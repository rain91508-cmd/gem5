"""R19 violation: Non-pending var written in helper called from CalleeIfcCL."""

from pymtl3 import *


class BadR19HelperInCallee(Component):
    """Non-pending variable written through helper in CalleeIfcCL method."""

    def construct(s, cfg_init_val=0, cfg_next_init=0):
        s._cfg_init_val = cfg_init_val
        s._cfg_next_init = cfg_next_init
        s._state_counter = cfg_init_val
        s._next_val = cfg_next_init
        s._pending_req = None

        def _write_state():
            s._state_counter = 1  # Line 14 - R19 violation!

        def _write_next():
            s._next_val = 1  # Line 17 - R19 warning

        @non_blocking
        def recv(req):
            _write_state()  # Calls helper - R19 violation
            _write_next()   # Calls helper - R19 warning

        def recv_rdy():
            return True

        @update_ff
        def up_state():
            s._state_counter = 0

        @update_once
        def up_compute():
            s._next_val = 0
