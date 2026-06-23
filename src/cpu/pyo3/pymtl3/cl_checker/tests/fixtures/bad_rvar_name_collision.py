"""R_VAR violation: name collision (_state_a vs state_a)."""
from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL


class BadRVarNameCollision(Component):
    def construct(s):
        s._state_a = 0   # base_name = "state_a"
        s.state_a = 0    # base_name = "state_a" -> COLLISION!

        @update_ff
        def up():
            if s.reset:
                s._state_a = 0
                s.state_a = 0
