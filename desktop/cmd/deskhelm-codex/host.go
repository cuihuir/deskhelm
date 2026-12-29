package main

import (
	"bufio"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

const (
	hostQueueLines = 4096
	hostQueueBytes = 32 << 20
	dialTimeout    = 5 * time.Second
	retryInitial   = 200 * time.Millisecond
	retryMax       = 5 * time.Second
)

// hostConn is the one DeskHelm host sharing the connection.
type hostConn struct {
	conn   io.ReadWriteCloser
	queue  chan []byte
	queued atomic.Int64
	done   chan struct{}
	once   sync.Once
}

func newHostConn(conn io.ReadWriteCloser) *hostConn {
	return &hostConn{conn: conn, queue: make(chan []byte, hostQueueLines), done: make(chan struct{})}
}

func (h *hostConn) enqueue(line []byte) bool {
	if h.queued.Add(int64(len(line))) > hostQueueBytes {
		return false
	}
	select {
	case h.queue <- line:
		return true
	default:
		return false
	}
}

func (h *hostConn) write() {
	for {
		select {
		case line := <-h.queue:
			if _, err := h.conn.Write(line); err != nil {
				h.close()
				return
			}
			h.queued.Add(-int64(len(line)))
		case <-h.done:
			return
		}
	}
}

func (h *hostConn) close() {
	h.once.Do(func() {
		close(h.done)
		_ = h.conn.Close()
	})
}

// serveHosts keeps one host connected. The app also starts this program for a
// short check that never initializes; such an instance stays away from the host.
func (p *proxy) serveHosts(dial func() (io.ReadWriteCloser, error), stop <-chan struct{}) {
	select {
	case <-stop:
		return
	case <-p.initialized:
	}
	delay := retryInitial
	for {
		if conn, err := dial(); err == nil {
			delay = retryInitial
			p.serveHost(conn, stop)
		}
		select {
		case <-stop:
			return
		case <-time.After(delay):
		}
		delay = min(delay*2, retryMax)
	}
}

func (p *proxy) serveHost(conn io.ReadWriteCloser, stop <-chan struct{}) {
	host := newHostConn(conn)
	go host.write()
	go func() {
		select {
		case <-stop:
			host.close()
		case <-host.done:
		}
	}()
	// The open threads and requests go first, under the same lock as live
	// traffic, so the host sees one consistent order.
	p.mu.Lock()
	replay := [][]byte{p.hello()}
	for _, id := range p.threads.order {
		replay = append(replay, p.threads.values[id].envelope())
	}
	for _, id := range p.pending.order {
		replay = append(replay, p.pending.values[id])
	}
	replay = append(replay, []byte("{\"type\":\"ready\"}\n"))
	admitted := true
	for _, line := range replay {
		admitted = admitted && line != nil && host.enqueue(line)
	}
	if admitted {
		p.host = host
	}
	p.mu.Unlock()
	reader := bufio.NewReaderSize(conn, 64<<10)
	for admitted {
		line, err := readLine(reader, hostLineLimit)
		if err != nil || !p.fromHost(host, line) {
			break
		}
	}
	host.close()
	p.mu.Lock()
	if p.host == host {
		p.host = nil
	}
	p.mu.Unlock()
}

func (p *proxy) dropHost() {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.host != nil {
		p.host.close()
		p.host = nil
	}
}

func readLine(reader *bufio.Reader, limit int) ([]byte, error) {
	var line []byte
	for {
		part, err := reader.ReadSlice('\n')
		line = append(line, part...)
		if len(line) > limit {
			return nil, errors.New("line too long")
		}
		if err == nil {
			return line, nil
		}
		if err != bufio.ErrBufferFull {
			return nil, err
		}
	}
}

// fromHost reports whether the host may stay connected.
func (p *proxy) fromHost(host *hostConn, line []byte) bool {
	var frame struct {
		Type    string          `json:"type"`
		Seq     int64           `json:"seq"`
		ID      json.RawMessage `json:"id"`
		Result  json.RawMessage `json:"result"`
		Message json.RawMessage `json:"message"`
	}
	if json.Unmarshal(line, &frame) != nil {
		return false
	}
	switch frame.Type {
	case "request":
		// Its answer returns to the host alone, recognised by this prefix.
		var message rpc
		if json.Unmarshal(frame.Message, &message) != nil || message.Method == nil ||
			!strings.HasPrefix(message.key(), hostIDPrefix) {
			return false
		}
		return p.writeCodex(append(append([]byte(nil), frame.Message...), '\n')) == nil
	case "answer":
		key := (&rpc{ID: frame.ID}).key()
		if key == "" || !given(frame.Result) {
			return false
		}
		p.mu.Lock()
		_, open := p.pending.take(key)
		if open {
			p.answered.put(key, struct{}{})
		}
		p.mu.Unlock()
		if open {
			answer := fmt.Appendf(nil, "{\"id\":%s,\"result\":%s}\n", key, frame.Result)
			if p.writeCodex(answer) != nil {
				// Unknown to the host: it gets no acknowledgement.
				return false
			}
		}
		return host.enqueue(fmt.Appendf(nil, "{\"type\":\"answered\",\"seq\":%d,\"written\":%t}\n", frame.Seq, open))
	}
	return false
}

// dialHost opens the host's endpoint: a Unix socket, or a file naming a
// loopback port and the key both ends prove they can read
// (deskhelm_protocol.local).
func dialHost(path string) (io.ReadWriteCloser, error) {
	info, err := os.Lstat(path)
	if err != nil {
		return nil, err
	}
	if info.Mode()&os.ModeSocket != 0 {
		return net.DialTimeout("unix", path, dialTimeout)
	}
	if !info.Mode().IsRegular() || info.Size() > 4096 {
		return nil, errors.New("the endpoint file is invalid")
	}
	body, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var endpoint struct {
		Port int    `json:"port"`
		Key  string `json:"key"`
	}
	if json.Unmarshal(body, &endpoint) != nil {
		return nil, errors.New("the endpoint file is invalid")
	}
	key, err := hex.DecodeString(endpoint.Key)
	if err != nil || len(key) != 32 || endpoint.Port <= 0 || endpoint.Port > 65535 {
		return nil, errors.New("the endpoint file is invalid")
	}
	conn, err := net.DialTimeout("tcp", fmt.Sprintf("127.0.0.1:%d", endpoint.Port), dialTimeout)
	if err != nil {
		return nil, err
	}
	_ = conn.SetDeadline(time.Now().Add(dialTimeout))
	if err := prove(conn, key); err != nil {
		_ = conn.Close()
		return nil, err
	}
	_ = conn.SetDeadline(time.Time{})
	return conn, nil
}

func proof(key []byte, side string, client, server []byte) []byte {
	mac := hmac.New(sha256.New, key)
	mac.Write([]byte("deskhelm-local-1\x00" + side))
	mac.Write(client)
	mac.Write(server)
	return mac.Sum(nil)
}

// prove sends a nonce, checks the listener's proof and answers with its own.
// The key itself never leaves this process.
func prove(conn io.ReadWriter, key []byte) error {
	client := make([]byte, 32)
	if _, err := rand.Read(client); err != nil {
		return err
	}
	if _, err := conn.Write(client); err != nil {
		return err
	}
	answer := make([]byte, 64)
	if _, err := io.ReadFull(conn, answer); err != nil {
		return err
	}
	if !hmac.Equal(answer[32:], proof(key, "server", client, answer[:32])) {
		return errors.New("the local endpoint could not identify itself")
	}
	_, err := conn.Write(proof(key, "client", client, answer[:32]))
	return err
}
