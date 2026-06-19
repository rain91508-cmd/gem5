"""R16 violation: interface call in @update_ff."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR16Component(Component):
    def construct(s):
        s.send = CallerIfcCL(Type=None)
        s._pending_req = None
        s._state_counter = 0

        @update_ff
        def up_state():
            if s.reset:
                s._state_counter = 0
            else:
                # R16 VIOLATION: calling CallerIfcCL in @update_ff
                if s.send.rdy():
                    s.send(None)  # interface call not allowed in @update_ff
                s._state_counter += 1

        def recv(msg):
            s._pending_req = msg

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)
