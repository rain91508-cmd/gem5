"""Item 6 (R33 subscript walk) regression: dict-key string literals are NOT
assigned string values.

`entry["paddr"]` uses "paddr" as a dict KEY (subscript slice), not an
assigned string value. R33 must not flag s._pending_result /
s._pending_fault as "assigned string literal(s)".
"""

from pymtl3 import *


class R33DictKey(Component):
    def construct(s):
        s._pending_result = None
        s._pending_fault = None

        @update_once
        def up_process():
            entry = {"paddr": 0, "fault": False}
            s._pending_result = entry["paddr"]
            s._pending_fault = entry["fault"]

        s.up_process = up_process

        @update_ff
        def up_state():
            if s.reset:
                s._pending_result = None
                s._pending_fault = None
            else:
                s._pending_result = None

        s.up_state = up_state
