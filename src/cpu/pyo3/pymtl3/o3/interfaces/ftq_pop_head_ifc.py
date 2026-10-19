"""FTQ pop_head interface (Spec Section 3.4).

Fetch requests to pop the head entry after consuming it.

ADR-0052 D13: the response type is gone.  A pop used to be able to refuse on
the head's `bpu_history_valid` bit, and the refusal was the answer that no
caller ever read; with the bit deleted the pop is unconditional and a request
is the whole conversation.

Spec reference: Section 3.4 pop_head Interface.
"""

from dataclasses import dataclass
from typing import (
    Any,
    Dict,
)


@dataclass
class PopHeadReq:
    """Pop head request from Fetch.

    Spec reference: Section 3.4 pop_head_req signals.
    """

    tid: int = 0  # Thread ID, MaxThreadBits (4 bits max)
    # ADR-0052 D13: the fetch target the pop was raised FOR -- the entry the
    # fill released, named by `end_pc`, the keying boundary the ledger stamps
    # too.  ASSERTION AND DIAGNOSTIC ONLY: the pop stays POSITIONAL and always
    # frees the queue head; selecting an entry by address is the CAM the D9
    # rulings removed.  It exists so a claim that does not match the queue
    # reports itself at the cycle it happens instead of as an empty-queue
    # assert two cycles later.
    ft_end_pc: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"tid": self.tid, "ft_end_pc": self.ft_end_pc}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PopHeadReq":
        return cls(
            tid=d.get("tid", 0), ft_end_pc=d.get("ft_end_pc", 0)
        )

