//go:build windows

package main

import (
	"errors"

	"golang.org/x/sys/windows"
)

func acquireSingleInstance() (*instanceLock, error) {
	name, err := windows.UTF16PtrFromString(`Local\NebulaMeshlightAgentGUI`)
	if err != nil {
		return nil, err
	}
	handle, err := windows.CreateMutex(nil, false, name)
	if err != nil {
		if errors.Is(err, windows.ERROR_ALREADY_EXISTS) {
			if handle != 0 {
				_ = windows.CloseHandle(handle)
			}
			return nil, errAlreadyRunning
		}
		return nil, err
	}
	return &instanceLock{
		closeFn: func() {
			_ = windows.CloseHandle(handle)
		},
	}, nil
}
