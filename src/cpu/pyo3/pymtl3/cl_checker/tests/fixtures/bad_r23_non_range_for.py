"""R23 violation: non-range for loop."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR23Component(Component):
    def construct(s):
        s._pending_req = None
        s._state_val = 0
        s._next_val = 0
        s._state_queue = [1, 2, 3]

        def recv(msg):
            s._pending_req = msg
            total = 0
            # R23 VIOLATION: iterating over list, not range()
            for item in s._state_queue:  # R23 VIOLATION
                total += item

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
                s._state_queue = [1, 2, 3]
            else:
                s._state_val = s._pending_req if s._pending_req else 0
