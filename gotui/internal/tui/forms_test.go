package tui

import (
	"slices"
	"strings"
	"testing"

	"github.com/jasperan/oci-vision-ai/gotui/internal/run"
)

func TestSeededImageGoesToTheFieldThatCanHoldIt(t *testing.T) {
	entries := testEntries(t)
	cases := []struct {
		name string
		seed Seed
		want string
	}{
		{"file name", Seed{Image: "departures_board.jpg"}, "departures_board.jpg"},
		{"id", Seed{Image: "departures_board"}, "departures_board.jpg"},
		// A select silently falls back to its first option when its value is not one
		// of them, so a path in the picker would analyse the wrong image.
		{"other path", Seed{Image: "/tmp/photo.png"}, "/tmp/photo.png"},
		{"live path", Seed{Image: "scans/street_dogs.jpg", Live: true}, "scans/street_dogs.jpg"},
	}
	for _, c := range cases {
		answers := AnalyzeDefaults(c.seed, entries)
		AnalyzeForm(&answers, entries)
		if got := answers.Image(); got != c.want {
			t.Errorf("%s: image = %q, want %q", c.name, got, c.want)
		}
	}
	if got := AnalyzeDefaults(Seed{Image: "photo.png"}, nil).Image(); got != "photo.png" {
		t.Errorf("without a gallery: image = %q", got)
	}
}

func TestDefaults(t *testing.T) {
	entries := testEntries(t)

	analyze := AnalyzeDefaults(Seed{}, entries)
	if !analyze.Demo || !slices.Equal(analyze.Features, run.Features) || analyze.Image() != "street_dogs.jpg" {
		t.Errorf("analyse defaults = %+v", analyze)
	}

	// The first two images have no features in common, so comparing them says nothing.
	compare := CompareDefaults(true, entries)
	if compare.LeftImage() != "invoice_1001.jpg" || compare.RightImage() != "invoice_1001_revised.jpg" {
		t.Errorf("compare defaults = %+v, want the two invoices", compare)
	}
	if one := CompareDefaults(true, entries[:1]); one.Validate() == nil {
		t.Error("one image must not default to a valid comparison")
	}

	// A receipt check needs a document, which the first image is not.
	if workflow := WorkflowDefaults(true, entries); workflow.Kind != "receipt" || workflow.Image() != "invoice_1001.jpg" {
		t.Errorf("workflow defaults = %+v, want a receipt check on an invoice", workflow)
	}

	// Editing one form's features must not change the list every form offers.
	analyze.Features[0] = "changed"
	if run.Features[0] != "classification" {
		t.Error("the defaults share run.Features")
	}
}

func TestDemoAndLiveReachEveryForm(t *testing.T) {
	for _, live := range []bool{false, true} {
		model := testModel(t, &stubExec{}, Seed{Live: live})
		if model.analyze.Demo == live || model.compare.Demo == live || model.workflow.Demo == live {
			t.Errorf("live=%v: analyse, compare and workflow demo = %v, %v, %v",
				live, model.analyze.Demo, model.compare.Demo, model.workflow.Demo)
		}
	}
}

func TestWorkflowPickerOffersUsableImages(t *testing.T) {
	entries := testEntries(t)
	want := map[string][]string{
		"receipt":        {"invoice_1001.jpg", "invoice_1001_revised.jpg"},
		"shelf":          {"street_dogs.jpg"},
		"inspection":     {"street_dogs.jpg", "departures_board.jpg"},
		"archive-search": {"invoice_1001.jpg,invoice_1001_revised.jpg", "invoice_1001.jpg", "invoice_1001_revised.jpg"},
	}
	for _, kind := range run.WorkflowKinds {
		var got []string
		for _, option := range workflowImages(kind, entries) {
			got = append(got, option.Value)
		}
		if !slices.Equal(got, want[kind]) {
			t.Errorf("%s offers %q, want %q", kind, got, want[kind])
		}
	}
}

func TestValidation(t *testing.T) {
	refused := map[string]interface{ Validate() error }{
		"analysis without an image": AnalyzeAnswers{Asset: "  "},
		"one-sided comparison":      CompareAnswers{Left: "a.png"},
		"workflow without an image": WorkflowAnswers{Kind: "receipt"},
		"search without a term":     WorkflowAnswers{Kind: "archive-search", Asset: "a.png", Query: " "},
		"unknown workflow":          WorkflowAnswers{Kind: "laundry", Asset: "a.png"},
	}
	for name, answers := range refused {
		if answers.Validate() == nil {
			t.Errorf("%s must be refused", name)
		}
	}
	accepted := map[string]interface{ Validate() error }{
		"picked image":      AnalyzeAnswers{Asset: "a.png"},
		"typed path":        AnalyzeAnswers{ImagePath: "/tmp/a.png"},
		"typed comparison":  CompareAnswers{LeftPath: "a.png", RightPath: "b.png"},
		"search with terms": WorkflowAnswers{Kind: "archive-search", Asset: "a.png", Query: "INV-1001"},
	}
	for name, answers := range accepted {
		if err := answers.Validate(); err != nil {
			t.Errorf("%s: %v", name, err)
		}
	}
}

func TestTypedPathBeatsThePicker(t *testing.T) {
	const want = "/tmp/path.png"
	for name, got := range map[string]string{
		"analyse":  AnalyzeAnswers{Asset: "a.png", ImagePath: " " + want + " "}.Image(),
		"workflow": WorkflowAnswers{Asset: "a.png", ImagePath: want}.Image(),
		"left":     CompareAnswers{Left: "a.png", LeftPath: want}.LeftImage(),
		"right":    CompareAnswers{Right: "a.png", RightPath: want}.RightImage(),
	} {
		if got != want {
			t.Errorf("%s image = %q, want the typed path", name, got)
		}
	}
}

func TestFormsWithoutAGalleryAskForAPath(t *testing.T) {
	model := New(Options{Exec: &stubExec{}, Binary: "oci-vision", Timeout: DefaultTimeout})
	for _, screen := range []Screen{ScreenAnalyze, ScreenCompare, ScreenWorkflow} {
		model.open(screen)
		view := stripANSI(model.View().Content)
		if strings.Contains(view, "Bundled image") || !strings.Contains(view, "path") {
			t.Errorf("%s form without a gallery:\n%s", screenTitles[screen], view)
		}
	}
}
