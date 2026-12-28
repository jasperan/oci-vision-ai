package tui

import (
	"bytes"
	"context"
	"errors"
	"strings"
	"testing"
	"time"

	"github.com/jasperan/oci-vision-ai/gotui/internal/cli"
	"github.com/jasperan/oci-vision-ai/gotui/internal/run"
)

func runPlan(t *testing.T, plan cli.Plan, exec Executor, json bool) (string, error) {
	t.Helper()
	var out bytes.Buffer
	err := RunPlan(plan, PlainOptions{Exec: exec, Binary: "oci-vision", Entries: testEntries(t), Timeout: time.Second, Out: &out, JSON: json})
	return out.String(), err
}

func TestPlainReportIsBareText(t *testing.T) {
	plan := cli.Plan{Action: cli.ActionAnalyze, Image: "street_dogs.jpg", Demo: true}
	out, err := runPlan(t, plan, &stubExec{raw: fixture(t, "analysis_street_dogs.json")}, false)
	if err != nil {
		t.Fatal(err)
	}
	contains(t, out, "street_dogs.jpg  recorded OCI response", "One box, two labels: Bear 90.8% and Dog 89.8%", "Bull", "95.5%")
	// Colour codes, swatches and bars are noise in a pipe and to a screen reader.
	for _, decoration := range []string{"\x1b", "■", "━", "…"} {
		if strings.Contains(out, decoration) {
			t.Errorf("plain output contains %q:\n%s", decoration, out)
		}
	}
	for _, line := range strings.Split(out, "\n") {
		if strings.TrimRight(line, " ") != line {
			t.Errorf("trailing blanks in %q", line)
		}
	}
}

func TestJSONIsTheCLIsDocument(t *testing.T) {
	raw := fixture(t, "workflow_receipt.json")
	plan := cli.Plan{Action: cli.ActionWorkflow, Workflow: "receipt", Image: "invoice_1001_revised.jpg", Demo: true}
	out, err := runPlan(t, plan, &stubExec{raw: raw}, true)
	if err != nil {
		t.Fatal(err)
	}
	if strings.TrimSpace(out) != strings.TrimSpace(string(raw)) {
		t.Errorf("JSON was changed:\n%s", out)
	}
}

func TestPassthroughKeepsTheCLIsText(t *testing.T) {
	out, err := runPlan(t, cli.Plan{Action: cli.ActionGallery}, &stubExec{raw: []byte("\n\x1b[1mstreet_dogs.jpg\x1b[0m\n  Running dogs\n\n")}, false)
	if err != nil {
		t.Fatal(err)
	}
	if out != "street_dogs.jpg\n  Running dogs\n" {
		t.Errorf("out = %q", out)
	}
}

// A script reading stdout must not receive an error as if it were a result.
func TestFailureIsReturnedNotPrinted(t *testing.T) {
	plan := cli.Plan{Action: cli.ActionAnalyze, Image: "missing.png", Demo: true}
	out, err := runPlan(t, plan, &stubExec{err: errors.New("no recorded response for missing.png")}, false)
	if err == nil || out != "" {
		t.Fatalf("out = %q, err = %v", out, err)
	}
	contains(t, err.Error(), "no recorded response", "$ oci-vision analyze missing.png")
}

func TestPlansBecomeCommands(t *testing.T) {
	cases := []struct {
		plan cli.Plan
		want string
	}{
		{cli.Plan{Action: cli.ActionAnalyze, Image: "a.png", Features: []string{"text"}, Demo: true},
			"oci-vision analyze a.png --features text --demo --output-format json"},
		{cli.Plan{Action: cli.ActionCompare, Left: "a.png", Right: "b.png", Demo: true},
			"oci-vision compare a.png b.png --demo --output-format json"},
		{cli.Plan{Action: cli.ActionFeature, Feature: "text", Image: "a.png", Demo: true},
			"oci-vision ocr a.png --demo --output-format json"},
		{cli.Plan{Action: cli.ActionWorkflow, Workflow: "receipt", Image: "a.png", Demo: true},
			"oci-vision workflow receipt a.png --demo --output-format json"},
		{cli.Plan{Action: cli.ActionWorkflow, Workflow: "receipt", Image: "a.png", DocumentType: "receipt"},
			"oci-vision workflow receipt a.png --output-format json --document-type receipt"},
		{cli.Plan{Action: cli.ActionFeature, Feature: "text", Image: "a.png", DocumentType: "receipt"},
			"oci-vision ocr a.png --output-format json"},
		{cli.Plan{Action: cli.ActionShowcase, Demo: true}, "oci-vision showcase --demo --output-format json"},
		{cli.Plan{Action: cli.ActionGallery}, "oci-vision gallery"},
		{cli.Plan{Action: cli.ActionConfig, Demo: true}, "oci-vision config --demo"},
	}
	for _, c := range cases {
		exec := &stubExec{raw: []byte("{}")}
		if _, err := runPlan(t, c.plan, exec, false); err != nil {
			t.Fatalf("%s: %v", c.plan.Action, err)
		}
		if got := exec.got.CommandLine(); got != c.want {
			t.Errorf("%s: command = %q, want %q", c.plan.Action, got, c.want)
		}
	}
}

