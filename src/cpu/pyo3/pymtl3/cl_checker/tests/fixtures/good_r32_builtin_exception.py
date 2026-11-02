"""R32 exemption: built-in exception constructors are not external calls.

`raise AssertionError(...)` / `RuntimeError(...)` / `ValueError(...)` only builds a
built-in exception object; it reads and writes no component state and is not an
"external function not defined in construct". R32 must stay quiet on the built-in
exception family (AssertionError, RuntimeError, ValueError, TypeError, KeyError,
IndexError, NotImplementedError), in `@update_once` blocks and in CalleeIfcCL
methods alike.
"""

from pymtl3 import *
from pymtl3.stdlib.ifcs import CalleeIfcCL


class BuiltinException(Component):
    def construct(s, cfg_limit=4):
        s._cfg_limit = cfg_limit
        s._pending_kind = None
        s._state_kind = 0

        # CalleeIfcCL method path: R32 checks callee methods too.
        def recv(msg):
            if msg > s._cfg_limit:
                raise RuntimeError(
                    "request above the configured limit"
                )
            s._pending_kind = msg

        def recv_rdy():
            return s._pending_kind is None

        s.recv = CalleeIfcCL(method=recv, rdy=recv_rdy, Type=None)

        @update_once
        def up_check():
            if s._state_kind > s._cfg_limit:
                raise AssertionError("kind above the configured limit")
            if s._state_kind == 0:
                raise ValueError("kind not set")
            if s._state_kind == 1:
                raise TypeError("kind is not callable")
            if s._state_kind == 2:
                raise KeyError("kind has no slot")
            if s._state_kind == 3:
                raise IndexError("kind slot out of range")
            if s._state_kind == 4:
                raise NotImplementedError("kind not handled")

        s.up_check = up_check

        @update_ff
        def up_commit():
            if s.reset:
                s._state_kind = 0
                s._pending_kind = None
            else:
                if s._pending_kind is not None:
                    s._state_kind = s._pending_kind
                s._pending_kind = None

        s.up_commit = up_commit
