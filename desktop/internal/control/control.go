// Package control talks to the DeskHelm backend on this computer. The backend
// owns every rule and all state; this package only carries requests.
package control

import (
	"time"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

// ErrUnsupported means this platform has no DeskHelm backend yet.
var ErrUnsupported = lang.New("此平台的后台尚未支持")

// Error is a refusal the backend worded for the user.
type Error struct {
	Code      string    `json:"code"`
	Message   string    `json:"message"`
	Addresses []Address `json:"addresses"`
}

func (e *Error) Error() string { return e.Message }

// Address is one LAN address the user can choose.
type Address struct {
	Address   string `json:"address"`
	Interface string `json:"interface"`
}

// Backend answers one request at a time. Closing it ends any pairing code it
// issued and leaves the connection service running.
type Backend interface {
	Call(method string, params map[string]any, result any) error
	Close()
}

type State struct {
	Version     string       `json:"version"`
	Socket      string       `json:"socket"`
	Service     string       `json:"service"` // running, stopped or failed
	Message     string       `json:"message"`
	Bridge      bool         `json:"bridge"`
	Discovery   *bool        `json:"discovery"` // nil: not used by this Bridge
	Connections *Connections `json:"connections"`
	// CodexHost shares the Codex desktop app's threads; nil: not used here.
	CodexHost *bool `json:"codex_host"`
	// CodexLink is on, off or foreign, and empty where the app cannot be linked.
	CodexLink string `json:"-"`
	// LANBlocked: the system firewall keeps phones out until the user allows it.
	LANBlocked bool `json:"-"`
	// Unsupported names what this system's DeskHelm lacks: invites, roots,
	// discovery or terminal. The window never offers those.
	Unsupported []string `json:"unsupported"`
}

// Lacks reports whether the backend said this feature is absent here.
func (s *State) Lacks(feature string) bool {
	if s == nil {
		return false
	}
	for _, name := range s.Unsupported {
		if name == feature {
			return true
		}
	}
	return false
}

type Connections struct {
	Web          Listener      `json:"web"`
	LAN          Listener      `json:"lan"`
	Paused       bool          `json:"paused"` // no phone can connect
	Relays       []Relay       `json:"relays"`
	RelaysNotice string        `json:"relays_notice"`
	Roots        []Root        `json:"roots"`
	RootsLocked  bool          `json:"roots_locked"`
	RootsNotice  string        `json:"roots_notice"`
	Sessions     SessionCounts `json:"sessions"`
}

type Listener struct {
	Running bool     `json:"running"`
	Address string   `json:"address"`
	Message string   `json:"message"`
	Devices []string `json:"devices"`
}

type Relay struct {
	Name    string   `json:"name"`
	Address string   `json:"address"`
	Enabled bool     `json:"enabled"`
	State   string   `json:"state"` // connected, connecting, error, disabled, paused or idle
	Message string   `json:"message"`
	Devices []string `json:"devices"`
}

type Root struct {
	Name string `json:"name"`
	Path string `json:"path"`
	Key  string `json:"key"`
}

type SessionCounts struct {
	Controllable int `json:"controllable"`
	Observed     int `json:"observed"`
}

type Sessions struct {
	Connected bool      `json:"connected"`
	Total     int       `json:"total"`
	Sessions  []Session `json:"sessions"`
}

type Session struct {
	AgentID      string `json:"agent_id"`
	Label        string `json:"label"`
	Project      string `json:"project"`
	Activity     string `json:"activity"`
	Controllable bool   `json:"controllable"`
}

// Pairing is a short-lived code. Never log it.
type Pairing struct {
	URI       string `json:"uri"`
	Address   string `json:"address"`
	ExpiresIn int    `json:"expires_in"`
}

func (p Pairing) Lifetime() time.Duration { return time.Duration(p.ExpiresIn) * time.Second }

// Options select the backend. Empty values mean the user's installed DeskHelm
// and its default Bridge.
type Options struct {
	Command string
	Socket  string
}
