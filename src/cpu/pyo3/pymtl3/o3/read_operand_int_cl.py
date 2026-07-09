"""ReadOperandIntCL — Integer cluster operand read (2026-07-09, Round 8b)."""

from .read_operand_base_cl import ReadOperandBaseCL


class ReadOperandIntCL(ReadOperandBaseCL):
    """Integer cluster ReadOperand — uses base class logic directly."""

    def construct(s, **kwargs):
        super().construct(**kwargs)
