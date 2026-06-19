"""R14 violation: state var written in multiple @update_ff blocks."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR14Component(Component):
    def construct(s):
        s._state_counter = 0  # state_ prefix

        # Two @update_ff blocks both writing _state_counter
        @update_ff
        def up_inc():
            if s.reset:
                s._state_counter = 0
            else:
                s._state_counter += 1  # R14 VIOLATION

        @update_ff
        def up_dec():
            if s.reset:
                s._state_counter = 0
            else:
                s._state_counter -= 1  # R14 VIOLATION

        s._pending_req = None
        s._next_val = 0

        def recv(msg):
            s._pending_req = msg

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)
