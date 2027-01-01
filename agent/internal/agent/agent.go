package agent

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"time"

	"nebula-meshlight/agent/internal/api"
	"nebula-meshlight/agent/internal/config"
	"nebula-meshlight/agent/internal/dns"
	"nebula-meshlight/agent/internal/logging"
	"nebula-meshlight/agent/internal/nebulactl"
	"nebula-meshlight/agent/internal/osconfig"
	"nebula-meshlight/agent/internal/platform"
	"nebula-meshlight/agent/internal/reachability"
	"nebula-meshlight/agent/internal/selfupdate"
	"nebula-meshlight/agent/internal/state"
)

// Agent polls desired state, applies it and reports heartbeats.
type Agent struct {
	Cfg      *config.AgentConfig
	Client   *api.Client
	Applier  *state.Applier
	Version  string
	Hostname string
	Platform platform.Info
	Applied  config.AppliedState
	first    bool

	DNS           *dns.Manager
	OS            *osconfig.Applier
	Log           *logging.Logger
	lastState     *api.State
	lastOSHash    string
	driftActive   bool
	driftFiles    []string
	Prober        reachability.Prober
	ProbeInterval time.Duration
	lastProbe     time.Time
	probeResults  map[int]bool
	pollSeconds   int

	StatusPath   string
	statusWarned bool
	instanceInfo *api.InstanceInfo
	lastInfoAt   time.Time
	InfoInterval time.Duration

	// UpdateApplier is injectable for tests; nil uses signed selfupdate.
	UpdateApplier       func(context.Context, *config.AgentConfig, string, *api.AgentUpdateInfo) error
	updateError         string
	updateFailedVersion string
	updateFailedAt      time.Time
	lastGoodMarked      bool
}

// New builds an agent from persisted configuration.
func New(cfg *config.AgentConfig, version string) (*Agent, error) {
	logger, err := logging.New(logging.Config{
		Target:    cfg.LogTarget,
		File:      cfg.LogFile,
		Level:     cfg.LogLevel,
		MaxSizeMB: cfg.LogMaxSizeMB,
		MaxFiles:  cfg.LogMaxFiles,
	})
	if err != nil {
		return nil, err
	}
	hostname, _ := os.Hostname()
	applied, err := config.LoadAppliedState(cfg.DataDir)
	if err != nil {
		_ = logger.Close()
		return nil, err
	}
	var service nebulactl.Service
	if cfg.ServiceMode == "direct" {
		nebulaBin := cfg.NebulaBin
		if nebulaBin == "" {
			nebulaBin = config.DefaultNebulaBin
		}
		service = nebulactl.NewDirect(
			nebulaBin,
			filepath.Join(cfg.ConfigDir, "config.yml"),
			cfg.DataDir,
		)
	} else {
		service = nebulactl.Systemd{Unit: cfg.ServiceName}
	}
	applier := &state.Applier{
		ConfigDir: cfg.ConfigDir,
		NebulaBin: cfg.NebulaBin,
		Service:   service,
		Runner:    nebulactl.ExecRunner{},
		Log:       logger,
	}
	dnsManager := dns.NewManager()
	dnsManager.Log = logger
	var osApplier *osconfig.Applier
	if runtime.GOOS != "windows" {
		osApplier = osconfig.NewRoot(nebulactl.ExecRunner{}, cfg.OSRoot)
		osApplier.Log = logger
	}
	return &Agent{
		Cfg:           cfg,
		Client:        api.New(cfg.ManagementURL, 20*time.Second),
		Applier:       applier,
		Version:       version,
		Hostname:      hostname,
		Platform:      platform.Current(),
		Applied:       applied,
		first:         true,
		DNS:           dnsManager,
		OS:            osApplier,
		Log:           logger,
		ProbeInterval: 30 * time.Second,
		pollSeconds:   15,
		StatusPath:    cfg.StatusFile,
	}, nil
}

func zeroHash() string {
	return "sha256:" + strings.Repeat("0", 64)
}

func isFatal(err error) bool {
	var apiErr *api.Error
	if !errors.As(err, &apiErr) {
		return false
	}
	if apiErr.StatusCode == 401 {
		return true
	}
	return apiErr.StatusCode == 403 &&
		(apiErr.Code == "peer_disabled" || apiErr.Code == "peer_revoked")
}

func equalStrings(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}

func containsString(items []string, target string) bool {
	for _, item := range items {
		if item == target {
			return true
		}
	}
	return false
}

