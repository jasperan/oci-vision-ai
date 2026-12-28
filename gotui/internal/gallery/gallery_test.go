package gallery

import (
	"os"
	"path/filepath"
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
    {"id": "waterhole", "filename": "waterhole.jpg", "title": "Waterhole", "features": ["classification", "detection"],
     "credit": {"author": "Pavel Špindler", "url": "https://example.org/photo", "license": "CC BY 3.0",
                "license_url": "https://example.org/license", "changes": "resized"}},
    {"id": "departures_board", "filename": "departures_board.jpg", "title": "Departures board", "features": ["text"]}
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
	waterhole := entries[0]
	if waterhole.Filename != "waterhole.jpg" || waterhole.Title != "Waterhole" {
		t.Errorf("first entry = %+v", waterhole)
	}
	if !waterhole.Has("detection") || !waterhole.Has("text", "classification") || waterhole.Has("document") {
		t.Errorf("features = %v", waterhole.Features)
	}
	// The license asks for all of these.
	want := Credit{"Pavel Špindler", "https://example.org/photo", "CC BY 3.0", "https://example.org/license", "resized"}
	if waterhole.Credit != want {
		t.Errorf("credit = %+v, want %+v", waterhole.Credit, want)
	}
}

func TestFindResolvesNamesTheWayDemoModeDoes(t *testing.T) {
	entries, err := Load(writeManifest(t, manifestBody))
	if err != nil {
		t.Fatal(err)
	}
	for _, image := range []string{"waterhole.jpg", "waterhole", " waterhole.jpg ", "/some/where/waterhole.jpg"} {
		if entry, ok := Find(entries, image); !ok || entry.ID != "waterhole" {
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
