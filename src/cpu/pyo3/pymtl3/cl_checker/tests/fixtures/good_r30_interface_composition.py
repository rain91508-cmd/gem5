"""Good R30: Sub-component interfaces properly exposed at parent level."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class SubComponent(Component):
    def construct(s):
        s.recv = CalleeIfcCL(method=s.recv_method, rdy=lambda: True, Type=None)
        s.send = CallerIfcCL(Type=None)

        def recv_method(msg):
            pass


class GoodR30Component(Component):
    def construct(s):
        s._pending_req = None
        s._state_val = 0
        s._next_val = 0

        s.sub = SubComponent()

        # R30 OK: Expose sub-component interfaces at parent level
        s.sub_recv = CalleeIfcCL(method=s.sub_recv_method, rdy=s.sub_recv_rdy, Type=None)
        s.sub_send = CallerIfcCL(Type=None)

        # Connect parent interfaces to sub-component interfaces
        connect(s.sub_recv, s.sub.recv)
        connect(s.sub_send, s.sub.send)

        def sub_recv_method(msg):
            s._pending_req = msg

        def sub_recv_rdy():
            return s._pending_req is None

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = s._pending_req if s._pending_req else 0