func (a *Agent) verifyLocalDrift() []string {
	if a.Cfg == nil || a.Cfg.ConfigDir == "" || a.Cfg.DataDir == "" {
		return nil
	}
	manifest, err := state.LoadAppliedFiles(a.Cfg.DataDir)
	if err != nil {
		a.Log.Warn("load applied files manifest failed", "error", err)
		return nil
	}
	if manifest == nil {
		if a.Applied.StateHash == "" || a.Applied.StateVersion == 0 {
			return nil
		}
		if missing := state.MissingManagedFiles(a.Cfg.ConfigDir); len(missing) > 0 {
			return missing
		}
		created, err := state.BuildAppliedFiles(
			a.Cfg.ConfigDir, a.Applied.StateVersion, a.Applied.StateHash,
		)
		if err != nil {
			a.Log.Warn("create applied files manifest failed", "error", err)
			return []string{"manifest"}
		}
		if err := state.SaveAppliedFiles(a.Cfg.DataDir, created); err != nil {
			a.Log.Warn("save applied files manifest failed", "error", err)
			return nil
		}
		return nil
	}
	return state.VerifyAppliedFiles(a.Cfg.ConfigDir, manifest)
}

func (a *Agent) recordAppliedFiles(desired *api.State) {
	if desired == nil || a.Cfg == nil {
		return
	}
	manifest, err := state.BuildAppliedFiles(
		a.Cfg.ConfigDir, desired.StateVersion, desired.StateHash,
	)
	if err != nil {
		a.Log.Warn("build applied files manifest failed", "error", err)
		return
	}
	// Never accept a changed node.key as the new baseline: it is not part of
	// desired state and must stay flagged as drift until repaired manually.
	if prev, err := state.LoadAppliedFiles(a.Cfg.DataDir); err == nil &&
		prev != nil && prev.NodeKeySHA256 != "" {
		manifest.NodeKeySHA256 = prev.NodeKeySHA256
	}
	if err := state.SaveAppliedFiles(a.Cfg.DataDir, manifest); err != nil {
		a.Log.Warn("save applied files manifest failed", "error", err)
	}
}

func (a *Agent) maybeFetchInstanceInfo(ctx context.Context) {
	if a == nil || a.Client == nil || a.Cfg == nil || a.Cfg.Token == "" {
		return
	}
	interval := a.InfoInterval
	if interval <= 0 {
		interval = 30 * time.Second
	}
	if !a.lastInfoAt.IsZero() && time.Since(a.lastInfoAt) < interval {
		return
	}
	a.lastInfoAt = time.Now()
	info, err := a.Client.GetInstanceInfo(ctx, a.Cfg.Token)
	if err != nil {
		if a.Log != nil {
			a.Log.Debug("instance info fetch failed", "error", err)
		}
		return
	}
	a.instanceInfo = info
}

func (a *Agent) maybeProbe(ctx context.Context) {
	if a.lastState == nil || len(a.lastState.ProbeTargets) == 0 {
		a.probeResults = nil
		return
	}
	interval := a.ProbeInterval
	if interval <= 0 {
		interval = 30 * time.Second
	}
	if !a.lastProbe.IsZero() && time.Since(a.lastProbe) < interval {
		return
	}
	prober := a.Prober
	if prober == nil {
		prober = reachability.NewICMPProber(time.Second)
	}
	a.probeResults = reachability.ProbeAll(
		ctx, prober, a.lastState.ProbeTargets, 16,
	)
	a.lastProbe = time.Now()
	reachable := 0
	for _, ok := range a.probeResults {
		if ok {
			reachable++
		}
	}
	if a.Log != nil {
		a.Log.Debug(
			"reachability probe completed",
			"targets", len(a.lastState.ProbeTargets),
			"reachable", reachable,
		)
	}
}

