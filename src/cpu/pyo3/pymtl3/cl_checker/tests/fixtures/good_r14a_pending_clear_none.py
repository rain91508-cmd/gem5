"""Test fixture: pending variable can be cleared to None in any method.

This should NOT trigger R14a violation because clearing to None is allowed
in any method, even if the pending variable is primarily written by another method.
"""

from pymtl3 import *


class GoodPendingClearNone(Component):
    """Example where pending variable is cleared to None in @update_once."""
    
    def construct(s):
        s._pending_req = None  # Primary write by recv(), clear by @update_once
        
        def recv(req):
            s._pending_req = req  # Primary writer
            
        def recv_rdy():
            return s._pending_req is None
        
        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy)
        
        @update_once
        def up_process():
            if s._pending_req is not None:
                # Process the request...
                s._pending_req = None  # OK: clearing to None in @update_once
        
        @update_ff
        def up_state():
            pass