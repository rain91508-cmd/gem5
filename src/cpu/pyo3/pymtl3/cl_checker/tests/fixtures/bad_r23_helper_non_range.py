"""R23 violation: Non-range for loop in helper function."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR23HelperNonRange(Component):
    """Non-range for loop in helper function called from @update_once."""

    def construct(s):
        s._pending_queue = []

        # Helper function with non-range for loop
        def _helper():
            for item in s._pending_queue:  # R23 VIOLATION: not range()
                item.process()

        @update_once
        def up_process():
            _helper()  # Calls helper that has non-range for loop

        @update_ff
        def up_state():
            pass

        def recv_rdy():
            return True

        def recv(msg):
            pass

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)
