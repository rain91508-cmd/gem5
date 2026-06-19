"""Good CL model - no violations should be found."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class GoodComponent(Component):
    def construct(s, max_entries=16):
        # Proper prefix naming
        s._pending_req = None           # pending_ prefix
        s._next_state = 0              # next_ prefix
        s._state_counter = 0           # state_ prefix
        s._state_buffer = [0] * max_entries  # state_ prefix

        # Interface declarations with proper rdy()
        s.recv = CalleeIfcCL(method=s.recv_method, rdy=s.recv_rdy, Type=None)
        s.send = CallerIfcCL(Type=None)

        # @update_ff with proper reset
        @update_ff
        def up_foo():
            if s.reset:
                s._state_counter = 0
                s._state_buffer = [0] * max_entries
            else:
                s._state_counter = s._next_state

        # @update_once only writes next_ vars and pending_ vars
        @update_once
        def up_process():
            # OK: writing pending_ var
            if s._pending_req is not None:
                s._pending_req = None
            # OK: writing next_ var
            s._next_state = s._state_counter + 1
            # OK: calling CallerIfcCL
            if s.send.rdy():
                pass  # s.send(req)

        # CalleeIfcCL method only writes pending_ vars
        def recv_method(msg):
            s._pending_req = msg  # OK: pending_ var

        # Good rdy() check - properly checks pending buffer
        def recv_rdy():
            return s._pending_req is None  # checks pending buffer
