//go:build !windows

package platform

import (
	"os"
	"strings"
)

const (
	osReleasePath     = "/etc/os-release"
	kernelReleasePath = "/proc/sys/kernel/osrelease"
)

func detect() (string, string) {
	return detectUnix(osReleasePath, kernelReleasePath)
}

func detectUnix(osRelease, kernelPath string) (string, string) {
	osVersion := ""
	if data, err := os.ReadFile(osRelease); err == nil {
		osVersion = parseOSRelease(string(data))
	}
	kernel := ""
	if data, err := os.ReadFile(kernelPath); err == nil {
		kernel = strings.TrimSpace(string(data))
	}
	return osVersion, kernel
}

func parseOSRelease(data string) string {
	values := map[string]string{}
	for _, rawLine := range strings.Split(data, "\n") {
		line := strings.TrimSpace(rawLine)
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		key, value, ok := strings.Cut(line, "=")
		if !ok {
			continue
		}
		value = strings.TrimSpace(value)
		if len(value) >= 2 && ((value[0] == '"' && value[len(value)-1] == '"') || (value[0] == '\'' && value[len(value)-1] == '\'')) {
			value = value[1 : len(value)-1]
		}
		values[strings.TrimSpace(key)] = value
	}
	if pretty := strings.TrimSpace(values["PRETTY_NAME"]); pretty != "" {
		return pretty
	}
	name := strings.TrimSpace(values["NAME"])
	version := strings.TrimSpace(values["VERSION_ID"])
	if version == "" {
		version = strings.TrimSpace(values["VERSION"])
	}
	if name != "" && version != "" {
		return name + " " + version
	}
	if name != "" {
		return name
	}
	return ""
}
