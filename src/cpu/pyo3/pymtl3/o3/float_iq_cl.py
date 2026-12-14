"""FloatIQCL — Float cluster IQ (2026-07-09, ADR 0028)."""

from .int_iq_cl import IntIQCL, IntIQCfg
from .params import O3Params as P


class FloatIQCL(IntIQCL):
    """Float cluster IQ — same architecture as IntIQCL, float-specific params."""

    def construct(
        s, cfg: IntIQCfg = IntIQCfg(iq_size=12,
                                    num_phys_regs=P.NumPhysFloatRegs)
    ):
        super().construct(cfg=cfg)
