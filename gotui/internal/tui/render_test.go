package tui

import (
	"strings"
	"testing"

	"github.com/charmbracelet/x/ansi"

	"github.com/jasperan/oci-vision-ai/gotui/internal/report"
	"github.com/jasperan/oci-vision-ai/gotui/internal/run"
)

// reports maps each captured CLI output to the request that produced it.
var reports = map[string]request{
	"analysis_street_dogs.json":      {kind: kindAnalysis, images: []string{"street_dogs.jpg"}, demo: true},
	"analysis_departures_board.json": {kind: kindAnalysis, images: []string{"departures_board.jpg"}, demo: true},
	"analysis_apollo11_crew.json":    {kind: kindAnalysis, images: []string{"apollo11_crew.jpg"}, demo: true},
	"analysis_invoice_revised.json":  {kind: kindAnalysis, images: []string{"invoice_1001_revised.jpg"}, demo: true},
	"comparison_invoices.json":       {kind: kindComparison, images: []string{"invoice_1001.jpg", "invoice_1001_revised.jpg"}, demo: true},
	"comparison_dogs_board.json":     {kind: kindComparison, images: []string{"street_dogs.jpg", "departures_board.jpg"}, demo: true},
	"showcase.json":                  {kind: kindShowcase, demo: true},
	"workflow_receipt.json":          {kind: "receipt", images: []string{"invoice_1001_revised.jpg"}, demo: true},
	"workflow_shelf.json":            {kind: "shelf", images: []string{"street_dogs.jpg"}, demo: true},
	"workflow_inspection.json":       {kind: "inspection", images: []string{"street_dogs.jpg"}, demo: true},
	"workflow_archive_search.json":   {kind: "archive-search", images: []string{"invoice_1001.jpg", "invoice_1001_revised.jpg"}, demo: true},
}

func draw(t *testing.T, p page, file string) string {
	t.Helper()
	out, err := p.render(reports[file], fixture(t, file), testEntries(t))
	if err != nil {
		t.Fatalf("%s: %v", file, err)
	}
	return out
}

func plainly(t *testing.T, file string) string {
	return draw(t, page{width: plainWidth, plain: true}, file)
}

// inOrder checks that each text appears after the one before it.
func inOrder(t *testing.T, text string, wants ...string) {
	t.Helper()
	rest := text
	for _, want := range wants {
		_, after, found := strings.Cut(rest, want)
		if !found {
			t.Fatalf("missing or out of order: %q in:\n%s", want, text)
		}
		rest = after
	}
}

func TestReportsFitTheirWidth(t *testing.T) {
	for file := range reports {
		for _, width := range []int{20, 40, 49, 50, 76, 79, 80, 96, 200} {
			for _, line := range strings.Split(draw(t, page{width: width}, file), "\n") {
				if got := ansi.StringWidth(line); got > width {
					t.Errorf("%s at %d columns drew %d: %q", file, width, got, stripANSI(line))
				}
			}
		}
	}
}

func TestAnalysisReport(t *testing.T) {
	out := plainly(t, "analysis_street_dogs.json")
	inOrder(t, out, "recorded OCI response", "Summary", "One box, two labels", "Objects  11, model 1.3.557", "Labels  130, model 1.5.97")
	contains(t, out, "Bull  95.5%  right")
	// confidence_pct is 99.25, which formats as 99.2% and contradicts the summary.
	inOrder(t, out, "Labels  130", "Dog", "99.3%", "Vegetation")
	for _, absent := range []string{"Faces", "Fields", "Text"} {
		if strings.Contains(out, "\n"+absent) {
			t.Errorf("drew %s, which the CLI did not return", absent)
		}
	}

	contains(t, plainly(t, "analysis_apollo11_crew.json"), "Face 1", "5 landmarks")
	contains(t, plainly(t, "analysis_departures_board.json"), "Text  42 lines", "stand-in data, not an OCI response")
	contains(t, plainly(t, "analysis_invoice_revised.json"), "Fields  7 on 1 page", "Table  4 × 4", "Harbour Survey Co.",
		"Total Due       £1,168.80           98.7%  InvoiceTotal")
}

