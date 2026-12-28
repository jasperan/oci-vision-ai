package tui

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	tea "charm.land/bubbletea/v2"
	"charm.land/huh/v2"
	"github.com/charmbracelet/x/ansi"

	"github.com/jasperan/oci-vision-ai/gotui/internal/gallery"
	"github.com/jasperan/oci-vision-ai/gotui/internal/run"
)

// These tests hand messages to the model. They do not run the commands forms return:
// a text input re-arms its cursor blink on every update, and each tick sleeps.

// stubExec records the call it was given and returns canned output.
type stubExec struct {
	raw     []byte
	err     error
	got     run.Invocation
	columns int
	ctx     context.Context
}

func (s *stubExec) Run(ctx context.Context, inv run.Invocation, columns int) ([]byte, error) {
	s.got, s.columns, s.ctx = inv, columns, ctx
	return s.raw, s.err
}

func testEntries(t *testing.T) []gallery.Entry {
	t.Helper()
	pavel := gallery.Credit{Author: "Pavel Špindler", URL: "https://example.org/photo",
		License: "CC BY 3.0", LicenseURL: "https://creativecommons.org/licenses/by/3.0/", Changes: "resized"}
	entry := func(id, title, description string, credit gallery.Credit, features ...string) gallery.Entry {
		return gallery.Entry{ID: id, Filename: id + ".jpg", Title: title, Description: description, Features: features, Credit: credit}
	}
	return []gallery.Entry{
		entry("waterhole", "Waterhole", "The elephant is called a camel.", pavel, "classification", "detection"),
		entry("waterhole_small", "Waterhole, 512 px", "The same photo, smaller.", pavel, "detection"),
		entry("departures_board", "Departures board", "A split-flap board.",
			gallery.Credit{Author: "Warren LeMay", License: "CC0", Changes: "cropped and resized"}, "text"),
		entry("restaurant_bill", "Restaurant bill", "Lunch.",
			gallery.Credit{Author: "Sakurakat", License: "CC0", Changes: "resized"}, "document"),
	}
}

func testModel(t *testing.T, exec Executor, seed Seed) *Model {
	t.Helper()
	model := New(Options{
		ProjectRoot: "/repo", Entries: testEntries(t), Exec: exec, Binary: "oci-vision", Timeout: 5 * time.Second, Seed: seed,
	})
	model.Update(tea.WindowSizeMsg{Width: 100, Height: 40})
	return model
}

