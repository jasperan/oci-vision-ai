package tui

import (
	"cmp"
	"fmt"
	"image/color"
	"path"
	"slices"
	"strconv"
	"strings"
	"unicode"

	"charm.land/lipgloss/v2"
	"github.com/charmbracelet/x/ansi"

	"github.com/jasperan/oci-vision-ai/gotui/internal/gallery"
	"github.com/jasperan/oci-vision-ai/gotui/internal/huhstyle"
	"github.com/jasperan/oci-vision-ai/gotui/internal/report"
	"github.com/jasperan/oci-vision-ai/gotui/internal/run"
)

// Result kinds besides the workflow names in run.WorkflowKinds.
const (
	kindAnalysis   = "analysis"
	kindComparison = "comparison"
	kindShowcase   = "showcase"
	kindGallery    = "gallery"  // The CLI's own list.
	kindManifest   = "manifest" // The same list, drawn from the manifest without a call.
	kindConfig     = "config"
)

// request is one CLI call and what its output will be.
type request struct {
	inv  run.Invocation
	kind string
	// images are the ones asked for. Workflow output does not name its image.
	images []string
	demo   bool
}

// passthrough reports whether the CLI prints this kind for people, not as JSON.
func (r request) passthrough() bool { return r.kind == kindGallery || r.kind == kindConfig }

// source says where the numbers came from. Every bundled image has a recorded OCI
// response. Nothing is claimed for an image that is not in the gallery.
func (r request) source(entries []gallery.Entry) string {
	if !r.demo {
		return "live"
	}
	for _, image := range r.images {
		if _, ok := gallery.Find(entries, image); !ok {
			return "demo data"
		}
	}
	return recorded
}

const recorded = "recorded OCI response"

// render turns finished CLI output into text for the page.
func (p page) render(req request, raw []byte, entries []gallery.Entry) (string, error) {
	if req.passthrough() {
		return strings.Trim(stripANSI(string(raw)), "\n"), nil
	}
	if req.kind == kindManifest {
		return p.gallery(entries), nil
	}
	data, err := extractJSON(raw)
	if err != nil {
		return "", err
	}

	source := req.source(entries)
	title := strings.Join(req.images, ", ")
	var sections []string

	switch req.kind {
	case kindAnalysis:
		analysis, err := report.Decode[report.Analysis](data)
		if err != nil {
			return "", err
		}
		if !req.demo {
			source = fmt.Sprintf("live, %.2f s", analysis.ElapsedSeconds)
		}
		sections = p.analysis(analysis)

	case kindComparison:
		comparison, err := report.Decode[report.Comparison](data)
		if err != nil {
			return "", err
		}
		title = strings.Join(req.images, " and ")
		sections = p.comparison(comparison)

	case kindShowcase:
		showcase, err := report.Decode[report.Showcase](data)
		if err != nil {
			return "", err
		}
		return strings.Join(p.showcase(showcase), "\n\n"), nil

	default:
		if sections, err = p.workflow(req.kind, data); err != nil {
			return "", err
		}
	}
	heading := p.heading(title, source)
	if ansi.StringWidth(title)+2+ansi.StringWidth(source) > p.width {
		// Where the numbers came from must not be what gets cut.
		heading = p.heading(title, "") + "\n" + paint(p.muted(), ansi.Truncate(source, p.width, "…"))
	}
	return heading + "\n\n" + strings.Join(sections, "\n\n"), nil
}

// gallery lists the bundled images. The author and the license link to their pages in
// terminals that support it.
func (p page) gallery(entries []gallery.Entry) string {
	link := func(text, url string) string {
		style := lipgloss.NewStyle().Foreground(huhstyle.Muted)
		if url != "" {
			style = style.Hyperlink(url)
		}
		return style.Render(text)
	}
	comma := paint(p.muted(), ", ")
	out := make([]string, len(entries))
	for i, entry := range entries {
		credit := paint(p.muted(), "Photo: ") + link(entry.Credit.Author, entry.Credit.URL) + comma +
			link(entry.Credit.License, entry.Credit.LicenseURL) + comma + paint(p.muted(), entry.Credit.Changes)
		out[i] = p.section(entry.Filename, strings.Join(entry.Features, ", "), p.lines([]string{entry.Description, credit}))
	}
	return strings.Join(out, "\n\n")
}