func (a *Agent) stopService() {
	a.stopSidecars()
	if a.Applier == nil || a.Applier.Service == nil {
		return
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	_ = a.Applier.Service.Stop(ctx)
}

// Step performs one state fetch/apply and heartbeat cycle.
func (a *Agent) Step(ctx context.Context) (time.Duration, error) {
	status := "ok"
	lastError := ""
	if a.updateError != "" {
		status = "degraded"
		lastError = a.updateError
	}
	defer func() { a.writeStatus(status, lastError) }()
	driftFiles := a.verifyLocalDrift()
	forceFetch := false
	if len(driftFiles) > 0 {
		if !a.driftActive || !equalStrings(a.driftFiles, driftFiles) {
			a.Log.Warn("drift detected", "files", strings.Join(driftFiles, ","))
		}
		a.driftActive = true
		a.driftFiles = driftFiles
		for _, name := range driftFiles {
			if name != "node.key" {
				forceFetch = true
				break
			}
		}
		if containsString(driftFiles, "node.key") {
			status = "degraded"
			lastError = joinErrors(lastError, "configuration drift: node.key")
		}
	} else if a.driftActive {
		a.Log.Info("drift cleared")
		a.driftActive = false
		a.driftFiles = nil
	}

	ifNoneMatch := ""
	if !a.first && !forceFetch && a.Applied.StateHash != "" {
		ifNoneMatch = `"` + a.Applied.StateHash + `"`
	}
	a.first = false

	desired, notModified, _, err := a.Client.GetState(ctx, a.Cfg.Token, ifNoneMatch)
	if err != nil {
		if isFatal(err) {
			status = "error"
			lastError = err.Error()
			a.Log.Error("agent authentication rejected, stopping nebula", "error", err)
			a.stopService()
			return 0, err
		}
		status = "error"
		lastError = err.Error()
		a.Log.Error("fetch desired state failed", "error", err)
	} else if notModified {
		a.Log.Debug("desired state unchanged")
	} else if desired != nil {
		a.Log.Info("desired state received", "state_version", desired.StateVersion, "state_hash", desired.StateHash)
		certChanged := a.lastState != nil && a.lastState.Cert != "" && a.lastState.Cert != desired.Cert
		if err := a.Applier.Apply(ctx, desired); err != nil {
			status = "error"
			lastError = err.Error()
			a.Log.Error("apply desired state failed", "state_version", desired.StateVersion, "error", err)
		} else {
			a.Applied = config.AppliedState{
				StateVersion: desired.StateVersion,
				StateHash:    desired.StateHash,
			}
			a.lastState = desired
			_ = config.SaveAppliedState(a.Cfg.DataDir, a.Applied)
			a.recordAppliedFiles(desired)
			if a.driftActive {
				if remaining := a.verifyLocalDrift(); len(remaining) == 0 {
					a.Log.Info("drift reverted", "state_version", desired.StateVersion)
					a.driftActive = false
					a.driftFiles = nil
				} else {
					a.driftFiles = remaining
				}
			}
			if certChanged {
				a.Log.Info("certificate renewed", "state_version", desired.StateVersion)
			}
			a.Log.Info("desired state applied", "state_version", desired.StateVersion)
		}
	}

	if a.lastState != nil {
		if a.DNS != nil {
			if err := a.DNS.Reconcile(a.lastState.DNS); err != nil {
				if status == "ok" {
					status = "degraded"
				}
				lastError = joinErrors(lastError, err.Error())
				a.Log.Error("dns reconcile failed", "error", err)
			}
		}
		if a.OS != nil && a.lastOSHash != a.lastState.StateHash {
			if err := a.OS.Apply(ctx, a.lastState.OS); err != nil {
				if status == "ok" {
					status = "degraded"
				}
				lastError = joinErrors(lastError, err.Error())
				a.Log.Error("os state apply failed", "error", err)
			} else {
				a.lastOSHash = a.lastState.StateHash
				a.Log.Info("os state applied", "state_version", a.lastState.StateVersion)
			}
		}
	}

	a.maybeProbe(ctx)
	a.maybeFetchInstanceInfo(ctx)

	hash := a.Applied.StateHash
	if hash == "" {
		hash = zeroHash()
	}
	pollSeconds := a.pollSeconds
	if pollSeconds <= 0 {
		pollSeconds = 15
	}
	platformInfo := a.Platform
	if platformInfo.OS == "" {
		platformInfo = platform.Current()
	}
	hbReq := api.HeartbeatRequest{
		AppliedStateVersion:    a.Applied.StateVersion,
		AppliedStateHash:       hash,
		AgentVersion:           a.Version,
		Hostname:               a.Hostname,
		Status:                 status,
		Logs:                   a.Log.Recent(),
		DriftDetected:          a.driftActive,
		CheckinIntervalSeconds: pollSeconds,
		OS:                     platformInfo.OS,
		Arch:                   platformInfo.Arch,
		OSVersion:              platformInfo.OSVersion,
		KernelVersion:          platformInfo.KernelVersion,
	}
	if len(a.driftFiles) > 0 {
		hbReq.DriftFiles = append([]string(nil), a.driftFiles...)
	}
	if len(a.probeResults) > 0 {
		reachabilityMap := make(map[string]bool, len(a.probeResults))
		for peerID, reachable := range a.probeResults {
			reachabilityMap[strconv.Itoa(peerID)] = reachable
		}
		hbReq.PeerReachability = reachabilityMap
	}
	if lastError != "" {
		value := lastError
		hbReq.LastError = &value
	}

	hb, hbErr := a.Client.Heartbeat(ctx, a.Cfg.Token, hbReq)
	if hbErr != nil {
		if isFatal(hbErr) {
			status = "error"
			lastError = joinErrors(lastError, hbErr.Error())
			a.Log.Error("heartbeat authentication rejected, stopping nebula", "error", hbErr)
			a.stopService()
			return 0, hbErr
		}
		status = "error"
		lastError = joinErrors(lastError, hbErr.Error())
		a.Log.Error("heartbeat failed", "error", hbErr)
		return 5 * time.Second, hbErr
	}
	if a.updateError != "" && lastError == a.updateError {
		a.updateError = ""
	}
	if !a.lastGoodMarked {
		if err := selfupdate.MarkCurrentHealthy(a.Cfg, a.Version); err != nil {
			if a.Log != nil {
				a.Log.Debug("last-good state update failed", "error", err)
			}
		} else {
			a.lastGoodMarked = true
		}
	}

	poll := 15 * time.Second
	if hb.NextPollSeconds > 0 {
		poll = time.Duration(hb.NextPollSeconds) * time.Second
	}
	if hb.HasUpdate && poll > time.Second {
		poll = time.Second
	}
	if (status == "error" || status == "degraded") && poll > 5*time.Second {
		poll = 5 * time.Second
	}
	a.pollSeconds = int(poll / time.Second)
	if a.pollSeconds <= 0 {
		a.pollSeconds = 15
	}
	if hb.AgentUpdate != nil && hb.AgentUpdate.Version != "" && hb.AgentUpdate.Version != a.Version {
		if a.updateFailedVersion == hb.AgentUpdate.Version && time.Since(a.updateFailedAt) < 5*time.Minute {
			return poll, nil
		}
		applier := a.UpdateApplier
		if applier == nil {
			applier = selfupdate.ApplyForAgent
		}
		if err := applier(ctx, a.Cfg, a.Version, hb.AgentUpdate); err != nil {
			a.updateFailedVersion = hb.AgentUpdate.Version
			a.updateFailedAt = time.Now()
			a.updateError = "agent update failed: " + err.Error()
			if a.Log != nil {
				a.Log.Error("agent update failed", "version", hb.AgentUpdate.Version, "error", err)
			}
			return 0, fmt.Errorf("agent update failed: %w", err)
		}
	}
	return poll, nil
}

func joinErrors(existing, addition string) string {
	if existing == "" {
		return addition
	}
	return existing + "; " + addition
}

func (a *Agent) stopSidecars() {
	if a.DNS != nil {
		a.DNS.Stop()
	}
}

// Run loops until context cancellation or a fatal authentication error.
func (a *Agent) Run(ctx context.Context) error {
	defer a.stopSidecars()
	rolledBack, rbErr := selfupdate.CheckPendingStartup(a.Cfg)
	if rbErr != nil && a.Log != nil {
		a.Log.Warn("selfupdate startup check failed", "error", rbErr)
	}
	if rolledBack {
		if a.Log != nil {
			a.Log.Error("selfupdate rolled back to last-good after repeated failed starts", "version", a.Version)
		}
		if err := selfupdate.ReexecAfterRollback(a.Cfg); err != nil {
			return err
		}
		return errors.New("selfupdate rolled back to last-good")
	}
	a.writeStatus("starting", "")
	if a.Log != nil {
		defer a.Log.Close()
		a.Log.Info(
			"agent started",
			"version", a.Version,
			"hostname", a.Hostname,
			"management_url", a.Cfg.ManagementURL,
			"service_mode", a.Cfg.ServiceMode,
			"log_target", a.Cfg.LogTarget,
			"applied_state_version", a.Applied.StateVersion,
		)
	}
	for {
		poll, err := a.Step(ctx)
		if err != nil {
			if isFatal(err) {
				a.Log.Error("agent stopped due to fatal error", "error", err)
				return err
			}
			a.Log.Error("agent step failed", "error", err)
		}
		if poll <= 0 {
			poll = 5 * time.Second
		}
		timer := time.NewTimer(poll)
		select {
		case <-ctx.Done():
			timer.Stop()
			return ctx.Err()
		case <-timer.C:
		}
	}
}
