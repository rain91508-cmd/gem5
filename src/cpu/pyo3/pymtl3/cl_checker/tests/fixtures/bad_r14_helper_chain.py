"""R14 violation: State written through multi-level helper chain."""

from pymtl3 import *


class BadR14HelperChain(Component):
    """State variable written through multi-level helper chain."""

    def construct(s, cfg_init_val=0):
        s._cfg_init_val = cfg_init_val
        s._state_counter = cfg_init_val

        def _level2():
            s._state_counter = 1  # Line 13 - deepest level

        def _level1():
            _level2()  # Calls level2

        @update_ff
        def up_state():
            _level1()  # Calls level1 -> level2

        @update_ff
        def up_other():
            _level1()  # Calls same chain - R14 violation!