func (p page) analysis(a report.Analysis) []string {
	var out []string
	if len(a.Errors) > 0 {
		out = append(out, p.section("OCI reported errors", "", paint(p.ink(huhstyle.Wrong), p.lines(a.Errors))))
	}
	out = append(out, p.notices(a.Notices)...)
	if len(a.Insights) > 0 {
		out = append(out, p.section("Summary", "", p.lines(a.Insights)))
	}
	if a.Detection != nil {
		out = append(out, p.objects(a.Detection))
	}
	if a.Faces != nil {
		out = append(out, p.faces(a.Faces))
	}
	if a.Document != nil {
		out = append(out, p.document(a.Document)...)
	}
	if a.Text != nil {
		rows := make([][]cell, len(a.Text.Lines))
		for i, line := range a.Text.Lines {
			rows[i] = []cell{p.swatch(huhstyle.TextLine), {text: percent(line.Confidence), paint: p.muted(), right: true}, {text: line.Text}}
		}
		out = append(out, p.section("Text", count(len(rows), "line"), p.table(rows)))
	}
	if a.Classification != nil {
		rows := make([][]cell, len(a.Classification.Labels))
		for i, label := range a.Classification.Labels {
			rows[i] = []cell{{text: label.Name}, {text: percent(label.Confidence), right: true}, p.bar(label.Confidence, huhstyle.Muted)}
		}
		out = append(out, p.section("Labels", counted(len(rows), a.Classification.ModelVersion), p.table(rows)))
	}
	return out
}

// notices are what the CLI says about a run, such as results cut off at a limit.
func (p page) notices(notices []string) []string {
	if len(notices) == 0 {
		return nil
	}
	return []string{p.section("Notice", "", p.lines(notices))}
}

// counted is a section note such as "11, model 1.3.557".
func counted(n int, model string) string {
	if model == "" {
		return strconv.Itoa(n)
	}
	return strconv.Itoa(n) + ", model " + model
}

func (p page) objects(detection *report.Detection) string {
	colors := classColors{}
	for _, object := range detection.Objects {
		colors.add(object.Name)
	}
	objects := slices.Clone(detection.Objects)
	slices.SortStableFunc(objects, func(a, b report.Object) int { return cmp.Compare(b.Confidence, a.Confidence) })

	// The box is in fractions of the image, as OCI returns it.
	boxes := p.width >= 80
	rows := [][]cell{append(p.header("", "", "", "", "position"), p.numbers("x", "y", "w", "h")...)}
	if !boxes {
		rows = nil
	}
	for _, object := range objects {
		cells := []cell{
			p.swatch(colors.of(object.Name)),
			{text: object.Name},
			{text: percent(object.Confidence), right: true},
			p.bar(object.Confidence, colors.of(object.Name)),
			{text: object.BoundingPolygon.Position(), paint: p.muted()},
		}
		if boxes {
			x, y, w, h := object.BoundingPolygon.Bounds()
			cells = append(cells, p.numbers(fixed(x), fixed(y), fixed(w), fixed(h))...)
		}
		rows = append(rows, cells)
	}
	return p.section("Objects", counted(len(objects), detection.ModelVersion), p.table(rows))
}

func fixed(v float64) string { return strconv.FormatFloat(v, 'f', 3, 64) }

func (p page) faces(faces *report.Faces) string {
	rows := make([][]cell, len(faces.Faces))
	for i, face := range faces.Faces {
		quality := ""
		if face.QualityScore != nil {
			quality = "quality " + percent(*face.QualityScore)
		}
		rows[i] = []cell{
			p.swatch(huhstyle.Face),
			{text: "Face " + strconv.Itoa(i+1)},
			{text: percent(face.Confidence), right: true},
			p.bar(face.Confidence, huhstyle.Face),
			{text: face.BoundingPolygon.Position(), paint: p.muted()},
			{text: count(len(face.Landmarks), "landmark"), paint: p.muted()},
			{text: quality, paint: p.muted()},
		}
	}
	return p.section("Faces", strconv.Itoa(len(rows)), p.table(rows))
}

