"""Replacement policy interface with Random and per-set LRU selection."""

from abc import ABC, abstractmethod
from random import Random

from src.config.cache import DEFAULT_REPLACEMENT_SEED


class ReplacementPolicy(ABC):
    """Define victim selection and reset for cache replacement policies."""

    @abstractmethod
    def reset(self) -> None:
        pass

    @abstractmethod
    def choose_victim(self, num_ways: int, *, set_index: int = 0) -> int:
        pass

    def touch(self, set_index: int, way: int) -> None:
        """Record a completed access; stateless policies need no update."""
        return None


class RandomReplacementPolicy(ReplacementPolicy):
    """Choose a way uniformly; invalid-line preference belongs to the cache."""

    def __init__(self, seed: int = DEFAULT_REPLACEMENT_SEED):
        self._seed = seed
        self._random = Random()
        self.reset()

    def reset(self) -> None:
        self._random.seed(self._seed)

    def choose_victim(self, num_ways: int, *, set_index: int = 0) -> int:
        return self._random.randrange(num_ways)


class LRUReplacementPolicy(ReplacementPolicy):
    """Evict the least recently used way within the requested set."""

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._access_number = 0
        self._last_used: dict[tuple[int, int], int] = {}  # (set, way) 的最近存取順序

    def touch(self, set_index: int, way: int) -> None:
        self._access_number += 1
        self._last_used[set_index, way] = self._access_number

    def choose_victim(self, num_ways: int, *, set_index: int = 0) -> int:
        return min(range(num_ways), key=lambda way: self._last_used.get((set_index, way), 0))
