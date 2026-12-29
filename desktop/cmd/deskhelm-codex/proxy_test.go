package main

import (
	"bufio"
	"bytes"
	"crypto/hmac"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// The codex in these tests is this test binary, copied, acting on a few
// synthetic JSON-RPC lines. Nothing here was captured from a real app-server.

func TestMain(m *testing.M) {
	if os.Getenv("DESKHELM_FAKE_CODEX") == "1" {
		os.Exit(fakeCodex())
	}
	os.Exit(m.Run())
}

func fakeCodex() int {
	shared := false
	for _, arg := range os.Args[1:] {
		shared = shared || arg == "app-server"
	}
	if !shared {
		fmt.Println(strings.Join(os.Args[1:], " "))
		return 7
	}
	reader := bufio.NewReader(os.Stdin)
	say := func(format string, values ...any) { fmt.Printf(format+"\n", values...) }
	for {
		line, err := reader.ReadBytes('\n')
		if err != nil {
			return 3
		}
		var message struct {
			ID     json.RawMessage `json:"id"`
			Method string          `json:"method"`
			Params struct {
				ThreadID string `json:"threadId"`
				Code     int    `json:"code"`
			} `json:"params"`
			Result json.RawMessage `json:"result"`
		}
		if json.Unmarshal(line, &message) != nil {
			os.Stdout.Write(line)
			continue
		}
		switch message.Method {
		case "initialize":
			say(`{"id":%s,"result":{"userAgent":"fake/1.0"}}`, message.ID)
		case "thread/resume":
			say(`{"id":%s,"result":{"cwd":"/work/demo","runtimeWorkspaceRoots":["/work/demo"],"thread":{"id":%q,"cwd":"/work/demo","status":{"type":"idle"},"turns":[{"id":"old","status":"completed","items":[{"text":"history"}]},{"id":"live","status":"inProgress","items":[]}]}}}`,
				message.ID, message.Params.ThreadID)
		case "turn/start":
			say(`{"id":%s,"result":{"turn":{"id":"turn-1"}}}`, message.ID)
			say(`{"method":"turn/started","params":{"threadId":%q,"turn":{"id":"turn-1"}}}`, message.Params.ThreadID)
			say(`{"method":"item/agentMessage/delta","params":{"threadId":%q,"delta":"x"}}`, message.Params.ThreadID)
		case "test/ask":
			say(`{"id":41,"method":"item/fileChange/requestApproval","params":{"threadId":%q}}`, message.Params.ThreadID)
		case "test/flood":
			for range 20000 {
				say(`{"method":"item/completed","params":{"threadId":"t1","item":{"text":%q}}}`, strings.Repeat("x", 4096))
			}
			say(`{"method":"test/flooded"}`)
		case "test/exit":
			return message.Params.Code
		case "":
			say(`{"method":"test/answered","params":{"id":%s,"result":%s}}`, message.ID, message.Result)
			say(`{"method":"serverRequest/resolved","params":{"threadId":"t1","requestId":%s}}`, message.ID)
		}
	}
}

type harness struct {
	t        *testing.T
	endpoint string
	app      *io.PipeWriter
	out      *bufio.Reader
	code     chan int
}

func start(t *testing.T) *harness {
	t.Helper()
	self, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	body, err := os.ReadFile(self)
	if err != nil {
		t.Fatal(err)
	}
	directory := t.TempDir()
	codex := filepath.Join(directory, "codex-fake")
	if err := os.WriteFile(codex, body, 0o700); err != nil {
		t.Fatal(err)
	}
	t.Setenv("DESKHELM_CODEX", codex)
	t.Setenv("DESKHELM_FAKE_CODEX", "1")
	stdin, app := io.Pipe()
	out, stdout := io.Pipe()
	h := &harness{t, filepath.Join(directory, "codex-desktop.sock"), app, bufio.NewReader(out), make(chan int, 1)}
	go func() {
		h.code <- run([]string{"app-server", "--listen", "stdio://"}, stdin, stdout, io.Discard, h.endpoint)
		stdout.Close()
	}()
	t.Cleanup(func() { app.Close() })
	return h
}

func (h *harness) initialize() {
	h.t.Helper()
	h.send(`{"id":1,"method":"initialize","params":{"capabilities":{"experimentalApi":true}}}`)
	h.expect(`{"id":1,"result":{"userAgent":"fake/1.0"}}`)
}

func (h *harness) send(line string) {
	h.t.Helper()
	if _, err := io.WriteString(h.app, line+"\n"); err != nil {
		h.t.Fatal(err)
	}
}

func (h *harness) expect(line string) {
	h.t.Helper()
	got, err := h.out.ReadString('\n')
	if err != nil || got != line+"\n" {
		h.t.Fatalf("app read %q (%v), want %q", got, err, line)
	}
}

func (h *harness) exit() int {
	h.t.Helper()
	select {
	case code := <-h.code:
		return code
	case <-time.After(10 * time.Second):
		h.t.Fatal("the proxy did not exit")
		return -1
	}
}

type host struct {
	t      *testing.T
	conn   net.Conn
	reader *bufio.Reader
}

func (h *harness) listen() net.Listener {
	h.t.Helper()
	listener, err := net.Listen("unix", h.endpoint)
	if err != nil {
		h.t.Fatal(err)
	}
	h.t.Cleanup(func() { listener.Close() })
	return listener
}

func accept(t *testing.T, listener net.Listener) *host {
	t.Helper()
	listener.(interface{ SetDeadline(time.Time) error }).SetDeadline(time.Now().Add(10 * time.Second))
	conn, err := listener.Accept()
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { conn.Close() })
	return &host{t, conn, bufio.NewReaderSize(conn, 1<<20)}
}

