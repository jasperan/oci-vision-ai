package report

import (
	"os"
	"path/filepath"
	"testing"
)

// load decodes real CLI output from testdata, so a renamed JSON field shows up here
// as a lost value once the file is captured again.
func load[T any](t *testing.T, name string) T {
	t.Helper()
	data, err := os.ReadFile(filepath.Join("testdata", name))
	if err != nil {
		t.Fatal(err)
	}
	value, err := Decode[T](data)
	if err != nil {
		t.Fatalf("%s: %v", name, err)
	}
	return value
}

func keys[V any](o Ordered[V]) []string {
	out := make([]string, len(o))
	for i, pair := range o {
		out[i] = pair.Key
	}
	return out
}

func equal(t *testing.T, what string, got, want []string) {
	t.Helper()
	if len(got) != len(want) {
		t.Fatalf("%s = %q, want %q", what, got, want)
	}
	for i := range want {
		if got[i] != want[i] {
			t.Fatalf("%s = %q, want %q", what, got, want)
		}
	}
}

func TestDecodeAnalysis(t *testing.T) {
	analysis := load[Analysis](t, "analysis_waterhole.json")

	if analysis.ImagePath != "waterhole.jpg" {
		t.Errorf("ImagePath = %q", analysis.ImagePath)
	}
	if analysis.Classification == nil || len(analysis.Classification.Labels) != 10 {
		t.Fatalf("classification = %+v, want 10 labels", analysis.Classification)
	}
	if analysis.Detection == nil || len(analysis.Detection.Objects) != 9 {
		t.Fatalf("detection = %+v, want 9 objects", analysis.Detection)
	}
	if camel := analysis.Detection.Objects[2]; camel.Name != "Camel" || camel.Confidence < 0.89 {
		t.Errorf("third object = %+v, want the camel", camel)
	}
	// Absent features must stay nil: nil decides which sections are drawn.
	if analysis.Text != nil || analysis.Faces != nil || analysis.Document != nil {
		t.Error("features the CLI did not return decoded as present")
	}
	if len(analysis.Insights) != 5 {
		t.Errorf("insights = %q", analysis.Insights)
	}
}

func TestDecodeDocument(t *testing.T) {
	document := load[Analysis](t, "analysis_restaurant_bill.json").Document
	if document == nil || document.PageCount != 1 || len(document.Fields) != 7 || len(document.Tables) != 2 {
		t.Fatalf("document = %+v", document)
	}
	if first := document.Fields[0]; first.Label != "MerchantName" || first.Value != "HOTEL VISHWANAND" || first.Title() != "Merchant Name" {
		t.Errorf("first field = %+v", first)
	}
	table := document.Tables[0]
	equal(t, "header", table.HeaderRows, []string{"Particulars", "Qty Rate", "Amount"})
	equal(t, "second row", table.BodyRows[1], []string{"TRIPLE SEZ FRIED RICE", "1 200", "200"})
	// The table has five dishes, and the service's own line items leave one out.
	if len(table.BodyRows) != 5 || len(document.LineItems) != 4 {
		t.Errorf("%d rows and %d line items, want 5 and 4", len(table.BodyRows), len(document.LineItems))
	}
}

func TestFieldTitles(t *testing.T) {
	for want, field := range map[string]DocumentField{
		"Total Due":     {Label: "InvoiceTotal", Printed: " Total Due: "},
		"Invoice Total": {Label: "InvoiceTotal"},
		"Subtotal":      {Label: "Subtotal"},
	} {
		if got := field.Title(); got != want {
			t.Errorf("Title(%+v) = %q, want %q", field, got, want)
		}
	}
}

func TestDecodeTextAndFaces(t *testing.T) {
	text := load[Analysis](t, "analysis_departures_board.json").Text
	if text == nil || len(text.Lines) != 58 || text.Lines[0].Text != "ARRIVES" {
		t.Fatalf("text = %+v, want 58 lines", text)
	}

	faces := load[Analysis](t, "analysis_apollo11_crew.json").Faces
	if faces == nil || len(faces.Faces) != 3 {
		t.Fatalf("faces = %+v, want 3", faces)
	}
	for i, face := range faces.Faces {
		if len(face.Landmarks) != 5 {
			t.Errorf("face %d has %d landmarks, want 5", i+1, len(face.Landmarks))
		}
		if face.QualityScore == nil || *face.QualityScore < 0.78 {
			t.Errorf("face %d lost its quality score", i+1)
		}
	}

	unscored, err := Decode[Face]([]byte(`{"confidence": 0.9, "quality_score": null}`))
	if err != nil || unscored.QualityScore != nil {
		t.Errorf("a null quality score decoded as %v (%v)", unscored.QualityScore, err)
	}
}

func TestDecodeComparison(t *testing.T) {
	sizes := load[Comparison](t, "comparison_waterhole.json")
	if len(sizes.ObjectChanges) != 5 {
		t.Fatalf("object changes = %+v, want 5", sizes.ObjectChanges)
	}
	elephant := sizes.ObjectChanges[1]
	if elephant.Where != "right" || *elephant.Left != "Camel 89.2%" || *elephant.Right != "Horse 85.2%, Camel 78.9%" {
		t.Errorf("second object change = %+v", elephant)
	}
	if gone := sizes.ObjectChanges[4]; gone.Right != nil {
		t.Errorf("an empty place decoded as %q", *gone.Right)
	}
	if sizes.OCRSimilarity != nil {
		t.Errorf("a null similarity decoded as %v", *sizes.OCRSimilarity)
	}

	mixed := load[Comparison](t, "comparison_waterhole_board.json")
	if !mixed.TopLabel.Changed || len(mixed.ObjectChanges) != 0 || mixed.Left.ObjectCount != 9 || mixed.Right.OCRLineCount != 58 {
		t.Errorf("comparison = %+v", mixed)
	}
}

