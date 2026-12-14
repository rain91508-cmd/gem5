"""VectorIQCL — Vector cluster IQ (2026-07-09, ADR 0028)."""

from .int_iq_cl import IntIQCL, IntIQCfg
from .params import O3Params as P


class VectorIQCL(IntIQCL):
    """Vector cluster IQ — same architecture as IntIQCL, vector-specific params."""

    def construct(
        s, cfg: IntIQCfg = IntIQCfg(iq_size=8,
                                    num_phys_regs=P.NumPhysVecRegs)
    ):
        super().construct(cfg=cfg)
