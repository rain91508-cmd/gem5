"""R_VAR violation: next_ prefix but written in callee method."""
from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL


class BadRVarNextInCallee(Component):
    def construct(s):
        s._next_data = 0

        def recv(msg):
            s._next_data = msg  # next_ written in callee -> should be pending_

        def recv_rdy():
            return s._next_data == 0

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_ff
        def up():
            if s.reset:
                s._next_data = 0
            else:
                s._next_data = s._next_data
