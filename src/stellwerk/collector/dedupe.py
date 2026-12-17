"""Remember the last value written for every stop event and report only changes.

The feed is a full snapshot every ~10 s, but most stop predictions do not move between polls.
Writing only changes keeps the archive small while losing nothing: the state of any stop at any
poll can be reconstructed as the latest row at or before that poll (an as-of join).
"""

from __future__ import annotations

from collections.abc import Hashable
from dataclasses import dataclass, field


@dataclass
class ChangeTracker:
    """In-memory map ``key -> (value, last_seen)`` with time-based eviction.

    ``ttl_s`` must exceed the longest gap during which a live trip can vanish from the feed and
    come back; otherwise a returning trip is re-written once (harmless, just a duplicate).
    """

    ttl_s: float = 6 * 3600
    _state: dict[Hashable, tuple[Hashable, float]] = field(default_factory=dict)

    def changed(self, key: Hashable, value: Hashable, now: float) -> bool:
        """Record ``value`` for ``key``; return True if it differs from the stored one."""
        previous = self._state.get(key)
        self._state[key] = (value, now)
        return previous is None or previous[0] != value

    def evict(self, now: float) -> int:
        """Drop keys not seen for ``ttl_s`` seconds and return how many were dropped."""
        cutoff = now - self.ttl_s
        stale = [k for k, (_, seen) in self._state.items() if seen < cutoff]
        for key in stale:
            del self._state[key]
        return len(stale)

    def __len__(self) -> int:
        return len(self._state)
