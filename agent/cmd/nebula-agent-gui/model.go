package main

import (
	"fmt"
	"regexp"
	"strings"
	"time"
)

type nmlPeerDetails struct {
	Status        string
	Presence      string
	ValidUntil    string
	CertRenewAt   string
	LastSeen      string
	Hostname      string
	OS            string
	Arch          string
	OSVersion     string
	KernelVersion string
}

type networkInfo struct {
	Name   string
	CIDR   string
	Online int
	Total  int
}

type nmlUpdateInfo struct {
	NebulaInstalled       string
	NebulaLatest          string
	NebulaUpdateAvailable bool
	AgentInstalled        string
	AgentLatest           string
	AgentUpdateAvailable  bool
	PeerStatus            string
}

var logTimeRE = regexp.MustCompile(`(^|\s)time=([^\s]+)`)

// localizeLogLine converts RFC3339 timestamps in logfmt lines from UTC (or any
// recorded offset) to the current local timezone for display.
func localizeLogLine(line string) string {
	return logTimeRE.ReplaceAllStringFunc(line, func(match string) string {
		parts := logTimeRE.FindStringSubmatch(match)
		if len(parts) != 3 {
			return match
		}
		parsed, ok := parseAPITime(parts[2])
		if !ok {
			return match
		}
		return parts[1] + "time=" + parsed.Local().Format(time.RFC3339)
	})
}

func compareVersions(a, b string) int {
	parse := func(v string) []int {
		v = strings.TrimSpace(v)
		v = strings.TrimPrefix(strings.TrimPrefix(v, "v"), "V")
		if i := strings.IndexAny(v, "-+"); i >= 0 {
			v = v[:i]
		}
		parts := strings.Split(v, ".")
		out := make([]int, 3)
		for i := 0; i < len(parts) && i < 3; i++ {
			var n int
			fmt.Sscanf(parts[i], "%d", &n)
			out[i] = n
		}
		return out
	}
	av, bv := parse(a), parse(b)
	for i := 0; i < 3; i++ {
		if av[i] < bv[i] {
			return -1
		}
		if av[i] > bv[i] {
			return 1
		}
	}
	return 0
}

func parseAPITime(value string) (time.Time, bool) {
	value = strings.TrimSpace(value)
	if value == "" {
		return time.Time{}, false
	}
	for _, layout := range []string{time.RFC3339Nano, time.RFC3339} {
		if parsed, err := time.Parse(layout, value); err == nil {
			return parsed, true
		}
	}
	return time.Time{}, false
}

func formatAPITime(value string) string {
	if parsed, ok := parseAPITime(value); ok {
		return parsed.Local().Format("2006-01-02 15:04:05")
	}
	if strings.TrimSpace(value) == "" {
		return "—"
	}
	return value
}

func formatClock(value string) string {
	if parsed, ok := parseAPITime(value); ok {
		return parsed.Local().Format("15:04:05")
	}
	if strings.TrimSpace(value) == "" {
		return "—"
	}
	return formatAPITime(value)
}

func formatAPIDate(value string) string {
	if parsed, ok := parseAPITime(value); ok {
		return parsed.Local().Format("2006-01-02")
	}
	if strings.TrimSpace(value) == "" {
		return "—"
	}
	if len(value) >= 10 {
		return value[:10]
	}
	return value
}

func presenceShort(value string) string {
	switch value {
	case "active":
		return "активен"
	case "idle":
		return "простой"
	case "offline":
		return "офлайн"
	case "re-enroll":
		return "нужен enroll"
	case "unknown", "":
		return "—"
	default:
		return value
	}
}

func firstNonEmpty(values ...string) string {
	for _, value := range values {
		if strings.TrimSpace(value) != "" {
			return value
		}
	}
	return ""
}

func pluralUpdates(n int) string {
	mod100 := n % 100
	mod10 := n % 10
	switch {
	case mod100 >= 11 && mod100 <= 14:
		return fmt.Sprintf("Доступно %d обновлений", n)
	case mod10 == 1:
		return fmt.Sprintf("Доступно %d обновление", n)
	case mod10 >= 2 && mod10 <= 4:
		return fmt.Sprintf("Доступно %d обновления", n)
	default:
		return fmt.Sprintf("Доступно %d обновлений", n)
	}
}
