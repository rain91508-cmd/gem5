"""R24 violation: Dynamic allocation in helper function."""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL, CallerIfcCL


class BadR24HelperDynAlloc(Component):
    """Dynamic allocation in helper function called from @update_once."""

    def construct(s):
        s._pending_queue = []

        # Helper function with dynamic allocation
        def _helper(item):
            s._pending_queue.append(item)  # R24 VIOLATION: append

        @update_once
        def up_process():
            if s._pending_queue:
                item = s._pending_queue[0]
                _helper(item)  # Calls helper that has dynamic allocation

        @update_ff
        def up_state():
            pass

        def recv_rdy():
            return True

        def recv(msg):
            pass

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)
