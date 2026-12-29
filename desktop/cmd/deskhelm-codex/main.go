// deskhelm-codex stands in for the codex program that the Codex desktop app
// starts (ADR 0079). It runs the real program, passes stdio through unchanged
// and lets one local DeskHelm host share the app-server connection.
package main

import (
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
)

func main() {
	os.Exit(run(os.Args[1:], os.Stdin, os.Stdout, os.Stderr, filepath.Join(runtimeDirectory(), "codex-desktop.sock")))
}

func run(args []string, stdin io.Reader, stdout, stderr io.Writer, endpoint string) int {
	codex, err := realCodex()
	if err != nil {
		fmt.Fprintln(stderr, "deskhelm-codex:", err)
		return 127
	}
	cmd := exec.Command(codex, args...)
	cmd.Stderr = stderr
	shared := false
	for _, arg := range args {
		shared = shared || arg == "app-server"
	}
	if !shared {
		cmd.Stdin, cmd.Stdout = stdin, stdout
		if err := cmd.Start(); err != nil {
			fmt.Fprintln(stderr, "deskhelm-codex: codex did not start")
			return 127
		}
		guard := protect(cmd.Process)
		code := exitCode(cmd.Wait())
		guard.release()
		return code
	}
	input, err := cmd.StdinPipe()
	if err != nil {
		return 127
	}
	output, err := cmd.StdoutPipe()
	if err != nil {
		return 127
	}
	if err := cmd.Start(); err != nil {
		fmt.Fprintln(stderr, "deskhelm-codex: codex did not start")
		return 127
	}
	guard := protect(cmd.Process)
	p := newProxy(input, stdout)
	stop := make(chan struct{})
	go func() {
		forward(stdin, p.fromApp)
		_ = input.Close()
	}()
	go p.serveHosts(func() (io.ReadWriteCloser, error) { return dialHost(endpoint) }, stop)
	forward(output, p.fromCodex)
	code := exitCode(cmd.Wait())
	close(stop)
	p.dropHost()
	// Codex ended by itself; what it left running is its own business.
	guard.release()
	return code
}

// realCodex is the program the desktop app would have started without us.
func realCodex() (string, error) {
	path := os.Getenv("DESKHELM_CODEX")
	if path == "" {
		image, err := parentImage()
		if err != nil {
			return "", errors.New("the desktop app's codex was not found; set DESKHELM_CODEX")
		}
		path = filepath.Join(filepath.Dir(image), "resources", codexName)
	}
	found, err := os.Stat(path)
	if err != nil || found.IsDir() {
		return "", errors.New("the real codex program was not found")
	}
	if self, err := os.Executable(); err == nil {
		if own, err := os.Stat(self); err == nil && os.SameFile(found, own) {
			return "", errors.New("refusing to run itself as codex")
		}
	}
	return path, nil
}

func exitCode(err error) int {
	if err == nil {
		return 0
	}
	var exit *exec.ExitError
	if errors.As(err, &exit) && exit.ExitCode() >= 0 {
		return exit.ExitCode()
	}
	return 1
}
