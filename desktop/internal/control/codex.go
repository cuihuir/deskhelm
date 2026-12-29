package control

// CodexLink decides whether the Codex desktop app starts through DeskHelm.
type CodexLink interface {
	// State is on, off or foreign.
	State() (string, error)
	Set(enabled bool) error
}

type withCodex struct {
	Backend
	link CodexLink
}

// WithCodex answers codex_link from the manager's own setting and adds its
// state to what the backend reports. Other requests pass unchanged.
func WithCodex(backend Backend, link CodexLink) Backend {
	return withCodex{backend, link}
}

func (w withCodex) Call(method string, params map[string]any, result any) error {
	if method == "codex_link" {
		enabled, _ := params["enabled"].(bool)
		if err := w.link.Set(enabled); err != nil {
			return &Error{Code: "failed", Message: err.Error()}
		}
		return nil
	}
	if err := w.Backend.Call(method, params, result); err != nil {
		return err
	}
	if state, ok := result.(*State); ok && state.CodexHost != nil {
		if link, err := w.link.State(); err == nil {
			state.CodexLink = link
		}
	}
	return nil
}
