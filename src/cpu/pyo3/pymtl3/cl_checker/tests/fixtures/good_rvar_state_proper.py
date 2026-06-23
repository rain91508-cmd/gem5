"""Good: state_ properly used (only in @update_ff)."""
from pymtl3 import *


class GoodRVarStateProper(Component):
    def construct(s):
        s._state_counter = 0

        @update_ff
        def up():
            if s.reset:
                s._state_counter = 0
            else:
                s._state_counter = s._state_counter + 1
