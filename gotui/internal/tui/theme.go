package tui

import (
	"fmt"
	"image/color"
	"strconv"
	"strings"

	"charm.land/lipgloss/v2"
	"github.com/charmbracelet/x/ansi"

	"github.com/jasperan/oci-vision-ai/gotui/internal/huhstyle"
)

// minWidth is the narrowest text column drawn. A smaller terminal clips it.
const minWidth = 20

// plainWidth stands in for "no limit": a pipe wants whole lines, not cut ones.
const plainWidth = 100_000

// page draws results for one column width. A plain page has no colour, swatches or
// bars, which would be noise in a pipe or a screen reader.
type page struct {
	width int
	plain bool
}

type painter func(string) string

func (p page) ink(c color.Color) painter {
	if p.plain {
		return nil
	}
	style := lipgloss.NewStyle().Foreground(c)
	return func(s string) string { return style.Render(s) }
}

func (p page) muted() painter { return p.ink(huhstyle.Muted) }

func paint(with painter, s string) string {
	if with == nil || s == "" {
		return s
	}
	return with(s)
}

// swatch marks a row or a section with its result colour.
func (p page) swatch(c color.Color) cell {
	if p.plain {
		return cell{}
	}
	return cell{text: "■", paint: p.ink(c)}
}

// bar draws a confidence.
func (p page) bar(confidence float64, c color.Color) cell {
	const cells = 20
	if p.plain {
		return cell{}
	}
	filled := int(min(max(confidence, 0), 1)*cells + 0.5)
	return cell{text: strings.Repeat("━", filled), paint: p.ink(c), optional: true}
}

// heading is a page title with a quiet note after it.
func (p page) heading(title, note string) string {
	if !p.plain {
		title = lipgloss.NewStyle().Bold(true).Render(title)
	}
	if note != "" {
		title += "  " + paint(p.muted(), note)
	}
	return ansi.Truncate(title, p.width, "…")
}

// section is a heading with its body indented below.
func (p page) section(title, note, body string) string {
	head := p.heading(title, note)
	if body == "" {
		return head
	}
	return head + "\n  " + strings.ReplaceAll(body, "\n", "\n  ")
}

// inner is the width available inside a section.
func (p page) inner() int { return max(p.width-2, 1) }

// lines wraps each item to the section width, indenting continuation lines.
func (p page) lines(items []string) string {
	out := make([]string, len(items))
	for i, item := range items {
		if ansi.StringWidth(item) > p.inner() {
			item = strings.ReplaceAll(ansi.Wrap(item, max(p.inner()-2, 1), ""), "\n", "\n  ")
		}
		out[i] = item
	}
	return strings.Join(out, "\n")
}

// cell is one table cell. Its text is measured, then painted.
type cell struct {
	text  string
	paint painter
	right bool
	// A column of optional cells is dropped when the table does not fit. A column of
	// whole cells is cut only after all the others.
	optional, whole bool
}

// table aligns rows into columns, two spaces apart. Columns that are empty in every
// row are dropped, and the widest are cut first when the page is too narrow.
func (p page) table(rows [][]cell) string {
	var widths []int
	var optional, whole []bool
	for _, row := range rows {
		for i, c := range row {
			if i == len(widths) {
				widths, optional, whole = append(widths, 0), append(optional, false), append(whole, false)
			}
			widths[i] = max(widths[i], ansi.StringWidth(c.text))
			optional[i] = optional[i] || c.optional
			whole[i] = whole[i] || c.whole
		}
	}

	excess := -2 - p.inner()
	for _, width := range widths {
		if width > 0 {
			excess += width + 2
		}
	}
	for i, width := range widths {
		if excess > 0 && optional[i] && width > 0 {
			widths[i], excess = 0, excess-width-2
		}
	}
	for _, spare := range []bool{true, false} {
		for ; excess > 0; excess-- {
			widest := -1
			for i, width := range widths {
				if width > 1 && !(spare && whole[i]) && (widest < 0 || width > widths[widest]) {
					widest = i
				}
			}
			if widest < 0 {
				break
			}
			widths[widest]--
		}
	}

	out := make([]string, len(rows))
	for i, row := range rows {
		var line strings.Builder
		gap := 0 // Spaces owed before the next cell, so no row ends in blanks.
		for column, c := range row {
			width := widths[column]
			if width == 0 {
				continue
			}
			text := ansi.Truncate(c.text, width, "…")
			pad := width - ansi.StringWidth(text)
			if text == "" {
				gap += width + 2
				continue
			}
			if c.right {
				gap, pad = gap+pad, 0
			}
			line.WriteString(strings.Repeat(" ", gap))
			line.WriteString(paint(c.paint, text))
			gap = pad + 2
		}
		out[i] = ansi.Truncate(line.String(), p.inner(), "")
	}
	return strings.Join(out, "\n")
}

// row is a table row of unstyled cells.
func row(texts ...string) []cell {
	cells := make([]cell, len(texts))
	for i, text := range texts {
		cells[i].text = text
	}
	return cells
}

// percent renders a 0..1 confidence the way the CLI does.
func percent(confidence float64) string {
	return strconv.FormatFloat(confidence*100, 'f', 1, 64) + "%"
}

// count renders "1 field" or "7 fields".
func count(n int, noun string) string {
	if n != 1 {
		noun += "s"
	}
	return strconv.Itoa(n) + " " + noun
}

// signed renders a change, so a decrease never reads as an increase.
func signed(n int) string {
	if n == 0 {
		return "0"
	}
	return fmt.Sprintf("%+d", n)
}
