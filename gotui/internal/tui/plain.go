package tui

import (
	"context"
	"fmt"
	"io"
	"strings"
	"time"

	"github.com/jasperan/oci-vision-ai/gotui/internal/cli"
	"github.com/jasperan/oci-vision-ai/gotui/internal/gallery"
	"github.com/jasperan/oci-vision-ai/gotui/internal/run"
)

// PlainOptions drive the path without a full-screen UI: pipes, screen readers and
// any action flag. It prints the same report as the UI, as bare text.
type PlainOptions struct {
	Exec    Executor
	Binary  string
	Entries []gallery.Entry
	Timeout time.Duration
	Out     io.Writer
	// JSON prints the CLI's own document unchanged, for scripts.
	JSON bool
}

// RunPlan runs a resolved plan and writes its result to Out. A failure is returned,
// never written there, so a script reading Out cannot mistake it for a result.
func RunPlan(plan cli.Plan, opts PlainOptions) error {
	req, err := requestFor(plan, opts.Binary)
	if err != nil {
		return err
	}

	ctx, cancel := context.WithTimeout(context.Background(), opts.Timeout)
	defer cancel()
	raw, err := opts.Exec.Run(ctx, req.inv, 0)
	if err != nil {
		return fmt.Errorf("%w\n$ %s", err, req.inv.CommandLine())
	}

	text := strings.TrimRight(stripANSI(string(raw)), "\n")
	if !opts.JSON {
		if text, err = (page{width: plainWidth, plain: true}).render(req, raw, opts.Entries); err != nil {
			return err
		}
	}
	_, err = fmt.Fprintln(opts.Out, text)
	return err
}

// requestFor maps a plan to the CLI call that performs it.
func requestFor(plan cli.Plan, binary string) (request, error) {
	req := request{demo: plan.Demo, images: []string{plan.Image}}
	var err error
	switch plan.Action {
	case cli.ActionAnalyze:
		req.kind, req.inv = kindAnalysis, run.Analyze(binary, plan.Image, plan.Features, plan.ModelID, plan.Demo)
	case cli.ActionCompare:
		req.images = []string{plan.Left, plan.Right}
		req.kind, req.inv = kindComparison, run.Compare(binary, plan.Left, plan.Right, plan.Features, plan.Demo)
	case cli.ActionFeature:
		req.kind = kindAnalysis
		req.inv, err = run.Feature(binary, plan.Feature, plan.Image, plan.ModelID, plan.Demo)
	case cli.ActionWorkflow:
		req.kind, req.images = plan.Workflow, run.SplitList(plan.Image)
		req.inv, err = run.Workflow(binary, plan.Workflow, plan.Image, plan.Query, plan.Demo)
	case cli.ActionShowcase:
		req.kind, req.inv = kindShowcase, run.Showcase(binary, plan.Demo)
	case cli.ActionGallery:
		req.kind, req.inv = kindGallery, run.Gallery(binary)
	case cli.ActionConfig:
		req.kind, req.inv = kindConfig, run.Config(binary, plan.Demo, "")
	default:
		err = fmt.Errorf("unknown action %q", plan.Action)
	}
	readsDocument := plan.Action == cli.ActionAnalyze || plan.Feature == "document" || plan.Workflow == "receipt"
	if err == nil && readsDocument {
		req.inv = req.inv.WithDocumentType(plan.DocumentType)
	}
	return req, err
}
