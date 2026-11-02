"""R32 exemption: calls through a config-injected callable are not external calls.

`s._cfg_mem_read` is assigned once in construct from a construct parameter — it is a
configuration value (R_VAR/R31 prefix), not component state — so `s._cfg_mem_read(...)`
is not "an external function not defined in construct". The public `s.cfg_*` spelling
is exempt for the same reason.

Calls to module-level functions, dataclass constructors and sub-component methods are
NOT exempt; see bad_r32_external_calls.py.
"""

from pymtl3 import *


class CfgCallable(Component):
    def construct(s, cfg_mem_read=None, cfg_lookup=None):
        # Configuration callables injected by construct (not state).
        s._cfg_mem_read = cfg_mem_read
        s.cfg_lookup = cfg_lookup
        s._cfg_limit = 4

        s._state_pte = 0
        s._next_pte = 0
        s._state_tag = 0
        s._next_tag = 0

        @update_once
        def up_walk():
            if s._cfg_mem_read is None:
                s._next_pte = 0
            else:
                s._next_pte = s._cfg_mem_read(0x1000) & ((1 << 64) - 1)

        s.up_walk = up_walk

        @update_once
        def up_lookup():
            if s.cfg_lookup is None:
                s._next_tag = 0
            else:
                s._next_tag = s.cfg_lookup(s._state_pte) & (s._cfg_limit - 1)

        s.up_lookup = up_lookup

        @update_ff
        def up_commit():
            if s.reset:
                s._state_pte = 0
                s._state_tag = 0
                s._next_pte = 0
                s._next_tag = 0
            else:
                s._state_pte = s._next_pte
                s._state_tag = s._next_tag

        s.up_commit = up_commit