func (p page) document(document *report.Document) []string {
	rows := make([][]cell, len(document.Fields))
	for i, field := range document.Fields {
		rows[i] = []cell{
			p.swatch(huhstyle.Field),
			{text: field.Title(), paint: p.muted()},
			{text: field.Value},
			{text: percent(field.Confidence), paint: p.muted(), right: true},
		}
		if field.Title() != field.Label {
			rows[i] = append(rows[i], cell{text: field.Label, paint: p.muted(), optional: true})
		}
	}
	out := []string{p.section("Fields", fmt.Sprintf("%d on %s", len(rows), count(document.PageCount, "page")), p.table(rows))}
	for _, table := range document.Tables {
		note := fmt.Sprintf("%d × %d", table.RowCount, table.ColumnCount)
		out = append(out, p.section("Table", note, p.grid(table.HeaderRows, table.BodyRows)))
	}
	// The service reads these apart from the tables, and the two can disagree.
	if len(document.LineItems) > 0 {
		out = append(out, p.lineItems(document.LineItems))
	}
	return out
}

// grid draws an extracted table, with columns of numbers aligned right.
func (p page) grid(header []string, body [][]string) string {
	numeric := func(column int) bool {
		for _, values := range body {
			if column < len(values) && values[column] != "" && !isAmount(values[column]) {
				return false
			}
		}
		return len(body) > 0
	}
	rows := make([][]cell, 0, len(body)+1)
	if len(header) > 0 {
		rows = append(rows, append([]cell{p.swatch(huhstyle.Table)}, p.header(header...)...))
	}
	for _, values := range body {
		// The swatch column stays empty: one mark names the whole table.
		rows = append(rows, append([]cell{{}}, row(values...)...))
	}
	for column := 1; len(rows) > 0 && column < len(rows[0]); column++ {
		right := numeric(column - 1)
		for _, cells := range rows {
			if column < len(cells) {
				cells[column].right = right
			}
		}
	}
	return p.table(rows)
}

// isAmount reports whether text is a number, with or without a currency.
func isAmount(text string) bool {
	return strings.IndexFunc(text, unicode.IsDigit) >= 0 && strings.IndexFunc(text, unicode.IsLetter) < 0
}

func (p page) header(texts ...string) []cell {
	cells := row(texts...)
	for i := range cells {
		cells[i].paint = p.muted()
	}
	return cells
}

func (p page) numbers(texts ...string) []cell {
	cells := p.header(texts...)
	for i := range cells {
		cells[i].right = true
	}
	return cells
}

