"""VectorIQCL — Vector cluster IQ (2026-07-09, ADR 0028)."""

from .int_iq_cl import IntIQCL
from .params import O3Params as P


class VectorIQCL(IntIQCL):
    """Vector cluster IQ — same architecture as IntIQCL, vector-specific params."""

    def construct(s, **kwargs):
        defaults = dict(
            cfg_iq_size=8,
            cfg_num_phys_regs=P.NumPhysVecRegs,
        )
        defaults.update(kwargs)
        super().construct(**defaults)
