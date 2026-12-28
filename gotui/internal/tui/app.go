// Package tui is the terminal UI. It runs the oci-vision CLI and draws the JSON it
// returns, so its numbers are the CLI's numbers.
package tui

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"charm.land/bubbles/v2/viewport"
	tea "charm.land/bubbletea/v2"
	"charm.land/huh/v2"
	"charm.land/lipgloss/v2"
	"github.com/charmbracelet/x/ansi"

	"github.com/jasperan/oci-vision-ai/gotui/internal/gallery"
	"github.com/jasperan/oci-vision-ai/gotui/internal/huhstyle"
	"github.com/jasperan/oci-vision-ai/gotui/internal/run"
)

// Screen identifies the active form.
type Screen int

// Screens.
const (
	ScreenMenu Screen = iota
	ScreenAnalyze
	ScreenCompare
	ScreenWorkflow
	ScreenConfig
)

var screenTitles = map[Screen]string{
	ScreenAnalyze:  "Analyse",
	ScreenCompare:  "Compare",
	ScreenWorkflow: "Workflow",
	ScreenConfig:   "Credentials",
}

// stage is what fills the frame. Results are a stage of their own, so scrolling keys
// never compete with a form's.
type stage int

const (
	stageForm stage = iota
	stageRunning
	stageResult
)

// Options configure the UI.
type Options struct {
	ProjectRoot string
	Entries     []gallery.Entry
	Exec        Executor
	Binary      string
	Timeout     time.Duration
	Seed        Seed
}

// resultMsg carries a finished CLI call back to the update loop. It holds the raw
// output, so a resize can lay it out again.
type resultMsg struct {
	request
	id  int
	raw []byte
	err error
}

// Model is the root Bubble Tea model.
type Model struct {
	opts          Options
	width, height int

	stage  stage
	screen Screen
	form   *huh.Form

	menu     string
	analyze  AnalyzeAnswers
	compare  CompareAnswers
	workflow WorkflowAnswers
	config   ConfigAnswers

	// runID and cancel belong to the call in flight. A result with another id was
	// abandoned.
	runID  int
	cancel context.CancelFunc
	active request

	result   resultMsg
	viewport viewport.Model
}

// New builds the model. A seeded image opens the analyse form, otherwise the menu.
func New(opts Options) *Model {
	demo := !opts.Seed.Live
	m := &Model{
		opts:     opts,
		width:    100,
		height:   30,
		analyze:  AnalyzeDefaults(opts.Seed, opts.Entries),
		compare:  CompareDefaults(demo, opts.Entries),
		workflow: WorkflowDefaults(demo, opts.Entries),
		viewport: viewport.New(),
		cancel:   func() {},
	}
	m.workflow.DocumentType = opts.Seed.DocumentType
	if strings.TrimSpace(opts.Seed.Image) != "" {
		m.screen = ScreenAnalyze
	}
	m.open(m.screen)
	return m
}

// Init implements tea.Model.
func (m *Model) Init() tea.Cmd { return m.form.Init() }

// open shows a form, keeping the answers it last had.
func (m *Model) open(screen Screen) tea.Cmd {
	m.stage, m.screen = stageForm, screen
	switch screen {
	case ScreenAnalyze:
		m.form = AnalyzeForm(&m.analyze, m.opts.Entries)
	case ScreenCompare:
		m.form = CompareForm(&m.compare, m.opts.Entries)
	case ScreenWorkflow:
		m.form = WorkflowForm(&m.workflow, m.opts.Entries)
	case ScreenConfig:
		m.form = ConfigForm(&m.config)
	default:
		m.menu = ""
		m.form = MenuForm(&m.menu, len(m.opts.Entries) > 0)
	}
	m.resize()
	return m.form.Init()
}

// margin is the space left and right of everything.
const margin = 2

func (m *Model) contentWidth() int { return max(m.width-2*margin, minWidth) }

// contentHeight leaves room for the header, the footer and a blank line by each.
func (m *Model) contentHeight() int { return max(m.height-4, 3) }

func (m *Model) resize() {
	// A huh form has no width until it is given one, and then draws blank lines.
	m.form = m.form.WithWidth(m.contentWidth()).WithHeight(m.contentHeight())
	m.viewport.SetWidth(m.contentWidth())
	m.viewport.SetHeight(m.contentHeight())
}

