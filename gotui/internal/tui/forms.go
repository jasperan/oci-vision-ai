package tui

import (
	"errors"
	"slices"
	"strings"

	"charm.land/huh/v2"

	"github.com/jasperan/oci-vision-ai/gotui/internal/gallery"
	"github.com/jasperan/oci-vision-ai/gotui/internal/huhstyle"
	"github.com/jasperan/oci-vision-ai/gotui/internal/run"
)

// Menu destinations.
const (
	ActionAnalyze  = "analyze"
	ActionCompare  = "compare"
	ActionWorkflow = "workflow"
	ActionShowcase = "showcase"
	ActionGallery  = "gallery"
	ActionConfig   = "config"
	ActionQuit     = "quit"
)

// MenuForm builds the main menu.
func MenuForm(choice *string, havePicker bool) *huh.Form {
	description := "Demo mode replays bundled responses and needs no OCI account."
	if !havePicker {
		description += " The bundled images were not found from here, so forms ask for a path or a name."
	}
	return themed(huh.NewSelect[string]().
		Title("What would you like to do?").
		Description(description).
		Options(
			huh.NewOption("Analyse an image", ActionAnalyze),
			huh.NewOption("Compare two images", ActionCompare),
			huh.NewOption("Run a workflow", ActionWorkflow),
			huh.NewOption("Score and summarise the bundled images", ActionShowcase),
			huh.NewOption("List the bundled images", ActionGallery),
			huh.NewOption("Check OCI credentials", ActionConfig),
			huh.NewOption("Quit", ActionQuit),
		).
		Value(choice))
}

// ImageOptions builds the image picker. The value is the file name, which demo mode
// resolves to the bundled image.
func ImageOptions(entries []gallery.Entry) []huh.Option[string] {
	width := 0
	for _, entry := range entries {
		width = max(width, len(entry.Filename))
	}
	options := make([]huh.Option[string], len(entries))
	for i, entry := range entries {
		label := entry.Filename + strings.Repeat(" ", width-len(entry.Filename)) + "  " + entry.Title
		options[i] = huh.NewOption(strings.TrimRight(label, " "), entry.Filename)
	}
	return options
}

func picker(title string, entries []gallery.Entry, value *string) *huh.Select[string] {
	return huh.NewSelect[string]().Title(title).Options(ImageOptions(entries)...).Value(value)
}

func input(title, description string, value *string) huh.Field {
	return huh.NewInput().Title(title).Description(description).Value(value)
}

// pathField overrides the picker, or replaces it when there is none.
func pathField(title string, havePicker bool, value *string) huh.Field {
	if havePicker {
		return input("Or "+title, "Leave empty to use the image above.", value)
	}
	return input(strings.ToUpper(title[:1])+title[1:], "A file, or the name of a bundled image in demo mode.", value)
}

func featuresField(value *[]string) huh.Field {
	return huh.NewMultiSelect[string]().
		Title("Features").
		Description("Space toggles one. None selected means all of them.").
		Options(huh.NewOptions(run.Features...)...).
		Height(len(run.Features) + 2).
		Value(value)
}

func modeField(demo *bool) huh.Field {
	return huh.NewConfirm().
		Title("Where should results come from?").
		Affirmative("Demo, bundled responses").
		Negative("Live, calls OCI").
		Value(demo)
}

// chosen prefers a typed path over the picker.
func chosen(path, asset string) string {
	if trimmed := strings.TrimSpace(path); trimmed != "" {
		return trimmed
	}
	return strings.TrimSpace(asset)
}

var errNoImage = errors.New("choose a bundled image or type a path")

// AnalyzeAnswers are the analyse form's values.
type AnalyzeAnswers struct {
	Asset        string // Picked file name.
	ImagePath    string // Typed path, which wins over Asset.
	Features     []string
	Demo         bool
	ModelID      string
	DocumentType string // From the flag; the form does not ask.
}

// Image is the image to send to the CLI.
func (a AnalyzeAnswers) Image() string { return chosen(a.ImagePath, a.Asset) }

// Validate reports whether the form can be run.
func (a AnalyzeAnswers) Validate() error {
	if a.Image() == "" {
		return errNoImage
	}
	return run.ValidateFeatureNames(a.Features)
}

// Seed pre-fills the forms from flags.
type Seed struct {
	Image        string
	Features     []string
	Live         bool
	ModelID      string
	DocumentType string
}

// AnalyzeDefaults seeds the analyse form. An image outside the gallery goes into the
// path field: a select drops a value that is not among its options.
func AnalyzeDefaults(seed Seed, entries []gallery.Entry) AnalyzeAnswers {
	answers := AnalyzeAnswers{Features: seed.Features, Demo: !seed.Live, ModelID: seed.ModelID, DocumentType: seed.DocumentType}
	if len(answers.Features) == 0 {
		answers.Features = slices.Clone(run.Features)
	}
	if entry, ok := gallery.Find(entries, seed.Image); ok && !seed.Live {
		answers.Asset = entry.Filename
	} else {
		answers.ImagePath = strings.TrimSpace(seed.Image)
		if len(entries) > 0 {
			answers.Asset = entries[0].Filename
		}
	}
	return answers
}

// AnalyzeForm builds the analyse form.
func AnalyzeForm(answers *AnalyzeAnswers, entries []gallery.Entry) *huh.Form {
	var fields []huh.Field
	if len(entries) > 0 {
		fields = append(fields, picker("Bundled image", entries, &answers.Asset))
	}
	return themed(append(fields,
		pathField("image path", len(entries) > 0, &answers.ImagePath),
		featuresField(&answers.Features),
		input("Custom model OCID", "Optional. Used by classification and detection.", &answers.ModelID),
		modeField(&answers.Demo),
	)...)
}