// fixture reads real CLI output.
func fixture(t *testing.T, name string) []byte {
	t.Helper()
	data, err := os.ReadFile(filepath.Join("..", "report", "testdata", name))
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func contains(t *testing.T, text string, wants ...string) {
	t.Helper()
	for _, want := range wants {
		if !strings.Contains(text, want) {
			t.Errorf("missing %q in:\n%s", want, text)
		}
	}
}

// finish runs a submitted call to its result.
func finish(t *testing.T, model *Model, cmd tea.Cmd) {
	t.Helper()
	if model.stage != stageRunning || cmd == nil {
		t.Fatalf("nothing is running, stage = %v", model.stage)
	}
	model.Update(cmd())
	if model.stage != stageResult {
		t.Fatalf("stage = %v after the result", model.stage)
	}
}

func screen(model *Model) string { return stripANSI(model.View().Content) }

func press(model *Model, key tea.KeyPressMsg) tea.Cmd {
	_, cmd := model.Update(key)
	return cmd
}

var escape = tea.KeyPressMsg{Code: tea.KeyEscape}

func TestStartsOnTheMenu(t *testing.T) {
	model := testModel(t, &stubExec{}, Seed{})
	if model.screen != ScreenMenu {
		t.Fatalf("screen = %v, want the menu", model.screen)
	}
	contains(t, screen(model), "Analyse an image", "Check OCI credentials", "demo")
}

func TestSeededImageOpensTheAnalyseForm(t *testing.T) {
	model := testModel(t, &stubExec{}, Seed{Image: "departures_board.jpg"})
	if model.screen != ScreenAnalyze || model.analyze.Image() != "departures_board.jpg" {
		t.Fatalf("screen = %v, answers = %+v", model.screen, model.analyze)
	}
}

// Bubble Tea also delivers key releases, and acting on both would act twice.
func TestKeyReleasesDoNothing(t *testing.T) {
	model := testModel(t, &stubExec{}, Seed{})
	model.open(ScreenAnalyze)
	model.Update(tea.KeyReleaseMsg{Code: tea.KeyEscape})
	if model.screen != ScreenAnalyze || model.stage != stageForm {
		t.Fatalf("a release moved to screen %v, stage %v", model.screen, model.stage)
	}
}

func TestMenuOpensEveryForm(t *testing.T) {
	for action, want := range map[string]Screen{
		ActionAnalyze: ScreenAnalyze, ActionCompare: ScreenCompare, ActionWorkflow: ScreenWorkflow, ActionConfig: ScreenConfig,
	} {
		model := testModel(t, &stubExec{}, Seed{})
		model.menu = action
		model.submit()
		if model.screen != want || model.stage != stageForm {
			t.Errorf("%s: screen = %v, stage = %v", action, model.screen, model.stage)
		}

		// huh never leaves a form on esc, so without help the form is a dead end.
		press(model, escape)
		if model.screen != ScreenMenu || model.form.State != huh.StateNormal {
			t.Errorf("%s: esc left screen %v, form %v", action, model.screen, model.form.State)
		}
		contains(t, screen(model), "Analyse an image")
	}
}

func TestEscClearsAPickerSearchFirst(t *testing.T) {
	model := testModel(t, &stubExec{}, Seed{})
	model.open(ScreenAnalyze)
	press(model, tea.KeyPressMsg{Code: '/', Text: "/"})
	if !model.filtering() {
		t.Fatal("/ should search the picker")
	}
	press(model, escape)
	if model.screen != ScreenAnalyze || model.filtering() {
		t.Fatalf("esc in a search: screen = %v, filtering = %v", model.screen, model.filtering())
	}
	press(model, escape)
	if model.screen != ScreenMenu {
		t.Fatalf("the next esc should leave the form, screen = %v", model.screen)
	}
}

func TestQuitting(t *testing.T) {
	model := testModel(t, &stubExec{}, Seed{})
	if cmd := press(model, escape); cmd != nil {
		if _, quits := cmd().(tea.QuitMsg); quits {
			t.Error("esc on the menu must not quit")
		}
	}
	model.open(ScreenCompare)
	cmd := press(model, tea.KeyPressMsg{Code: 'c', Mod: tea.ModCtrl})
	if cmd == nil {
		t.Fatal("ctrl+c must quit from a form")
	}
	if _, quits := cmd().(tea.QuitMsg); !quits {
		t.Fatal("ctrl+c must quit from a form")
	}
}

func TestFormsRunTheirCommand(t *testing.T) {
	cases := []struct {
		screen Screen
		edit   func(*Model)
		want   string
	}{
		{ScreenAnalyze, func(m *Model) { m.analyze.Features = []string{"detection"} },
			"oci-vision analyze waterhole.jpg --features detection --demo --output-format json"},
		{ScreenAnalyze, func(m *Model) { m.analyze.ImagePath, m.analyze.Features = "/tmp/custom.png", nil },
			"oci-vision analyze /tmp/custom.png --demo --output-format json"},
		{ScreenCompare, func(*Model) {},
			"oci-vision compare waterhole.jpg waterhole_small.jpg --demo --output-format json"},
		{ScreenWorkflow, func(m *Model) { m.workflow.Kind, m.workflow.Query = "archive-search", "rice" },
			"oci-vision workflow archive-search restaurant_bill.jpg --query rice --demo --output-format json"},
		{ScreenWorkflow, func(m *Model) { m.workflow.DocumentType = "receipt" },
			"oci-vision workflow receipt restaurant_bill.jpg --demo --output-format json --document-type receipt"},
		{ScreenConfig, func(m *Model) { m.config.Profile = "TEAM" }, "oci-vision config --profile TEAM"},
		// Live mode reads files, and the bundled ones live in the checkout.
		{ScreenAnalyze, func(m *Model) { m.analyze.Features, m.analyze.Demo = nil, false },
			"oci-vision analyze /repo/src/oci_vision/gallery/images/waterhole.jpg --output-format json"},
	}
	for _, c := range cases {
		exec := &stubExec{raw: []byte("{}")}
		model := testModel(t, exec, Seed{})
		model.open(c.screen)
		c.edit(model)
		finish(t, model, model.submit())
		if got := exec.got.CommandLine(); got != c.want {
			t.Errorf("command = %q, want %q", got, c.want)
		}
	}
}

func TestMenuRunsShowcaseAndGallery(t *testing.T) {
	exec := &stubExec{raw: fixture(t, "showcase.json")}
	model := testModel(t, exec, Seed{})
	model.menu = ActionShowcase
	cmd := model.submit()
	contains(t, screen(model), "Running", "oci-vision showcase --demo")
	finish(t, model, cmd)
	contains(t, screen(model), "5 right, 3 wrong, 6 missed", "Elephant called Camel at 89.2% confidence")

	press(model, tea.KeyPressMsg{Code: 'q', Text: "q"})
	model.menu = ActionGallery
	if cmd := model.submit(); cmd != nil || model.stage != stageResult {
		t.Fatalf("the manifest is already loaded, stage = %v", model.stage)
	}
	contains(t, screen(model), "waterhole.jpg  classification, detection", "Photo: Pavel Špindler, CC BY 3.0, resized")

	// Without the manifest, the CLI still knows its images.
	press(model, tea.KeyPressMsg{Code: 'q', Text: "q"})
	model.opts.Entries = nil
	exec.raw, model.menu = []byte("waterhole.jpg  classification"), ActionGallery
	finish(t, model, model.submit())
	contains(t, screen(model), "waterhole.jpg  classification")
	if exec.columns != model.contentWidth() {
		t.Errorf("the CLI laid its text out for %d columns, want %d", exec.columns, model.contentWidth())
	}
}

func TestAnInvalidFormRunsNothing(t *testing.T) {
	exec := &stubExec{}
	model := testModel(t, exec, Seed{})
	model.open(ScreenAnalyze)
	model.analyze.Asset = ""
	model.submit()
	if model.stage != stageResult || exec.got.Argv != nil {
		t.Fatalf("stage = %v, ran %v", model.stage, exec.got.Argv)
	}
	contains(t, screen(model), "choose a bundled image or type a path")
}

func TestFailureShowsTheCauseAndTheCommand(t *testing.T) {
	model := testModel(t, &stubExec{err: errors.New("no recorded response for missing.png")}, Seed{Image: "missing.png"})
	finish(t, model, model.submit())
	contains(t, screen(model), "no recorded response for missing.png", "$ oci-vision analyze missing.png", "change and rerun")
}

func TestEscStopsARunningCall(t *testing.T) {
	exec := &stubExec{raw: fixture(t, "analysis_waterhole.json")}
	model := testModel(t, exec, Seed{Image: "waterhole.jpg"})
	cmd := model.submit()
	press(model, escape)
	if model.stage != stageForm || model.screen != ScreenAnalyze {
		t.Fatalf("esc: stage = %v, screen = %v", model.stage, model.screen)
	}

	late := cmd()
	if exec.ctx.Err() == nil {
		t.Error("the abandoned call was not cancelled")
	}
	model.Update(late)
	if model.stage != stageForm {
		t.Error("an abandoned result took over the form")
	}

	next := model.submit()
	model.Update(late)
	if model.stage != stageRunning {
		t.Error("an abandoned result was taken for the next one")
	}
	finish(t, model, next)
}

func TestResultKeys(t *testing.T) {
	model := testModel(t, &stubExec{raw: fixture(t, "analysis_waterhole.json")}, Seed{Image: "waterhole.jpg"})
	model.Update(tea.WindowSizeMsg{Width: 100, Height: 16})
	finish(t, model, model.submit())
	if !model.viewport.AtTop() || strings.Contains(screen(model), "Wildlife") {
		t.Fatal("a new result should start at the top, with the labels below the fold")
	}

	press(model, tea.KeyPressMsg{Code: tea.KeyDown})
	if model.viewport.YOffset() != 1 {
		t.Errorf("down moved to line %d", model.viewport.YOffset())
	}
	press(model, tea.KeyPressMsg{Code: 'g', ShiftedCode: 'G', Text: "G", Mod: tea.ModShift})
	if !model.viewport.AtBottom() {
		t.Error("G should reach the end")
	}
	contains(t, screen(model), "100%")
	press(model, tea.KeyPressMsg{Code: 'g', Text: "g"})
	if !model.viewport.AtTop() {
		t.Error("g should return to the top")
	}

	press(model, tea.KeyPressMsg{Code: 'r', Text: "r"})
	if model.stage != stageForm || model.screen != ScreenAnalyze || model.analyze.Image() != "waterhole.jpg" {
		t.Errorf("r: stage = %v, screen = %v, answers = %+v", model.stage, model.screen, model.analyze)
	}
	finish(t, model, model.submit())
	press(model, tea.KeyPressMsg{Code: 'q', Text: "q"})
	if model.stage != stageForm || model.screen != ScreenMenu {
		t.Errorf("q: stage = %v, screen = %v", model.stage, model.screen)
	}
}

// Every frame must fit its terminal, whatever is on screen and however it got there.
func TestFramesFitTheTerminal(t *testing.T) {
	check := func(name string, model *Model) {
		t.Helper()
		for _, size := range []tea.WindowSizeMsg{{Width: 160, Height: 50}, {Width: 80, Height: 24}, {Width: 44, Height: 12}, {Width: 24, Height: 8}} {
			model.Update(size)
			lines := strings.Split(model.View().Content, "\n")
			if len(lines) > size.Height {
				t.Errorf("%s at %dx%d is %d lines tall", name, size.Width, size.Height, len(lines))
			}
			for _, line := range lines {
				if width := ansi.StringWidth(line); width > size.Width {
					t.Errorf("%s at %dx%d is %d wide: %q", name, size.Width, size.Height, width, stripANSI(line))
				}
			}
		}
		for _, size := range []tea.WindowSizeMsg{{Width: 5, Height: 3}, {Width: 1, Height: 1}, {}} {
			model.Update(size)
			_ = model.View() // Must not panic.
		}
	}

	model := testModel(t, &stubExec{}, Seed{})
	for _, s := range []Screen{ScreenMenu, ScreenAnalyze, ScreenCompare, ScreenWorkflow, ScreenConfig} {
		model.open(s)
		check("form "+screenTitles[s], model)
	}
	for file, req := range reports {
		model.show(resultMsg{request: req, raw: fixture(t, file)})
		check(file, model)
	}
	model.show(resultMsg{err: errors.New(strings.Repeat("a long explanation ", 20))})
	check("failure", model)
}

func TestResizeLaysTheResultOutAgain(t *testing.T) {
	model := testModel(t, &stubExec{raw: fixture(t, "analysis_waterhole.json")}, Seed{Image: "waterhole.jpg"})
	finish(t, model, model.submit())
	contains(t, model.viewport.GetContent(), "━━━━")
	model.Update(tea.WindowSizeMsg{Width: 36, Height: 40})
	narrow := model.viewport.GetContent()
	if strings.Contains(narrow, "━") {
		t.Error("the report kept its wide layout")
	}
	contains(t, narrow, "Camel", "89.2%")
}