// submit runs the CLI call the current form describes.
func (m *Model) submit() tea.Cmd {
	var req request
	var err error
	binary := m.opts.Binary
	switch m.screen {
	case ScreenAnalyze:
		a := m.analyze
		image := m.locate(a.Image(), a.Demo)
		req = request{kind: kindAnalysis, images: []string{a.Image()}, demo: a.Demo}
		req.inv, err = run.Analyze(binary, image, a.Features, strings.TrimSpace(a.ModelID), a.Demo), a.Validate()
		req.inv = req.inv.WithDocumentType(a.DocumentType)
	case ScreenCompare:
		a := m.compare
		req = request{kind: kindComparison, images: []string{a.LeftImage(), a.RightImage()}, demo: a.Demo}
		req.inv = run.Compare(binary, m.locate(a.LeftImage(), a.Demo), m.locate(a.RightImage(), a.Demo), a.Features, a.Demo)
		err = a.Validate()
	case ScreenWorkflow:
		a := m.workflow
		if err = a.Validate(); err == nil {
			req = request{kind: a.Kind, images: run.SplitList(a.Image()), demo: a.Demo}
			req.inv, err = run.Workflow(binary, a.Kind, m.locate(a.Image(), a.Demo), strings.TrimSpace(a.Query), a.Demo)
			if a.Kind == "receipt" {
				req.inv = req.inv.WithDocumentType(strings.TrimSpace(a.DocumentType))
			}
		}
	case ScreenConfig:
		req = request{kind: kindConfig, inv: run.Config(binary, false, strings.TrimSpace(m.config.Profile))}
	default:
		return m.choose()
	}
	if err != nil {
		m.show(resultMsg{err: err})
		return nil
	}
	return m.start(req)
}

// choose follows the menu.
func (m *Model) choose() tea.Cmd {
	switch m.menu {
	case ActionAnalyze:
		return m.open(ScreenAnalyze)
	case ActionCompare:
		return m.open(ScreenCompare)
	case ActionWorkflow:
		return m.open(ScreenWorkflow)
	case ActionConfig:
		return m.open(ScreenConfig)
	case ActionShowcase:
		return m.start(request{kind: kindShowcase, inv: run.Showcase(m.opts.Binary, true), demo: true})
	case ActionGallery:
		if len(m.opts.Entries) > 0 {
			m.show(resultMsg{request: request{kind: kindManifest, demo: true}})
			return nil
		}
		return m.start(request{kind: kindGallery, inv: run.Gallery(m.opts.Binary), demo: true})
	}
	return tea.Quit
}

// locate turns bundled file names into paths for live mode, which reads real files.
func (m *Model) locate(images string, demo bool) string {
	if demo {
		return images
	}
	names := strings.Split(images, ",")
	for i, name := range names {
		if _, err := os.Stat(name); err == nil {
			continue
		}
		for _, entry := range m.opts.Entries {
			if entry.Filename == name {
				names[i] = filepath.Join(m.opts.ProjectRoot, filepath.Dir(gallery.ManifestRelPath), "images", name)
			}
		}
	}
	return strings.Join(names, ",")
}

// start runs a request in the background.
func (m *Model) start(req request) tea.Cmd {
	ctx, cancel := context.WithTimeout(context.Background(), m.opts.Timeout)
	m.runID++
	m.stage, m.active, m.cancel = stageRunning, req, cancel

	id, exec, columns := m.runID, m.opts.Exec, 0
	if req.passthrough() {
		columns = m.contentWidth()
	}
	return func() tea.Msg {
		defer cancel()
		raw, err := exec.Run(ctx, req.inv, columns)
		return resultMsg{request: req, id: id, raw: raw, err: err}
	}
}

// show puts a finished call on screen.
func (m *Model) show(msg resultMsg) {
	m.stage, m.result = stageResult, msg
	m.layout()
	m.viewport.GotoTop()
}

func (m *Model) layout() {
	p := page{width: m.contentWidth()}
	body, err := "", m.result.err
	if err == nil {
		body, err = p.render(m.result.request, m.result.raw, m.opts.Entries)
	}
	if err != nil {
		body = p.problem(err, m.result.inv)
	}
	m.viewport.SetContent(body)
}

// problem shows a failure, then the command that reproduces it.
func (p page) problem(err error, inv run.Invocation) string {
	text := []string{paint(p.ink(huhstyle.Wrong), ansi.Wrap(err.Error(), p.inner(), ""))}
	if len(inv.Argv) > 0 {
		text = append(text, "", paint(p.muted(), ansi.Wrap("$ "+inv.CommandLine(), p.inner(), "")))
	}
	return p.section("That did not work", "", strings.Join(text, "\n"))
}

