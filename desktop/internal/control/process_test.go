package control

import (
	"errors"
	"os"
	"os/exec"
	"strings"
	"testing"
	"time"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

// The test binary doubles as the backend process.
func TestMain(m *testing.M) {
	switch os.Getenv("DESKHELM_FAKE") {
	case "":
		lang.Use(lang.Chinese)
		os.Exit(m.Run())
	case "echo":
		buffer := make([]byte, 64*1024)
		for id := '1'; ; id++ {
			n, err := os.Stdin.Read(buffer)
			if err != nil {
				return
			}
			line := string(buffer[:n])
			switch {
			case strings.Contains(line, `"refuse"`):
				os.Stdout.WriteString(`{"id":` + string(id) + `,"error":{"code":"choose_lan","message":"选择","addresses":[{"address":"10.0.0.2","interface":"eth0"}]}}` + "\n")
			case strings.Contains(line, `"other"`):
				os.Stdout.WriteString(`{"id":99,"result":{}}` + "\n")
			case strings.Contains(line, `"language_of_process"`):
				os.Stdout.WriteString(`{"id":` + string(id) + `,"result":"` + os.Getenv(lang.Variable) + `"}` + "\n")
			case strings.Contains(line, `"request"`):
				os.Stdout.WriteString(`{"id":` + string(id) + `,"result":` + strings.TrimSpace(line) + "}\n")
			case strings.Contains(line, `"exit"`):
				return
			case strings.Contains(line, `"large"`):
				os.Stdout.WriteString(strings.Repeat("x", replyLimit*2))
			case strings.Contains(line, `"hang"`):
				time.Sleep(time.Minute)
			default:
				os.Stdout.WriteString(`{"id":` + string(id) + `,"result":{"version":"` + strings.Repeat("v", 9000) + `"}}` + "\n")
			}
		}
	}
}

func fake(starts *int) *Process {
	return NewProcess(func() (*exec.Cmd, error) {
		*starts++
		cmd := exec.Command(os.Args[0])
		cmd.Env = append(os.Environ(), "DESKHELM_FAKE=echo")
		return cmd, nil
	})
}

func TestCallsShareOneProcessAndKeepRefusals(t *testing.T) {
	starts := 0
	p := fake(&starts)
	defer p.Close()
	var state State
	if err := p.Call("state", nil, &state); err != nil || len(state.Version) != 9000 {
		t.Fatal(err, len(state.Version))
	}
	var refused *Error
	if err := p.Call("refuse", nil, nil); !errors.As(err, &refused) || refused.Code != "choose_lan" || refused.Addresses[0].Address != "10.0.0.2" {
		t.Fatal(err)
	}
	if err := p.Call("state", nil, &state); err != nil || starts != 1 {
		t.Fatal(err, starts)
	}
}

func TestBrokenAnswersAreReportedAsUnknownAndNotSentAgain(t *testing.T) {
	for _, method := range []string{"exit", "other", "large", "hang"} {
		starts := 0
		p := fake(&starts)
		p.timeout = 2 * time.Second
		var refused *Error
		if err := p.Call(method, nil, nil); !errors.As(err, &refused) || starts != 1 {
			t.Fatal(method, err, starts)
		}
		p.Close()
		if err := p.Call("state", nil, nil); err == nil {
			t.Fatal("a closed backend answered")
		}
	}
}

func TestEveryRequestNamesTheLanguageOfItsMoment(t *testing.T) {
	defer lang.Use(lang.Chinese)
	starts := 0
	p := fake(&starts)
	defer p.Close()
	for _, language := range []string{lang.English, lang.Chinese} {
		lang.Use(language)
		var request struct {
			Method, Language string
			Params           map[string]any
		}
		if err := p.Call("request", map[string]any{"name": "a"}, &request); err != nil || request.Language != language || request.Method != "request" || len(request.Params) != 1 {
			t.Error(language, err, request)
		}
		var own string
		if err := p.Call("language_of_process", nil, &own); err != nil || own != lang.English || starts != 1 {
			t.Error("the backend did not start in the language of its start: ", own, err)
		}
	}
}

func TestMissingCommandIsExplained(t *testing.T) {
	backend := Open(Options{Command: "/nonexistent/deskhelm"})
	defer backend.Close()
	var refused *Error
	if err := backend.Call("state", nil, nil); PlatformNotice.Empty() && (!errors.As(err, &refused) || refused.Code != "missing") {
		t.Fatal(err)
	}
}
