"""R_VAR / R15 overlap: "other" prefix variable written outside @update_ff.

R_VAR should flag the naming (missing pending_/next_/state_ prefix).
R15 should NOT flag it — R_VAR takes priority, and the designer must
rename the variable first.  Once renamed to state_*, R15 would apply.
"""
from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL


class BadR15RVarOverlap(Component):
    """Variable with unrecognized prefix written in callee method."""

    def construct(s):
        s._bad_var = 0  # R_VAR: "other" prefix (no pending_/next_/state_)

        s._pending_req = None
        s._state_val = 0

        def recv(msg):
            s._pending_req = msg
            # Would be R15 if _bad_var had state_ prefix, but naming
            # is wrong — R_VAR flags this first.
            s._bad_var = msg  # noqa

        def recv_rdy():
            return s._pending_req is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_once
        def up_process():
            # Same: "other" prefix, R_VAR-only territory
            s._bad_var = 1  # noqa

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = s._pending_req if s._pending_req else 0