// Update implements tea.Model.
func (m *Model) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	switch msg := msg.(type) {
	case tea.WindowSizeMsg:
		m.width, m.height = msg.Width, msg.Height
		m.resize()
		if m.stage == stageResult {
			m.layout()
		}
		return m, nil

	case resultMsg:
		if m.stage == stageRunning && msg.id == m.runID {
			m.show(msg)
		}
		return m, nil

	case tea.KeyPressMsg:
		switch {
		case msg.String() == "ctrl+c":
			m.cancel()
			return m, tea.Quit
		case m.stage == stageResult:
			return m, m.resultKey(msg)
		case msg.String() == "esc" && m.stage == stageRunning:
			m.cancel()
			return m, m.open(m.screen)
		case msg.String() == "esc" && m.screen != ScreenMenu && !m.filtering():
			// huh forms have no key that leaves them.
			return m, m.open(ScreenMenu)
		}
	}

	if m.stage != stageForm {
		return m, nil
	}
	updated, cmd := m.form.Update(msg)
	m.form = updated.(*huh.Form)
	if m.form.State == huh.StateCompleted {
		return m, m.submit()
	}
	return m, cmd
}

// filtering reports whether the focused picker is being searched, where esc clears
// the search instead of leaving the form.
func (m *Model) filtering() bool {
	field, ok := m.form.GetFocusedField().(interface{ GetFiltering() bool })
	return ok && field.GetFiltering()
}

// resultKey handles keys on the result stage.
func (m *Model) resultKey(msg tea.KeyPressMsg) tea.Cmd {
	switch msg.String() {
	case "q", "esc":
		return m.open(ScreenMenu)
	case "r":
		return m.open(m.screen)
	case "g", "home":
		m.viewport.GotoTop()
	case "G", "end":
		m.viewport.GotoBottom()
	default:
		var cmd tea.Cmd
		m.viewport, cmd = m.viewport.Update(msg)
		return cmd
	}
	return nil
}

// View implements tea.Model.
func (m *Model) View() tea.View {
	var body string
	switch m.stage {
	case stageRunning:
		p := page{width: m.contentWidth()}
		body = p.section("Running", "", paint(p.muted(), ansi.Wrap("$ "+m.active.inv.CommandLine(), p.inner(), "")))
	case stageResult:
		body = m.viewport.View()
	default:
		body = m.form.View()
	}

	frame := lipgloss.NewStyle().Padding(0, margin).
		Render(m.header() + "\n\n" + lipgloss.NewStyle().Height(m.contentHeight()).Render(body) + "\n\n" + m.footer())
	view := tea.NewView(frame)
	view.AltScreen = true
	view.WindowTitle = "oci-vision"
	view.BackgroundColor = huhstyle.Background
	view.ForegroundColor = huhstyle.Text
	return view
}

func (m *Model) header() string {
	mode := "live, calls OCI"
	if m.demo() {
		mode = "demo"
	}
	return m.spread(page{width: m.contentWidth()}.heading("oci-vision", screenTitles[m.screen]), mode)
}

// demo reports whether what is on screen runs without OCI.
func (m *Model) demo() bool {
	switch m.screen {
	case ScreenAnalyze:
		return m.analyze.Demo
	case ScreenCompare:
		return m.compare.Demo
	case ScreenWorkflow:
		return m.workflow.Demo
	case ScreenConfig:
		return false
	}
	return m.stage != stageForm || !m.opts.Seed.Live
}

func (m *Model) footer() string {
	keys := func(pairs ...string) string {
		p := page{}
		out := make([]string, 0, len(pairs)/2)
		for i := 0; i < len(pairs); i += 2 {
			out = append(out, pairs[i]+" "+paint(p.muted(), pairs[i+1]))
		}
		return strings.Join(out, "   ")
	}
	switch {
	case m.stage == stageRunning:
		return m.spread(keys("esc", "stop", "ctrl+c", "quit"), "")
	case m.stage == stageForm && m.screen == ScreenMenu:
		return m.spread(keys("↑↓", "move", "enter", "select", "ctrl+c", "quit"), "")
	case m.stage == stageForm:
		return m.spread(keys("enter", "next", "shift+tab", "previous", "esc", "menu", "ctrl+c", "quit"), "")
	}

	position := ""
	if !m.viewport.AtTop() || !m.viewport.AtBottom() {
		position = fmt.Sprintf("%.0f%%", m.viewport.ScrollPercent()*100)
	}
	pairs := []string{"q", "menu", "↑↓", "scroll", "g G", "top, bottom"}
	if m.screen != ScreenMenu {
		pairs = append([]string{"r", "change and rerun"}, pairs...)
	}
	return m.spread(keys(pairs...), position)
}

// spread puts text at both ends of a line, dropping the right one if they collide.
func (m *Model) spread(left, right string) string {
	gap := m.contentWidth() - ansi.StringWidth(left) - ansi.StringWidth(right)
	if right == "" || gap < 1 {
		return ansi.Truncate(left, m.contentWidth(), "…")
	}
	return left + strings.Repeat(" ", gap) + paint(page{}.muted(), right)
}
