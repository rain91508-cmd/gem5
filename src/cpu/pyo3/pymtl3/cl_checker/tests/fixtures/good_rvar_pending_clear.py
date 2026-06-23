"""Good: pending_ with clear in @update_ff else (assign back to init value)."""
from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL


class GoodRVarPendingClear(Component):
    def construct(s):
        s._pending_data = 0     # initial = 0

        def recv(msg):
            s._pending_data = msg  # non-clear write in callee

        def recv_rdy():
            return s._pending_data == 0

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_ff
        def up():
            if s.reset:
                s._pending_data = 0
            else:
                if s._pending_data != 0:
                    s._state_val = s._pending_data
                    s._pending_data = 0  # clear back to init -> OK

        s._state_val = 0
