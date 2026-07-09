"""ReadOperandFloatCL — Float cluster operand read (2026-07-09, Round 8b)."""

from .read_operand_base_cl import ReadOperandBaseCL


class ReadOperandFloatCL(ReadOperandBaseCL):
    """Float cluster ReadOperand."""

    def construct(s, **kwargs):
        super().construct(**kwargs)
