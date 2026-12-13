package storage

import (
	"testing"

	"github.com/NordCoder/censorly/apps/server/internal/game"
)

func TestBoundedPuzzleCache(t *testing.T) {
	c := newPuzzleCache()
	p := &game.Puzzle{Language: "ru"}
	for i := int64(1); i <= cacheCount; i++ {
		c.put(i, p, 1)
	}
	if c.get(1) != p {
		t.Fatal("cache miss")
	}
	c.put(9, p, 1)
	if c.get(2) != nil || c.get(1) != p {
		t.Fatal("LRU eviction failed")
	}
	c.put(10, p, cacheBytes+1)
	if c.get(10) != nil {
		t.Fatal("oversized entry cached")
	}
	c.put(11, p, cacheBytes)
	if c.order.Len() != 1 || c.bytes != cacheBytes || c.get(11) != p {
		t.Fatal("byte budget not enforced")
	}
}
