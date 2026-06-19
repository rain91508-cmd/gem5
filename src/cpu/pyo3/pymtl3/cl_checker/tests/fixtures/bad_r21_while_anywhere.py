"""R21 violation: while loop anywhere in construct."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR21Component(Component):
    def construct(s):
        s._pending_req = None
        s._state_val = 0
        s._next_val = 0

        # R21 VIOLATION: while loop in CalleeIfcCL method
        def recv(msg):
            s._pending_req = msg
            i = 0
            while i < 10:  # R21 VIOLATION
                i += 1

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = s._pending_req if s._pending_req else 0
