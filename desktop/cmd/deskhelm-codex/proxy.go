package main

import (
	"bufio"
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"io"
	"strings"
	"sync"
)

const (
	envelopeLimit = 4 << 20 // one line to the host
	hostLineLimit = 1 << 20 // one line from the host
	maxThreads    = 32
	maxPending    = 64
	maxSelections = 64
	maxAnswered   = 256
	hostIDPrefix  = `"deskhelm-`
)

// What the host uses. Everything else, such as token deltas, stays with the app.
var hostNotifications = map[string]bool{
	"item/started": true, "item/completed": true, "turn/started": true, "turn/completed": true,
	"thread/status/changed": true, "thread/settings/updated": true, "thread/closed": true,
	"serverRequest/resolved": true,
}

// Requests of the app that end or move a thread. The host sees only the
// thread and workspace they name.
var hostAppRequests = map[string]bool{
	"thread/unsubscribe": true, "thread/archive": true, "turn/start": true, "thread/settings/update": true,
}

var threadSelections = map[string]bool{"thread/start": true, "thread/resume": true, "thread/fork": true}

type rpc struct {
	ID     json.RawMessage `json:"id"`
	Method *string         `json:"method"`
	Params json.RawMessage `json:"params"`
	Result json.RawMessage `json:"result"`
	Error  json.RawMessage `json:"error"`
}

// key names a request id; a number and a string never collide.
func (m *rpc) key() string {
	id := bytes.TrimSpace(m.ID)
	if len(id) == 0 || bytes.Equal(id, []byte("null")) {
		return ""
	}
	return string(id)
}

// bounded is a small insertion-ordered map.
type bounded[V any] struct {
	limit  int
	values map[string]V
	order  []string
}

func newBounded[V any](limit int) *bounded[V] {
	return &bounded[V]{limit: limit, values: map[string]V{}}
}

func (b *bounded[V]) full() bool { return len(b.values) >= b.limit }

// put replaces or adds a value; the oldest one leaves when there is no room.
func (b *bounded[V]) put(key string, value V) {
	if _, known := b.values[key]; !known {
		if b.full() {
			b.take(b.order[0])
		}
		b.order = append(b.order, key)
	}
	b.values[key] = value
}

func (b *bounded[V]) take(key string) (V, bool) {
	value, known := b.values[key]
	if known {
		delete(b.values, key)
		for index, name := range b.order {
			if name == key {
				b.order = append(b.order[:index], b.order[index+1:]...)
				break
			}
		}
	}
	return value, known
}

type proxy struct {
	instance string
	codexMu  sync.Mutex
	codex    io.Writer
	app      io.Writer

	mu           sync.Mutex
	host         *hostConn
	initialize   string        // the id of the app's initialize request
	initialized  chan struct{} // closed once codex answered it: this is a desktop connection
	experimental bool
	userAgent    string
	selections   *bounded[struct{}] // thread requests of the app awaiting their result
	threads      *bounded[*thread]
	pending      *bounded[[]byte] // server requests nobody answered yet, as envelopes
	answered     *bounded[struct{}]
}

func newProxy(codex, app io.Writer) *proxy {
	instance := make([]byte, 16)
	_, _ = rand.Read(instance)
	return &proxy{
		instance: hex.EncodeToString(instance), codex: codex, app: app,
		selections: newBounded[struct{}](maxSelections), threads: newBounded[*thread](maxThreads),
		pending: newBounded[[]byte](maxPending), answered: newBounded[struct{}](maxAnswered),
		initialized: make(chan struct{}),
	}
}

// forward hands over every byte read, one line at a time.
func forward(source io.Reader, handle func([]byte)) {
	reader := bufio.NewReaderSize(source, 64<<10)
	for {
		line, err := reader.ReadBytes('\n')
		if len(line) > 0 {
			handle(line)
		}
		if err != nil {
			return
		}
	}
}

func (p *proxy) writeCodex(line []byte) error {
	p.codexMu.Lock()
	defer p.codexMu.Unlock()
	_, err := p.codex.Write(line)
	return err
}

func (p *proxy) fromApp(line []byte) {
	var message rpc
	if json.Unmarshal(line, &message) == nil {
		p.mu.Lock()
		keep := p.noteApp(&message, line)
		p.mu.Unlock()
		if !keep {
			return
		}
	}
	_ = p.writeCodex(line)
}

// noteApp reports whether the line still goes to codex.
func (p *proxy) noteApp(message *rpc, line []byte) bool {
	key := message.key()
	if key == "" {
		return true
	}
	if message.Method == nil {
		if _, open := p.pending.take(key); open {
			p.tee(messageEnvelope("app", message, line))
			return true
		}
		// The host answered first; codex must not see a second answer.
		_, late := p.answered.take(key)
		return !late
	}
	method := *message.Method
	switch {
	case method == "initialize":
		var params struct {
			Capabilities struct {
				ExperimentalAPI bool `json:"experimentalApi"`
			} `json:"capabilities"`
		}
		_ = json.Unmarshal(message.Params, &params)
		p.initialize, p.experimental = key, params.Capabilities.ExperimentalAPI
	case threadSelections[method]:
		p.selections.put(key, struct{}{})
	case hostAppRequests[method]:
		var params workspaceParams
		if json.Unmarshal(message.Params, &params) != nil {
			return true
		}
		if cached, known := p.threads.values[params.ThreadID]; known {
			if method == "thread/unsubscribe" || method == "thread/archive" || !cached.follow(&params) {
				p.threads.take(params.ThreadID)
			}
		}
		p.tee(digestEnvelope("app", message, &params))
	}
	return true
}

