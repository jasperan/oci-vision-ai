// Package cli turns flags into one action, for the path without a full-screen UI.
package cli

import (
	"errors"
	"fmt"
	"strings"

	"github.com/jasperan/oci-vision-ai/gotui/internal/run"
)

// Actions.
const (
	ActionAnalyze  = "analyze"
	ActionCompare  = "compare"
	ActionFeature  = "feature"
	ActionWorkflow = "workflow"
	ActionShowcase = "showcase"
	ActionGallery  = "gallery"
	ActionConfig   = "config"
)

// Options are the flags that say what to do.
type Options struct {
	Image    string
	Features string
	ModelID  string
	// DocumentType is the kind of document, for calls that read one.
	DocumentType string
	Feature      string
	Workflow     string
	Query        string
	Left         string
	Right        string
	Showcase     bool
	Gallery      bool
	Config       bool
	Live         bool
}

// Plan is one resolved action.
type Plan struct {
	Action       string
	Image        string
	Left         string
	Right        string
	Feature      string
	Workflow     string
	Query        string
	ModelID      string
	DocumentType string
	Features     []string
	Demo         bool
}

// HasAction reports whether the flags name a complete action, so there is nothing
// left to ask in a form. An image alone is only a starting point.
func (o Options) HasAction() bool {
	return o.Showcase || o.Gallery || o.Config || o.Feature+o.Workflow+o.Left+o.Right != ""
}

// Resolve turns flags into a Plan, or says which flag is missing.
func Resolve(o Options) (Plan, error) {
	for _, value := range []*string{&o.Image, &o.ModelID, &o.DocumentType, &o.Feature, &o.Workflow, &o.Query, &o.Left, &o.Right} {
		*value = strings.TrimSpace(*value)
	}
	plan := Plan{
		Image: o.Image, Left: o.Left, Right: o.Right, Feature: o.Feature, Workflow: o.Workflow,
		Query: o.Query, ModelID: o.ModelID, DocumentType: o.DocumentType, Features: run.SplitList(o.Features), Demo: !o.Live,
	}
	if err := run.ValidateFeatureNames(plan.Features); err != nil {
		return Plan{}, err
	}

	switch {
	case o.Gallery:
		plan.Action = ActionGallery
	case o.Config:
		plan.Action = ActionConfig
	case o.Left != "" || o.Right != "":
		if o.Left == "" || o.Right == "" {
			return Plan{}, errors.New("a comparison needs both -compare-left and -compare-right")
		}
		plan.Action = ActionCompare
	case o.Workflow != "":
		if err := run.ValidateWorkflowKind(o.Workflow); err != nil {
			return Plan{}, err
		}
		if o.Workflow == "archive-search" && o.Query == "" {
			return Plan{}, errors.New("-workflow archive-search needs -query")
		}
		if o.Image == "" {
			return Plan{}, fmt.Errorf("-workflow %s needs -image", o.Workflow)
		}
		plan.Action = ActionWorkflow
	case o.Feature != "":
		if err := run.ValidateFeatureNames([]string{o.Feature}); err != nil {
			return Plan{}, err
		}
		if o.Image == "" {
			return Plan{}, fmt.Errorf("-feature %s needs -image", o.Feature)
		}
		plan.Action = ActionFeature
	case o.Showcase:
		plan.Action = ActionShowcase
	case o.Image != "":
		plan.Action = ActionAnalyze
	default:
		return Plan{}, errors.New("nothing to do: pass -image, -feature, -workflow, " +
			"-compare-left with -compare-right, -showcase, -gallery or -config")
	}
	return plan, nil
}
