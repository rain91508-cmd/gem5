"""R26 violation: direct sub-component method call instead of interface."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class SimpleSubComponent(Component):
    def construct(s):
        s._internal_val = 0
        def method():
            s._internal_val = 1
        s.some_method = method


class BadR26Component(Component):
    def construct(s):
        s._pending_req = None
        s._state_val = 0  # state_ prefix
        s._next_val = 0
        s.sub = SimpleSubComponent()

        @update_once
        def up_process():
            # R26 VIOLATION: direct method call on sub-component
            s.sub.some_method()  # R26 VIOLATION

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