func TestNoticesComeFirst(t *testing.T) {
	const notice = "Stopped at 100 labels"
	p := page{width: 80, plain: true}
	for kind, body := range map[string]string{
		kindAnalysis: `{"notices": ["` + notice + `"], "insights": ["x"]}`,
		"shelf":      `{"notices": ["` + notice + `"], "review": []}`,
		"inspection": `{"notices": ["` + notice + `"], "review": []}`,
	} {
		out, err := p.render(request{kind: kind, images: []string{"a.jpg"}}, []byte(body), nil)
		if err != nil {
			t.Fatal(err)
		}
		_, after, _ := strings.Cut(out, "\n\n")
		if !strings.HasPrefix(after, "Notice\n  "+notice) {
			t.Errorf("%s does not lead with the notice:\n%s", kind, out)
		}
	}
}

func TestScoresWithNothingToDivideByAreNotZero(t *testing.T) {
	recall := 0.0
	contains(t, page{width: 80, plain: true}.evaluation(&report.Evaluation{Recall: &recall}), "Precision n/a, recall 0%, F1 n/a")
}

func TestPartialFailureIsShownFirst(t *testing.T) {
	out, err := page{width: 80, plain: true}.render(
		request{kind: kindAnalysis, images: []string{"a.jpg"}},
		[]byte(`{"errors": ["text: service unavailable"], "elapsed_seconds": 1.234, "insights": ["3 faces"]}`), nil)
	if err != nil {
		t.Fatal(err)
	}
	inOrder(t, out, "a.jpg  live, 1.23 s", "OCI reported errors", "text: service unavailable", "3 faces")
}

// A class keeps the colour it has in the studio: palette order, first appearance.
func TestClassColoursFollowFirstAppearance(t *testing.T) {
	swatches := map[string]string{
		"Dog": "255;210;63", "Bull": "76;201;240", "Car": "255;122;182", "Bear": "140;233;154", "Van": "255;159;90", "Tree": "192;166;255",
	}
	for _, file := range []string{
		"analysis_street_dogs.json", "workflow_shelf.json", "workflow_inspection.json", "comparison_dogs_board.json",
	} {
		seen := 0
		for _, line := range strings.Split(draw(t, page{width: 100}, file), "\n") {
			swatch, rest, found := strings.Cut(line, "■")
			if !found {
				continue
			}
			seen++
			name := strings.Fields(stripANSI(rest))[0]
			if !strings.Contains(swatch, "38;2;"+swatches[name]) {
				t.Errorf("%s: %s has the wrong colour in %q", file, name, swatch)
			}
		}
		if seen < len(swatches) {
			t.Errorf("%s: %d swatches, want one for each of %d classes", file, seen, len(swatches))
		}
	}
}

func TestComparisonReport(t *testing.T) {
	out := plainly(t, "comparison_invoices.json")
	inOrder(t, out, "invoice_1001.jpg and invoice_1001_revised.jpg  stand-in data", "Differences  compared: document",
		"Survey lens, 35 mm: Qty", "2", "3", "Survey lens, 35 mm: Amount", "£680.00", "£1,020.00", "Issue Date", "31 Mar 2026", "02 Apr 2026")
	if strings.Contains(out, "—") || strings.Contains(out, "Top label") {
		t.Errorf("an unchanged, absent label was listed:\n%s", out)
	}

	mixed := plainly(t, "comparison_dogs_board.json")
	contains(t, mixed, "no features in common", "Objects       11    n/a", "Text lines   n/a     42")
	if strings.Contains(mixed, "Top label") || strings.Contains(mixed, "-11") {
		t.Errorf("a feature only one side has was reported as a change:\n%s", mixed)
	}
	// One stand-in side is enough: the pair is not a recorded response.
	contains(t, mixed, "stand-in data")
}

