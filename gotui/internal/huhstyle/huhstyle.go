// Package huhstyle holds the colours shared with the web studio and applies them to
// huh forms.
//
// The interface is grey, so every colour on screen belongs to a result. Result
// colours match core/marks.py: a class looks the same here and in the studio.
package huhstyle

import (
	"image/color"
	"os"

	"charm.land/huh/v2"
	"charm.land/lipgloss/v2"
	"golang.org/x/term"
)

// Interface greys.
var (
	Background = lipgloss.Color("#141414")
	Raised     = lipgloss.Color("#2a2a2a")
	Line       = lipgloss.Color("#353535")
	Text       = lipgloss.Color("#ededed")
	Muted      = lipgloss.Color("#a6a6a6")
)

// Result colours.
var (
	Right = lipgloss.Color("#8ce99a")
	Wrong = lipgloss.Color("#ff6f61")
	Field = lipgloss.Color("#2fc27a")
	Table = lipgloss.Color("#8f7bff")

	// Classes are coloured in order of first appearance.
	Classes = []color.Color{
		lipgloss.Color("#ffd23f"), lipgloss.Color("#4cc9f0"), lipgloss.Color("#ff7ab6"), lipgloss.Color("#8ce99a"),
		lipgloss.Color("#ff9f5a"), lipgloss.Color("#c0a6ff"), lipgloss.Color("#5eead4"), lipgloss.Color("#f1f0ea"),
	}
	TextLine = Classes[0]
	Face     = Classes[1]
)

// Accessible reports whether the user asked for screen-reader output.
func Accessible() bool { return os.Getenv("ACCESSIBLE") != "" }

// Interactive reports whether both ends are a terminal, so the full-screen UI can
// be answered and seen. /dev/null is a character device but not a terminal, so an
// os.ModeCharDevice check would be wrong here.
func Interactive() bool {
	return term.IsTerminal(int(os.Stdin.Fd())) && term.IsTerminal(int(os.Stdout.Fd()))
}

// Theme styles a huh form. A bar on the left marks the focused field, and the
// blurred bar is blank so nothing shifts when focus moves.
func Theme(bool) *huh.Styles {
	t := huh.ThemeBase(true)
	muted := lipgloss.NewStyle().Foreground(Muted)
	strong := lipgloss.NewStyle().Foreground(Text).Bold(true)

	focused := &t.Focused
	focused.Base = focused.Base.BorderForeground(Text)
	focused.Card = focused.Base
	focused.Title = strong
	focused.Description = muted
	focused.ErrorIndicator = focused.ErrorIndicator.Foreground(Wrong)
	focused.ErrorMessage = focused.ErrorMessage.Foreground(Wrong)

	focused.SelectSelector = focused.SelectSelector.Foreground(Text)
	focused.MultiSelectSelector = focused.MultiSelectSelector.Foreground(Text)
	focused.Option = muted
	focused.SelectedOption = lipgloss.NewStyle().Foreground(Text)
	focused.SelectedPrefix = focused.SelectedPrefix.Foreground(Text).SetString("[x] ")
	focused.UnselectedOption = muted
	focused.UnselectedPrefix = focused.UnselectedPrefix.Foreground(Muted)

	focused.FocusedButton = focused.FocusedButton.Foreground(Background).Background(Text)
	focused.BlurredButton = focused.BlurredButton.Foreground(Muted).Background(Raised)

	focused.TextInput.Cursor = lipgloss.NewStyle().Foreground(Text)
	focused.TextInput.Placeholder = muted
	focused.TextInput.Prompt = muted
	focused.TextInput.Text = lipgloss.NewStyle().Foreground(Text)

	t.Blurred = t.Focused
	t.Blurred.Base = t.Blurred.Base.BorderStyle(lipgloss.HiddenBorder())
	t.Blurred.Card = t.Blurred.Base
	t.Blurred.Title = lipgloss.NewStyle().Foreground(Text)
	t.Blurred.SelectSelector = t.Blurred.SelectSelector.Foreground(Muted)
	t.Blurred.MultiSelectSelector = lipgloss.NewStyle().SetString("  ")
	t.Blurred.FocusedButton = t.Blurred.FocusedButton.Foreground(Text).Background(Line)
	return t
}
