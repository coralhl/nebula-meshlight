package osconfig

import (
	"context"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"strings"

	"nebula-meshlight/agent/internal/api"
	"nebula-meshlight/agent/internal/logging"
	"nebula-meshlight/agent/internal/nebulactl"
)

const (
	exitTable      = "4242"
	prefExceptions = "42420"
	prefTunnel     = "42421"
	defaultTunDev  = "nebula0"
	resolvedDropIn = "90-nebula.conf"
	sysctlFileName = "99-nebula.conf"
	nftFileName    = "nebula-gateway.nft"
)

// Applier reconciles Linux network helpers with desired OS state.
type Applier struct {
	ResolvedDir string
	NftDir      string
	SysctlDir   string
	TunDev      string
	Runner      nebulactl.Runner
	Resolve     func(ctx context.Context, host string) []string
	Log         *logging.Logger
}

// New creates an Applier with system paths.
func New(runner nebulactl.Runner) *Applier {
	return NewRoot(runner, "")
}

// NewRoot creates an Applier with OS paths under a custom root (for tests).
func NewRoot(runner nebulactl.Runner, root string) *Applier {
	prefix := strings.TrimRight(root, "/")
	if prefix == "" {
		prefix = "/"
	}
	return &Applier{
		ResolvedDir: filepath.Join(prefix, "etc/systemd/resolved.conf.d"),
		NftDir:      filepath.Join(prefix, "etc/nftables.d"),
		SysctlDir:   filepath.Join(prefix, "etc/sysctl.d"),
		TunDev:      defaultTunDev,
		Runner:      runner,
	}
}

// Apply reconciles systemd-resolved, gateway nftables/sysctl and exit routing.
func (a *Applier) Apply(ctx context.Context, state api.OSState) error {
	runner := a.Runner
	if runner == nil {
		runner = nebulactl.ExecRunner{}
	}
	tunDev := a.TunDev
	if tunDev == "" {
		tunDev = defaultTunDev
	}

	// --- systemd-resolved split DNS ---
	dropinPath := filepath.Join(a.ResolvedDir, resolvedDropIn)
	if state.Resolver != nil {
		content := fmt.Sprintf(
			"[Resolve]\nDNS=%s\nDomains=~%s\n",
			strings.Join(state.Resolver.Servers, " "),
			state.Resolver.Domain,
		)
		changed, err := writeIfChanged(dropinPath, []byte(content), 0o644)
		if err != nil {
			return err
		}
		if changed {
			_, _ = runner.Run(ctx, "resolvectl", "flush-caches")
			a.Log.Info("systemd-resolved split DNS updated", "domain", state.Resolver.Domain, "servers", strings.Join(state.Resolver.Servers, ","))
		}
	} else {
		removed, err := removeIfExists(dropinPath)
		if err != nil {
			return err
		}
		if removed {
			_, _ = runner.Run(ctx, "resolvectl", "flush-caches")
			a.Log.Info("systemd-resolved split DNS removed")
		}
	}

	// --- Gateway forwarding and NAT ---
	sysctlPath := filepath.Join(a.SysctlDir, sysctlFileName)
	nftPath := filepath.Join(a.NftDir, nftFileName)
	if state.Gateway.Enabled {
		if _, err := writeIfChanged(
			sysctlPath,
			[]byte("net.ipv4.ip_forward = 1\n"),
			0o644,
		); err != nil {
			return err
		}
		if _, err := runner.Run(ctx, "sysctl", "-w", "net.ipv4.ip_forward=1"); err != nil {
			return fmt.Errorf("enable ip forwarding: %w", err)
		}
		overlay := state.Gateway.OverlayCIDR
		if overlay == "" {
			overlay = "0.0.0.0/0"
		}
		nft := fmt.Sprintf(`table ip nebula_gateway {
  chain forward {
    type filter hook forward priority filter; policy accept;
    ip saddr %s oifname != "%s" accept
    iifname != "%s" oifname "%s" ct state established,related accept
  }
  chain postrouting {
    type nat hook postrouting priority srcnat; policy accept;
    ip saddr %s oifname != "%s" masquerade
  }
}
`, overlay, tunDev, tunDev, tunDev, overlay, tunDev)
		if _, err := writeIfChanged(nftPath, []byte(nft), 0o644); err != nil {
			return err
		}
		if _, err := runner.Run(ctx, "nft", "-f", nftPath); err != nil {
			return fmt.Errorf("apply nftables gateway rules: %w", err)
		}
		a.Log.Info("gateway NAT and forwarding enabled", "overlay_cidr", overlay)
	} else {
		if _, err := removeIfExists(sysctlPath); err != nil {
			return err
		}
		removed, err := removeIfExists(nftPath)
		if err != nil {
			return err
		}
		if removed {
			// Best-effort cleanup; table may not have been loaded.
			_, _ = runner.Run(ctx, "nft", "delete", "table", "ip", "nebula_gateway")
			a.Log.Info("gateway NAT and forwarding disabled")
		}
	}

	// --- Exit node client policy routing ---
	return a.applyExitRouting(ctx, runner, tunDev, state.ExitNode)
}

