"""R27 violation: CalleeIfcCL without explicit rdy()."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR27Component(Component):
    def construct(s):
        s._pending_req = None
        s._state_val = 0  # state_ prefix
        s._next_val = 0

        # R27 VIOLATION: CalleeIfcCL without rdy=
        s.recv = CalleeIfcCL(method=s.recv_method, Type=None)

        def recv_method(msg):
            s._pending_req = msg

        def recv_rdy():
            return s._pending_req is None

        # Use s.recv_rdy as the rdy function (wired separately)
        # This is the R27 violation: the interface has no inline rdy

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = s._pending_req if s._pending_req else 0
