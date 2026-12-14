"""ReadOperandBranchCL — Branch cluster operand read (2026-07-09, Round 8b)."""

from .read_operand_base_cl import ReadOperandBaseCL, ReadOperandCfg


class ReadOperandBranchCL(ReadOperandBaseCL):
    """Branch cluster ReadOperand."""

    def construct(s, cfg: ReadOperandCfg = ReadOperandCfg()):
        super().construct(cfg=cfg)