func (h *host) send(line string) {
	h.t.Helper()
	if _, err := io.WriteString(h.conn, line+"\n"); err != nil {
		h.t.Fatal(err)
	}
}

func (h *host) read() map[string]any {
	h.t.Helper()
	h.conn.SetReadDeadline(time.Now().Add(10 * time.Second))
	line, err := h.reader.ReadBytes('\n')
	if err != nil {
		h.t.Fatalf("host read: %v", err)
	}
	var envelope map[string]any
	if err := json.Unmarshal(line, &envelope); err != nil {
		h.t.Fatal(err)
	}
	return envelope
}

// until skips envelopes up to the first of one type.
func (h *host) until(kind string) map[string]any {
	h.t.Helper()
	for {
		if envelope := h.read(); envelope["type"] == kind {
			return envelope
		}
	}
}

func (h *host) message(method string) map[string]any {
	h.t.Helper()
	for {
		envelope := h.until("message")
		if message := envelope["message"].(map[string]any); message["method"] == method {
			return envelope
		}
	}
}

func TestPassesThroughWithoutAHost(t *testing.T) {
	h := start(t)
	h.send(`{"id":1,"method":"initialize","params":{"capabilities":{"experimentalApi":true}}}`)
	h.expect(`{"id":1,"result":{"userAgent":"fake/1.0"}}`)
	h.send(`not json at all`)
	h.expect(`not json at all`)
	// An id the proxy never saw, and one that only looks like the host's.
	h.send(`{"id":99,"result":{"a":  1}}`)
	h.expect(`{"method":"test/answered","params":{"id":99,"result":{"a":  1}}}`)
	h.expect(`{"method":"serverRequest/resolved","params":{"threadId":"t1","requestId":99}}`)
	h.send(`{"id":2,"method":"test/exit","params":{"code":5}}`)
	if code := h.exit(); code != 5 {
		t.Fatalf("exit code %d, want 5", code)
	}
}

func TestClosesCodexWhenTheAppCloses(t *testing.T) {
	h := start(t)
	h.app.Close()
	if code := h.exit(); code != 3 {
		t.Fatalf("exit code %d, want codex's 3", code)
	}
}

