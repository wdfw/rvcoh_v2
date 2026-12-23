"""Bounded repeat for held arrow keys, independent of simulation speed."""

import pygame

ARROW_KEYS = (pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT)
REPEAT_DELAY_MS = 350
REPEAT_INTERVAL_MS = 35


class ArrowRepeat:
    def __init__(self):
        self.clear()

    def clear(self):
        self.key = None
        self.next_at = 0

    def press(self, key, now):
        if self.key == key:
            return False  # Ignore duplicate OS key-downs; use one repeat clock.
        self.key = key
        self.next_at = now + REPEAT_DELAY_MS
        return True

    def release(self, key):
        if self.key == key:
            self.clear()

    def poll(self, now):
        if self.key is None or now < self.next_at:
            return None
        self.next_at += REPEAT_INTERVAL_MS
        if self.next_at <= now:
            self.next_at = now + REPEAT_INTERVAL_MS
        return self.key  # At most once per frame; never replay a stalled backlog.
