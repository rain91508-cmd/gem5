"""R18 violation: CallerIfcCL call in CalleeIfcCL method."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR18Component(Component):
    def construct(s):
        s.send = CallerIfcCL(Type=None)
        s._pending_req = None
        s._state_counter = 0

        def recv(msg):
            s._pending_req = msg
            # R18 VIOLATION: calling CallerIfcCL in CalleeIfcCL method
            if s.send.rdy():
                s.send(msg)  # not allowed in callee

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        s._next_val = 0

        @update_ff
        def up_state():
            if s.reset:
                s._state_counter = 0
            else:
                s._state_counter = s._pending_req if s._pending_req else 0