func TestUnknownActionRunsNothing(t *testing.T) {
	exec := &stubExec{}
	if _, err := runPlan(t, cli.Plan{Action: "teleport"}, exec, false); err == nil || exec.got.Argv != nil {
		t.Fatalf("err = %v, ran %v", err, exec.got.Argv)
	}
}

func TestExtractJSON(t *testing.T) {
	for _, raw := range []string{`{"a": 1}`, "\x1b[32m{\"a\": 1}\x1b[0m", "warning: something\n{\"a\": 1}\n"} {
		if got, err := extractJSON([]byte(raw)); err != nil || string(got) != `{"a": 1}` {
			t.Errorf("extractJSON(%q) = %q, %v", raw, got, err)
		}
	}
	for raw, want := range map[string]string{"total failure\nmore": "total failure", "": "nothing"} {
		if _, err := extractJSON([]byte(raw)); err == nil || !strings.Contains(err.Error(), want) {
			t.Errorf("extractJSON(%q) error = %v, want %q", raw, err, want)
		}
	}
}

func TestCLIErrorFindsTheMessage(t *testing.T) {
	cases := map[string]struct{ stderr, want string }{
		"the CLI's own error": {
			"\x1b[31mError:\x1b[0m Demo mode has no recorded response for x.png.\n",
			"Demo mode has no recorded response for x.png.",
		},
		"after a warning": {"UserWarning: old config\nError: Image not found: x.png\n", "Image not found: x.png"},
		// The first line of a usage error is the usage, which does not say what is wrong.
		"usage error": {
			"Usage: oci-vision workflow [OPTIONS] KIND IMAGE\nTry 'oci-vision workflow --help' for help.\n" +
				"╭─ Error ─────────────────────╮\n│ Invalid value: --query is   │\n│ required for archive-search │\n╰─────────────────────────────╯\n",
			"Invalid value: --query is required for archive-search",
		},
		"traceback": {
			"╭─ Traceback (most recent call last) ─╮\n│ app.py:12 in main │\n╰─────╯\noci.exceptions.ServiceError: {'status': 401}\n",
			"oci.exceptions.ServiceError: {'status': 401}",
		},
		"plain text": {"killed\n", "killed"},
		"nothing":    {"", ""},
	}
	for name, c := range cases {
		if got := cliError(c.stderr); got != c.want {
			t.Errorf("%s: got %q, want %q", name, got, c.want)
		}
	}
}

func shell(script string) run.Invocation { return run.Invocation{Argv: []string{"sh", "-c", script}} }

func TestShellExec(t *testing.T) {
	ctx := context.Background()

	out, err := ShellExec{}.Run(ctx, shell(`echo noise >&2; echo "columns $COLUMNS"`), 72)
	if err != nil || string(out) != "columns 72\n" {
		t.Errorf("out = %q, err = %v", out, err)
	}
	if _, err := (ShellExec{}).Run(ctx, shell(`echo "Error: no such image" >&2; exit 1`), 0); err == nil || err.Error() != "no such image" {
		t.Errorf("failure = %v, want the CLI's message", err)
	}
	if _, err := (ShellExec{}).Run(ctx, run.Invocation{Argv: []string{"definitely-not-a-binary-xyz"}}, 0); err == nil || !strings.Contains(err.Error(), "definitely-not-a-binary-xyz") {
		t.Errorf("missing binary = %v", err)
	}

	short, cancel := context.WithTimeout(ctx, 20*time.Millisecond)
	defer cancel()
	if _, err := (ShellExec{}).Run(short, run.Invocation{Argv: []string{"sleep", "5"}}, 0); err == nil || !strings.Contains(err.Error(), "timed out") {
		t.Errorf("timeout = %v", err)
	}
}
