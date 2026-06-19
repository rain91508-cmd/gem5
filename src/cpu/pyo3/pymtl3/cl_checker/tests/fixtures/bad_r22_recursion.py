"""R22 violation: recursive algorithm."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR22Component(Component):
    def construct(s):
        s._pending_req = None
        s._state_val = 0
        s._next_val = 0

        # R22 VIOLATION: recursive function
        def recursive_sum(n):
            if n <= 0:
                return 0
            return n + recursive_sum(n - 1)  # R22: recursive call

        def recv(msg):
            s._pending_req = msg
            recursive_sum(5)  # call the recursive function

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = s._pending_req if s._pending_req else 0
