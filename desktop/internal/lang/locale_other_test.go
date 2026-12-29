//go:build !windows

package lang

import "testing"

func TestTheFirstLocaleVariableThatIsSetCounts(t *testing.T) {
	t.Setenv(Variable, "")
	t.Setenv("LC_ALL", "")
	t.Setenv("LC_MESSAGES", "en_US.UTF-8")
	t.Setenv("LANG", "zh_CN.UTF-8")
	defer Use(System)
	if Use(System); Current() != English {
		t.Error("LANG won over LC_MESSAGES")
	}
	t.Setenv("LC_ALL", "zh_CN.UTF-8")
	if Use("unknown"); Current() != Chinese {
		t.Error("LC_ALL did not win")
	}
}