func TestComparisonEdgeCases(t *testing.T) {
	p := page{width: 100, plain: true}
	draw := func(raw string) string {
		out, err := p.render(request{kind: kindComparison, images: []string{"a", "b"}, demo: true}, []byte(raw), nil)
		if err != nil {
			t.Fatal(err)
		}
		return out
	}
	contains(t, draw(`{"left_image": "a", "right_image": "b", "shared_features": ["text"], "ocr_similarity": 1}`), "None", "Text similarity  100.0%")
	contains(t, draw(`{"document_table_changes": [{"table": 1, "row": 2, "column": 3, "header": "", "row_label": "", "left": null, "right": "9"}]}`),
		"Table 2, row 3: column 4  absent  9")
	whole := draw(`{"document_table_changes": [
		{"kind": "table", "table": 1, "header": "whole table", "row_label": "Table 2", "left": null, "right": "3 × 4"},
		{"kind": "row", "table": 0, "row": 4, "header": "whole row", "row_label": "Tripod plate", "left": "Tripod plate, 4", "right": null}]}`)
	contains(t, whole, "\n  Table 2: whole table     absent           3 × 4", "\n  Tripod plate: whole row  Tripod plate, 4  absent")
	contains(t, draw(`{"shared_features": ["classification"], "top_label_change": {"left": "Dog", "right": "Cat", "changed": true}}`), "Top label  Dog  Cat")
}

func TestReceiptReportPutsFailuresFirst(t *testing.T) {
	out := plainly(t, "workflow_receipt.json")
	inOrder(t, out, "invoice_1001_revised.jpg  stand-in data", "Arithmetic  does not add up, 1 of 5 checks failed",
		"fail  Line items add up to Subtotal", "comes to 1,314.00, the page says 974.00",
		"ok    Survey lens, 35 mm: quantity × price", "Fields  7 on 1 page",
		"Invoice Id", "Invoice Date", "Customer Name", "£974.00, fails its check", "£194.80",
		"Line items  3", "Description", "Qty", "Unit price", "Amount", "£1,020.00")
	if strings.Count(out, "fails its check") != 1 {
		t.Errorf("only the subtotal fails:\n%s", out)
	}
}

// Document Understanding leaves out what a line does not have.
func TestLineItemsWithMissingValuesStayInTheirColumns(t *testing.T) {
	p := page{width: 100, plain: true}
	items := `[{"Description": "Lens", "Quantity": "2", "Amount": "680.00"}, {"Description": "Setup", "Amount": "80.00", "Tax": "16.00"}]`
	want := "Description  Quantity  Amount    Tax\n" +
		"  Lens                2  680.00\n" +
		"  Setup                   80.00  16.00"

	receipt, err := p.workflow("receipt", []byte(`{"line_items": `+items+`}`))
	if err != nil {
		t.Fatal(err)
	}
	contains(t, strings.Join(receipt, "\n"), "Line items  2\n  "+want)

	analysis, err := p.render(request{kind: kindAnalysis, images: []string{"a.jpg"}},
		[]byte(`{"document": {"fields": [], "tables": [], "line_items": `+items+`, "page_count": 1}}`), nil)
	if err != nil {
		t.Fatal(err)
	}
	contains(t, analysis, "Line items  2\n  "+want)
}

func TestReceiptWithNothingToCheckDoesNotPass(t *testing.T) {
	p := page{width: 80, plain: true}
	sections, err := p.workflow("receipt", []byte(`{"fields": {}, "page_count": 1, "checks": [], "reconciled": null}`))
	if err != nil {
		t.Fatal(err)
	}
	contains(t, sections[0], "Nothing to check")
	sections, err = p.workflow("receipt", []byte(`{"checks": [{"check": "Sum", "stated": "1.00", "computed": "1.00", "ok": true}], "reconciled": true}`))
	if err != nil {
		t.Fatal(err)
	}
	contains(t, sections[0], "adds up, 1 check passed")
}

func TestOtherWorkflowReports(t *testing.T) {
	shelf := plainly(t, "workflow_shelf.json")
	inOrder(t, shelf, "Review  4", "One box, two labels: Bear 90.8% and Dog 89.8%", "Objects  11", "lowest", "Dog", "5", "80.0%", "Tree", "79.0%")

	inspection := plainly(t, "workflow_inspection.json")
	inOrder(t, inspection, "Review  4", "Objects  11", "Labels", "Dog, Vegetation, Metal, Fur, Paw")

	archive := plainly(t, "workflow_archive_search.json")
	inOrder(t, archive, "Matches for INV-1001  2 images", "invoice_1001.jpg", "Invoice Number: INV-1001", "invoice_1001_revised.jpg", "Invoice Number: INV-1001")

	clean, err := page{width: 80, plain: true}.workflow("shelf", []byte(`{"object_count": 1, "objects": {"Dog": 1}, "lowest_confidence": {"Dog": 0.99}, "review": []}`))
	if err != nil {
		t.Fatal(err)
	}
	contains(t, clean[0], "nothing flagged")
}

