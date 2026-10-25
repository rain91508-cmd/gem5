"""FTQ head-entry type (Spec Sections 2.1 and 3.2).

`FTQHeadEntry` is the converted head/peek payload: the FTQ's peek port
(`ftq_peek_peek`) returns it, and Fetch imports it for that read.

Task #109 deleted `ReadHeadReq`/`ReadHeadResp` together with the FTQ's
`read_head` port: the port had no model-side caller (BAC's `ftq_read_head`
was wired and never called, and the FrontEnd's `get_ftq_head` was a
test/diagnostic wrapper), and it mixed the SM chain's live view with a
committed count one cycle behind.  The module is now `FTQHeadEntry`-only;
it should be renamed to say so (e.g. `ftq_head_entry_ifc.py`) in a later
sweep -- not renamed here.

Spec reference: Section 2.1 FTQ Entry Structure, Section 3.2.
"""

from dataclasses import dataclass
from typing import (
    Any,
    Dict,
)


@dataclass
class FTQHeadEntry:
    """FTQ head entry data (combinational output to Fetch).

    Spec reference: Section 2.1 FTQ Entry Structure, Section 3.2 ftq_head_entry.
    bb_idx is the universal checkpoint index allocated by BPU during predict(),
    carried through FTQ to Fetch for O(1) squash_to operations.
    """

    ft_bb_idx: int = (
        0  # Basic block index (StorageManager index), BasicBlockIdxWidth=8
    )
    start_pc: int = 0  # Start PC of the basic block, PCStateWidth=64
    end_pc: int = 0  # End PC of the basic block, PCStateWidth=64
    pred_target: int = 0  # Predicted target PC, PCStateWidth=64 (valid when is_branch=1)
    is_branch: bool = False  # v2 delta §1.1: this FT ENDS THE BB
    term_kind: int = 0  # ADR-0052 D16: TermKind -- how this FT ends
    term_slot: int = -1  # absolute window slot of the terminal granule
    # --- v2 delta (FTQ_Fetch_Decode_CL_v2_Delta_Spec.md §1.1) ---
    # Fetch reads `window_base` to compute `slot = (pc - window_base) >> 1`
    # (ABSOLUTE window slot) and `slots_valid` to test membership there
    # (delta §2.1).  Fetch needs no FT_SIZE because the base is carried.
    window_base: int = 0  # align_down(start_pc, FT_SIZE), AddrWidth=64
    slots_valid: int = 0  # 16-bit absolute member bitmap == the BPU row's
    # `ft_bitmap`; bit i = a member starts at byte offset 2i from window_base

    # Computed properties (Spec Section 2.1)
    def start_address(self) -> int:
        """Start PC as raw address. Spec: ftq.hh:117-121."""
        return self.start_pc

    def end_address(self) -> int:
        """End PC as raw address. MaxAddr if invalid. Spec: ftq.hh:123-128."""
        return self.end_pc

    def size(self) -> int:
        """Byte span from start to end. Spec: ftq.hh:130-135."""
        return self.end_address() - self.start_address()

    def in_range(self, addr: int) -> bool:
        """Whether addr falls within the FT's PC range (both bounds inclusive).
        Spec: ftq.hh:137-141.
        """
        return self.start_address() <= addr <= self.end_address()

    def is_exit_inst(self, addr: int) -> bool:
        """Whether addr is the exit instruction PC. Spec: ftq.hh:143-147."""
        return addr == self.end_address()

    def is_exit_branch(self, addr: int) -> bool:
        """Whether addr is exit instruction AND it is a branch.
        Spec: ftq.hh:149-153.
        """
        return self.is_exit_inst(addr) and self.is_branch

    def has_exceeded(self, addr: int) -> bool:
        """Whether addr has gone past the FT's range (exclusive upper bound).
        Spec: ftq.hh:155-159.
        """
        return addr > self.end_address()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ft_bb_idx": self.ft_bb_idx & 0xFF,
            "start_pc": self.start_pc,
            "end_pc": self.end_pc,
            "pred_target": self.pred_target,
            "is_branch": bool(self.is_branch),
            "term_kind": int(self.term_kind),
            "term_slot": self.term_slot,
            "window_base": self.window_base & 0xFFFFFFFFFFFFFFFF,
            "slots_valid": self.slots_valid & 0xFFFF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FTQHeadEntry":
        return cls(
            ft_bb_idx=d.get("ft_bb_idx", 0),
            start_pc=d.get("start_pc", 0),
            end_pc=d.get("end_pc", 0),
            pred_target=d.get("pred_target", 0),
            is_branch=d.get("is_branch", False),
            term_kind=d.get("term_kind", 0),
            term_slot=d.get("term_slot", -1),
            window_base=d.get("window_base", 0),
            slots_valid=d.get("slots_valid", 0),
        )
