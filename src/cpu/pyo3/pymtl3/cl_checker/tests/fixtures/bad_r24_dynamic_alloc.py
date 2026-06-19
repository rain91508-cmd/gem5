"""R24 violation: dynamic list operations."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR24Component(Component):
    def construct(s):
        s._pending_req = None
        s._state_val = 0
        s._next_val = 0
        s._state_queue = [0] * 16

        @update_once
        def up_process():
            # R24 VIOLATION: dynamic append
            s._state_queue.append(1)  # R24 VIOLATION

        def recv(msg):
            s._pending_req = msg

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
                s._state_queue = [0] * 16
            else:
                s._state_val = s._pending_req if s._pending_req else 0
