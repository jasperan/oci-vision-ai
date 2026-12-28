// Package report holds the parts of the oci-vision CLI's JSON that this front-end
// draws. The Python side owns every number: see core/models.py, core/insights.py,
// core/showcase.py and workflows/. testdata/ holds real CLI output.
package report

import (
	"bytes"
	"cmp"
	"encoding/json"
	"fmt"
	"math"
	"regexp"
	"strings"
)

// Pair is one entry of an Ordered object.
type Pair[V any] struct {
	Key   string
	Value V
}

// Ordered is a JSON object that keeps its key order.
//
// The CLI writes classes in order of first appearance, which decides their colour,
// and document fields in reading order. A Go map would lose both.
type Ordered[V any] []Pair[V]

// UnmarshalJSON implements json.Unmarshaler.
func (o *Ordered[V]) UnmarshalJSON(data []byte) error {
	*o = nil
	decoder := json.NewDecoder(bytes.NewReader(data))
	token, err := decoder.Token()
	if err != nil || token == nil {
		return err
	}
	if token != json.Delim('{') {
		return fmt.Errorf("expected a JSON object, got %v", token)
	}
	for decoder.More() {
		key, err := decoder.Token()
		if err != nil {
			return err
		}
		var value V
		if err := decoder.Decode(&value); err != nil {
			return err
		}
		*o = append(*o, Pair[V]{key.(string), value})
	}
	return nil
}

// Get returns the value stored under key.
func (o Ordered[V]) Get(key string) (value V, ok bool) {
	for _, pair := range o {
		if pair.Key == key {
			return pair.Value, true
		}
	}
	return value, false
}

// Vertex is a normalized image coordinate.
type Vertex struct {
	X float64 `json:"x"`
	Y float64 `json:"y"`
}

// BoundingPolygon is the normalized quadrilateral around a result.
type BoundingPolygon struct {
	NormalizedVertices []Vertex  `json:"normalized_vertices"`
	Center             []float64 `json:"center"`
}

// Bounds is the upright box around the polygon.
func (p BoundingPolygon) Bounds() (x, y, width, height float64) {
	if len(p.NormalizedVertices) == 0 {
		return 0, 0, 0, 0
	}
	left, top := math.Inf(1), math.Inf(1)
	right, bottom := math.Inf(-1), math.Inf(-1)
	for _, v := range p.NormalizedVertices {
		left, right = min(left, v.X), max(right, v.X)
		top, bottom = min(top, v.Y), max(bottom, v.Y)
	}
	return left, top, right - left, bottom - top
}

// Position names where the centre sits on a 3x3 grid, such as "top right". It uses
// the same thresholds as BoundingPolygon.position in core/models.py.
func (p BoundingPolygon) Position() string {
	if len(p.Center) < 2 {
		return ""
	}
	third := func(v float64, low, high string) string {
		switch {
		case v < 0.33:
			return low
		case v > 0.66:
			return high
		}
		return ""
	}
	column, row := third(p.Center[0], "left", "right"), third(p.Center[1], "top", "bottom")
	switch {
	case row == "" && column == "":
		return "center"
	case row == "":
		return column
	case column == "":
		return row
	}
	return row + " " + column
}

// Label is one image-level label.
type Label struct {
	Name       string  `json:"name"`
	Confidence float64 `json:"confidence"`
}

// Classification is the image-level result.
type Classification struct {
	ModelVersion string  `json:"model_version"`
	Labels       []Label `json:"labels"`
}

// Object is one detected object.
type Object struct {
	Name            string          `json:"name"`
	Confidence      float64         `json:"confidence"`
	BoundingPolygon BoundingPolygon `json:"bounding_polygon"`
}

// Detection is the object detection result.
type Detection struct {
	ModelVersion string   `json:"model_version"`
	Objects      []Object `json:"objects"`
}

