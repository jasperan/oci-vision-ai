package tui

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/charmbracelet/x/ansi"

	"github.com/jasperan/oci-vision-ai/gotui/internal/run"
)

// DefaultTimeout bounds every CLI call. A live OCI request can be slow, but it has
// to end.
const DefaultTimeout = 5 * time.Minute

// Executor runs a CLI call and returns its stdout. columns is the width for output
// the CLI lays out itself; 0 leaves it alone.
type Executor interface {
	Run(ctx context.Context, inv run.Invocation, columns int) ([]byte, error)
}

// ShellExec runs the real CLI in the current directory, so relative image paths mean
// what the user typed.
type ShellExec struct{}

// Run implements Executor. JSON is the whole of stdout; errors arrive on stderr.
func (ShellExec) Run(ctx context.Context, inv run.Invocation, columns int) ([]byte, error) {
	cmd := exec.CommandContext(ctx, inv.Argv[0], inv.Argv[1:]...)
	if columns > 0 {
		cmd.Env = append(os.Environ(), "COLUMNS="+strconv.Itoa(columns))
	}
	cmd.WaitDelay = time.Second
	var stdout, stderr bytes.Buffer
	cmd.Stdout, cmd.Stderr = &stdout, &stderr

	err := cmd.Run()
	var exit *exec.ExitError
	switch {
	case err == nil:
		return stdout.Bytes(), nil
	case errors.Is(ctx.Err(), context.DeadlineExceeded):
		return nil, errors.New("the call timed out; -timeout sets a longer limit")
	case !errors.As(err, &exit):
		return nil, fmt.Errorf("cannot run %s: %w", inv.Argv[0], err)
	}
	if message := cliError(stderr.String()); message != "" {
		return stdout.Bytes(), errors.New(message)
	}
	return stdout.Bytes(), err
}

var (
	exceptionLine = regexp.MustCompile(`^[A-Za-z_][\w.]*(Error|Exception):`)
	boxBorder     = regexp.MustCompile(`^[╭╰]`)
)

// cliError finds the message in the CLI's stderr. It is, in order: what follows
// "Error:", the last line of a traceback, the contents of a usage error's box, or
// whatever was printed.
func cliError(stderr string) string {
	text := strings.TrimSpace(stripANSI(stderr))
	if _, message, found := strings.Cut("\n"+text, "\nError: "); found {
		return strings.TrimSpace(message)
	}
	lines := strings.Split(text, "\n")
	if last := lines[len(lines)-1]; exceptionLine.MatchString(last) {
		return last
	}
	var boxed []string
	for _, line := range lines {
		line = strings.TrimSpace(line)
		if inner, ok := strings.CutPrefix(line, "│"); ok && !boxBorder.MatchString(line) {
			boxed = append(boxed, strings.TrimSpace(strings.TrimSuffix(inner, "│")))
		}
	}
	if len(boxed) > 0 {
		return strings.TrimSpace(strings.Join(boxed, " "))
	}
	return text
}

func stripANSI(s string) string { return ansi.Strip(s) }

// extractJSON returns the JSON document in stdout. A library warning printed around
// it is ignored.
func extractJSON(stdout []byte) ([]byte, error) {
	text := stripANSI(string(stdout))
	start, end := strings.Index(text, "{"), strings.LastIndex(text, "}")
	if start < 0 || end < start {
		first, _, _ := strings.Cut(strings.TrimSpace(text), "\n")
		if first == "" {
			return nil, errors.New("the CLI printed nothing")
		}
		return nil, fmt.Errorf("the CLI returned no JSON: %s", ansi.Truncate(first, 160, "…"))
	}
	return []byte(text[start : end+1]), nil
}
