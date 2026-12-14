"""BranchIQCL — Branch cluster IQ (2026-07-09, ADR 0028)."""

from .int_iq_cl import IntIQCL, IntIQCfg
from .params import O3Params as P


class BranchIQCL(IntIQCL):
    """Branch cluster IQ — same architecture as IntIQCL, branch-specific params."""

    def construct(
        s, cfg: IntIQCfg = IntIQCfg(iq_size=8,
                                    serialize_branches=True)
    ):
        super().construct(cfg=cfg)
