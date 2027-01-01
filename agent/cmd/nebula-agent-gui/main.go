package main

import (
	_ "embed"
	"errors"
	"flag"
	"fmt"
	"os"

	"nebula-meshlight/agent/internal/config"
)

//go:embed icon.png
var iconPNG []byte

var version = "0.8.2"

func main() {
	if handled, code := runConfigHelperIfRequested(); handled {
		if code != 0 {
			os.Exit(code)
		}
		return
	}

	dataDir := flag.String("data-dir", config.DefaultDataDir, "agent state directory")
	configDir := flag.String("config-dir", config.DefaultConfigDir, "nebula config directory")
	statusFlag := flag.String("status-file", "", "status JSON path (default: from agent config or platform default)")
	flag.Parse()

	instance, err := acquireSingleInstance()
	if err != nil {
		if errors.Is(err, errAlreadyRunning) {
			fmt.Fprintln(os.Stderr, "nebula-agent-gui: already running")
			return
		}
		fmt.Fprintf(os.Stderr, "nebula-agent-gui: %v\n", err)
		os.Exit(1)
	}
	defer instance.Close()

	g := newGUI(*dataDir, *configDir, *statusFlag, *statusFlag != "")
	g.instance = instance
	g.run()
}
