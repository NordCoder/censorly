package normalization

import "strings"

// Normalize implements the shared, deliberately limited v1 normalization.
func Normalize(value string) string {
	var out strings.Builder
	space := false
	for _, r := range value {
		switch r {
		case ' ', '\t', '\n', '\r', '\v', '\f', '\u00a0':
			space = out.Len() > 0
			continue
		case 'Ё', 'ё':
			r = 'е'
		case '\u2010', '\u2011', '\u2013', '\u2014':
			r = '-'
		default:
			if r >= 'A' && r <= 'Z' || r >= 'А' && r <= 'Я' {
				r += 32
			}
		}
		if space {
			out.WriteByte(' ')
			space = false
		}
		out.WriteRune(r)
	}
	return out.String()
}
