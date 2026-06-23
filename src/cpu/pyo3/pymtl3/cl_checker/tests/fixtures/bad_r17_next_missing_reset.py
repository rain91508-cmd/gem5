"""R17 violation: next_ variable declared but missing from @update_ff reset."""
from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL


class BadR17NextMissingReset(Component):
    def construct(s):
        s._next_val = 0    # next_ but no reset in @update_ff

        @update_once
        def up_once():
            s._next_val = 1

        @update_ff
        def up():
            if s.reset:
                s._state_val = 0
            else:
                s._state_val = s._next_val

        s._state_val = 0
