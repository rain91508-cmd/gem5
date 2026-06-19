"""R20 violation: rdy() doesn't check pending buffer availability."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR20Component(Component):
    def construct(s):
        s._pending_req = None

        def recv(msg):
            s._pending_req = msg  # could silently overwrite

        # R20 VIOLATION: rdy=lambda: True doesn't check _pending_req
        s.recv = CalleeIfcCL(method=recv, rdy=lambda: True, Type=None)

        s._state_val = 0
        s._next_val = 0

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = s._pending_req if s._pending_req else 0
