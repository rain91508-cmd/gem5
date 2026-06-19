"""R14b violation: next var written in multiple @update_once blocks."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR14bComponent(Component):
    def construct(s):
        s._next_val = 0  # next_ prefix
        s._pending_req = None
        s._state_counter = 0

        @update_once
        def up_inc():
            s._next_val = 1  # R14b VIOLATION

        @update_once
        def up_dec():
            s._next_val = 2  # R14b VIOLATION

        @update_ff
        def up_state():
            if s.reset:
                s._state_counter = 0
            else:
                s._state_counter = s._next_val

        def recv(msg):
            s._pending_req = msg

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)
