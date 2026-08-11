"""Item 1 (is_suppressed span) regression: a waiver on the closing-paren line
of a multi-line statement must suppress the violation.

The `# cl_check: allow=R32` sits on the closing-paren line, which is BELOW
the external-call line that R32 reports. The old is_suppressed() only
scanned the violation line + 1 above, so this waiver was ineffective; the
span fix scans up to 5 lines below the violation line.
"""

from pymtl3 import *


class SpanSuppress(Component):
    def construct(s):
        s._state_val = 0

        @update_once
        def up_process():
            some_external(
                s._state_val,
                s._state_val,
            )  # cl_check: allow=R32

        s.up_process = up_process

        @update_ff
        def up_state():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = 0

        s.up_state = up_state