func TestRunsOtherCommandsUnchanged(t *testing.T) {
	h := start(t)
	h.app.Close()
	h.exit()
	var out bytes.Buffer
	code := run([]string{"exec", "--json", "hello"}, strings.NewReader(""), &out, io.Discard, h.endpoint)
	if code != 7 || out.String() != "exec --json hello\n" {
		t.Fatalf("got %d %q", code, out.String())
	}
}

func TestRefusesToRunItself(t *testing.T) {
	self, _ := os.Executable()
	t.Setenv("DESKHELM_CODEX", self)
	var errors bytes.Buffer
	if code := run([]string{"app-server"}, strings.NewReader(""), io.Discard, &errors, ""); code != 127 {
		t.Fatalf("exit code %d", code)
	}
	if !strings.Contains(errors.String(), "itself") || strings.Contains(errors.String(), self) {
		t.Fatalf("message %q", errors.String())
	}
}

func TestALateHostGetsOpenThreadsAndRequests(t *testing.T) {
	h := start(t)
	h.send(`{"id":1,"method":"initialize","params":{"capabilities":{"experimentalApi":true}}}`)
	h.expect(`{"id":1,"result":{"userAgent":"fake/1.0"}}`)
	h.send(`{"id":2,"method":"thread/resume","params":{"threadId":"t1"}}`)
	if line, _ := h.out.ReadString('\n'); !strings.Contains(line, `"history"`) {
		t.Fatalf("the app lost its history: %q", line)
	}
	h.send(`{"id":3,"method":"thread/resume","params":{"threadId":"t2"}}`)
	h.out.ReadString('\n')
	h.send(`{"id":4,"method":"turn/start","params":{"threadId":"t1","runtimeWorkspaceRoots":null,"environments":[{"environmentId":"local","cwd":"/work/demo","runtimeWorkspaceRoots":["/work","/work/demo"]}],"input":[{"text":"secret prompt"}]}}`)
	h.expect(`{"id":4,"result":{"turn":{"id":"turn-1"}}}`)
	h.expect(`{"method":"turn/started","params":{"threadId":"t1","turn":{"id":"turn-1"}}}`)
	h.expect(`{"method":"item/agentMessage/delta","params":{"threadId":"t1","delta":"x"}}`)
	h.send(`{"id":5,"method":"test/ask","params":{"threadId":"t1"}}`)
	h.expect(`{"id":41,"method":"item/fileChange/requestApproval","params":{"threadId":"t1"}}`)
	h.send(`{"id":6,"method":"thread/unsubscribe","params":{"threadId":"t2"}}`)

	listener := h.listen()
	peer := accept(t, listener)
	hello := peer.read()
	if hello["type"] != "hello" || hello["experimentalApi"] != true || hello["userAgent"] != "fake/1.0" || len(hello["instance"].(string)) != 32 {
		t.Fatalf("hello %v", hello)
	}
	opened := peer.read()
	result := opened["result"].(map[string]any)
	thread := result["thread"].(map[string]any)
	turns, _ := json.Marshal(thread["turns"])
	if opened["type"] != "thread" || thread["id"] != "t1" || string(turns) != `[{"id":"turn-1","status":"inProgress"}]` || result["cwd"] != "/work/demo" {
		t.Fatalf("thread %v", opened)
	}
	request := peer.read()
	if request["type"] != "message" || request["from"] != "codex" || request["message"].(map[string]any)["method"] != "item/fileChange/requestApproval" {
		t.Fatalf("request %v", request)
	}
	if ready := peer.read(); ready["type"] != "ready" {
		t.Fatalf("after the replay came %v", ready)
	}
}

