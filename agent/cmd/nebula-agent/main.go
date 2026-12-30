package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log"
	"os"
	"os/signal"
	"syscall"

	"nebula-meshlight/agent/internal/agent"
	"nebula-meshlight/agent/internal/config"
	"nebula-meshlight/agent/internal/enroll"
	"nebula-meshlight/agent/internal/selfupdate"
)

var version = "0.7.0"

func main() {
	log.SetFlags(log.LstdFlags | log.LUTC)
	if len(os.Args) < 2 {
		usage()
		os.Exit(2)
	}
	var err error
	switch os.Args[1] {
	case "enroll":
		err = runEnroll(os.Args[2:])
	case "run":
		err = runAgent(os.Args[2:])
	case "update":
		err = runUpdate(os.Args[2:])
	case "rollback":
		err = runRollback(os.Args[2:])
	case "version":
		fmt.Println(version)
		return
	case "-h", "--help", "help":
		usage()
		return
	default:
		usage()
		os.Exit(2)
	}
	if err != nil {
		log.Fatalf("%v", err)
	}
}

func usage() {
	fmt.Fprintf(os.Stderr, `Usage: nebula-agent <command> [flags]

Commands:
  enroll   Generate key, enroll peer and save agent config
  run      Run agent loop (heartbeat, state fetch, config apply)
  update   Update nebula-agent binary from the control plane (signed)
  rollback Restore the last-good agent binary and restart the service
  version  Print agent version
`)
}

func runEnroll(args []string) error {
	fs := flag.NewFlagSet("enroll", flag.ContinueOnError)
	management := fs.String("management", "", "control plane URL (required)")
	setupKey := fs.String("setup-key", "", "setup key (required)")
	name := fs.String("name", "", "peer name (required)")
	hostname := fs.String("hostname", "", "hostname to report")
	dataDir := fs.String("data-dir", config.DefaultDataDir, "agent state directory")
	configDir := fs.String("config-dir", config.DefaultConfigDir, "nebula config directory")
	nebulaBin := fs.String("nebula-bin", config.DefaultNebulaBin, "path to nebula binary")
	nebulaCertBin := fs.String("nebula-cert-bin", config.DefaultCertBin, "path to nebula-cert binary")
	serviceName := fs.String("service-name", config.DefaultService, "systemd unit for nebula")
	serviceMode := fs.String("service-mode", config.DefaultServiceMode(), "service manager: systemd or direct")
	osRoot := fs.String("os-root", "", "optional filesystem root for OS config files (tests)")
	if err := fs.Parse(args); err != nil {
		return err
	}
	ctx, stop := signal.NotifyContext(
		context.Background(), os.Interrupt, syscall.SIGTERM,
	)
	defer stop()
	resp, _, err := enroll.Run(ctx, enroll.Options{
		ManagementURL: *management,
		SetupKey:      *setupKey,
		Name:          *name,
		Hostname:      *hostname,
		DataDir:       *dataDir,
		ConfigDir:     *configDir,
		NebulaBin:     *nebulaBin,
		NebulaCertBin: *nebulaCertBin,
		ServiceName:   *serviceName,
		ServiceMode:   *serviceMode,
		OSRoot:        *osRoot,
		Version:       version,
	})
	if err != nil {
		return err
	}
	fmt.Printf("Enrolled peer %d (%s) in network %d\n", resp.PeerID, *name, resp.NetworkID)
	return nil
}

func runUpdate(args []string) error {
	fs := flag.NewFlagSet("update", flag.ContinueOnError)
	dataDir := fs.String("data-dir", config.DefaultDataDir, "agent state directory")
	force := fs.Bool("force", false, "reinstall the current version")
	if err := fs.Parse(args); err != nil {
		return err
	}
	cfg, err := config.Load(*dataDir)
	if err != nil {
		return err
	}
	ctx, stop := signal.NotifyContext(
		context.Background(), os.Interrupt, syscall.SIGTERM,
	)
	defer stop()
	return selfupdate.Run(ctx, cfg, version, *force)
}

func runRollback(args []string) error {
	fs := flag.NewFlagSet("rollback", flag.ContinueOnError)
	dataDir := fs.String("data-dir", config.DefaultDataDir, "agent state directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	cfg, err := config.Load(*dataDir)
	if err != nil {
		return err
	}
	ctx, stop := signal.NotifyContext(
		context.Background(), os.Interrupt, syscall.SIGTERM,
	)
	defer stop()
	return selfupdate.Rollback(ctx, cfg)
}

func runAgent(args []string) error {
	fs := flag.NewFlagSet("run", flag.ContinueOnError)
	dataDir := fs.String("data-dir", config.DefaultDataDir, "agent state directory")
	logTarget := fs.String("log-target", "", "log destination: journald (default) or file")
	logFile := fs.String("log-file", "", "log file path when --log-target=file (default <data-dir>/agent.log)")
	logLevel := fs.String("log-level", "", "log level: debug, info, warn, error")
	logMaxSize := fs.Int("log-max-size-mb", 0, "max log file size in MB before rotation")
	logMaxFiles := fs.Int("log-max-files", 0, "number of rotated log files to keep")
	serviceMode := fs.String("service-mode", "", "override service manager: systemd or direct")
	statusFile := fs.String("status-file", "", "status JSON path for the GUI/observability")
	if err := fs.Parse(args); err != nil {
		return err
	}
	cfg, err := config.Load(*dataDir)
	if err != nil {
		return err
	}
	if *logTarget != "" {
		cfg.LogTarget = *logTarget
	}
	if *logFile != "" {
		cfg.LogFile = *logFile
	}
	if *logLevel != "" {
		cfg.LogLevel = *logLevel
	}
	if *logMaxSize > 0 {
		cfg.LogMaxSizeMB = *logMaxSize
	}
	if *logMaxFiles > 0 {
		cfg.LogMaxFiles = *logMaxFiles
	}
	if *serviceMode != "" {
		if *serviceMode != "systemd" && *serviceMode != "direct" {
			return fmt.Errorf("unknown service mode %q", *serviceMode)
		}
		cfg.ServiceMode = *serviceMode
	}
	if *statusFile != "" {
		cfg.StatusFile = *statusFile
	}
	a, err := agent.New(cfg, version)
	if err != nil {
		return err
	}
	if handled, err := runAsServiceIfNeeded(a.Run); handled {
		if errors.Is(err, context.Canceled) {
			return nil
		}
		return err
	}
	ctx, stop := signal.NotifyContext(
		context.Background(), os.Interrupt, syscall.SIGTERM,
	)
	defer stop()
	if err := a.Run(ctx); err != nil && !errors.Is(err, context.Canceled) {
		return err
	}
	return nil
}
