// Package tunnel publishes one loopback port through a self-hosted DeskHelm
// gateway, as `ssh -N -R` does on Linux (ADR 0080).
package tunnel

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"errors"
	"fmt"
	"io"
	"net"
	"sync"
	"time"

	"golang.org/x/crypto/ssh"
)

const (
	user             = "deskhelm-relay"
	dialTimeout      = 5 * time.Second
	handshakeTimeout = 10 * time.Second
	maxStreams       = 32
)

// Keepalives find a dead path, such as after sleep or a network change.
var (
	keepaliveEvery   = 5 * time.Second
	keepaliveTimeout = 10 * time.Second
)

// Why a tunnel did not open or did not last.
var (
	ErrNetwork = errors.New("network")
	ErrHostKey = errors.New("host_key")
	ErrRefused = errors.New("refused")
	ErrForward = errors.New("forward")
	ErrLost    = errors.New("lost")
)

// Config names the gateway, its pinned key and this computer's own key.
type Config struct {
	Relay     string `json:"relay"`
	SSHPort   int    `json:"ssh_port"`
	Port      int    `json:"port"`
	LocalPort int    `json:"local_port"`
	Seed      []byte `json:"seed"`     // Ed25519 private seed
	HostKey   []byte `json:"host_key"` // Ed25519 public key
}

func (c *Config) check() error {
	if ip := net.ParseIP(c.Relay).To4(); ip == nil || ip.String() != c.Relay {
		return errors.New("the gateway must be an IPv4 address")
	}
	for _, port := range []int{c.SSHPort, c.Port, c.LocalPort} {
		if port < 1 || port > 65535 {
			return errors.New("a port is invalid")
		}
	}
	if len(c.Seed) != ed25519.SeedSize || len(c.HostKey) != ed25519.PublicKeySize {
		return errors.New("a key is invalid")
	}
	return nil
}

// Run holds the tunnel until ctx ends or the gateway is lost. It calls ready
// once the gateway has confirmed the public port.
func Run(ctx context.Context, c Config, ready func()) error {
	if err := c.check(); err != nil {
		return err
	}
	signer, err := ssh.NewSignerFromKey(ed25519.NewKeyFromSeed(c.Seed))
	if err != nil {
		return err
	}
	pinned, err := ssh.NewPublicKey(ed25519.PublicKey(c.HostKey))
	if err != nil {
		return err
	}
	address := net.JoinHostPort(c.Relay, fmt.Sprint(c.SSHPort))
	raw, err := (&net.Dialer{Timeout: dialTimeout}).DialContext(ctx, "tcp4", address)
	if err != nil {
		return ErrNetwork
	}
	defer raw.Close()
	defer context.AfterFunc(ctx, func() { raw.Close() })()
	_ = raw.SetDeadline(time.Now().Add(handshakeTimeout))
	wrongKey, verified := false, false
	conn, channels, requests, err := ssh.NewClientConn(raw, address, &ssh.ClientConfig{
		User:              user,
		Auth:              []ssh.AuthMethod{ssh.PublicKeys(signer)},
		HostKeyAlgorithms: []string{ssh.KeyAlgoED25519},
		HostKeyCallback: func(_ string, _ net.Addr, key ssh.PublicKey) error {
			if !bytes.Equal(key.Marshal(), pinned.Marshal()) {
				wrongKey = true
				return ErrHostKey
			}
			verified = true
			return nil
		},
	})
	switch {
	case wrongKey:
		return ErrHostKey
	case err != nil && verified:
		return ErrRefused
	case err != nil:
		return ErrNetwork
	}
	client := ssh.NewClient(conn, channels, requests)
	defer client.Close()
	listener, err := client.Listen("tcp", fmt.Sprintf("0.0.0.0:%d", c.Port))
	if err != nil {
		return ErrForward
	}
	_ = raw.SetDeadline(time.Time{})
	go keepalive(client, keepaliveEvery, keepaliveTimeout)
	ready()
	serve(listener, fmt.Sprintf("127.0.0.1:%d", c.LocalPort))
	return ErrLost
}

func keepalive(client *ssh.Client, every, timeout time.Duration) {
	for {
		time.Sleep(every)
		answered := make(chan error, 1)
		go func() {
			_, _, err := client.SendRequest("keepalive@openssh.com", true, nil)
			answered <- err
		}()
		select {
		case err := <-answered:
			if err != nil {
				return
			}
		case <-time.After(timeout):
			client.Close()
			return
		}
	}
}

func serve(listener net.Listener, local string) {
	slots := make(chan struct{}, maxStreams)
	for {
		remote, err := listener.Accept()
		if err != nil {
			return
		}
		select {
		case slots <- struct{}{}:
			go func() {
				defer func() { <-slots }()
				join(remote, local)
			}()
		default:
			remote.Close()
		}
	}
}

func join(remote net.Conn, address string) {
	defer remote.Close()
	local, err := net.DialTimeout("tcp4", address, dialTimeout)
	if err != nil {
		return
	}
	defer local.Close()
	var both sync.WaitGroup
	for _, way := range [][2]net.Conn{{local, remote}, {remote, local}} {
		both.Go(func() {
			_, err := io.Copy(way[0], way[1])
			half, ok := way[0].(interface{ CloseWrite() error })
			if err != nil || !ok || half.CloseWrite() != nil {
				remote.Close()
				local.Close()
			}
		})
	}
	both.Wait()
}
