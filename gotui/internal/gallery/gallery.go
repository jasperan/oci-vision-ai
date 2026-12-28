// Package gallery reads the bundled demo images from
// src/oci_vision/gallery/manifest.json, because `oci-vision gallery` has no JSON
// output. Without the manifest the forms fall back to a typed path.
package gallery

import (
	"encoding/json"
	"fmt"
	"os"
	"path"
	"path/filepath"
	"slices"
	"strings"
)

// ManifestRelPath is the gallery manifest, relative to the project root.
var ManifestRelPath = filepath.Join("src", "oci_vision", "gallery", "manifest.json")

// Entry is one bundled image.
type Entry struct {
	ID          string   `json:"id"`
	Filename    string   `json:"filename"`
	Title       string   `json:"title"`
	Description string   `json:"description"`
	Features    []string `json:"features"`
	Credit      Credit   `json:"credit"`
}

// Credit names the photographer and the license, which some licenses require.
type Credit struct {
	Author     string `json:"author"`
	URL        string `json:"url"`
	License    string `json:"license"`
	LicenseURL string `json:"license_url"` // Empty for the public domain.
	Changes    string `json:"changes"`
}

// Has reports whether the image has a bundled response for any of the features.
func (e Entry) Has(features ...string) bool {
	return slices.ContainsFunc(features, func(feature string) bool { return slices.Contains(e.Features, feature) })
}

// Load reads the gallery manifest under projectRoot.
func Load(projectRoot string) ([]Entry, error) {
	data, err := os.ReadFile(filepath.Join(projectRoot, ManifestRelPath))
	if err != nil {
		return nil, fmt.Errorf("read gallery manifest: %w", err)
	}
	var manifest struct {
		Images []Entry `json:"images"`
	}
	if err := json.Unmarshal(data, &manifest); err != nil {
		return nil, fmt.Errorf("decode gallery manifest: %w", err)
	}
	return manifest.Images, nil
}

// Find resolves an image by file name or id, which is how demo mode resolves it.
func Find(entries []Entry, image string) (Entry, bool) {
	base := path.Base(strings.TrimSpace(image))
	stem := strings.TrimSuffix(base, path.Ext(base))
	for _, entry := range entries {
		if base == entry.Filename || stem == entry.ID {
			return entry, true
		}
	}
	return Entry{}, false
}

// FindProjectRoot looks for the checkout that owns the manifest, upwards from the
// working directory and then from the executable. Empty means not found.
func FindProjectRoot() string {
	if wd, err := os.Getwd(); err == nil {
		if root := walkUp(wd); root != "" {
			return root
		}
	}
	if executable, err := os.Executable(); err == nil {
		return walkUp(filepath.Dir(executable))
	}
	return ""
}

func walkUp(dir string) string {
	for {
		if _, err := os.Stat(filepath.Join(dir, ManifestRelPath)); err == nil {
			return dir
		}
		parent := filepath.Dir(dir)
		if parent == dir {
			return ""
		}
		dir = parent
	}
}
