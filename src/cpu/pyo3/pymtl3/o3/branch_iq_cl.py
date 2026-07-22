"""BranchIQCL — Branch cluster IQ (2026-07-09, ADR 0028)."""

from .int_iq_cl import IntIQCL
from .params import O3Params as P


class BranchIQCL(IntIQCL):
    """Branch cluster IQ — same architecture as IntIQCL, branch-specific params."""

    def construct(s, **kwargs):
        defaults = dict(cfg_iq_size=8, cfg_serialize_branches=False)
        defaults.update(kwargs)
        super().construct(**defaults)
