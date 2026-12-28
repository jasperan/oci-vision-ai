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
	analysis := load[Analysis](t, "analysis_street_dogs.json")

	if analysis.ImagePath != "street_dogs.jpg" {
		t.Errorf("ImagePath = %q", analysis.ImagePath)
	}
	if analysis.Classification == nil || len(analysis.Classification.Labels) != 130 {
		t.Fatalf("classification = %+v, want 130 labels", analysis.Classification)
	}
	if analysis.Detection == nil || len(analysis.Detection.Objects) != 11 {
		t.Fatalf("detection = %+v, want 11 objects", analysis.Detection)
	}
	if bull := analysis.Detection.Objects[3]; bull.Name != "Bull" || bull.Confidence < 0.95 {
		t.Errorf("fourth object = %+v, want the bull", bull)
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
	document := load[Analysis](t, "analysis_invoice_revised.json").Document
	if document == nil || document.PageCount != 1 || len(document.Fields) != 7 || len(document.Tables) != 1 {
		t.Fatalf("document = %+v", document)
	}
	if first := document.Fields[0]; first.Label != "InvoiceId" || first.Value != "INV-1001" || first.Title() != "Invoice Number" {
		t.Errorf("first field = %+v", first)
	}
	table := document.Tables[0]
	equal(t, "header", table.HeaderRows, []string{"Description", "Qty", "Unit price", "Amount"})
	equal(t, "first row", table.BodyRows[0], []string{"Survey lens, 35 mm", "3", "£340.00", "£1,020.00"})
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
	if text == nil || len(text.Lines) != 42 || text.Lines[0].Text == "" {
		t.Fatalf("text = %+v, want 42 lines", text)
	}

	faces := load[Analysis](t, "analysis_apollo11_crew.json").Faces
	if faces == nil || len(faces.Faces) != 3 {
		t.Fatalf("faces = %+v, want 3", faces)
	}
	for i, face := range faces.Faces {
		if len(face.Landmarks) != 5 {
			t.Errorf("face %d has %d landmarks, want 5", i+1, len(face.Landmarks))
		}
		if face.QualityScore != nil {
			t.Errorf("face %d: a null quality score decoded as %v", i+1, *face.QualityScore)
		}
	}
}

func TestDecodeComparison(t *testing.T) {
	invoices := load[Comparison](t, "comparison_invoices.json")
	if len(invoices.TableChanges) != 2 || len(invoices.FieldChanges) != 1 {
		t.Fatalf("changes = %+v and %+v", invoices.TableChanges, invoices.FieldChanges)
	}
	quantity := invoices.TableChanges[0]
	if quantity.Header != "Qty" || quantity.RowLabel != "Survey lens, 35 mm" || *quantity.Left != "2" || *quantity.Right != "3" {
		t.Errorf("first table change = %+v", quantity)
	}
	if invoices.OCRSimilarity != nil {
		t.Errorf("a null similarity decoded as %v", *invoices.OCRSimilarity)
	}

	mixed := load[Comparison](t, "comparison_dogs_board.json")
	if !mixed.TopLabel.Changed || mixed.Left.ObjectCount != 11 || mixed.Right.OCRLineCount != 42 {
		t.Errorf("comparison = %+v", mixed)
	}
}

func TestDecodeShowcase(t *testing.T) {
	showcase := load[Showcase](t, "showcase.json")
	if len(showcase.Gallery) != 5 {
		t.Fatalf("gallery = %d images, want 5", len(showcase.Gallery))
	}
	dogs := showcase.Gallery[0]
	if dogs.Provenance.Kind != "recorded" || showcase.Gallery[1].Provenance.Kind != "stand-in" {
		t.Error("provenance was lost")
	}
	score := dogs.Evaluation
	if score == nil || score.TruePositives != 8 || score.FalsePositives != 2 || score.FalseNegatives != 9 {
		t.Fatalf("evaluation = %+v, want 8 right, 2 wrong, 9 missed", score)
	}
	if len(score.Confusions) != 2 || score.Confusions[0].Predicted != "Bull" || score.Confusions[0].Actual != "Dog" {
		t.Errorf("confusions = %+v", score.Confusions)
	}
	if showcase.Gallery[1].Evaluation != nil {
		t.Error("an image without hand labels must have no evaluation")
	}
	if len(showcase.Workflows.Receipt.Checks) != 5 || len(showcase.Comparison.TableChanges) != 2 {
		t.Error("the receipt or the comparison was lost")
	}
}

func TestDecodeWorkflows(t *testing.T) {
	receipt := load[Receipt](t, "workflow_receipt.json")
	if receipt.Reconciled == nil || *receipt.Reconciled {
		t.Errorf("reconciled = %v, want false", receipt.Reconciled)
	}
	if failed := receipt.Checks[3]; failed.OK || failed.Field != "Subtotal" || failed.Computed != "1,314.00" {
		t.Errorf("subtotal check = %+v", failed)
	}
	if receipt.Checks[0].Field != "" {
		t.Errorf("a null check field decoded as %q", receipt.Checks[0].Field)
	}
	equal(t, "line item columns", keys(receipt.LineItems[0]), []string{"Description", "Qty", "Unit price", "Amount"})

	unchecked, err := Decode[Receipt]([]byte(`{"fields": {}, "checks": [], "reconciled": null}`))
	if err != nil || unchecked.Reconciled != nil {
		t.Errorf("reconciled = %v (%v), want nil for nothing to check", unchecked.Reconciled, err)
	}

	shelf := load[Shelf](t, "workflow_shelf.json")
	if lowest, ok := shelf.LowestConfidence.Get("Tree"); !ok || lowest != 0.7896 {
		t.Errorf("lowest tree confidence = %v", lowest)
	}
	if len(shelf.Review) != 4 {
		t.Errorf("review = %q", shelf.Review)
	}

	archive := load[ArchiveSearch](t, "workflow_archive_search.json")
	if len(archive.Matches) != 2 || archive.Matches[0].Hits[0] != "Invoice Number: INV-1001" {
		t.Errorf("matches = %+v", archive.Matches)
	}
}

// Class colours follow first appearance, so the order in the JSON has to survive.
func TestOrderedKeepsKeyOrder(t *testing.T) {
	want := []string{"Dog", "Bull", "Car", "Bear", "Van", "Tree"}
	equal(t, "shelf objects", keys(load[Shelf](t, "workflow_shelf.json").Objects), want)
	equal(t, "comparison objects", keys(load[Comparison](t, "comparison_dogs_board.json").Left.ObjectCounts), want)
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
	objects := load[Analysis](t, "analysis_street_dogs.json").Detection.Objects
	// The CLI's own flags read "Van 82.5%, right" and "Tree 79.0%, top right".
	for _, object := range objects {
		want := map[string]string{"Van": "right", "Tree": "top right"}[object.Name]
		if got := object.BoundingPolygon.Position(); want != "" && got != want {
			t.Errorf("%s is at %q, want %q", object.Name, got, want)
		}
	}
}

func TestBoundsCoverASkewedPolygon(t *testing.T) {
	polygon := BoundingPolygon{NormalizedVertices: []Vertex{{0.25, 0.25}, {0.75, 0.125}, {0.875, 0.5}, {0.375, 0.625}}}
	if x, y, w, h := polygon.Bounds(); x != 0.25 || y != 0.125 || w != 0.625 || h != 0.5 {
		t.Errorf("Bounds = %v %v %v %v", x, y, w, h)
	}
}
