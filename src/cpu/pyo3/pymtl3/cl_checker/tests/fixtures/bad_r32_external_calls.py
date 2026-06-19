"""R32 violation: Calls to methods defined outside construct()."""

from pymtl3 import *


class ExternalFunction:
    """External function defined outside construct."""
    @staticmethod
    def helper():
        pass


class BadR32Component(Component):
    def construct(s, cfg_max_entries=8):
        s._cfg_max_entries = cfg_max_entries  # Use cfg prefix
        s._pending_req = None
        s._state_counter = 0

        def _local_helper():
            s._state_counter = 1

        def _external_helper():
            ExternalFunction.helper()  # External call

        @update_ff
        def up_state():
            _local_helper()
            ExternalFunction.helper()  # External call at line 29

        @update_once
        def up_compute():
            self.external_method()  # External method call at line 34

        def external_method(self):
            s._pending_req = None  # Only write to pending
