//go:build !windows

package config

// Default paths and binary names used by the agent on Unix-like systems.
const (
	DefaultDataDir    = "/var/lib/nebula-agent"
	DefaultConfigDir  = "/etc/nebula"
	DefaultNebulaBin  = "nebula"
	DefaultCertBin    = "nebula-cert"
	DefaultService    = "nebula"
	DefaultStatusFile = "/run/nebula-agent/status.json"
)
