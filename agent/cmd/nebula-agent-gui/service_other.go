//go:build !linux

package main

import "errors"

var errServiceControlUnsupported = errors.New("управление службой Nebula доступно только на Linux с systemd")

func detectNebulaServiceState(unit string) (string, error) {
	return "", errServiceControlUnsupported
}

func controlNebulaService(unit, action string) error {
	return errServiceControlUnsupported
}

func restartAgentService() error {
	return errServiceControlUnsupported
}
