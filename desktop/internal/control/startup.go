package control

import "encoding/json"

// Startup is a login entry that the manager owns itself, where DeskHelm has
// no user service to enable.
type Startup interface {
	// State is on, off, foreign or other_bridge.
	State() (string, error)
	Set(enabled bool) error
}

type withStartup struct {
	Backend
	startup Startup
}

// WithStartup answers the autostart request from the manager's own login
// entry. Every other request reaches the backend unchanged.
func WithStartup(backend Backend, startup Startup) Backend {
	return withStartup{backend, startup}
}

func (w withStartup) Call(method string, params map[string]any, result any) error {
	if method != "autostart" {
		return w.Backend.Call(method, params, result)
	}
	if enabled, ok := params["enabled"].(bool); ok {
		if err := w.startup.Set(enabled); err != nil {
			return &Error{Code: "failed", Message: err.Error()}
		}
	}
	state, err := w.startup.State()
	if err != nil {
		return &Error{Code: "failed", Message: err.Error()}
	}
	if result == nil {
		return nil
	}
	data, err := json.Marshal(map[string]string{"autostart": state, "scope": "manager"})
	if err != nil {
		return err
	}
	return json.Unmarshal(data, result)
}
