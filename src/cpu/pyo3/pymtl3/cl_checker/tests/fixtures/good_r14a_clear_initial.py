"""R14a good: pending_ cleared with construct initial value (not just None/0)."""
from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL


class GoodR14aClearInitial(Component):
    def construct(s):
        s._pending_queue = []  # initial = [] (list literal)

        def recv(msg):
            s._pending_queue = [msg]  # non-clear write

        def recv_rdy():
            return len(s._pending_queue) == 0

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_ff
        def up():
            if s.reset:
                s._pending_queue = []  # clear to init value -> OK
            else:
                if s._pending_queue:
                    val = s._pending_queue[0]
                    s._pending_queue = []  # clear to init value -> OK
                    s._state_done = val

        s._state_done = 0