// CompareAnswers are the compare form's values.
type CompareAnswers struct {
	Left      string
	Right     string
	LeftPath  string
	RightPath string
	Features  []string
	Demo      bool
}

// LeftImage and RightImage are the images to send to the CLI.
func (a CompareAnswers) LeftImage() string  { return chosen(a.LeftPath, a.Left) }
func (a CompareAnswers) RightImage() string { return chosen(a.RightPath, a.Right) }

// Validate reports whether the form can be run.
func (a CompareAnswers) Validate() error {
	if a.LeftImage() == "" || a.RightImage() == "" {
		return errors.New("compare needs a left and a right image")
	}
	return run.ValidateFeatureNames(a.Features)
}

// CompareDefaults starts from the first two images with the same features, since
// images with nothing in common have nothing to compare.
func CompareDefaults(demo bool, entries []gallery.Entry) CompareAnswers {
	answers := CompareAnswers{Demo: demo}
	for i, left := range entries {
		for _, right := range entries[i+1:] {
			if slices.Equal(left.Features, right.Features) {
				answers.Left, answers.Right = left.Filename, right.Filename
				return answers
			}
		}
	}
	return answers
}

// CompareForm builds the compare form.
func CompareForm(answers *CompareAnswers, entries []gallery.Entry) *huh.Form {
	havePicker := len(entries) > 0
	var fields []huh.Field
	if havePicker {
		fields = append(fields, picker("Left image", entries, &answers.Left))
	}
	fields = append(fields, pathField("left path", havePicker, &answers.LeftPath))
	if havePicker {
		fields = append(fields, picker("Right image", entries, &answers.Right))
	}
	return themed(append(fields,
		pathField("right path", havePicker, &answers.RightPath),
		featuresField(&answers.Features),
		modeField(&answers.Demo),
	)...)
}

// WorkflowAnswers are the workflow form's values.
type WorkflowAnswers struct {
	Kind         string
	Asset        string // Picked file name, or several separated by commas.
	ImagePath    string
	Query        string
	DocumentType string // Used by receipt.
	Demo         bool
}

// Image is the image, or the comma-separated images, to send to the CLI.
func (a WorkflowAnswers) Image() string { return chosen(a.ImagePath, a.Asset) }

// Validate reports whether the form can be run.
func (a WorkflowAnswers) Validate() error {
	if a.Image() == "" {
		return errNoImage
	}
	_, err := run.Workflow("", a.Kind, a.Image(), a.Query, a.Demo)
	return err
}

// workflowFeatures are the results each workflow reads.
var workflowFeatures = map[string][]string{
	"receipt":        {"document"},
	"shelf":          {"detection"},
	"inspection":     {"classification", "detection", "text"},
	"archive-search": {"document"},
}

// workflowImages offers only the bundled images a workflow can use. A search starts
// with all of them at once.
func workflowImages(kind string, entries []gallery.Entry) []huh.Option[string] {
	var usable []gallery.Entry
	var names []string
	for _, entry := range entries {
		if entry.Has(workflowFeatures[kind]...) {
			usable = append(usable, entry)
			names = append(names, entry.Filename)
		}
	}
	options := ImageOptions(usable)
	if kind == "archive-search" && len(names) > 1 {
		all := huh.NewOption("All bundled documents", strings.Join(names, ","))
		options = append([]huh.Option[string]{all}, options...)
	}
	return options
}

// WorkflowDefaults starts with the first workflow and an image it can use.
func WorkflowDefaults(demo bool, entries []gallery.Entry) WorkflowAnswers {
	answers := WorkflowAnswers{Kind: run.WorkflowKinds[0], Demo: demo}
	if options := workflowImages(answers.Kind, entries); len(options) > 0 {
		answers.Asset = options[0].Value
	}
	return answers
}

// WorkflowForm builds the workflow form.
func WorkflowForm(answers *WorkflowAnswers, entries []gallery.Entry) *huh.Form {
	fields := []huh.Field{
		huh.NewSelect[string]().
			Title("Workflow").
			Options(
				huh.NewOption("Receipt: read an invoice and check its arithmetic", "receipt"),
				huh.NewOption("Shelf: count objects and flag doubtful ones", "shelf"),
				huh.NewOption("Inspection: labels, objects and text together", "inspection"),
				huh.NewOption("Archive search: find a term across documents", "archive-search"),
			).
			Value(&answers.Kind),
	}

	havePicker, most := false, 0
	for _, kind := range run.WorkflowKinds {
		most = max(most, len(workflowImages(kind, entries)))
	}
	if options := workflowImages(answers.Kind, entries); len(options) > 0 {
		havePicker = true
		fields = append(fields, huh.NewSelect[string]().
			Title("Bundled image").
			Options(options...).
			OptionsFunc(func() []huh.Option[string] { return workflowImages(answers.Kind, entries) }, &answers.Kind).
			Height(most+1).
			Value(&answers.Asset))
	}

	return themed(append(fields,
		pathField("image path", havePicker, &answers.ImagePath),
		input("Search term", "Archive search only, for example INV-1001.", &answers.Query),
		input("Document type", "Receipt only: invoice, receipt and others. Empty means invoice.", &answers.DocumentType),
		modeField(&answers.Demo),
	)...)
}

// ConfigAnswers are the credential check's values.
type ConfigAnswers struct{ Profile string }

// ConfigForm builds the credential check form.
func ConfigForm(answers *ConfigAnswers) *huh.Form {
	return themed(input("OCI profile", "Checks ~/.oci/config. Leave empty for the default profile.", &answers.Profile))
}

func themed(fields ...huh.Field) *huh.Form {
	return huh.NewForm(huh.NewGroup(fields...)).
		WithTheme(huh.ThemeFunc(huhstyle.Theme)).
		WithShowHelp(false)
}
