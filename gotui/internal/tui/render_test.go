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
	"analysis_waterhole.json":         {kind: kindAnalysis, images: []string{"waterhole.jpg"}, demo: true},
	"analysis_departures_board.json":  {kind: kindAnalysis, images: []string{"departures_board.jpg"}, demo: true},
	"analysis_apollo11_crew.json":     {kind: kindAnalysis, images: []string{"apollo11_crew.jpg"}, demo: true},
	"analysis_restaurant_bill.json":   {kind: kindAnalysis, images: []string{"restaurant_bill.jpg"}, demo: true},
	"comparison_waterhole.json":       {kind: kindComparison, images: []string{"waterhole.jpg", "waterhole_small.jpg"}, demo: true},
	"comparison_waterhole_board.json": {kind: kindComparison, images: []string{"waterhole.jpg", "departures_board.jpg"}, demo: true},
	"showcase.json":                   {kind: kindShowcase, demo: true},
	"workflow_receipt.json":           {kind: "receipt", images: []string{"restaurant_bill.jpg"}, demo: true},
	"workflow_shelf.json":             {kind: "shelf", images: []string{"waterhole.jpg"}, demo: true},
	"workflow_inspection.json":        {kind: "inspection", images: []string{"waterhole.jpg"}, demo: true},
	"workflow_archive_search.json":    {kind: "archive-search", images: []string{"restaurant_bill.jpg", "departures_board.jpg"}, demo: true},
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
	for _, width := range []int{20, 40, 49, 50, 76, 79, 80, 96, 200} {
		p := page{width: width}
		drawn := map[string]string{"gallery": p.gallery(testEntries(t))}
		for file := range reports {
			drawn[file] = draw(t, p, file)
		}
		for name, text := range drawn {
			for _, line := range strings.Split(text, "\n") {
				if got := ansi.StringWidth(line); got > width {
					t.Errorf("%s at %d columns drew %d: %q", name, width, got, stripANSI(line))
				}
			}
		}
	}
}

func TestGalleryCreditsEveryPhoto(t *testing.T) {
	out := page{width: 96}.gallery(testEntries(t))
	contains(t, out, "https://example.org/photo", "https://creativecommons.org/licenses/by/3.0/")
	inOrder(t, stripANSI(out), "waterhole.jpg  classification, detection", "The elephant is called a camel.",
		"Photo: Pavel Špindler, CC BY 3.0, resized", "restaurant_bill.jpg  document", "Photo: Sakurakat, CC0, resized")
}

func TestAnalysisReport(t *testing.T) {
	out := plainly(t, "analysis_waterhole.json")
	inOrder(t, out, "recorded OCI response", "Summary", "One box, two labels", "Objects  9, model 2.0.11", "Labels  10, model 2.2.15")
	contains(t, out, "Camel    89.2%  right")
	inOrder(t, out, "Labels  10", "Springbok", "99.9%", "Wildlife")
	for _, absent := range []string{"Faces", "Fields", "Text"} {
		if strings.Contains(out, "\n"+absent) {
			t.Errorf("drew %s, which the CLI did not return", absent)
		}
	}

	contains(t, plainly(t, "analysis_apollo11_crew.json"), "Face 1", "5 landmarks  quality 88.7%")
	contains(t, plainly(t, "analysis_departures_board.json"), "Text  58 lines", "recorded OCI response")
	// The table and the line items disagree, so both are shown.
	bill := plainly(t, "analysis_restaurant_bill.json")
	inOrder(t, bill, "Fields  7 on 1 page", "HOTEL VISHWANAND", "98.9%  MerchantName", "Table  6 × 3", "TRIPLE SEZ FRIED RICE", "Line items  4", "Item Total Price", "VEG BIRYANI")
	if strings.Count(bill, "TRIPLE SEZ FRIED RICE") != 1 {
		t.Errorf("the dish is only in the table:\n%s", bill)
	}

	total, err := page{width: 80, plain: true}.render(request{kind: kindAnalysis, images: []string{"a.jpg"}},
		[]byte(`{"document": {"fields": [{"label": "InvoiceTotal", "printed": "Total Due:", "value": "£9", "confidence": 0.987}], "page_count": 1}}`), nil)
	if err != nil {
		t.Fatal(err)
	}
	contains(t, total, "Total Due  £9  98.7%  InvoiceTotal")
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
	contains(t, page{width: 80, plain: true}.evaluation(&report.Evaluation{Recall: &recall}), "Precision n/a, recall 0.0%, F1 n/a")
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
		"Deer": "255;210;63", "Camel": "76;201;240", "Giraffe": "255;122;182", "Tree": "140;233;154",
	}
	for _, file := range []string{
		"analysis_waterhole.json", "workflow_shelf.json", "workflow_inspection.json", "comparison_waterhole_board.json",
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
	out := plainly(t, "comparison_waterhole.json")
	inOrder(t, out, "waterhole.jpg and waterhole_small.jpg  recorded OCI response", "Differences  compared: detection",
		"Bottom left", "Giraffe 86.7%", "Bird 79.5%", "Right", "Camel 89.2%", "Horse 85.2%, Camel 78.9%", "Bottom", "Deer 84.3%", "nothing")
	if strings.Contains(out, "—") || strings.Contains(out, "Top label") {
		t.Errorf("a label only one side looked for was listed:\n%s", out)
	}
	if strings.Contains(out, "Counts") {
		t.Errorf("counts repeat what the places already say:\n%s", out)
	}

	mixed := plainly(t, "comparison_waterhole_board.json")
	contains(t, mixed, "no features in common", "Objects        9    n/a", "Text lines   n/a     58")
	if strings.Contains(mixed, "Top label") || strings.Contains(mixed, "-9") {
		t.Errorf("a feature only one side has was reported as a change:\n%s", mixed)
	}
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
	contains(t, draw(`{"document_table_changes": [{"table": 0, "row": 1, "column": 1, "header": "Qty", "row_label": "Lens", "left": "2", "right": "3"}],
		"document_field_changes": [{"title": "Issue Date", "left": "31 Mar 2026", "right": null}]}`),
		"\n  Lens: Qty   2            3", "\n  Issue Date  31 Mar 2026  absent")
	// Two scenes have no places in common, so the counts are all there is.
	contains(t, draw(`{"shared_features": ["detection"], "object_changes": [],
		"left_summary": {"object_count": 1, "object_counts": {"Dog": 1}}, "right_summary": {"object_count": 3, "object_counts": {"Dog": 3}}}`), "Counts", "+2")
	whole := draw(`{"document_table_changes": [
		{"kind": "table", "table": 1, "header": "whole table", "row_label": "Table 2", "left": null, "right": "3 × 4"},
		{"kind": "row", "table": 0, "row": 4, "header": "whole row", "row_label": "Tripod plate", "left": "Tripod plate, 4", "right": null}]}`)
	contains(t, whole, "\n  Table 2: whole table     absent           3 × 4", "\n  Tripod plate: whole row  Tripod plate, 4  absent")
	contains(t, draw(`{"shared_features": ["classification"], "top_label_change": {"left": "Dog", "right": "Cat", "changed": true}}`), "Top label  Dog  Cat")
}