// TextLine is one recognized line of text.
type TextLine struct {
	Text       string  `json:"text"`
	Confidence float64 `json:"confidence"`
}

// Text is the OCR result.
type Text struct {
	Lines []TextLine `json:"lines"`
}

// Face is one detected face.
type Face struct {
	Confidence      float64           `json:"confidence"`
	QualityScore    *float64          `json:"quality_score"`
	BoundingPolygon BoundingPolygon   `json:"bounding_polygon"`
	Landmarks       []json.RawMessage `json:"landmarks"`
}

// Faces is the face detection result.
type Faces struct {
	Faces []Face `json:"faces"`
}

// DocumentField is one extracted key and value.
type DocumentField struct {
	Label      string  `json:"label"`   // The service's key, such as InvoiceTotal.
	Printed    string  `json:"printed"` // The words on the page, empty when unknown.
	Value      string  `json:"value"`
	Confidence float64 `json:"confidence"`
}

// Title is what to call the field, as DocumentField.title in core/models.py.
func (f DocumentField) Title() string {
	return strings.TrimRight(strings.TrimSpace(cmp.Or(f.Printed, SplitWords(f.Label))), ":")
}

var wordStart = regexp.MustCompile(`([a-z])([A-Z])`)

// SplitWords turns a key such as InvoiceTotal into words.
func SplitWords(key string) string { return wordStart.ReplaceAllString(key, "$1 $2") }

// DocumentTable is one extracted table.
type DocumentTable struct {
	RowCount    int        `json:"row_count"`
	ColumnCount int        `json:"column_count"`
	HeaderRows  []string   `json:"header_rows"`
	BodyRows    [][]string `json:"body_rows"`
}

// Document is the document result.
type Document struct {
	Fields    []DocumentField   `json:"fields"`
	LineItems []Ordered[string] `json:"line_items"`
	Tables    []DocumentTable   `json:"tables"`
	PageCount int               `json:"page_count"`
}

// Analysis is the output of analyze and of the single-feature commands. A feature
// the CLI did not return is nil.
type Analysis struct {
	ImagePath      string          `json:"image_path"`
	Classification *Classification `json:"classification"`
	Detection      *Detection      `json:"detection"`
	Text           *Text           `json:"text"`
	Faces          *Faces          `json:"faces"`
	Document       *Document       `json:"document"`
	Errors         []string        `json:"errors"`
	Notices        []string        `json:"notices"`
	ElapsedSeconds float64         `json:"elapsed_seconds"`
	Insights       []string        `json:"insights"`
}

// Summary is the per-image roll-up.
type Summary struct {
	ObjectCount        int          `json:"object_count"`
	ObjectCounts       Ordered[int] `json:"object_counts"`
	OCRLineCount       int          `json:"ocr_line_count"`
	FaceCount          int          `json:"face_count"`
	DocumentFieldCount int          `json:"document_field_count"`
	DocumentTableCount int          `json:"document_table_count"`
}

// LabelChange is the top label on each side.
type LabelChange struct {
	Left    string `json:"left"`
	Right   string `json:"right"`
	Changed bool   `json:"changed"`
}

// FieldChange is a document field that differs. A nil side does not have the field.
type FieldChange struct {
	Title string  `json:"title"`
	Left  *string `json:"left"`
	Right *string `json:"right"`
}

// TableChange is a table cell that differs, or a whole row or table that one side
// lacks. Row 0 is the header row.
type TableChange struct {
	Kind     string  `json:"kind"` // cell, row or table
	Table    int     `json:"table"`
	Row      int     `json:"row"`
	Column   int     `json:"column"`
	Header   string  `json:"header"`
	RowLabel string  `json:"row_label"`
	Left     *string `json:"left"`
	Right    *string `json:"right"`
}

// ObjectChange is a place whose objects differ. A nil side has nothing there.
type ObjectChange struct {
	Where string  `json:"where"`
	Left  *string `json:"left"`
	Right *string `json:"right"`
}

