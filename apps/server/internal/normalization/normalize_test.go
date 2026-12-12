package normalization

import (
	"encoding/json"
	"os"
	"testing"
)

func TestSharedFixtures(t *testing.T) {
	data, err := os.ReadFile("../../../../contracts/normalization.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases []struct{ Input, Expected string }
	if err := json.Unmarshal(data, &cases); err != nil {
		t.Fatal(err)
	}
	for _, tc := range cases {
		if got := Normalize(tc.Input); got != tc.Expected {
			t.Errorf("Normalize(%q) = %q; want %q", tc.Input, got, tc.Expected)
		}
	}
}
