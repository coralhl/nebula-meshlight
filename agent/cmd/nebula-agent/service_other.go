//go:build !windows

package main

import "context"

func runAsServiceIfNeeded(run func(context.Context) error) (bool, error) {
	return false, nil
}
