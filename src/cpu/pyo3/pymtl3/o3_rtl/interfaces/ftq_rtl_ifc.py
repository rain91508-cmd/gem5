"""RTL interfaces for FTQ component.

BitStruct types for FTQ entries, requests, and responses.
All widths are fixed to support default O3Params configuration.
"""

from pymtl3 import *

# ---------------------------------------------------------------------------
# FTQEntryBits — internal circular buffer storage
# Spec reference: Section 2.1 FTQ Entry Structure
# ---------------------------------------------------------------------------


@bitstruct
class FTQEntryBits:
    tid: Bits4
    start_pc: Bits64
    end_pc: Bits64
    pred_target: Bits64
    is_branch: Bits1
    branch_taken: Bits1
    bpred_hist: Bits8
    bpu_history_valid: Bits1
    valid: Bits1


# ---------------------------------------------------------------------------
# FTQInsertReqBits — BAC insert request
# Spec reference: Section 3.1, Section 3.5
# ---------------------------------------------------------------------------


@bitstruct
class FTQInsertReqBits:
    ftq_seqnum: Bits16
    ftq_tid: Bits4
    ftq_start_pc: Bits64
    ftq_end_pc: Bits64
    ftq_pred_target: Bits64
    ftq_is_branch: Bits1
    ftq_branch_taken: Bits1
    ftq_bpred_hist: Bits8


# ---------------------------------------------------------------------------
# FTQHeadEntryBits — head entry for read_head / registered head buffer
# Spec reference: Section 2.1, Section 2.3.1
# ---------------------------------------------------------------------------


@bitstruct
class FTQHeadEntryBits:
    ft_seqnum: Bits16
    start_pc: Bits64
    end_pc: Bits64
    pred_target: Bits64
    is_branch: Bits1
    branch_taken: Bits1
    bpred_hist: Bits8
    bpu_history_valid: Bits1


# ---------------------------------------------------------------------------
# FtqHeadEntryBits — head entry for ftq_to_fetch output
# (identical fields to FTQHeadEntryBits, separate type for clarity)
# ---------------------------------------------------------------------------


@bitstruct
class FtqHeadEntryBits:
    ft_seqnum: Bits16
    start_pc: Bits64
    end_pc: Bits64
    pred_target: Bits64
    is_branch: Bits1
    branch_taken: Bits1
    bpred_hist: Bits8
    bpu_history_valid: Bits1


# ---------------------------------------------------------------------------
# PopHead request / response
# Spec reference: Section 3.4
# ---------------------------------------------------------------------------


@bitstruct
class PopHeadReqBits:
    tid: Bits4


@bitstruct
class PopHeadRespBits:
    valid: Bits1
    success: Bits1
    fail_reason: Bits2
