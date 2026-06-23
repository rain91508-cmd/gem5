"""Good: Proper next_ usage (@update_once writer, @update_ff commit)."""
from pymtl3 import *


class GoodRVarNextProper(Component):
    def construct(s):
        s._next_result = 0

        @update_once
        def up_calc():
            s._next_result = 42

        @update_ff
        def up():
            if s.reset:
                s._next_result = 0
                s._state_result = 0
            else:
                s._state_result = s._next_result

        s._state_result = 0
