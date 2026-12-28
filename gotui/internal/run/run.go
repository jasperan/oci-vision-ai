// Package run builds the command lines for the oci-vision CLI. The subcommands and
// flags are the ones declared in src/oci_vision/cli/app.py.
//
// No credential reaches argv: live mode reads the OCI config file through the
// Python SDK, so a command line is safe to show.
package run

import (
	"errors"
	"fmt"
	"slices"
	"strings"
)

// Features are the vision features, in the order the CLI lists them.
var Features = []string{"classification", "detection", "text", "faces", "document"}

// WorkflowKinds are the workflows in src/oci_vision/workflows.
var WorkflowKinds = []string{"receipt", "shelf", "inspection", "archive-search"}

// Invocation is one CLI call.
type Invocation struct {
	Argv []string
}

// CommandLine renders argv so it can be pasted into a shell.
func (i Invocation) CommandLine() string {
	words := make([]string, len(i.Argv))
	for n, word := range i.Argv {
		if word == "" || strings.ContainsAny(word, " \t\n\"'\\$`&|;<>()*?[]#~!{}") {
			word = "'" + strings.ReplaceAll(word, "'", `'\''`) + "'"
		}
		words[n] = word
	}
	return strings.Join(words, " ")
}

// WithDocumentType says which keys to look for in a document. The CLI's default,
// invoice, is left out.
func (i Invocation) WithDocumentType(name string) Invocation {
	if name == "" || name == "invoice" {
		return i
	}
	return Invocation{Argv: append(slices.Clone(i.Argv), "--document-type", name)}
}

// ValidateFeatureNames rejects anything the CLI would reject.
func ValidateFeatureNames(features []string) error {
	for _, feature := range features {
		if !slices.Contains(Features, feature) {
			return fmt.Errorf("unknown feature %q; choose from %s", feature, strings.Join(Features, ", "))
		}
	}
	return nil
}

// ValidateWorkflowKind rejects an unknown workflow before it is run.
func ValidateWorkflowKind(kind string) error {
	if !slices.Contains(WorkflowKinds, kind) {
		return fmt.Errorf("unknown workflow %q; choose from %s", kind, strings.Join(WorkflowKinds, ", "))
	}
	return nil
}

// SplitList splits a comma-separated value and drops blanks.
func SplitList(raw string) []string {
	var out []string
	for part := range strings.SplitSeq(raw, ",") {
		if trimmed := strings.TrimSpace(part); trimmed != "" {
			out = append(out, trimmed)
		}
	}
	return out
}

func withJSON(argv []string, demo bool) Invocation {
	return Invocation{Argv: append(withDemo(argv, demo), "--output-format", "json")}
}

func withDemo(argv []string, demo bool) []string {
	if demo {
		return append(argv, "--demo")
	}
	return argv
}

// Analyze builds `analyze IMAGE`. No features means all of them.
func Analyze(binary, image string, features []string, modelID string, demo bool) Invocation {
	argv := []string{binary, "analyze", image}
	if len(features) > 0 {
		argv = append(argv, "--features", strings.Join(features, ","))
	}
	if modelID != "" {
		argv = append(argv, "--model-id", modelID)
	}
	return withJSON(argv, demo)
}

// Compare builds `compare LEFT RIGHT`.
func Compare(binary, left, right string, features []string, demo bool) Invocation {
	argv := []string{binary, "compare", left, right}
	if len(features) > 0 {
		argv = append(argv, "--features", strings.Join(features, ","))
	}
	return withJSON(argv, demo)
}

// featureCommands maps a feature to the subcommand that runs it alone.
var featureCommands = map[string]string{
	"classification": "classify",
	"detection":      "detect",
	"text":           "ocr",
	"faces":          "faces",
	"document":       "document",
}

// Feature builds a single-feature command.
func Feature(binary, feature, image, modelID string, demo bool) (Invocation, error) {
	if err := ValidateFeatureNames([]string{feature}); err != nil {
		return Invocation{}, err
	}
	argv := []string{binary, featureCommands[feature], image}
	// Only classify and detect take a custom model.
	if modelID != "" && (feature == "classification" || feature == "detection") {
		argv = append(argv, "--model-id", modelID)
	}
	return withJSON(argv, demo), nil
}

// Workflow builds `workflow KIND IMAGE`. The query is sent only to archive-search,
// the one workflow that reads it.
func Workflow(binary, kind, image, query string, demo bool) (Invocation, error) {
	if err := ValidateWorkflowKind(kind); err != nil {
		return Invocation{}, err
	}
	argv := []string{binary, "workflow", kind, image}
	if kind == "archive-search" {
		if strings.TrimSpace(query) == "" {
			return Invocation{}, errors.New("archive-search needs a query")
		}
		argv = append(argv, "--query", query)
	}
	return withJSON(argv, demo), nil
}

// Showcase builds `showcase`.
func Showcase(binary string, demo bool) Invocation {
	return withJSON([]string{binary, "showcase"}, demo)
}

// Gallery builds `gallery`, which prints text for people.
func Gallery(binary string) Invocation {
	return Invocation{Argv: []string{binary, "gallery"}}
}

// Config builds `config`, which prints text for people.
func Config(binary string, demo bool, profile string) Invocation {
	argv := []string{binary, "config"}
	if profile != "" {
		argv = append(argv, "--profile", profile)
	}
	return Invocation{Argv: withDemo(argv, demo)}
}
