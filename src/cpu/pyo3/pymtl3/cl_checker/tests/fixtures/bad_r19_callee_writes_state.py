"""R19 violation: CalleeIfcCL method writes non-pending var."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR19Component(Component):
    def construct(s):
        s._pending_req = None
        s.counter = 0  # R_VAR: no pending_/next_/state_ prefix

        # R19 VIOLATION: CalleeIfcCL method writes state var
        def recv(msg):
            s._pending_req = msg
            s.counter = msg  # R19: should only write pending_*

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        s._state_val = 0
        s._next_val = 0

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = s._pending_req if s._pending_req else 0
