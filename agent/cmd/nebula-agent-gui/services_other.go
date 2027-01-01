//go:build !linux && !windows

package main

import (
	"errors"

	"nebula-meshlight/agent/internal/config"
)

var errServiceControlUnsupported = errors.New("управление службами доступно только на Linux и Windows")

func serviceUnit(name string, _ *config.AgentConfig) string {
	if name == serviceAgent {
		return "nebula-agent.service"
	}
	return "nebula.service"
}

func detectServicePhase(string) (string, error) {
	return phaseUnknown, nil
}

func controlService(string, string) error {
	return errServiceControlUnsupported
}

func restartAgentService(*config.AgentConfig) error {
	return errServiceControlUnsupported
}