func TestDecodeShowcase(t *testing.T) {
	showcase := load[Showcase](t, "showcase.json")
	if len(showcase.Gallery) != 5 {
		t.Fatalf("gallery = %d images, want 5", len(showcase.Gallery))
	}
	score := showcase.Gallery[0].Evaluation
	if score == nil || score.TruePositives != 5 || score.FalsePositives != 3 || score.FalseNegatives != 6 {
		t.Fatalf("evaluation = %+v, want 5 right, 3 wrong, 6 missed", score)
	}
	if len(score.Confusions) != 3 || score.Confusions[0].Predicted != "Camel" || score.Confusions[0].Actual != "Elephant" {
		t.Errorf("confusions = %+v", score.Confusions)
	}
	if showcase.Gallery[1].Evaluation != nil {
		t.Error("an image without hand labels must have no evaluation")
	}
	if len(showcase.Workflows.Receipt.Checks) != 6 || len(showcase.Comparison.ObjectChanges) != 5 {
		t.Error("the receipt or the comparison was lost")
	}
}

func TestDecodeWorkflows(t *testing.T) {
	receipt := load[Receipt](t, "workflow_receipt.json")
	if receipt.Reconciled == nil || *receipt.Reconciled {
		t.Errorf("reconciled = %v, want false", receipt.Reconciled)
	}
	failed := receipt.Checks[5]
	if failed.OK || failed.Field != "Subtotal" || failed.Computed != "300.00" ||
		failed.Note != "TRIPLE SEZ FRIED RICE, 200.00, is in the table but missing from the line items." {
		t.Errorf("line item check = %+v", failed)
	}
	if receipt.Checks[0].Field != "" {
		t.Errorf("a null check field decoded as %q", receipt.Checks[0].Field)
	}
	equal(t, "line item columns", keys(receipt.LineItems[0]), []string{"Particulars", "Qty Rate", "Amount"})

	unchecked, err := Decode[Receipt]([]byte(`{"fields": {}, "checks": [], "reconciled": null}`))
	if err != nil || unchecked.Reconciled != nil {
		t.Errorf("reconciled = %v (%v), want nil for nothing to check", unchecked.Reconciled, err)
	}

	shelf := load[Shelf](t, "workflow_shelf.json")
	if lowest, ok := shelf.LowestConfidence.Get("Tree"); !ok || lowest != 0.8069 {
		t.Errorf("lowest tree confidence = %v", lowest)
	}
	if len(shelf.Review) != 5 {
		t.Errorf("review = %q", shelf.Review)
	}

	archive := load[ArchiveSearch](t, "workflow_archive_search.json")
	if len(archive.Matches) != 1 || archive.Matches[0].Hits[0] != "TRIPLE SEZ FRIED RICE" {
		t.Errorf("matches = %+v", archive.Matches)
	}
}

// Class colours follow first appearance, so the order in the JSON has to survive.
func TestOrderedKeepsKeyOrder(t *testing.T) {
	want := []string{"Deer", "Camel", "Giraffe", "Tree"}
	equal(t, "shelf objects", keys(load[Shelf](t, "workflow_shelf.json").Objects), want)
	equal(t, "comparison objects", keys(load[Comparison](t, "comparison_waterhole_board.json").Left.ObjectCounts), want)
}

func TestDecodeRejectsTheWrongShape(t *testing.T) {
	if _, err := Decode[Analysis]([]byte(`{"image_path": 42}`)); err == nil {
		t.Error("a wrong-typed field must be reported")
	}
	if _, err := Decode[Shelf]([]byte(`{"objects": ["Dog"]}`)); err == nil {
		t.Error("an array where an object belongs must be reported")
	}
	if _, err := Decode[Shelf]([]byte(`{"objects": {"Dog": "five"}}`)); err == nil {
		t.Error("a wrong-typed count must be reported")
	}
}

func TestPositionMatchesTheReviewFlags(t *testing.T) {
	objects := load[Analysis](t, "analysis_waterhole.json").Detection.Objects
	// The CLI's own flags read "Deer 84.3%, bottom", "Deer 83.2%, bottom right",
	// "Giraffe 81.5%, bottom left" and "Tree 80.7%, right".
	for i, want := range []string{"bottom", "bottom right", "bottom left", "right"} {
		if got := objects[5+i].BoundingPolygon.Position(); got != want {
			t.Errorf("%s is at %q, want %q", objects[5+i].Name, got, want)
		}
	}
}

func TestBoundsCoverASkewedPolygon(t *testing.T) {
	polygon := BoundingPolygon{NormalizedVertices: []Vertex{{0.25, 0.25}, {0.75, 0.125}, {0.875, 0.5}, {0.375, 0.625}}}
	if x, y, w, h := polygon.Bounds(); x != 0.25 || y != 0.125 || w != 0.625 || h != 0.5 {
		t.Errorf("Bounds = %v %v %v %v", x, y, w, h)
	}
}
