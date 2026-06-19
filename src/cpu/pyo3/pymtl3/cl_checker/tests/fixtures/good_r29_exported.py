"""Test fixture: exported interfaces should not trigger R29.

Interfaces marked with '# @export' or '# exported' are intentionally
exposed for external connection and should not be flagged as unused.
"""

from pymtl3 import *


class GoodExportedInterface(Component):
    """Example with exported interfaces for external connection."""
    
    def construct(s):
        s._pending_req = None
        
        def _recv_method(req):
            s._pending_req = req
        
        def _recv_rdy():
            return s._pending_req is None
        
        # Exported CalleeIfcCL - should NOT trigger R29
        s.recv = CalleeIfcCL(method=_recv_method, rdy=_recv_rdy)  # @export
        
        # Exported CallerIfcCL - should NOT trigger R29
        s.send = CallerIfcCL(Type=None)  # @export
        
        @update_once
        def up_process():
            if s._pending_req is not None:
                # Process and send
                s._pending_req = None
        
        @update_ff
        def up_state():
            pass