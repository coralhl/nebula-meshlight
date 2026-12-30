//go:build windows

package main

import (
	"context"
	"errors"

	"golang.org/x/sys/windows/svc"
)

const windowsServiceName = "NebulaMeshlightAgent"

type agentService struct {
	run func(context.Context) error
}

func (s *agentService) Execute(
	args []string, requests <-chan svc.ChangeRequest, status chan<- svc.Status,
) (bool, uint32) {
	const accepts = svc.AcceptStop | svc.AcceptShutdown
	status <- svc.Status{State: svc.StartPending}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	done := make(chan error, 1)
	go func() {
		done <- s.run(ctx)
	}()
	status <- svc.Status{State: svc.Running, Accepts: accepts}
	for {
		select {
		case err := <-done:
			if err != nil && !errors.Is(err, context.Canceled) {
				return false, 1
			}
			return false, 0
		case change := <-requests:
			switch change.Cmd {
			case svc.Interrogate:
				status <- change.CurrentStatus
			case svc.Stop, svc.Shutdown:
				status <- svc.Status{State: svc.StopPending}
				cancel()
				<-done
				return false, 0
			}
		}
	}
}

func runAsServiceIfNeeded(run func(context.Context) error) (bool, error) {
	isService, err := svc.IsWindowsService()
	if err != nil {
		return false, err
	}
	if !isService {
		return false, nil
	}
	if err := svc.Run(windowsServiceName, &agentService{run: run}); err != nil {
		return true, err
	}
	return true, nil
}