func TestShowcaseReport(t *testing.T) {
	inOrder(t, plainly(t, "showcase.json"), "street_dogs.jpg  recorded OCI response", "Against hand labels  17 objects",
		"Precision 80%, recall 47%, F1 0.59", "8 right, 2 wrong, 9 missed", "Dog called Bull at 95.5% confidence",
		"departures_board.jpg  stand-in data, not an OCI response", "What changed between the invoices", "does not add up")
}

func TestEveryWorkflowHasAReport(t *testing.T) {
	for _, kind := range run.WorkflowKinds {
		if _, err := (page{width: 80}).workflow(kind, []byte("{}")); err != nil {
			t.Errorf("%s: %v", kind, err)
		}
		if _, err := (page{width: 80}).workflow(kind, []byte("[]")); err == nil {
			t.Errorf("%s: the wrong shape must be reported", kind)
		}
	}
}

func TestSourceNeverClaimsAnUnknownImage(t *testing.T) {
	entries := testEntries(t)
	for _, c := range []struct {
		req  request
		want string
	}{
		{request{images: []string{"street_dogs.jpg"}, demo: true}, "recorded OCI response"},
		{request{images: []string{"street_dogs.jpg"}}, "live"},
		{request{images: []string{"invoice_1001.jpg", "street_dogs.jpg"}, demo: true}, "stand-in data, not an OCI response"},
		{request{images: []string{"other.jpg"}, demo: true}, "demo data"},
	} {
		if got := c.req.source(entries); got != c.want {
			t.Errorf("source(%v, demo %v) = %q, want %q", c.req.images, c.req.demo, got, c.want)
		}
	}
}

func TestTable(t *testing.T) {
	p := page{width: 14, plain: true}
	// The empty middle column is dropped, wide characters count double, and the widest
	// column is the one that is cut.
	got := p.table([][]cell{
		{{text: "日本語の駅"}, {}, {text: "9", right: true}},
		{{text: "a"}, {}, {text: "10", right: true}},
	})
	if want := "日本語…    9\na         10"; got != want {
		t.Errorf("table =\n%s\nwant\n%s", got, want)
	}
	if got := p.table(nil); got != "" {
		t.Errorf("empty table = %q", got)
	}
}

// An 80-column terminal is the common case, and the page is 76 wide there.
func TestNarrowTablesKeepWhatMatters(t *testing.T) {
	p := page{width: 76}
	contains(t, stripANSI(draw(t, p, "workflow_receipt.json")), "Line items add up to Subtotal", "comes to 1,314.00, the page says 974.00")
	contains(t, stripANSI(draw(t, p, "comparison_invoices.json")), "\nstand-in data, not an OCI response\n")
	for _, width := range []int{40, 76, 80} {
		if out := stripANSI(draw(t, page{width: width}, "analysis_street_dogs.json")); strings.Contains(out, "━…") {
			t.Errorf("a cut bar misstates its confidence at %d columns:\n%s", width, out)
		}
	}
}

func TestLinesIndentWhatTheyWrap(t *testing.T) {
	got := page{width: 14, plain: true}.lines([]string{"one two three four", "five"})
	if want := "one two\n  three four\nfive"; got != want {
		t.Errorf("lines = %q, want %q", got, want)
	}
}

func TestSmallFormats(t *testing.T) {
	for _, c := range [][2]string{
		{signed(3), "+3"}, {signed(-3), "-3"}, {signed(0), "0"}, {count(1, "page"), "1 page"}, {count(0, "page"), "0 pages"},
		{percent(0.9925129), "99.3%"}, {percent(1), "100.0%"},
	} {
		if c[0] != c[1] {
			t.Errorf("got %q, want %q", c[0], c[1])
		}
	}
	for text, want := range map[string]bool{"£1,020.00": true, "-3": true, "(12.50)": true, "35 mm": false, "": false, "-": false} {
		if isAmount(text) != want {
			t.Errorf("isAmount(%q) = %v", text, !want)
		}
	}
}
