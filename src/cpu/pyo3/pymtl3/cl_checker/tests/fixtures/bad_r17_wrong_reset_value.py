"""R17 violation: reset value differs from construct initial value."""
from pymtl3 import *


class BadR17WrongResetValue(Component):
    def construct(s):
        s._state_count = 42   # initial value = 42

        @update_ff
        def up():
            if s.reset:
                s._state_count = 0  # ERROR: reset = 0, but initial = 42
            else:
                s._state_count = s._state_count + 1
