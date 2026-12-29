package control

import (
	"errors"
	"testing"
)

type fakeStartup struct {
	state string
	sets  []bool
	err   error
}

func (f *fakeStartup) State() (string, error) { return f.state, nil }
func (f *fakeStartup) Set(enabled bool) error {
	f.sets = append(f.sets, enabled)
	if f.err == nil {
		f.state = map[bool]string{true: "on", false: "off"}[enabled]
	}
	return f.err
}

type recorder struct{ methods []string }

func (r *recorder) Call(method string, _ map[string]any, _ any) error {
	r.methods = append(r.methods, method)
	return nil
}
func (r *recorder) Close() {}

func TestLoginStartupIsAnsweredByTheManagerAndNothingElseIs(t *testing.T) {
	inner, startup := &recorder{}, &fakeStartup{state: "off"}
	backend := WithStartup(inner, startup)
	var result struct{ Autostart, Scope string }
	if err := backend.Call("autostart", nil, &result); err != nil || result.Autostart != "off" || result.Scope != "manager" {
		t.Fatal("read: ", err, result)
	}
	if err := backend.Call("autostart", map[string]any{"enabled": true}, &result); err != nil || result.Autostart != "on" {
		t.Fatal("enable: ", err, result)
	}
	startup.err = errors.New("登录启动项属于其他程序")
	var refused *Error
	if err := backend.Call("autostart", map[string]any{"enabled": false}, nil); !errors.As(err, &refused) || refused.Message != startup.err.Error() {
		t.Fatal("a refusal was not reported: ", err)
	}
	if len(startup.sets) != 2 || len(inner.methods) != 0 {
		t.Fatal("unexpected calls: ", startup.sets, inner.methods)
	}
	if err := backend.Call("state", nil, nil); err != nil || len(inner.methods) != 1 || inner.methods[0] != "state" {
		t.Fatal("state did not reach the backend")
	}
}

func TestStateNamesAbsentFeatures(t *testing.T) {
	state := &State{Unsupported: []string{"relays", "roots"}}
	if !state.Lacks("roots") || state.Lacks("terminal") || (*State)(nil).Lacks("roots") {
		t.Fatal("wrong features")
	}
}