func (a *Applier) resolveHost(ctx context.Context, host string) []string {
	if a.Resolve != nil {
		return a.Resolve(ctx, host)
	}
	if ip := net.ParseIP(host); ip != nil {
		return []string{ip.String()}
	}
	ips, err := net.DefaultResolver.LookupHost(ctx, host)
	if err != nil {
		return nil
	}
	return ips
}

func (a *Applier) applyExitRouting(
	ctx context.Context, runner nebulactl.Runner, tunDev string, exit api.ExitNodeState,
) error {
	// Remove any previous rules installed by this agent.
	for i := 0; i < 8; i++ {
		if _, err := runner.Run(ctx, "ip", "rule", "del", "pref", prefExceptions); err != nil {
			break
		}
	}
	_, _ = runner.Run(ctx, "ip", "rule", "del", "pref", prefTunnel)
	_, _ = runner.Run(ctx, "ip", "route", "flush", "table", exitTable)

	if !exit.Enabled || exit.Via == nil || strings.TrimSpace(*exit.Via) == "" {
		a.Log.Debug("exit node routing disabled")
		return nil
	}

	if _, err := runner.Run(
		ctx, "ip", "route", "replace", "default", "dev", tunDev, "table", exitTable,
	); err != nil {
		return fmt.Errorf("install exit route: %w", err)
	}
	if _, err := runner.Run(
		ctx, "ip", "rule", "add", "pref", prefTunnel, "lookup", exitTable,
	); err != nil {
		if !strings.Contains(err.Error(), "File exists") {
			return fmt.Errorf("install exit rule: %w", err)
		}
	}

	seen := map[string]bool{}
	for _, endpoint := range exit.Exclude {
		host := endpoint
		if h, _, err := net.SplitHostPort(endpoint); err == nil {
			host = h
		}
		for _, ip := range a.resolveHost(ctx, host) {
			if seen[ip] {
				continue
			}
			seen[ip] = true
			if _, err := runner.Run(
				ctx, "ip", "rule", "add", "pref", prefExceptions,
				"to", ip, "lookup", "main",
			); err != nil && !strings.Contains(err.Error(), "File exists") {
				return fmt.Errorf("install exit exception rule: %w", err)
			}
		}
	}
	a.Log.Info("exit node routing applied", "via", *exit.Via, "exceptions", len(seen))
	return nil
}

func writeIfChanged(path string, data []byte, perm os.FileMode) (bool, error) {
	existing, err := os.ReadFile(path)
	if err == nil && string(existing) == string(data) {
		return false, nil
	}
	if err != nil && !os.IsNotExist(err) {
		return false, err
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return false, err
	}
	tmp, err := os.CreateTemp(filepath.Dir(path), ".tmp-*")
	if err != nil {
		return false, err
	}
	tmpName := tmp.Name()
	cleanup := true
	defer func() {
		if cleanup {
			_ = os.Remove(tmpName)
		}
	}()
	if _, err := tmp.Write(data); err != nil {
		_ = tmp.Close()
		return false, err
	}
	if err := tmp.Chmod(perm); err != nil {
		_ = tmp.Close()
		return false, err
	}
	if err := tmp.Close(); err != nil {
		return false, err
	}
	if err := os.Rename(tmpName, path); err != nil {
		return false, err
	}
	cleanup = false
	return true, nil
}

func removeIfExists(path string) (bool, error) {
	err := os.Remove(path)
	if os.IsNotExist(err) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	return true, nil
}
