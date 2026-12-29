package main

import (
	"os"
	"path/filepath"
	"syscall"
	"unsafe"
)

const codexName = "codex.exe"

var (
	kernel32                     = syscall.NewLazyDLL("kernel32.dll")
	procCreateJobObject          = kernel32.NewProc("CreateJobObjectW")
	procSetInformationJobObject  = kernel32.NewProc("SetInformationJobObject")
	procAssignProcessToJobObject = kernel32.NewProc("AssignProcessToJobObject")
	procQueryFullProcessImage    = kernel32.NewProc("QueryFullProcessImageNameW")
)

const (
	processTerminate                   = 0x0001
	processSetQuota                    = 0x0100
	processQueryLimited                = 0x1000
	jobExtendedLimitInformation        = 9
	jobLimitKillOnJobClose             = 0x2000
	maxImagePath                uint32 = 32768
)

// runtimeDirectory mirrors deskhelm_protocol.paths.runtime_directory.
func runtimeDirectory() string {
	local := os.Getenv("LOCALAPPDATA")
	if local == "" {
		home, _ := os.UserHomeDir()
		local = filepath.Join(home, "AppData", "Local")
	}
	return filepath.Join(local, "DeskHelm", "run")
}

func parentImage() (string, error) {
	process, err := syscall.OpenProcess(processQueryLimited, false, uint32(os.Getppid()))
	if err != nil {
		return "", err
	}
	defer syscall.CloseHandle(process)
	buffer := make([]uint16, maxImagePath)
	size := maxImagePath
	ok, _, err := procQueryFullProcessImage.Call(
		uintptr(process), 0, uintptr(unsafe.Pointer(&buffer[0])), uintptr(unsafe.Pointer(&size)),
	)
	if ok == 0 {
		return "", err
	}
	return syscall.UTF16ToString(buffer[:size]), nil
}

type jobBasicLimits struct {
	PerProcessUserTimeLimit int64
	PerJobUserTimeLimit     int64
	LimitFlags              uint32
	MinimumWorkingSetSize   uintptr
	MaximumWorkingSetSize   uintptr
	ActiveProcessLimit      uint32
	Affinity                uintptr
	PriorityClass           uint32
	SchedulingClass         uint32
}

type jobExtendedLimits struct {
	Basic                 jobBasicLimits
	IO                    [6]uint64
	ProcessMemoryLimit    uintptr
	JobMemoryLimit        uintptr
	PeakProcessMemoryUsed uintptr
	PeakJobMemoryUsed     uintptr
}

// processGuard is a job that ends codex when this process is killed.
type processGuard struct{ job syscall.Handle }

func protect(process *os.Process) *processGuard {
	job, _, _ := procCreateJobObject.Call(0, 0)
	if job == 0 {
		return nil
	}
	guard := &processGuard{syscall.Handle(job)}
	child, err := syscall.OpenProcess(processSetQuota|processTerminate, false, uint32(process.Pid))
	if err != nil || !guard.limit(jobLimitKillOnJobClose) {
		syscall.CloseHandle(guard.job)
		return nil
	}
	procAssignProcessToJobObject.Call(job, uintptr(child))
	syscall.CloseHandle(child)
	return guard
}

func (g *processGuard) limit(flags uint32) bool {
	limits := jobExtendedLimits{Basic: jobBasicLimits{LimitFlags: flags}}
	ok, _, _ := procSetInformationJobObject.Call(
		uintptr(g.job), jobExtendedLimitInformation, uintptr(unsafe.Pointer(&limits)), unsafe.Sizeof(limits),
	)
	return ok != 0
}

// release lets what is still in the job run on after this process exits.
func (g *processGuard) release() {
	if g == nil {
		return
	}
	g.limit(0)
	syscall.CloseHandle(g.job)
}
