"""R30 violation: Sub-component interfaces not exposed at parent level."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class SubComponent(Component):
    def construct(s):
        s.recv = CalleeIfcCL(method=s.recv_method, rdy=lambda: True, Type=None)
        s.send = CallerIfcCL(Type=None)

        def recv_method(msg):
            pass


class BadR30Component(Component):
    def construct(s):
        s._pending_req = None
        s._state_val = 0
        s._next_val = 0

        s.sub = SubComponent()

        # R30 VIOLATION: sub.send is connected via connect_extra() string pattern
        # but its sub-component interface name is NOT registered as exposed.
        # The string-based connect_extra only records the parent port, not the
        # sub-component interface.
        s.parent_send = CallerIfcCL(Type=None)
        connect_extra("s.parent_send //= s.sub.send")

        # sub.recv is not connected at all — purely internal, no R30 needed

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = s._pending_req if s._pending_req else 0
