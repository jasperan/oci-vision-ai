package gallery

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// writeManifest creates a minimal checkout containing the gallery manifest at the
// path Load expects.
func writeManifest(t *testing.T, body string) string {
	t.Helper()
	root := t.TempDir()
	path := filepath.Join(root, ManifestRelPath)
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatalf("mkdir: %v", err)
	}
	if err := os.WriteFile(path, []byte(body), 0o644); err != nil {
		t.Fatalf("write manifest: %v", err)
	}
	return root
}

const manifestBody = `{
  "images": [
    {"id": "street_dogs", "filename": "street_dogs.jpg", "title": "Street dogs", "features": ["classification", "detection"],
     "provenance": {"kind": "recorded", "source": "OCI Vision"}},
    {"id": "departures_board", "filename": "departures_board.jpg", "title": "Departures board", "features": ["text"],
     "provenance": {"kind": "stand-in", "source": "Rendered layout"}}
  ]
}`

func TestLoadReadsTheReposOwnManifest(t *testing.T) {
	root := writeManifest(t, manifestBody)

	entries, err := Load(root)
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	if len(entries) != 2 {
		t.Fatalf("entries = %d, want 2", len(entries))
	}
	dogs, board := entries[0], entries[1]
	if dogs.Filename != "street_dogs.jpg" || dogs.Title != "Street dogs" {
		t.Errorf("first entry = %+v", dogs)
	}
	if !dogs.Has("detection") || !dogs.Has("text", "classification") || dogs.Has("document") {
		t.Errorf("features = %v", dogs.Features)
	}
	// Only a recorded response may be presented as OCI output.
	if got := dogs.Provenance.Note(); got != "recorded OCI response" {
		t.Errorf("recorded note = %q", got)
	}
	if got := board.Provenance.Note(); !strings.Contains(got, "not an OCI response") {
		t.Errorf("stand-in note = %q", got)
	}
}

func TestFindResolvesNamesTheWayDemoModeDoes(t *testing.T) {
	entries, err := Load(writeManifest(t, manifestBody))
	if err != nil {
		t.Fatal(err)
	}
	for _, image := range []string{"street_dogs.jpg", "street_dogs", " street_dogs.jpg ", "/some/where/street_dogs.jpg"} {
		if entry, ok := Find(entries, image); !ok || entry.ID != "street_dogs" {
			t.Errorf("Find(%q) = %+v, %v", image, entry, ok)
		}
	}
	for _, image := range []string{"", "/tmp/photo.jpg"} {
		if entry, ok := Find(entries, image); ok {
			t.Errorf("Find(%q) = %+v, want nothing", image, entry)
		}
	}
}

func TestLoadReportsAMissingManifest(t *testing.T) {
	if _, err := Load(t.TempDir()); err == nil {
		t.Fatal("a missing manifest must be reported so the caller can fall back")
	}
}

func TestLoadReportsMalformedJSON(t *testing.T) {
	root := writeManifest(t, `{"images": [`)
	if _, err := Load(root); err == nil {
		t.Fatal("malformed JSON must be reported")
	}
}

// TestFindProjectRootWalksUpFromAWorkingDirectory pins the search that lets a
// binary built anywhere still find the checkout.
func TestFindProjectRootWalksUpFromAWorkingDirectory(t *testing.T) {
	root := writeManifest(t, manifestBody)
	nested := filepath.Join(root, "gotui", "cmd", "oci-vision-tui")
	if err := os.MkdirAll(nested, 0o755); err != nil {
		t.Fatalf("mkdir: %v", err)
	}

	t.Chdir(nested)
	found, _ := filepath.EvalSymlinks(FindProjectRoot())
	if want, _ := filepath.EvalSymlinks(root); found != want {
		t.Fatalf("FindProjectRoot = %q, want %q", found, want)
	}
}

// TestWalkUpReturnsEmptyOutsideACheckout documents the fallback contract: an empty
// string means "no picker", never an error the user has to fix.
func TestWalkUpReturnsEmptyOutsideACheckout(t *testing.T) {
	if got := walkUp(t.TempDir()); got != "" {
		t.Fatalf("walkUp = %q, want empty outside a checkout", got)
	}
}