func (p page) comparison(c report.Comparison) []string {
	shared := "no features in common"
	if len(c.SharedFeatures) > 0 {
		shared = "compared: " + strings.Join(c.SharedFeatures, ", ")
	}
	out := []string{p.section("Differences", shared, p.differences(c))}

	// Counts say what the two images hold, whether or not it changed.
	colors := classColors{}
	rows := [][]cell{append(p.header("", ""), p.numbers("left", "right", "change")...)}
	add := func(feature, name string, swatch cell, left, right int) {
		if left == 0 && right == 0 {
			return
		}
		cells := []cell{
			swatch, {text: name},
			{text: strconv.Itoa(left), right: true}, {text: strconv.Itoa(right), right: true}, {text: signed(right - left), right: true},
		}
		// Not looked for is not the same as none found.
		if !slices.Contains(c.SharedFeatures, feature) {
			missing := 2
			if slices.Contains(c.LeftOnlyFeatures, feature) {
				missing = 3
			}
			cells[missing].text, cells[4].text = "n/a", ""
		}
		rows = append(rows, cells)
	}
	// Changes place by place say more than counts, which hide a swapped label.
	if len(c.ObjectChanges) == 0 {
		add("detection", "Objects", cell{}, c.Left.ObjectCount, c.Right.ObjectCount)
		for _, pair := range append(slices.Clone(c.Left.ObjectCounts), c.Right.ObjectCounts...) {
			if colors.add(pair.Key) {
				left, _ := c.Left.ObjectCounts.Get(pair.Key)
				right, _ := c.Right.ObjectCounts.Get(pair.Key)
				add("detection", pair.Key, p.swatch(colors.of(pair.Key)), left, right)
			}
		}
	}
	add("text", "Text lines", cell{}, c.Left.OCRLineCount, c.Right.OCRLineCount)
	add("faces", "Faces", cell{}, c.Left.FaceCount, c.Right.FaceCount)
	add("document", "Fields", cell{}, c.Left.DocumentFieldCount, c.Right.DocumentFieldCount)
	add("document", "Tables", cell{}, c.Left.DocumentTableCount, c.Right.DocumentTableCount)
	if len(rows) > 1 {
		out = append(out, p.section("Counts", "", p.table(rows)))
	}
	return out
}

// differences lists what changed, with one column per image.
func (p page) differences(c report.Comparison) string {
	rows := [][]cell{p.header("", c.LeftImage, c.RightImage)}
	add := func(name, left, right string) {
		rows = append(rows, []cell{{text: name, paint: p.muted()}, {text: left}, {text: right}})
	}

	for _, change := range c.TableChanges {
		add(cellName(change), or(change.Left, "absent"), or(change.Right, "absent"))
	}
	for _, change := range c.FieldChanges {
		add(change.Title, or(change.Left, "absent"), or(change.Right, "absent"))
	}
	for _, change := range c.ObjectChanges {
		add(capitalized(change.Where), or(change.Left, "nothing"), or(change.Right, "nothing"))
	}
	// Without the feature on both sides, a label was not looked for, not lost.
	if c.TopLabel.Changed && slices.Contains(c.SharedFeatures, "classification") {
		add("Top label", c.TopLabel.Left, c.TopLabel.Right)
	}
	if len(c.LeftOnlyFeatures)+len(c.RightOnlyFeatures) > 0 {
		add("Found only here", strings.Join(c.LeftOnlyFeatures, ", "), strings.Join(c.RightOnlyFeatures, ", "))
	}
	if len(rows) == 1 {
		rows = [][]cell{row("None")}
	}
	if c.OCRSimilarity != nil {
		rows = append(rows, []cell{{text: "Text similarity", paint: p.muted()}, {text: percent(*c.OCRSimilarity)}})
	}
	return p.table(rows)
}

// cellName says what changed: a cell by its row and column, a row, or a table.
func cellName(change report.TableChange) string {
	name := cmp.Or(change.RowLabel, "row "+strconv.Itoa(change.Row+1)) + ": " +
		cmp.Or(change.Header, "column "+strconv.Itoa(change.Column+1))
	// A whole table already has its number as the row label.
	if change.Table > 0 && change.Kind != "table" {
		name = "Table " + strconv.Itoa(change.Table+1) + ", " + name
	}
	return name
}

// or is the value, or a word for a side that has none.
func or(value *string, missing string) string {
	if value == nil {
		return missing
	}
	return *value
}

// capitalized starts a place name such as "bottom left" with a capital.
func capitalized(s string) string {
	if s == "" {
		return s
	}
	return strings.ToUpper(s[:1]) + s[1:]
}

func (p page) showcase(s report.Showcase) []string {
	var out []string
	for _, item := range s.Gallery {
		out = append(out, p.section(item.Filename, recorded, p.lines(item.Insights)))
		if item.Evaluation != nil {
			out = append(out, p.evaluation(item.Evaluation))
		}
	}
	if s.Comparison.LeftImage != "" {
		out = append(out, p.section("What changed when the photo was shrunk", "", p.differences(s.Comparison)))
	}
	if len(s.Workflows.Receipt.Checks) > 0 {
		out = append(out, p.arithmetic(s.Workflows.Receipt))
	}
	return out
}

