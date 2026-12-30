//go:build windows

package config

// Default paths and binary names used by the agent on Windows.
const (
	DefaultDataDir    = `C:\ProgramData\NebulaMeshlight\agent`
	DefaultConfigDir  = `C:\ProgramData\NebulaMeshlight\nebula`
	DefaultNebulaBin  = `C:\Program Files\NebulaMeshlight\nebula.exe`
	DefaultCertBin    = `C:\Program Files\NebulaMeshlight\nebula-cert.exe`
	DefaultService    = "nebula"
	DefaultStatusFile = `C:\ProgramData\NebulaMeshlight\status.json`
)
