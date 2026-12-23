"""Lazy set/way rows: materialize only the visible slice of cache storage."""

from bisect import bisect_left
from collections.abc import Sequence


class CacheRows(Sequence):
    def __init__(self, cache, indices):
        self.cache = cache
        self.indices = indices

    def __len__(self):
        return len(self.indices)

    def __getitem__(self, item):
        if isinstance(item, slice):
            return [self._row(index) for index in self.indices[item]]
        return self._row(self.indices[item])

    def _row(self, index):
        set_index, way = divmod(index, self.cache.config.associativity)
        return set_index, way, self.cache.sets[set_index][way]

    def position(self, index):
        if isinstance(self.indices, range):
            return index if 0 <= index < len(self.indices) else None
        offset = bisect_left(self.indices, index)
        return offset if offset < len(self.indices) and self.indices[offset] == index else None

    def __eq__(self, other):
        return len(self) == len(other) and all(a == b for a, b in zip(self, other, strict=True))