func (p page) evaluation(e *report.Evaluation) string {
	truth := e.TruePositives + e.FalseNegatives
	lines := []string{
		fmt.Sprintf("Precision %s, recall %s, F1 %s", score("%.1f%%", e.Precision, 100), score("%.1f%%", e.Recall, 100), score("%.2f", e.F1, 1)),
		strings.Join([]string{
			paint(p.ink(huhstyle.Right), fmt.Sprintf("%d right", e.TruePositives)),
			paint(p.ink(huhstyle.Wrong), fmt.Sprintf("%d wrong", e.FalsePositives)),
			fmt.Sprintf("%d missed", e.FalseNegatives),
		}, ", "),
	}
	for _, c := range e.Confusions {
		lines = append(lines, fmt.Sprintf("%s called %s at %s confidence", c.Actual, c.Predicted, percent(c.Confidence)))
	}
	return p.section("Against hand labels", count(truth, "object"), p.lines(lines))
}

func score(format string, value *float64, scale float64) string {
	if value == nil {
		return "n/a"
	}
	return fmt.Sprintf(format, *value*scale)
}

func (p page) workflow(kind string, data []byte) ([]string, error) {
	switch kind {
	case "receipt":
		receipt, err := report.Decode[report.Receipt](data)
		return p.receipt(receipt), err
	case "shelf":
		shelf, err := report.Decode[report.Shelf](data)
		return append(p.notices(shelf.Notices), p.review(shelf.Review), p.tally(shelf.Objects, shelf.LowestConfidence)), err
	case "inspection":
		inspection, err := report.Decode[report.Inspection](data)
		out := append(p.notices(inspection.Notices), p.review(inspection.Review), p.tally(inspection.Detection, nil))
		if len(inspection.Classification) > 0 {
			out = append(out, p.section("Labels", "", p.lines([]string{strings.Join(inspection.Classification, ", ")})))
		}
		if inspection.Text != "" {
			out = append(out, p.section("Text", "", p.lines(strings.Split(inspection.Text, "\n"))))
		}
		return out, err
	case "archive-search":
		search, err := report.Decode[report.ArchiveSearch](data)
		return p.archive(search), err
	}
	return nil, run.ValidateWorkflowKind(kind)
}

func (p page) receipt(r report.Receipt) []string {
	checked, failed := map[string]int{}, map[string]int{}
	for _, check := range r.Checks {
		checked[check.Field]++
		if !check.OK {
			failed[check.Field]++
		}
	}

	fields := make([][]cell, len(r.Fields))
	for i, field := range r.Fields {
		fields[i] = []cell{p.swatch(huhstyle.Field), {text: report.SplitWords(field.Key), paint: p.muted()}, {text: field.Value}}
		// A field that passes one check and fails another is probably not the wrong part.
		if n, of := failed[field.Key], checked[field.Key]; n > 0 {
			verdict := ", fails its check"
			if of > 1 {
				verdict = fmt.Sprintf(", fails %d of %d checks", n, of)
			}
			fields[i][2] = cell{text: field.Value + verdict, paint: p.ink(huhstyle.Wrong)}
		}
	}
	out := []string{
		p.arithmetic(r),
		p.section("Fields", fmt.Sprintf("%d on %s", len(fields), count(r.PageCount, "page")), p.table(fields)),
	}

	if len(r.LineItems) > 0 {
		out = append(out, p.lineItems(r.LineItems))
	}
	return out
}

// lineItems lines values up by name, since a line can lack some of them.
func (p page) lineItems(items []report.Ordered[string]) string {
	var header []string
	for _, item := range items {
		for _, value := range item {
			if !slices.Contains(header, value.Key) {
				header = append(header, value.Key)
			}
		}
	}
	body := make([][]string, len(items))
	for i, item := range items {
		body[i] = make([]string, len(header))
		for column, name := range header {
			body[i][column], _ = item.Get(name)
		}
	}
	for column, name := range header {
		header[column] = report.SplitWords(name) // The service's keys, such as ItemName.
	}
	return p.section("Line items", strconv.Itoa(len(items)), p.grid(header, body))
}