// Comparison is the output of compare.
type Comparison struct {
	LeftImage         string      `json:"left_image"`
	RightImage        string      `json:"right_image"`
	SharedFeatures    []string    `json:"shared_features"`
	LeftOnlyFeatures  []string    `json:"left_only_features"`
	RightOnlyFeatures []string    `json:"right_only_features"`
	TopLabel          LabelChange `json:"top_label_change"`
	OCRSimilarity     *float64    `json:"ocr_similarity"`
	// ObjectChanges is empty when the images show different scenes, which have no
	// places in common. Then only the counts can be compared.
	ObjectChanges []ObjectChange `json:"object_changes"`
	FieldChanges  []FieldChange  `json:"document_field_changes"`
	TableChanges  []TableChange  `json:"document_table_changes"`
	Left          Summary        `json:"left_summary"`
	Right         Summary        `json:"right_summary"`
}

// Check is one sum the receipt workflow recomputed.
type Check struct {
	Check string `json:"check"`
	// Field is the document field holding the stated amount, empty for a table cell.
	Field    string `json:"field"`
	Stated   string `json:"stated"`
	Computed string `json:"computed"`
	OK       bool   `json:"ok"`
	Note     string `json:"note"` // What explains a failure, often empty.
}

// Receipt is the output of the receipt workflow.
type Receipt struct {
	Fields    Ordered[string]   `json:"fields"`
	PageCount int               `json:"page_count"`
	LineItems []Ordered[string] `json:"line_items"`
	Checks    []Check           `json:"checks"`
	// Reconciled is nil when there was nothing to check, which is not a pass.
	Reconciled *bool `json:"reconciled"`
}

// Shelf is the output of the shelf workflow.
type Shelf struct {
	ObjectCount      int              `json:"object_count"`
	Objects          Ordered[int]     `json:"objects"`
	LowestConfidence Ordered[float64] `json:"lowest_confidence"`
	Review           []string         `json:"review"`
	Notices          []string         `json:"notices"`
}

// Inspection is the output of the inspection workflow.
type Inspection struct {
	Classification []string     `json:"classification"`
	Detection      Ordered[int] `json:"detection"`
	Text           string       `json:"text"`
	Review         []string     `json:"review"`
	Notices        []string     `json:"notices"`
}

// ArchiveSearch is the output of the archive-search workflow.
type ArchiveSearch struct {
	Query   string `json:"query"`
	Matches []struct {
		Image string   `json:"image"`
		Hits  []string `json:"hits"`
	} `json:"matches"`
}

// Evaluation scores detections against hand labels. A score is nil when there was
// nothing to divide by, such as the precision of no predictions.
type Evaluation struct {
	TruePositives  int      `json:"true_positives"`
	FalsePositives int      `json:"false_positives"`
	FalseNegatives int      `json:"false_negatives"`
	Precision      *float64 `json:"precision"`
	Recall         *float64 `json:"recall"`
	F1             *float64 `json:"f1"`
	Confusions     []struct {
		Predicted  string  `json:"predicted"`
		Actual     string  `json:"actual"`
		Confidence float64 `json:"confidence"`
	} `json:"confusions"`
}

// Showcase is the output of showcase: every bundled image, analysed.
type Showcase struct {
	Gallery []struct {
		Filename   string      `json:"filename"`
		Insights   []string    `json:"insights"`
		Evaluation *Evaluation `json:"evaluation"`
	} `json:"gallery"`
	Comparison Comparison `json:"comparison"`
	Workflows  struct {
		Receipt Receipt `json:"receipt"`
	} `json:"workflows"`
}

// Decode parses one of the CLI's JSON documents.
func Decode[T any](data []byte) (T, error) {
	var value T
	if err := json.Unmarshal(data, &value); err != nil {
		return value, fmt.Errorf("unexpected JSON from the CLI: %w", err)
	}
	return value, nil
}
