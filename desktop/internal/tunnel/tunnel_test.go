package tunnel

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"errors"
	"io"
	"net"
	"testing"
	"time"

	"golang.org/x/crypto/ssh"
)

// gateway is a synthetic stand-in for the relay's sshd.
type gateway struct {
	port   int
	host   ed25519.PublicKey
	seed   []byte
	refuse bool // the forward
	mute   chan struct{}
	conns  chan *ssh.ServerConn
}

func newGateway(t *testing.T) *gateway {
	t.Helper()
	public, private, _ := ed25519.GenerateKey(rand.Reader)
	_, client, _ := ed25519.GenerateKey(rand.Reader)
	g := &gateway{host: public, seed: client.Seed(), mute: make(chan struct{}), conns: make(chan *ssh.ServerConn, 4)}
	signer, _ := ssh.NewSignerFromKey(private)
	allowed, _ := ssh.NewPublicKey(client.Public())
	config := &ssh.ServerConfig{PublicKeyCallback: func(meta ssh.ConnMetadata, key ssh.PublicKey) (*ssh.Permissions, error) {
		if meta.User() != user || !bytes.Equal(key.Marshal(), allowed.Marshal()) {
			return nil, errors.New("refused")
		}
		return nil, nil
	}}
	config.AddHostKey(signer)
	listener, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { listener.Close() })
	g.port = listener.Addr().(*net.TCPAddr).Port
	go func() {
		for {
			raw, err := listener.Accept()
			if err != nil {
				return
			}
			go g.serve(raw, config)
		}
	}()
	return g
}

func (g *gateway) serve(raw net.Conn, config *ssh.ServerConfig) {
	conn, channels, requests, err := ssh.NewServerConn(raw, config)
	if err != nil {
		raw.Close()
		return
	}
	go func() {
		for channel := range channels {
			channel.Reject(ssh.Prohibited, "")
		}
	}()
	for request := range requests {
		if request.Type == "tcpip-forward" {
			var asked struct {
				Host string
				Port uint32
			}
			ssh.Unmarshal(request.Payload, &asked)
			ok := !g.refuse && asked.Host == "0.0.0.0" && asked.Port == 28768
			request.Reply(ok, nil)
			if ok {
				g.conns <- conn
			}
			continue
		}
		select {
		case <-g.mute:
		default:
			request.Reply(false, nil)
		}
	}
}

func (g *gateway) config(local int) Config {
	return Config{Relay: "127.0.0.1", SSHPort: g.port, Port: 28768, LocalPort: local, Seed: g.seed, HostKey: g.host}
}

func open(t *testing.T, c Config) (context.CancelFunc, chan error) {
	t.Helper()
	ctx, cancel := context.WithCancel(context.Background())
	t.Cleanup(cancel)
	ready, ended := make(chan struct{}), make(chan error, 1)
	go func() { ended <- Run(ctx, c, func() { close(ready) }) }()
	select {
	case <-ready:
	case err := <-ended:
		t.Fatal("did not open: ", err)
	case <-time.After(5 * time.Second):
		t.Fatal("did not open in time")
	}
	return cancel, ended
}

func finished(t *testing.T, ended chan error) error {
	t.Helper()
	select {
	case err := <-ended:
		return err
	case <-time.After(5 * time.Second):
		t.Fatal("the tunnel did not end")
		return nil
	}
}

func TestAPhoneReachesTheLocalListenerAndTheTunnelEndsOnRequest(t *testing.T) {
	g := newGateway(t)
	local, _ := net.Listen("tcp4", "127.0.0.1:0")
	defer local.Close()
	go func() {
		peer, err := local.Accept()
		if err != nil {
			return
		}
		data, _ := io.ReadAll(peer) // Needs the phone's half close.
		peer.Write(append([]byte("echo "), data...))
		peer.Close()
	}()
	cancel, ended := open(t, g.config(local.Addr().(*net.TCPAddr).Port))
	conn := <-g.conns
	channel, requests, err := conn.OpenChannel("forwarded-tcpip", ssh.Marshal(struct {
		Host   string
		Port   uint32
		Origin string
		From   uint32
	}{"0.0.0.0", 28768, "192.0.2.1", 5000}))
	if err != nil {
		t.Fatal(err)
	}
	go ssh.DiscardRequests(requests)
	channel.Write([]byte("hello"))
	channel.CloseWrite()
	if answer, _ := io.ReadAll(channel); string(answer) != "echo hello" {
		t.Errorf("got %q", answer)
	}
	cancel()
	finished(t, ended)
}

func TestEachRefusalIsNamedAndNothingIsPublished(t *testing.T) {
	g := newGateway(t)
	other := make([]byte, 32)
	cases := []struct {
		name   string
		want   error
		change func(*Config)
	}{
		{"another gateway key", ErrHostKey, func(c *Config) { c.HostKey = other }},
		{"an unknown workstation key", ErrRefused, func(c *Config) { c.Seed = other }},
		{"a port of someone else", ErrForward, func(c *Config) { c.Port = 28769 }},
		{"nothing listening", ErrNetwork, func(c *Config) { c.SSHPort = 1 }},
	}
	for _, test := range cases {
		c := g.config(1)
		test.change(&c)
		if err := Run(context.Background(), c, func() { t.Error(test.name, ": ready") }); !errors.Is(err, test.want) {
			t.Errorf("%s: %v", test.name, err)
		}
	}
}

func TestASilentGatewayIsGivenUp(t *testing.T) {
	every, timeout := keepaliveEvery, keepaliveTimeout
	keepaliveEvery, keepaliveTimeout = 20*time.Millisecond, 100*time.Millisecond
	defer func() { keepaliveEvery, keepaliveTimeout = every, timeout }()
	g := newGateway(t)
	_, ended := open(t, g.config(1))
	close(g.mute)
	if err := finished(t, ended); !errors.Is(err, ErrLost) {
		t.Error(err)
	}
}
