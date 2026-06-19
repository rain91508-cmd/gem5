"""R14a violation: pending var written in multiple CalleeIfcCL methods."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR14aComponent(Component):
    def construct(s):
        s._pending_req = None  # pending_ prefix

        # Two CalleeIfcCL methods writing the same pending var
        def recv_a(msg):
            s._pending_req = msg  # R14a VIOLATION

        def recv_b(msg):
            s._pending_req = msg  # R14a VIOLATION

        def recv_a_rdy():
            return s._pending_req is None

        def recv_b_rdy():
            return s._pending_req is None

        s.recv_a = CalleeIfcCL(method=recv_a, rdy=recv_a_rdy, Type=None)
        s.recv_b = CalleeIfcCL(method=recv_b, rdy=recv_b_rdy, Type=None)

        s._state_counter = 0
        s._next_val = 0

        @update_ff
        def up_state():
            if s.reset:
                s._state_counter = 0
            else:
                s._state_counter = s._pending_req if s._pending_req else 0