// arithmetic lists the recomputed sums, failures first, each with what explains it.
func (p page) arithmetic(r report.Receipt) string {
	if r.Reconciled == nil {
		return p.section("Arithmetic", "", "Nothing to check: no amounts were found.")
	}
	checks := slices.Clone(r.Checks)
	slices.SortStableFunc(checks, func(a, b report.Check) int {
		switch {
		case a.OK == b.OK:
			return 0
		case b.OK:
			return -1
		}
		return 1
	})

	// Words where symbols would be read aloud or lost, symbols where space is short.
	pass, fail := "✓", "✗"
	if p.plain {
		pass, fail = "ok", "fail"
	}
	failures := 0
	rows := make([][]cell, len(checks))
	for i, check := range checks {
		verdict, result := cell{text: pass, paint: p.ink(huhstyle.Right)}, cell{text: check.Stated, paint: p.muted()}
		if !check.OK {
			failures++
			verdict = cell{text: fail, paint: p.ink(huhstyle.Wrong)}
			result = cell{text: "comes to " + check.Computed + ", the page says " + check.Stated, paint: p.ink(huhstyle.Wrong), whole: true}
		}
		rows[i] = []cell{verdict, {text: check.Check}, result}
	}
	note := fmt.Sprintf("adds up, %s passed", count(len(checks), "check"))
	if failures > 0 {
		note = fmt.Sprintf("%d of %s failed", failures, count(len(checks), "check"))
	}
	lines := strings.Split(p.table(rows), "\n")
	indent := strings.Repeat(" ", ansi.StringWidth(fail)+2)
	for i, check := range checks {
		if check.OK || check.Note == "" {
			continue
		}
		for _, line := range strings.Split(ansi.Wrap(check.Note, max(p.inner()-len(indent), 1), ""), "\n") {
			lines[i] += "\n" + indent + paint(p.muted(), line)
		}
	}
	return p.section("Arithmetic", note, strings.Join(lines, "\n"))
}

func (p page) review(flags []string) string {
	if len(flags) == 0 {
		return p.section("Review", "nothing flagged", "")
	}
	return p.section("Review", strconv.Itoa(len(flags)), p.lines(flags))
}

// tally counts objects per class, with the lowest confidence in each when known.
func (p page) tally(objects report.Ordered[int], lowest report.Ordered[float64]) string {
	colors := classColors{}
	total := 0
	var rows [][]cell
	if len(lowest) > 0 {
		rows = append(rows, append(p.header("", "", ""), p.numbers("lowest")...))
	}
	for _, object := range objects {
		colors.add(object.Key)
		total += object.Value
		cells := []cell{p.swatch(colors.of(object.Key)), {text: object.Key}, {text: strconv.Itoa(object.Value), right: true}}
		if confidence, ok := lowest.Get(object.Key); ok {
			cells = append(cells, cell{text: percent(confidence), paint: p.muted(), right: true})
		}
		rows = append(rows, cells)
	}
	return p.section("Objects", strconv.Itoa(total), p.table(rows))
}

func (p page) archive(search report.ArchiveSearch) []string {
	out := []string{p.heading("Matches for "+search.Query, count(len(search.Matches), "image"))}
	for _, match := range search.Matches {
		out = append(out, p.section(path.Base(match.Image), "", p.lines(match.Hits)))
	}
	return out
}

// classColors gives each class a colour in order of first appearance, as
// class_colors in core/marks.py does.
type classColors map[string]color.Color

// add reports whether the class is new.
func (c classColors) add(name string) bool {
	if _, seen := c[name]; seen {
		return false
	}
	c[name] = huhstyle.Classes[len(c)%len(huhstyle.Classes)]
	return true
}

func (c classColors) of(name string) color.Color { return c[name] }
