"""R16 violation: Interface call in helper function called from @update_ff."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR16HelperIfcCall(Component):
    """Interface call in helper function called from @update_ff."""

    def construct(s):
        s.send = CallerIfcCL(Type=None)
        s._pending_req = None

        # Helper function with interface call
        def _helper():
            if s._pending_req is not None:
                s.send(s._pending_req)  # R16 VIOLATION: interface call in @update_ff

        @update_ff
        def up_state():
            _helper()  # Calls helper that has interface call

        # Reset in @update_ff reset branch to avoid R17
        @update_ff
        def up_reset():
            if s.reset:
                s._pending_req = None

        @update_once
        def up_once():
            pass

        def recv_rdy():
            return s._pending_req is None  # Check pending to avoid R20

        def recv(msg):
            s._pending_req = msg

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)