// The app also starts this program for a check that never initializes.
func TestAnInstanceThatNeverInitializesStaysAwayFromTheHost(t *testing.T) {
	h := start(t)
	listener := h.listen()
	h.send(`{"id":2,"method":"thread/resume","params":{"threadId":"t1"}}`)
	h.out.ReadString('\n')
	listener.(*net.UnixListener).SetDeadline(time.Now().Add(1500 * time.Millisecond))
	if conn, err := listener.Accept(); err == nil {
		conn.Close()
		t.Fatal("an instance that never initialized reached the host")
	}
	listener.(*net.UnixListener).SetDeadline(time.Time{})
	h.initialize()
	accept(t, listener).until("ready")
}

func TestTheFirstAnswerWinsAndTheHostLearnsWhich(t *testing.T) {
	h := start(t)
	h.initialize()
	peer := accept(t, h.listen())
	peer.until("ready")
	h.send(`{"id":2,"method":"thread/resume","params":{"threadId":"t1"}}`)
	h.out.ReadString('\n')
	if opened := peer.until("thread"); strings.Contains(fmt.Sprint(opened), "history") {
		t.Fatalf("history reached the host: %v", opened)
	}

	// The host answers first; the app's later answer never reaches codex.
	h.send(`{"id":5,"method":"test/ask","params":{"threadId":"t1"}}`)
	h.expect(`{"id":41,"method":"item/fileChange/requestApproval","params":{"threadId":"t1"}}`)
	peer.message("item/fileChange/requestApproval")
	peer.send(`{"type":"answer","seq":1,"id":41,"result":{"decision":"accept"}}`)
	if ack := peer.until("answered"); ack["seq"] != 1.0 || ack["written"] != true {
		t.Fatalf("acknowledgement %v", ack)
	}
	h.expect(`{"method":"test/answered","params":{"id":41,"result":{"decision":"accept"}}}`)
	h.expect(`{"method":"serverRequest/resolved","params":{"threadId":"t1","requestId":41}}`)
	peer.message("serverRequest/resolved")
	h.send(`{"id":41,"result":{"decision":"decline"}}`)

	// The app answers first; the host is told that nothing of its was written.
	h.send(`{"id":6,"method":"test/ask","params":{"threadId":"t1"}}`)
	h.expect(`{"id":41,"method":"item/fileChange/requestApproval","params":{"threadId":"t1"}}`)
	peer.message("item/fileChange/requestApproval")
	h.send(`{"id":41,"result":{"decision":"decline"}}`)
	h.expect(`{"method":"test/answered","params":{"id":41,"result":{"decision":"decline"}}}`)
	h.expect(`{"method":"serverRequest/resolved","params":{"threadId":"t1","requestId":41}}`)
	native := peer.until("message")
	if native["from"] != "app" || fmt.Sprint(native["message"]) != "map[id:41 result:map[decision:decline]]" {
		t.Fatalf("the app's answer reached the host as %v", native)
	}
	peer.send(`{"type":"answer","seq":2,"id":41,"result":{"decision":"accept"}}`)
	if ack := peer.until("answered"); ack["seq"] != 2.0 || ack["written"] != false {
		t.Fatalf("acknowledgement %v", ack)
	}
}

func TestHostRequestsAreAnsweredToTheHostAlone(t *testing.T) {
	h := start(t)
	h.initialize()
	peer := accept(t, h.listen())
	peer.until("ready")
	peer.send(`{"type":"request","message":{"id":"deskhelm-abc:0:1","method":"turn/start","params":{"threadId":"t1"}}}`)
	answer := peer.until("message")
	if answer["from"] != "codex" || answer["message"].(map[string]any)["id"] != "deskhelm-abc:0:1" {
		t.Fatalf("answer %v", answer)
	}
	// The app sees the turn it did not start, but never the host's answer.
	h.expect(`{"method":"turn/started","params":{"threadId":"t1","turn":{"id":"turn-1"}}}`)
	h.expect(`{"method":"item/agentMessage/delta","params":{"threadId":"t1","delta":"x"}}`)
	peer.message("turn/started")
	// The app's own requests reach the host only as the thread they name.
	h.send(`{"id":9,"method":"turn/start","params":{"threadId":"t1","environments":[{"environmentId":"local","cwd":"/work/other","runtimeWorkspaceRoots":["/work/secret"]}],"input":[{"text":"secret prompt"}]}}`)
	for range 3 {
		h.out.ReadString('\n')
	}
	digest := peer.message("turn/start")
	if fmt.Sprint(digest) != "map[digest:true from:app message:map[id:9 method:turn/start params:map[environments:[map[cwd:/work/other]] threadId:t1]] type:message]" {
		t.Fatalf("digest %v", digest)
	}
	// A request outside the host's ids ends that host, never the app.
	peer.send(`{"type":"request","message":{"id":7,"method":"turn/start","params":{}}}`)
	peer.conn.SetReadDeadline(time.Now().Add(10 * time.Second))
	if _, err := io.ReadAll(peer.reader); err != nil {
		t.Fatalf("the host was not disconnected: %v", err)
	}
	h.send(`{"id":10,"method":"test/exit","params":{"code":0}}`)
	if code := h.exit(); code != 0 {
		t.Fatalf("exit code %d", code)
	}
}

