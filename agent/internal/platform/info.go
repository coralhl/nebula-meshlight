// Package platform reports the operating system, architecture and kernel
// version of the host running an agent.
package platform

import "runtime"

// Info describes the host platform reported in enroll and heartbeat requests.
type Info struct {
	OS            string
	Arch          string
	OSVersion     string
	KernelVersion string
}

// Current returns platform information for the current process host.
func Current() Info {
	osVersion, kernelVersion := detect()
	return Info{
		OS:            runtime.GOOS,
		Arch:          runtime.GOARCH,
		OSVersion:     osVersion,
		KernelVersion: kernelVersion,
	}
}
