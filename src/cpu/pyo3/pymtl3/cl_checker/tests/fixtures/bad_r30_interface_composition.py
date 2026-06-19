"""R30 violation: Sub-component interfaces not exposed at parent level."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class SubComponent(Component):
    def construct(s):
        # These interfaces should be exposed at parent level
        s.recv = CalleeIfcCL(method=s.recv_method, rdy=lambda: True, Type=None)
        s.send = CallerIfcCL(Type=None)

        def recv_method(msg):
            pass


class BadR30Component(Component):
    def construct(s):
        s._pending_req = None
        s._state_val = 0
        s._next_val = 0

        # R30 VIOLATION: SubComponent has interfaces that are not exposed
        s.sub = SubComponent()

        # This component has its own interface but doesn't connect to sub's interfaces
        s.parent_recv = CalleeIfcCL(method=s.parent_recv_method, rdy=s.parent_recv_rdy, Type=None)

        def parent_recv_method(msg):
            s._pending_req = msg

        def parent_recv_rdy():
            return s._pending_req is None

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = s._pending_req if s._pending_req else 0