func TestASlowHostIsDroppedWhileTheAppGoesOn(t *testing.T) {
	h := start(t)
	h.initialize()
	peer := accept(t, h.listen())
	peer.until("ready")
	// The host reads nothing more; about 80 MiB pass to the app regardless.
	h.send(`{"id":1,"method":"test/flood"}`)
	deadline := time.After(30 * time.Second)
	done := make(chan bool, 1)
	go func() {
		for {
			line, err := h.out.ReadString('\n')
			if err != nil || line == "{\"method\":\"test/flooded\"}\n" {
				done <- err == nil
				return
			}
		}
	}()
	select {
	case ok := <-done:
		if !ok {
			t.Fatal("the app's stream broke")
		}
	case <-deadline:
		t.Fatal("the app waited for the host")
	}
	peer.conn.SetReadDeadline(time.Now().Add(10 * time.Second))
	if _, err := io.Copy(io.Discard, peer.reader); err != nil {
		t.Fatalf("the slow host was not disconnected: %v", err)
	}
}

func TestTheLoopbackEndpointNeedsTheKey(t *testing.T) {
	h := start(t)
	h.initialize()
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	key := make([]byte, 32)
	rand.Read(key)
	publish := func(key []byte) {
		body := fmt.Sprintf(`{"port": %d, "key": "%s"}`, listener.Addr().(*net.TCPAddr).Port, hex.EncodeToString(key))
		temporary := h.endpoint + ".new"
		if os.WriteFile(temporary, []byte(body), 0o600) != nil || os.Rename(temporary, h.endpoint) != nil {
			t.Fatal("cannot publish the endpoint")
		}
	}
	// What deskhelm_protocol.local.admit does.
	admit := func() (*host, bool) {
		peer := accept(t, listener)
		client, server := make([]byte, 32), make([]byte, 32)
		rand.Read(server)
		if _, err := io.ReadFull(peer.reader, client); err != nil {
			t.Fatal(err)
		}
		peer.conn.Write(append(server, proof(key, "server", client, server)...))
		answer := make([]byte, 32)
		peer.conn.SetReadDeadline(time.Now().Add(10 * time.Second))
		if _, err := io.ReadFull(peer.reader, answer); err != nil {
			return peer, false
		}
		return peer, hmac.Equal(answer, proof(key, "client", client, server))
	}
	wrong := make([]byte, 32)
	publish(wrong)
	if peer, ok := admit(); ok {
		t.Fatal("a proxy with the wrong key was admitted")
	} else if rest, _ := io.ReadAll(peer.reader); len(rest) != 0 {
		t.Fatalf("a proxy that could not check the endpoint sent %d bytes", len(rest))
	}
	publish(key)
	peer, ok := admit()
	if !ok {
		t.Fatal("the proxy's proof was wrong")
	}
	if hello := peer.read(); hello["type"] != "hello" {
		t.Fatalf("got %v", hello)
	}
}
