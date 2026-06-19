"""R14 violation: State written through helper chain in multiple @update_ff."""

from pymtl3 import *


class BadR14HelperMultiWriter(Component):
    """State variable written in helper called from multiple @update_ff blocks."""

    def construct(s, cfg_init_val=0):
        s._cfg_init_val = cfg_init_val
        s._state_counter = cfg_init_val

        def _helper():
            s._state_counter = 1  # Line 14

        @update_ff
        def up_main():
            _helper()  # Calls helper

        @update_ff
        def up_aux():
            _helper()  # Calls same helper - R14 violation!
