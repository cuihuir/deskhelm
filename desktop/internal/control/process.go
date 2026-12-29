package control

import (
	"bufio"
	"encoding/json"
	"errors"
	"io"
	"os/exec"
	"sync"
	"time"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

const (
	replyLimit  = 256 * 1024
	callTimeout = 60 * time.Second
)

// Process runs the backend command and exchanges JSON lines with it.
type Process struct {
	command func() (*exec.Cmd, error)
	timeout time.Duration

	mu     sync.Mutex
	closed bool
	next   int
	cmd    *exec.Cmd
	input  io.WriteCloser
	output *bufio.Reader
}

func NewProcess(command func() (*exec.Cmd, error)) *Process {
	return &Process{command: command, timeout: callTimeout}
}

func (p *Process) Call(method string, params map[string]any, result any) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.closed {
		return lang.New("管理程序正在关闭。")
	}
	if p.cmd == nil {
		if err := p.start(); err != nil {
			return err
		}
	}
	p.next++
	if params == nil {
		params = map[string]any{}
	}
	request, err := json.Marshal(map[string]any{"id": p.next, "method": method, "params": params, "language": lang.Current()})
	if err != nil {
		return err
	}

	// A late answer must never be read as the next request's, so a timeout
	// ends the process. Nothing is sent twice.
	cmd := p.cmd
	timer := time.AfterFunc(p.timeout, func() { _ = cmd.Process.Kill() })
	line, err := p.exchange(append(request, '\n'))
	if !timer.Stop() || err != nil {
		p.stop()
		return &Error{Code: "disconnected", Message: lang.T("DeskHelm 后台没有回应，操作结果未知，请查看最新状态。")}
	}
	var answer struct {
		ID     int             `json:"id"`
		Result json.RawMessage `json:"result"`
		Error  *Error          `json:"error"`
	}
	if err := json.Unmarshal(line, &answer); err != nil || answer.ID != p.next {
		p.stop()
		return &Error{Code: "invalid_reply", Message: lang.T("DeskHelm 后台返回了无法识别的内容，请检查版本是否一致。")}
	}
	if answer.Error != nil {
		return answer.Error
	}
	if result == nil {
		return nil
	}
	return json.Unmarshal(answer.Result, result)
}

func (p *Process) exchange(request []byte) ([]byte, error) {
	if _, err := p.input.Write(request); err != nil {
		return nil, err
	}
	var line []byte
	for {
		part, err := p.output.ReadSlice('\n')
		line = append(line, part...)
		if err == nil {
			return line, nil
		}
		if !errors.Is(err, bufio.ErrBufferFull) || len(line) > replyLimit {
			return nil, errors.New("invalid reply")
		}
	}
}

func (p *Process) start() error {
	cmd, err := p.command()
	if err != nil {
		return err
	}
	// Requests name their language too: a running service keeps its own.
	cmd.Env = append(cmd.Environ(), lang.Variable+"="+lang.Current())
	input, err := cmd.StdinPipe()
	if err != nil {
		return err
	}
	output, err := cmd.StdoutPipe()
	if err != nil {
		return err
	}
	if err := cmd.Start(); err != nil {
		return &Error{Code: "missing", Message: lang.T("无法启动 DeskHelm 后台，请检查安装。")}
	}
	p.cmd, p.input, p.output = cmd, input, bufio.NewReader(output)
	return nil
}

func (p *Process) stop() {
	if p.cmd == nil {
		return
	}
	// The backend ends when its input closes; it owns no lasting work.
	_ = p.input.Close()
	cmd := p.cmd
	timer := time.AfterFunc(2*time.Second, func() { _ = cmd.Process.Kill() })
	_ = cmd.Wait()
	timer.Stop()
	p.cmd = nil
}

func (p *Process) Close() {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.closed = true
	p.stop()
}
