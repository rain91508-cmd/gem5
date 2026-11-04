"""R_FV10 good case: a *lru*-named recency counter is not a permutation array.

ITLB shape: `_state_lru_clock` is an int touch clock and `_state_lru_counter`
is a per-entry touch counter (`[0] * N`).  Neither is initialized as a
permutation, so neither is a permutation array — the *lru* name alone must not
subject them to the permutation invariant (which forbids direct @update_ff
writes).  R_FV10 warns "recency-counter structure, not a permutation"; the
warning is the intended finding, an ERROR would be the bug.
"""

from pymtl3 import *


class FV10CounterLRU(Component):
    def construct(s, cfg_entries=4):
        s._state_lru_counter = [0] * cfg_entries
        s._state_lru_clock = 0

        @update_ff
        def up_commit():
            if s.reset:
                s._state_lru_counter = [0] * cfg_entries
                s._state_lru_clock = 0
            else:
                s._state_lru_clock = s._state_lru_clock + 1
                s._state_lru_counter[0] = s._state_lru_clock

        s.up_commit = up_commit
