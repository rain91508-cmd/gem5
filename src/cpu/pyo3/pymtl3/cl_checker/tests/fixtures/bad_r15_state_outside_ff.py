"""R15 violation: state mutation outside @update_ff."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR15Component(Component):
    def construct(s):
        s._state_counter = 0  # state_ prefix
        s._pending_req = None

        def recv(msg):
            s._pending_req = msg
            # R15 VIOLATION: state var written in callee method
            s._state_counter = msg  # should only write pending_

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_once
        def up_process():
            # R15 VIOLATION: writing state var in @update_once
            s._state_counter += 1  # should only write next_ or pending_

        s._next_val = 0

        @update_ff
        def up_state():
            if s.reset:
                s._state_counter = 0
            else:
                s._state_counter = s._pending_req if s._pending_req else 0
