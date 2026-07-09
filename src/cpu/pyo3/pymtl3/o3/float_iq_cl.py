"""FloatIQCL — Float cluster IQ (2026-07-09, ADR 0028)."""

from .int_iq_cl import IntIQCL
from .params import O3Params as P


class FloatIQCL(IntIQCL):
    """Float cluster IQ — same architecture as IntIQCL, float-specific params."""

    def construct(s, **kwargs):
        defaults = dict(
            cfg_iq_size=12,
            cfg_num_phys_regs=P.NumPhysFloatRegs,
        )
        defaults.update(kwargs)
        super().construct(**defaults)
