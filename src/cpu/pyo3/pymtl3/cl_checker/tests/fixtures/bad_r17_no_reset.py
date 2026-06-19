"""R17 violation: state assigned without explicit reset."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR17Component(Component):
    def construct(s):
        s._pending_req = None
        s._next_val = 0
        s._state_counter = 0  # state_ prefix

        # R17 VIOLATION: _state_counter has no reset branch
        @update_ff
        def up_state():
            # Missing: if s.reset: s._state_counter = 0
            if s._pending_req is not None:
                s._state_counter = s._pending_req
            else:
                s._state_counter = 0

        def recv(msg):
            s._pending_req = msg

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)
