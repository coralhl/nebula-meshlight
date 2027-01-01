package main

import (
	"image/color"
	"strings"
)

const (
	serviceAgent  = "nebula-agent"
	serviceNebula = "nebula"
)

const (
	phaseRunning  = "running"
	phaseStopped  = "stopped"
	phaseStarting = "starting"
	phaseStopping = "stopping"
	phaseFailed   = "failed"
	phaseUnknown  = "unknown"
	phaseDirect   = "direct"
)

var serviceOrder = []string{serviceAgent, serviceNebula}

type serviceState struct {
	Name      string
	Unit      string
	Phase     string
	Busy      bool
	LastError string
}

func newServiceState(name, unit string) *serviceState {
	return &serviceState{Name: name, Unit: unit, Phase: phaseUnknown}
}

func mapSystemdState(raw string) string {
	switch strings.TrimSpace(raw) {
	case "active":
		return phaseRunning
	case "inactive", "dead":
		return phaseStopped
	case "failed":
		return phaseFailed
	case "activating", "reloading":
		return phaseStarting
	case "deactivating":
		return phaseStopping
	case "unknown", "":
		return phaseUnknown
	default:
		return phaseUnknown
	}
}

func mapWindowsState(raw string) string {
	switch strings.ToUpper(strings.TrimSpace(raw)) {
	case "RUNNING":
		return phaseRunning
	case "STOPPED":
		return phaseStopped
	case "START_PENDING":
		return phaseStarting
	case "STOP_PENDING":
		return phaseStopping
	case "PAUSED", "PAUSED_PENDING":
		return phaseStopped
	default:
		return phaseUnknown
	}
}

func serviceStatusText(phase string) (string, color.Color) {
	switch phase {
	case phaseRunning:
		return "активен", colOk
	case phaseStopped:
		return "остановлен", colWarn
	case phaseStarting:
		return "запуск…", colWarn
	case phaseStopping:
		return "остановка…", colWarn
	case phaseFailed:
		return "сбой", colError
	case phaseDirect:
		return "direct", colText2
	default:
		return "неизвестно", colMuted
	}
}

func serviceCanStart(s *serviceState) bool {
	if s == nil || s.Busy {
		return false
	}
	return s.Phase == phaseStopped || s.Phase == phaseFailed || s.Phase == phaseUnknown
}

func serviceCanStop(s *serviceState) bool {
	if s == nil || s.Busy {
		return false
	}
	return s.Phase == phaseRunning || s.Phase == phaseStarting
}

func serviceCanRestart(s *serviceState) bool {
	if s == nil || s.Busy {
		return false
	}
	return s.Phase == phaseRunning || s.Phase == phaseStopped || s.Phase == phaseFailed
}

func serviceDisplayName(name string) string {
	if name == serviceAgent {
		return "nebula-agent"
	}
	return "nebula"
}

func serviceActionLabel(service, action string) string {
	verb := "запустить"
	switch action {
	case "stop":
		verb = "остановить"
	case "restart":
		verb = "перезапустить"
	}
	return "Не удалось " + verb + " службу " + serviceDisplayName(service)
}