func (p *proxy) fromCodex(line []byte) {
	var message rpc
	if json.Unmarshal(line, &message) == nil {
		p.mu.Lock()
		keep := p.noteCodex(&message, line)
		p.mu.Unlock()
		if !keep {
			return
		}
	}
	_, _ = p.app.Write(line)
}

// noteCodex reports whether the line still goes to the app.
func (p *proxy) noteCodex(message *rpc, line []byte) bool {
	key := message.key()
	if message.Method == nil {
		if strings.HasPrefix(key, hostIDPrefix) {
			p.tee(messageEnvelope("codex", message, line))
			return false
		}
		if key == "" {
			return true
		}
		if key == p.initialize {
			var result struct {
				UserAgent string `json:"userAgent"`
			}
			_ = json.Unmarshal(message.Result, &result)
			if len(result.UserAgent) <= 512 {
				p.userAgent = result.UserAgent
			}
			p.initialize = ""
			if len(message.Error) == 0 {
				select {
				case <-p.initialized:
				default:
					close(p.initialized)
				}
			}
			p.tee(p.hello())
		} else if _, selected := p.selections.take(key); selected && len(message.Error) == 0 {
			if id, opened := openThread(message.Result); opened != nil {
				if _, known := p.threads.values[id]; known || !p.threads.full() {
					p.threads.put(id, opened)
					p.tee(opened.envelope())
				}
			}
		}
		return true
	}
	if key != "" {
		envelope := messageEnvelope("codex", message, line)
		if !p.pending.full() {
			p.pending.put(key, envelope)
		}
		p.tee(envelope)
		return true
	}
	if !hostNotifications[*message.Method] {
		return true
	}
	var params struct {
		ThreadID  string          `json:"threadId"`
		RequestID json.RawMessage `json:"requestId"`
		Status    json.RawMessage `json:"status"`
		Turn      struct {
			ID string `json:"id"`
		} `json:"turn"`
	}
	_ = json.Unmarshal(message.Params, &params)
	cached := p.threads.values[params.ThreadID]
	switch *message.Method {
	case "serverRequest/resolved":
		p.pending.take((&rpc{ID: params.RequestID}).key())
	case "thread/closed":
		p.threads.take(params.ThreadID)
	case "thread/status/changed":
		var status struct {
			Type string `json:"type"`
		}
		if cached == nil || json.Unmarshal(params.Status, &status) != nil {
			break
		}
		if status.Type == "notLoaded" {
			p.threads.take(params.ThreadID)
		} else {
			cached.fields["status"] = append(json.RawMessage(nil), params.Status...)
		}
	case "turn/started":
		if cached != nil {
			cached.turn = params.Turn.ID
		}
	case "turn/completed":
		if cached != nil {
			cached.turn = ""
		}
	}
	p.tee(messageEnvelope("codex", message, line))
	return true
}

// tee never waits: a host that cannot keep up loses its connection.
func (p *proxy) tee(envelope []byte) {
	if p.host == nil || envelope == nil {
		return
	}
	if !p.host.enqueue(envelope) {
		p.host.close()
		p.host = nil
	}
}

func (p *proxy) hello() []byte {
	line, _ := json.Marshal(map[string]any{
		"type": "hello", "version": 1, "instance": p.instance,
		"experimentalApi": p.experimental, "userAgent": p.userAgent,
	})
	return append(line, '\n')
}

func messageEnvelope(from string, message *rpc, line []byte) []byte {
	body := bytes.TrimSpace(line)
	if len(body)+64 > envelopeLimit {
		var params workspaceParams
		_ = json.Unmarshal(message.Params, &params)
		return digestEnvelope(from, message, &params)
	}
	envelope := make([]byte, 0, len(body)+64)
	envelope = append(envelope, `{"type":"message","from":"`+from+`","message":`...)
	envelope = append(envelope, body...)
	return append(envelope, '}', '\n')
}

// digestEnvelope names a message without its content.
func digestEnvelope(from string, message *rpc, params *workspaceParams) []byte {
	digest := map[string]any{"params": params}
	if id := message.key(); id != "" {
		digest["id"] = json.RawMessage(id)
	}
	if message.Method != nil {
		digest["method"] = *message.Method
	}
	if emptyList(params.Environments) {
		params.Environments = nil
	} else if given(params.Environments) {
		// Each environment's directory and nothing else of it.
		directories, err := json.Marshal(environmentDirectories(params.Environments))
		if err != nil || len(directories) <= len("[]") {
			directories = []byte("true")
		}
		params.Environments = directories
	}
	line, err := json.Marshal(map[string]any{"type": "message", "from": from, "digest": true, "message": digest})
	if err != nil || len(line) >= envelopeLimit {
		return nil
	}
	return append(line, '\n')
}
