"""R05 violation: while loop in @update_ff."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR05Component(Component):
    def construct(s):
        s._state_counter = 0  # state_ prefix

        @update_ff
        def up_count():
            if s.reset:
                s._state_counter = 0
            else:
                # BAD: while loop in @update_ff
                i = 0
                while i < 10:  # R05 VIOLATION
                    i += 1
                s._state_counter = i

        s._pending_req = None
        s._next_val = 0

        def recv(msg):
            s._pending_req = msg

        def recv_rdy():
            return s._pending_req is None  # proper rdy check

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)
