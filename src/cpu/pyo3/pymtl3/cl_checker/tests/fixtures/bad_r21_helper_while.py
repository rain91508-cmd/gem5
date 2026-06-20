"""R21 violation: While loop in helper function called from CalleeIfcCL method."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR21HelperWhile(Component):
    """While loop in helper function called from CalleeIfcCL method."""

    def construct(s):
        s._pending_counter = 0

        # Helper function with while loop
        def _helper():
            while s._pending_counter < 10:  # R21 VIOLATION: while loop
                s._pending_counter += 1

        def recv_rdy():
            return s._pending_counter < 10

        def recv(msg):
            _helper()  # Calls helper that has while loop

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_ff
        def up_state():
            pass

        @update_once
        def up_once():
            pass
