"""R05 violation: While loop in helper function called from @update_ff."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR05HelperWhile(Component):
    """While loop in helper function called from @update_ff."""

    def construct(s):
        s._state_counter = 0

        # Helper function with while loop
        def _process():
            while s._state_counter < 10:  # R05 VIOLATION: while loop
                s._state_counter += 1

        @update_ff
        def up_count():
            _process()  # Calls helper that has while loop
            # Reset happens in same function to avoid R14
            if s.reset:
                s._state_counter = 0

        @update_once
        def up_once():
            pass

        def recv_rdy():
            return True

        def recv(msg):
            pass

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)
