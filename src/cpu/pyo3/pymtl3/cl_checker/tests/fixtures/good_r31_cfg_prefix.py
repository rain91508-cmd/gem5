"""Good R31: Component parameters with _cfg or cfg prefix."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class GoodR31Component(Component):
    def construct(s, _cfg_param1, cfg_param2, _cfg_max_entries=16):
        # R31 OK: parameters have _cfg or cfg prefix
        s._state_val = 0
        s._pending_req = None

        def recv(msg):
            s._pending_req = msg

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = s._pending_req if s._pending_req else 0
