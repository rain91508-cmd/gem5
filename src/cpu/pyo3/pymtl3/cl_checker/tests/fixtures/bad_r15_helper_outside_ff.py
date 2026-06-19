"""R15 violation: State written in helper called from @update_once."""

from pymtl3 import *


class BadR15HelperOutsideFF(Component):
    """State variable written through helper in @update_once (not @update_ff)."""

    def construct(s, cfg_init_val=0):
        s._cfg_init_val = cfg_init_val
        s._state_counter = cfg_init_val
        s._pending_req = None

        def _write_state():
            s._state_counter = 1  # Line 13 - R15 violation!

        @update_once
        def up_compute():
            _write_state()  # Calls helper at line 18

        @update_ff
        def up_state():
            pass

        @non_blocking
        def recv(req):
            s._pending_req = req

        def recv_rdy():
            return True
