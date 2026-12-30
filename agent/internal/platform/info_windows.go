//go:build windows

package platform

import (
	"fmt"
	"strings"

	"golang.org/x/sys/windows/registry"
)

func detect() (string, string) {
	key, err := registry.OpenKey(
		registry.LOCAL_MACHINE,
		`SOFTWARE\Microsoft\Windows NT\CurrentVersion`,
		registry.QUERY_VALUE,
	)
	if err != nil {
		return "", ""
	}
	defer key.Close()
	product, _, _ := key.GetStringValue("ProductName")
	display, _, _ := key.GetStringValue("DisplayVersion")
	build, _, _ := key.GetStringValue("CurrentBuildNumber")
	version := strings.TrimSpace(product)
	if display != "" {
		version = strings.TrimSpace(version + " " + display)
	}
	if build != "" {
		version = fmt.Sprintf("%s (build %s)", version, build)
	}
	return strings.TrimSpace(version), strings.TrimSpace(build)
}
