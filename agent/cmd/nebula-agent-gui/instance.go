package main

import "errors"

var errAlreadyRunning = errors.New("nebula-agent-gui is already running")

// instanceLock is held for the lifetime of the GUI process. Activations is
// non-nil on platforms that support bringing the running window to front.
type instanceLock struct {
	closeFn     func()
	activations <-chan struct{}
}

func (l *instanceLock) Close() {
	if l != nil && l.closeFn != nil {
		l.closeFn()
	}
}

func (l *instanceLock) Activations() <-chan struct{} {
	if l == nil {
		return nil
	}
	return l.activations
}
