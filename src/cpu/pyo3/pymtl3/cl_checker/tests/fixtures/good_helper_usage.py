"""Good case: Proper use of helper functions."""

from pymtl3 import *


class GoodHelperUsage(Component):
    """Helper functions used correctly - no violations."""

    def construct(s, cfg_size=8, cfg_init_val=0, cfg_next_init=0):
        s._cfg_size = cfg_size
        s._cfg_init_val = cfg_init_val
        s._cfg_next_init = cfg_next_init
        s._pending_req = None
        s._state_counter = cfg_init_val
        s._next_val = cfg_next_init

        # Helper for pending operations
        def _handle_pending():
            if s._pending_req is not None:
                s._pending_req = None

        # Helper for state computation
        def _compute_next():
            s._next_val = s._state_counter + 1

        # Helper for state update
        def _update_state():
            s._state_counter = s._next_val

        # CalleeIfcCL - only writes pending
        @non_blocking
        def recv(req):
            s._pending_req = req  # OK: pending in callee
            _handle_pending()     # OK: clearing to None

        def recv_rdy():
            return True

        # @update_once - only writes next
        @update_once
        def up_compute():
            _compute_next()  # OK: next in update_once

        # @update_ff - only writes state
        @update_ff
        def up_state():
            _update_state()  # OK: state in update_ff
