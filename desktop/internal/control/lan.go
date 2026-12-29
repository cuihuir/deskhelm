package control

// LANAccess is the system firewall's admission of phones on this network.
type LANAccess interface {
	Allowed() bool
	// Allow asks the user for administrator consent.
	Allow() error
}

type withLAN struct {
	Backend
	access LANAccess
}

// WithLANAccess answers lan_allow and adds the firewall's state to what the
// backend reports.
func WithLANAccess(backend Backend, access LANAccess) Backend {
	return withLAN{backend, access}
}

func (w withLAN) Call(method string, params map[string]any, result any) error {
	if method == "lan_allow" {
		if err := w.access.Allow(); err != nil {
			return &Error{Code: "failed", Message: err.Error()}
		}
		return nil
	}
	if err := w.Backend.Call(method, params, result); err != nil {
		return err
	}
	if state, ok := result.(*State); ok {
		state.LANBlocked = !w.access.Allowed()
	}
	return nil
}
