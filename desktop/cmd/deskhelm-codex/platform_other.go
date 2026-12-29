//go:build !windows

package main

import (
	"fmt"
	"os"
	"path/filepath"
)

const codexName = "codex"

// runtimeDirectory mirrors deskhelm_protocol.paths.runtime_directory.
func runtimeDirectory() string {
	root := os.Getenv("XDG_RUNTIME_DIR")
	if root == "" {
		root = filepath.Join("/tmp", fmt.Sprintf("deskhelm-%d", os.Getuid()))
	}
	return filepath.Join(root, "deskhelm")
}

func parentImage() (string, error) {
	return os.Readlink(fmt.Sprintf("/proc/%d/exe", os.Getppid()))
}

type processGuard struct{}

func protect(*os.Process) *processGuard { return nil }

func (*processGuard) release() {}