func TestReceiptReportPutsFailuresFirst(t *testing.T) {
	out := plainly(t, "workflow_receipt.json")
	inOrder(t, out, "restaurant_bill.jpg  recorded OCI response", "Arithmetic  1 of 6 checks failed",
		"fail  Line items add up to Subtotal", "comes to 300.00, the page says 500.00",
		"\n        TRIPLE SEZ FRIED RICE, 200.00, is in the table but missing from the line items.\n",
		"ok    VEG BIRYANI: quantity × price", "ok    Table rows add up to Subtotal", "Fields  7 on 1 page",
		"Merchant Name", "Transaction Date", "500.00, fails 1 of 2 checks", "525",
		"Line items  5", "Particulars", "Qty Rate", "Amount", "152.38")
	if strings.Count(out, ", fails") != 1 {
		t.Errorf("only the subtotal fails:\n%s", out)
	}
}

func TestAFieldWithOneCheckFailsIt(t *testing.T) {
	sections, err := page{width: 80, plain: true}.workflow("receipt", []byte(`{"fields": {"Total": "9"}, "reconciled": false,
		"checks": [{"check": "Sum", "field": "Total", "stated": "9.00", "computed": "8.00", "ok": false, "note": ""}]}`))
	if err != nil {
		t.Fatal(err)
	}
	contains(t, sections[1], "9, fails its check")
	if strings.HasSuffix(sections[0], "\n") {
		t.Errorf("an empty note drew a line: %q", sections[0])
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
	inOrder(t, shelf, "Review  5", "One box, two labels: Deer 90.3% and Giraffe 81.5%", "Objects  9", "lowest", "Deer", "5", "83.2%", "Tree", "80.7%")

	inspection := plainly(t, "workflow_inspection.json")
	inOrder(t, inspection, "Review  5", "Objects  9", "Labels", "Springbok, Wildlife, Antelope, Grassland, Animal")

	archive := plainly(t, "workflow_archive_search.json")
	inOrder(t, archive, "Matches for rice  1 image", "restaurant_bill.jpg", "TRIPLE SEZ FRIED RICE")

	clean, err := page{width: 80, plain: true}.workflow("shelf", []byte(`{"object_count": 1, "objects": {"Dog": 1}, "lowest_confidence": {"Dog": 0.99}, "review": []}`))
	if err != nil {
		t.Fatal(err)
	}
	contains(t, clean[0], "nothing flagged")
}

func TestShowcaseReport(t *testing.T) {
	inOrder(t, plainly(t, "showcase.json"), "waterhole.jpg  recorded OCI response", "Against hand labels  11 objects",
		"Precision 62.5%, recall 45.5%, F1 0.53", "5 right, 3 wrong, 6 missed", "Elephant called Camel at 89.2% confidence",
		"departures_board.jpg  recorded OCI response", "What changed when the photo was shrunk", "Horse 85.2%, Camel 78.9%",
		"1 of 6 checks failed", "TRIPLE SEZ FRIED RICE, 200.00, is in the table")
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
		{request{images: []string{"waterhole.jpg"}, demo: true}, "recorded OCI response"},
		{request{images: []string{"waterhole.jpg"}}, "live"},
		{request{images: []string{"waterhole.jpg", "other.jpg"}, demo: true}, "demo data"},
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
	contains(t, stripANSI(draw(t, p, "workflow_receipt.json")), "Line items add up to Subtotal", "comes to 300.00, the page says 500.00")
	contains(t, stripANSI(draw(t, page{width: 50}, "comparison_waterhole.json")), "\nrecorded OCI response\n")
	for _, width := range []int{40, 76, 80} {
		if out := stripANSI(draw(t, page{width: width}, "analysis_waterhole.json")); strings.Contains(out, "━…") {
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
