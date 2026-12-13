package storage

import (
	"container/list"
	"sync"

	"github.com/NordCoder/censorly/apps/server/internal/game"
)

// The byte budget counts encoded size, not actual heap usage.
// Entries are immutable and may be shared across concurrent sessions.
type cacheEntry struct {
	id     int64
	puzzle *game.Puzzle
	size   int
}

type puzzleCache struct {
	mu      sync.Mutex
	entries map[int64]*list.Element
	order   *list.List
	bytes   int
}

const cacheBytes = 16 << 20
const cacheCount = 8

func newPuzzleCache() *puzzleCache {
	return &puzzleCache{entries: make(map[int64]*list.Element), order: list.New()}
}

func (c *puzzleCache) get(id int64) *game.Puzzle {
	c.mu.Lock()
	defer c.mu.Unlock()
	if elem := c.entries[id]; elem != nil {
		c.order.MoveToFront(elem)
		return elem.Value.(cacheEntry).puzzle
	}
	return nil
}

func (c *puzzleCache) put(id int64, p *game.Puzzle, size int) {
	if size <= 0 || size > cacheBytes {
		return
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if elem := c.entries[id]; elem != nil {
		c.order.MoveToFront(elem)
		return
	}
	for c.order.Len() >= cacheCount || c.bytes+size > cacheBytes {
		elem := c.order.Back()
		old := elem.Value.(cacheEntry)
		delete(c.entries, old.id)
		c.bytes -= old.size
		c.order.Remove(elem)
	}
	c.entries[id] = c.order.PushFront(cacheEntry{id, p, size})
	c.bytes += size
}
