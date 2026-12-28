// Command oci-vision-tui is a Bubble Tea front-end for the oci-vision CLI. It runs
// the installed CLI and draws the JSON it returns.
//
// In a terminal it opens a full-screen UI. With an action flag, a pipe or ACCESSIBLE
// set, it prints a plain report and exits. Demo mode is the default; -live calls OCI.
package main

import (
	"flag"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"

	tea "charm.land/bubbletea/v2"

	"github.com/jasperan/oci-vision-ai/gotui/internal/cli"
	"github.com/jasperan/oci-vision-ai/gotui/internal/gallery"
	"github.com/jasperan/oci-vision-ai/gotui/internal/huhstyle"
	"github.com/jasperan/oci-vision-ai/gotui/internal/run"
	"github.com/jasperan/oci-vision-ai/gotui/internal/tui"
)

const version = "0.1.0"

func main() { os.Exit(realMain()) }

func realMain() int {
	var opts cli.Options
	features, workflows := strings.Join(run.Features, ", "), strings.Join(run.WorkflowKinds, ", ")
	flag.StringVar(&opts.Image, "image", "", "image path or bundled image name; archive-search takes several, separated by commas")
	flag.StringVar(&opts.Features, "features", "", "comma-separated, for analysis and comparison: "+features+" (default all)")
	flag.StringVar(&opts.Feature, "feature", "", "run this feature alone")
	flag.StringVar(&opts.ModelID, "model-id", "", "custom model OCID for classification or detection")
	flag.StringVar(&opts.DocumentType, "document-type", "invoice", "kind of document to read: invoice, receipt, passport, payslip...")
	flag.StringVar(&opts.Workflow, "workflow", "", "run a workflow: "+workflows)
	flag.StringVar(&opts.Query, "query", "", "what archive-search looks for")
	flag.StringVar(&opts.Left, "compare-left", "", "left image of a comparison")
	flag.StringVar(&opts.Right, "compare-right", "", "right image of a comparison")
	flag.BoolVar(&opts.Showcase, "showcase", false, "score and summarise the bundled images")
	flag.BoolVar(&opts.Gallery, "gallery", false, "list the bundled images")
	flag.BoolVar(&opts.Config, "config", false, "check the configuration; add -live to check OCI credentials")
	flag.BoolVar(&opts.Live, "live", false, "call OCI instead of replaying bundled responses")
	binary := flag.String("bin", "", "oci-vision CLI to run (default: from PATH, then the checkout's .venv)")
	timeout := flag.Duration("timeout", tui.DefaultTimeout, "limit for one CLI call")
	jsonOut := flag.Bool("json", false, "print the CLI's JSON unchanged")
	plain := flag.Bool("plain", false, "print a plain report instead of opening the UI")
	list := flag.Bool("list-features", false, "print the features and workflows, then exit")
	showVersion := flag.Bool("version", false, "print the version, then exit")
	flag.Parse()
	if flag.NArg() > 0 {
		fmt.Fprintf(os.Stderr, "Error: unexpected argument %q; pass an image with -image\n", flag.Arg(0))
		return 2
	}

	switch {
	case *showVersion:
		fmt.Println("oci-vision-tui " + version)
		return 0
	case *list:
		fmt.Printf("features: %s\nworkflows: %s\n", features, workflows)
		return 0
	}

	root := gallery.FindProjectRoot()
	// Without a checkout there is no picker, and the forms say so.
	entries, _ := gallery.Load(root)
	if *binary == "" {
		*binary = findCLI(root)
	}

	if *plain || *jsonOut || opts.HasAction() || huhstyle.Accessible() || !huhstyle.Interactive() {
		plan, err := cli.Resolve(opts)
		if err != nil {
			fmt.Fprintf(os.Stderr, "Error: %v\n", err)
			return 2
		}
		if err := tui.RunPlan(plan, tui.PlainOptions{
			Exec: tui.ShellExec{}, Binary: *binary, Entries: entries, Timeout: *timeout, Out: os.Stdout, JSON: *jsonOut,
		}); err != nil {
			fmt.Fprintf(os.Stderr, "Error: %v\n", err)
			return 1
		}
		return 0
	}

	model := tui.New(tui.Options{
		ProjectRoot: root, Entries: entries, Exec: tui.ShellExec{}, Binary: *binary, Timeout: *timeout,
		Seed: tui.Seed{Image: opts.Image, Features: run.SplitList(opts.Features), Live: opts.Live, ModelID: opts.ModelID, DocumentType: opts.DocumentType},
	})
	if _, err := tea.NewProgram(model).Run(); err != nil {
		fmt.Fprintf(os.Stderr, "Error: %v\n", err)
		return 1
	}
	return 0
}

// findCLI prefers PATH, then the environment `uv sync` creates in the checkout.
func findCLI(root string) string {
	const name = "oci-vision"
	if _, err := exec.LookPath(name); err != nil && root != "" {
		if local, err := exec.LookPath(filepath.Join(root, ".venv", "bin", name)); err == nil {
			return local
		}
	}
	return name
}
