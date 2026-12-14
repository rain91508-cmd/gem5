"""TageV2CL — L2 TAGE (phase 2B) — BPU §1.6.2a.

Increment 1: the pure index/tag/path contract (§1.6.2a §§1-2).  The CL
component, banked storage, four-stage pipeline, checkpoint carriage and
training land in later TDD increments; this module intentionally has no
component state yet.

Every constant and formula is normative in BPU §1.6.2a; the shared bank/fold
helpers live in `interfaces/bpu_cpred_ifc_v2.py` so gshare, bimodal and TAGE
cannot disagree about them.
"""

from dataclasses import dataclass
from typing import List, Optional, Tuple

from pymtl3 import *

from .interfaces.bpu_cpred_ifc_v2 import (
    CPredTrainReqV2,
    bank_field,
    counter_step,
    slot_fold_for,
)

#: §1.6.2a §1: the geometry.
TAGE_NUM_TABLES = 8
TAGE_HIST_LENGTHS = [4, 8, 16, 32, 64, 128, 256, 400]
TAGE_PATH_BITS = 400
TAGE_INST_BITS = 10
TAGE_PATH_MASK = (1 << TAGE_PATH_BITS) - 1
TAGE_TAGGED_TABLES = 1024
TAGE_BANKS = 32
TAGE_TAG_BITS = 12
TAGE_TAG_MASK = (1 << TAGE_TAG_BITS) - 1
TAGE_BANK_BITS = 5  # log2(TAGE_BANKS)
TAGE_WITHIN_SLOTS = 32  # the pre-bank index field is 5 bits
TAGE_WINDOW_SLOTS = 16  # one FT window
TAGE_COUNTER_BITS = 2
TAGE_USEFUL_BITS = 2
TAGE_GHR_BITS = 20
TAGE_BASE_INDEX_BITS = 10
TAGE_TABLE_BITS = 3
TAGE_INDEX_BITS = 10
TAGE_SIDE_BITS = (
    1 + TAGE_TABLE_BITS + TAGE_INDEX_BITS + TAGE_TAG_BITS + TAGE_USEFUL_BITS
)  # 28
TAGE_CKPT_BITS = (
    TAGE_PATH_BITS
    + TAGE_NUM_TABLES * TAGE_INST_BITS
    + TAGE_GHR_BITS
    + 2 * TAGE_SIDE_BITS
    + 1  # sat
    + 1  # base pred
    + TAGE_BASE_INDEX_BITS
)  # 568
TAGE_CKPT_STORE_BITS = 576


def path_push(path: int, key: int) -> int:
    """One branch: P = ((P << 10) | (key & 0x3FF)) & (2^400 - 1)."""
    return ((path << TAGE_INST_BITS) | (key & ((1 << TAGE_INST_BITS) - 1))) & (
        TAGE_PATH_MASK
    )


def path_fold(path: int, length: int) -> int:
    """XOR-fold the 10-bit slices of the newest `length` bits of P.

    LSB = newest; the last partial slice is zero-extended.  The fold is an
    image, not a state: it cannot be advanced without P (§1.6.2a §1).
    """
    h = 0
    for s in range((length + TAGE_INST_BITS - 1) // TAGE_INST_BITS):
        width = min(TAGE_INST_BITS, length - TAGE_INST_BITS * s)
        h ^= (path >> (TAGE_INST_BITS * s)) & ((1 << width) - 1)
    return h & ((1 << TAGE_INST_BITS) - 1)


def path_folds(path: int):
    """The eight ladder folds `H_i` of `path`, in table order."""
    return tuple(path_fold(path, length) for length in TAGE_HIST_LENGTHS)


def rotl10(value: int, amount: int) -> int:
    """10-bit rotate-left used for `G_i = rotl10(H_i, i)`."""
    amount %= TAGE_INST_BITS
    if amount == 0:
        return value & ((1 << TAGE_INST_BITS) - 1)
    return (
        (value << amount) | (value >> (TAGE_INST_BITS - amount))
    ) & ((1 << TAGE_INST_BITS) - 1)


def _slot_fold(key: int) -> int:
    return slot_fold_for(TAGE_WITHIN_SLOTS) if (key >> 1) & 1 else 0


def tage_bank(key: int) -> int:
    """The bank field: raw PC bits, §1.6.2's contract at 32 banks."""
    return bank_field(key, TAGE_BANKS, 2)


def tage_within(key: int, h_i: int) -> int:
    """(group ^ slot_fold ^ H_i) mod 32 — strictly above the bank field."""
    return ((key >> 2) ^ _slot_fold(key) ^ h_i) % TAGE_WITHIN_SLOTS


def tage_index(key: int, h_i: int) -> int:
    """(within << 5) | bank."""
    return (tage_within(key, h_i) << TAGE_BANK_BITS) | tage_bank(key)


def tage_tag(key: int, g_i: int) -> int:
    """(group ^ G_i) & 0xFFF."""
    return ((key >> 2) ^ g_i) & TAGE_TAG_MASK


def tage_base_index(key: int) -> int:
    """The base table's index: the same form without history."""
    within_b = ((key >> 2) ^ _slot_fold(key)) % TAGE_WITHIN_SLOTS
    return (within_b << TAGE_BANK_BITS) | tage_bank(key)


#: §1.6.2a §1/§5: the store and its port law.
TAGE_ENTRY_BITS = 1 + TAGE_TAG_BITS + TAGE_COUNTER_BITS + TAGE_USEFUL_BITS
TAGE_TRAIN_BUF_DEPTH = 4
TAGE_BASE_ARRAY = TAGE_NUM_TABLES


class TageEntry:
    """One tagged-table entry: {valid, tag[12], counter[2], useful[2]} = 17 b."""

    __slots__ = ("valid", "tag", "counter", "useful")

    def __init__(self, valid=True, tag=0, counter=0, useful=0):
        if not 0 <= tag < (1 << TAGE_TAG_BITS):
            raise ValueError(f"TAGE tag {tag} does not fit {TAGE_TAG_BITS} bits")
        if not 0 <= counter < (1 << TAGE_COUNTER_BITS):
            raise ValueError(
                f"TAGE counter {counter} does not fit {TAGE_COUNTER_BITS} bits"
            )
        if not 0 <= useful < (1 << TAGE_USEFUL_BITS):
            raise ValueError(
                f"TAGE useful {useful} does not fit {TAGE_USEFUL_BITS} bits"
            )
        self.valid = bool(valid)
        self.tag = tag
        self.counter = counter
        self.useful = useful

    @classmethod
    def invalid(cls):
        return cls(valid=False, tag=0, counter=0, useful=0)

    def __eq__(self, other):
        return isinstance(other, TageEntry) and (
            self.valid,
            self.tag,
            self.counter,
            self.useful,
        ) == (
            other.valid,
            other.tag,
            other.counter,
            other.useful,
        )

    def __hash__(self):
        return hash((self.valid, self.tag, self.counter, self.useful))

    def __repr__(self):
        return (
            f"TageEntry(valid={self.valid}, tag=0x{self.tag:03x}, "
            f"counter={self.counter}, useful={self.useful})"
        )


class TageTables:
    """The 9 arrays and their per-bank 4-entry write buffers (ADR-0050 D3/D5).

    The buffer is per `(array, bank)`, keyed by cell index.  A second write to
    the same cell merges (the newer entry supersedes, because a TAGE write is
    an RMW whose input is the merged read); a write to a different cell in the
    same bank consumes one slot.  `enqueue_atomic` applies all writes or none.
    """

    def __init__(
        self,
        num_tables=TAGE_NUM_TABLES,
        table_size=TAGE_TAGGED_TABLES,
        banks=TAGE_BANKS,
        depth=TAGE_TRAIN_BUF_DEPTH,
    ):
        self.num_tables = num_tables
        self.table_size = table_size
        self.banks = banks
        self.depth = depth
        self.entries = [
            [TageEntry.invalid() for _ in range(table_size)]
            for _ in range(num_tables)
        ]
        self.base = [0] * table_size
        # One dict per (array, bank); array == num_tables is the base array.
        self.buffers = [
            [{} for _ in range(banks)] for _ in range(num_tables + 1)
        ]

    # -- reads -------------------------------------------------------------

    def read_tagged(self, table, index):
        self._check(table, index)
        return self._read(table, index)

    def read_base(self, index):
        self._check(TAGE_BASE_ARRAY, index)
        return self._read(TAGE_BASE_ARRAY, index)

    def _read(self, array, index):
        bank = index % self.banks
        buffered = self.buffers[array][bank]
        if index in buffered:
            return buffered[index]
        if array == TAGE_BASE_ARRAY:
            return self.base[index]
        return self.entries[array][index]

    # -- writes ------------------------------------------------------------

    def can_enqueue(self, writes):
        """Would this atomic event fit every target bank's buffer?"""
        staged = {}
        for array, index, payload in writes:
            self._check(array, index)
            self._check_payload(array, payload)
            bank = index % self.banks
            staged.setdefault((array, bank), {})[index] = payload
        for (array, bank), cells in staged.items():
            merged = set(self.buffers[array][bank]) | set(cells)
            if len(merged) > self.depth:
                return False
        return True

    def enqueue_atomic(self, writes):
        """Enqueue every write or none; True iff every target bank had room."""
        if not self.can_enqueue(writes):
            return False
        staged = {}
        for array, index, payload in writes:
            bank = index % self.banks
            staged.setdefault((array, bank), {})[index] = payload
        for (array, bank), cells in staged.items():
            self.buffers[array][bank].update(cells)
        return True

    def drain(self, array, bank):
        """Apply the oldest buffered cell of one bank; False if empty."""
        buffered = self.buffers[array][bank]
        if not buffered:
            return False
        index = next(iter(buffered))
        payload = buffered.pop(index)
        if array == TAGE_BASE_ARRAY:
            self.base[index] = payload
        else:
            self.entries[array][index] = payload
        return True

    def buffered_count(self, array, bank):
        return len(self.buffers[array][bank])

    # -- validation --------------------------------------------------------

    def _check(self, array, index):
        if not 0 <= array <= self.num_tables:
            raise IndexError(f"TAGE array {array} out of range")
        if not 0 <= index < self.table_size:
            raise IndexError(f"TAGE index {index} out of range")

    def _check_payload(self, array, payload):
        if array == TAGE_BASE_ARRAY:
            if not 0 <= payload < (1 << TAGE_COUNTER_BITS):
                raise ValueError(
                    f"TAGE base counter {payload} does not fit "
                    f"{TAGE_COUNTER_BITS} bits"
                )
        elif not isinstance(payload, TageEntry):
            raise TypeError(
                f"TAGE array {array} requires a TageEntry, got {type(payload)}"
            )


class PredSide:
    """One side of the stage-3 provider/alternate snapshot.

    `tagged = 0` means this side is the base; the tagged index/tag/useful
    fields are then don't-care and the slot's base fields are authoritative
    (§1.6.2a §3).
    """

    __slots__ = ("tagged", "table", "index", "tag", "useful")

    def __init__(self, tagged, table=0, index=0, tag=0, useful=0):
        self.tagged = tagged
        self.table = table
        self.index = index
        self.tag = tag
        self.useful = useful

    @classmethod
    def base(cls):
        return cls(False)

    def __eq__(self, other):
        return isinstance(other, PredSide) and (
            self.tagged,
            self.table,
            self.index,
            self.tag,
            self.useful,
        ) == (
            other.tagged,
            other.table,
            other.index,
            other.tag,
            other.useful,
        )

    def __repr__(self):
        if not self.tagged:
            return "PredSide(base)"
        return (
            f"PredSide(table={self.table}, index={self.index}, "
            f"tag=0x{self.tag:03x}, useful={self.useful})"
        )


class SlotPrediction:
    """The stage-3 result for one window slot (§1.6.2a §§3-4)."""

    __slots__ = ("value", "provider", "alternate", "sat", "base_pred", "base_index")

    def __init__(self, value, provider, alternate, sat, base_pred, base_index):
        # BT4 (companion to T3-alpha): the field types are stated
        # here, at the class's home.  A tree whose cpred_l2 resolves
        # to a non-TAGE engine contains no construction site for
        # this record, so nothing there can type it from evidence;
        # the annotations are the class's contract in every tree.
        self.value: int = value
        self.provider: PredSide = provider
        self.alternate: PredSide = alternate
        self.sat: bool = sat
        self.base_pred: int = base_pred
        self.base_index: int = base_index

    def __repr__(self):
        return (
            f"SlotPrediction(value={self.value}, provider={self.provider}, "
            f"alternate={self.alternate}, sat={self.sat}, "
            f"base=({self.base_pred}, {self.base_index}))"
        )

    def __eq__(self, other):
        return isinstance(other, SlotPrediction) and (
            self.value,
            self.provider,
            self.alternate,
            self.sat,
            self.base_pred,
            self.base_index,
        ) == (
            other.value,
            other.provider,
            other.alternate,
            other.sat,
            other.base_pred,
            other.base_index,
        )


class SlotReads:
    """The stage-2 read snapshot for one window slot.

    The expected tag and the index are computed at stage 1; the table entry is
    the stage-2 read (merged with the bank buffer).  The stage-3 select uses
    this snapshot, never a fresh table read, which is what makes the pipeline
    stage boundary real.
    """

    __slots__ = (
        "table_indices",
        "table_tags",
        "table_entries",
        "base_index",
        "base_counter",
    )

    def __init__(
        self, table_indices, table_tags, table_entries, base_index, base_counter
    ):
        self.table_indices = tuple(table_indices)
        self.table_tags = tuple(table_tags)
        self.table_entries = tuple(table_entries)
        self.base_index = base_index
        self.base_counter = base_counter

    def __repr__(self):
        return (
            f"SlotReads(indices={self.table_indices}, tags={self.table_tags}, "
            f"base=({self.base_index}, {self.base_counter}))"
        )


def read_slot(tables, key, h_i):
    """Stage 2: read every table at the slot key's index; keep the snapshot."""
    indices = []
    tags = []
    entries = []
    for table in range(TAGE_NUM_TABLES):
        h = h_i[table]
        idx = tage_index(key, h)
        indices.append(idx)
        tags.append(tage_tag(key, rotl10(h, table)))
        entries.append(tables.read_tagged(table, idx))
    base_index = tage_base_index(key)
    base_counter = tables.read_base(base_index)
    return SlotReads(indices, tags, entries, base_index, base_counter)


def read_window(tables, keys, h_i):
    """Stage 2 for the whole window, in slot order."""
    return [read_slot(tables, key, h_i) for key in keys]


def select_slot_reads(reads):
    """Stage 3: compare the registered tags and select provider/alternate."""
    matches = []
    for table in range(TAGE_NUM_TABLES - 1, -1, -1):
        entry = reads.table_entries[table]
        if entry.valid and entry.tag == reads.table_tags[table]:
            matches.append(
                (
                    table,
                    reads.table_indices[table],
                    reads.table_tags[table],
                    entry,
                )
            )

    base_side = PredSide.base()
    if matches:
        p_table, p_index, p_tag, p_entry = matches[0]
        provider = PredSide(True, p_table, p_index, p_tag, p_entry.useful)
        if len(matches) > 1:
            a_table, a_index, a_tag, a_entry = matches[1]
            alternate = PredSide(True, a_table, a_index, a_tag, a_entry.useful)
        else:
            alternate = base_side
        value = p_entry.counter
    else:
        provider = base_side
        alternate = base_side
        value = reads.base_counter

    sat = (value == 3) if value >= 2 else (value == 0)
    base_pred = 1 if reads.base_counter >= 2 else 0
    return SlotPrediction(
        value, provider, alternate, sat, base_pred, reads.base_index
    )


def select_slot(tables, key, h_i):
    """The read+select composition used by the pure tests and the trainer."""
    return select_slot_reads(read_slot(tables, key, h_i))


def select_window_reads(reads_list):
    """Stage 3 for the whole window, in slot order."""
    return [select_slot_reads(reads) for reads in reads_list]


def select_window(tables, keys, h_i):
    """Select every slot of the window, in slot order."""
    return select_window_reads(read_window(tables, keys, h_i))


class TrainResult:
    """The outcome of one resolve event (§1.6.2a §5)."""

    __slots__ = ("accepted", "uroom", "writes")

    def __init__(self, accepted, uroom, writes):
        self.accepted = accepted
        self.uroom = uroom
        self.writes = writes

    def __repr__(self):
        return (
            f"TrainResult(accepted={self.accepted}, uroom={self.uroom}, "
            f"writes={len(self.writes)})"
        )


class TrainPlan:
    """The writes one resolve event would enqueue, before any state mutation."""

    __slots__ = ("uroom", "writes")

    def __init__(self, uroom, writes):
        self.uroom = uroom
        self.writes = writes

    def __repr__(self):
        return f"TrainPlan(uroom={self.uroom}, writes={len(self.writes)})"


def plan_train(
    tables,
    key,
    taken,
    predicted_taken,
    h_i,
    provider=None,
    alternate=None,
    base_index=None,
    d6_sat=False,
):
    """Plan one resolve event: counters, useful, allocations, base.

    `provider`/`alternate` are the terminal's stored snapshot; when omitted an
    interior member recomputes the current longest match from `h_i` (S16's
    accepted risk).  The plan is pure; `train_resolve` enqueues it atomically
    and the CL component checks `can_enqueue` before accepting an event.
    """
    if provider is None or alternate is None:
        slot = select_slot(tables, key, h_i)
        provider = slot.provider
        alternate = slot.alternate
        base_index = slot.base_index
    elif base_index is None:
        base_index = tage_base_index(key)

    base_counter = tables.read_base(base_index)
    correct = predicted_taken == taken
    writes = []

    if provider.tagged:
        p_entry = tables.read_tagged(provider.table, provider.index)
        p_counter = p_entry.counter
        p_useful = p_entry.useful
        # D6 withholds only the tagged provider's counter step; the useful
        # update and the base still execute.
        new_p_counter = (
            p_counter
            if (d6_sat and correct)
            else counter_step(p_counter, taken)
        )
        if alternate.tagged:
            a_counter = tables.read_tagged(
                alternate.table, alternate.index
            ).counter
        else:
            a_counter = base_counter
        a_correct = (a_counter >= 2) == taken
        new_useful = p_useful
        if correct != a_correct:
            new_useful = (
                min(p_useful + 1, (1 << TAGE_USEFUL_BITS) - 1)
                if correct
                else max(p_useful - 1, 0)
            )
        if new_p_counter != p_counter or new_useful != p_useful:
            writes.append(
                (
                    provider.table,
                    provider.index,
                    TageEntry(
                        valid=True,
                        tag=p_entry.tag,
                        counter=new_p_counter,
                        useful=new_useful,
                    ),
                )
            )

    new_base = counter_step(base_counter, taken)
    if new_base != base_counter:
        writes.append((TAGE_BASE_ARRAY, base_index, new_base))

    uroom = 0
    if not correct:
        candidates = []
        for table in range(TAGE_NUM_TABLES - 1, -1, -1):
            if provider.tagged and table == provider.table:
                continue
            index = tage_index(key, h_i[table])
            entry = tables.read_tagged(table, index)
            if entry.valid and entry.useful != 0:
                continue
            candidates.append((table, index))
            if len(candidates) == 2:
                break
        uroom = len(candidates)
        for table, index in candidates:
            writes.append(
                (
                    table,
                    index,
                    TageEntry(
                        valid=True,
                        tag=tage_tag(key, rotl10(h_i[table], table)),
                        counter=2 if taken else 1,
                        useful=0,
                    ),
                )
            )

    return TrainPlan(uroom, writes)


def train_resolve(
    tables,
    key,
    taken,
    predicted_taken,
    h_i,
    provider=None,
    alternate=None,
    base_index=None,
    d6_sat=False,
):
    """Plan and enqueue one resolve event (the pure tests' entry point)."""
    plan = plan_train(
        tables,
        key,
        taken,
        predicted_taken,
        h_i,
        provider,
        alternate,
        base_index,
        d6_sat,
    )
    accepted = tables.enqueue_atomic(plan.writes)
    return TrainResult(accepted, plan.uroom, plan.writes)


class TageCheckpoint:
    """The compact terminal map, including raw P (§1.6.2a §3/§7)."""

    __slots__ = (
        "p",
        "h_i",
        "ghr",
        "provider",
        "alternate",
        "sat",
        "base_pred",
        "base_index",
        "valid",
    )

    def __init__(
        self,
        p,
        h_i,
        ghr,
        provider=None,
        alternate=None,
        sat=0,
        base_pred=0,
        base_index=0,
        valid=True,
    ):
        if not 0 <= p <= TAGE_PATH_MASK:
            raise ValueError(f"TAGE checkpoint P {p} does not fit 400 bits")
        if len(h_i) != TAGE_NUM_TABLES:
            raise ValueError(
                f"TAGE checkpoint needs {TAGE_NUM_TABLES} H_i values, got {len(h_i)}"
            )
        for h in h_i:
            if not 0 <= h < (1 << TAGE_INST_BITS):
                raise ValueError(f"TAGE checkpoint H_i {h} does not fit 10 bits")
        if not 0 <= ghr < (1 << TAGE_GHR_BITS):
            raise ValueError(f"TAGE checkpoint GHR {ghr} does not fit 20 bits")
        if not 0 <= base_index < (1 << TAGE_BASE_INDEX_BITS):
            raise ValueError(
                f"TAGE checkpoint base index {base_index} does not fit 10 bits"
            )
        if sat not in (0, 1) or base_pred not in (0, 1):
            raise ValueError("TAGE checkpoint sat/base_pred must be one bit")
        self.p = p
        self.h_i = tuple(h_i)
        self.ghr = ghr
        self.provider = provider if provider is not None else PredSide.base()
        self.alternate = alternate if alternate is not None else PredSide.base()
        self.sat = sat
        self.base_pred = base_pred
        self.base_index = base_index
        self.valid = bool(valid)

    def __repr__(self):
        return (
            f"TageCheckpoint(p=0x{self.p:x}, ghr=0x{self.ghr:05x}, "
            f"provider={self.provider}, alternate={self.alternate}, "
            f"sat={self.sat}, base=({self.base_pred}, {self.base_index}), "
            f"valid={self.valid})"
        )


def checkpoint_alloc(p, ghr):
    """Allocation: raw P (the pre-window front), its H_i image and the GHR."""
    return TageCheckpoint(p=p, h_i=path_folds(p), ghr=ghr)


def checkpoint_terminal(ckpt, slot):
    """Stage 4: write the terminal snapshot; the path fields are unchanged."""
    return TageCheckpoint(
        p=ckpt.p,
        h_i=ckpt.h_i,
        ghr=ckpt.ghr,
        provider=slot.provider,
        alternate=slot.alternate,
        sat=1 if slot.sat else 0,
        base_pred=slot.base_pred,
        base_index=slot.base_index,
        valid=ckpt.valid,
    )


@dataclass
class BPChkptEntry:
    """One cPred checkpoint-store entry (the §1.6.2 chkpt SM payload).

    The (valid, ghr, ckpt) record both cPred engines store: the
    alloc writes (valid, ghr); the finalize completes the entry
    with the TAGE terminal/path map in `ckpt`, which therefore
    stays None on an entry only the alloc has written.
    """

    valid: bool = False
    ghr: int = 0
    ckpt: Optional[TageCheckpoint] = None


def _bp_ckpt_entry():
    """Factory for a default checkpoint entry."""
    return BPChkptEntry()


def corrective_path(ckpt, leading_keys, z_key):
    """Restore P and re-apply the row's leading members + Z in program order."""
    p = ckpt.p
    for key in list(leading_keys) + [z_key]:
        p = path_push(p, key)
    return p


class PathHistory:
    """The front/lookahead raw-P registers and their lifecycle (§1.6.2a §6)."""

    __slots__ = ("front_p", "lookahead_p")

    def __init__(self, p=0):
        if not 0 <= p <= TAGE_PATH_MASK:
            raise ValueError(f"TAGE path {p} does not fit 400 bits")
        self.front_p = p
        self.lookahead_p = p

    def stage1(self, keys):
        for key in keys:
            self.lookahead_p = path_push(self.lookahead_p, key)

    def finalize(self, keys):
        for key in keys:
            self.front_p = path_push(self.front_p, key)

    def retry_restore(self):
        self.lookahead_p = self.front_p

    def squash_restore(self, ckpt, leading_keys, z_key):
        self.front_p = corrective_path(ckpt, leading_keys, z_key)
        self.lookahead_p = self.front_p

    def checkpoint(self, ghr):
        return checkpoint_alloc(self.front_p, ghr)

    def front_folds(self):
        return path_folds(self.front_p)

    def lookahead_folds(self):
        return path_folds(self.lookahead_p)


class WindowRequest:
    """The stage-1 index/tag formation for one window.

    The in-flight id is minted at *acceptance* by the component, not here: the
    callee and the pipeline's accept are in the same cycle, and the id must be
    stable across the pending's lifetime.
    """

    __slots__ = ("count", "indices", "tags", "base_indices", "h_i")

    def __init__(self, count, indices, tags, base_indices, h_i):
        self.count = count
        self.indices = indices
        self.tags = tags
        self.base_indices = base_indices
        self.h_i = h_i

    def __repr__(self):
        return f"WindowRequest(count={self.count})"


class WindowResult:
    """The stage-3 select, held for the BPU's stage 4."""

    __slots__ = ("in_flight_id", "slots", "h_i")

    def __init__(self, in_flight_id, slots, h_i=None):
        # BT4 (companion to T3-alpha): field types stated at the
        # home, as on SlotPrediction above.  The one construction
        # site always passes a real H_i image; the None default is
        # never exercised, and the sentinel form below keeps the
        # stated type true for it (the zero path's folds).
        self.in_flight_id: int = in_flight_id
        self.slots: List[SlotPrediction] = slots
        self.h_i: Tuple[int, int, int, int, int, int, int, int] = (
            h_i if h_i is not None else (0, 0, 0, 0, 0, 0, 0, 0)
        )

    def __repr__(self):
        return f"WindowResult(id={self.in_flight_id}, slots={len(self.slots)})"


def _make_window_request(keys, count, h_i) -> WindowRequest:
    if not 0 <= count <= TAGE_WINDOW_SLOTS:
        raise ValueError(f"TAGE window count {count} out of range")
    if len(h_i) != TAGE_NUM_TABLES:
        raise ValueError(
            f"TAGE window needs {TAGE_NUM_TABLES} H_i values, got {len(h_i)}"
        )
    indices = []
    tags = []
    base_indices = []
    for slot in range(count):
        key = keys[slot]
        row_indices = []
        row_tags = []
        for table in range(TAGE_NUM_TABLES):
            h = h_i[table]
            row_indices.append(tage_index(key, h))
            row_tags.append(tage_tag(key, rotl10(h, table)))
        indices.append(tuple(row_indices))
        tags.append(tuple(row_tags))
        base_indices.append(tage_base_index(key))
    return WindowRequest(
        count, tuple(indices), tuple(tags), tuple(base_indices), tuple(h_i)
    )


def _read_request(tables, req):
    reads = []
    for slot in range(req.count):
        indices = req.indices[slot]
        tags = req.tags[slot]
        entries = tuple(
            tables.read_tagged(table, indices[table])
            for table in range(TAGE_NUM_TABLES)
        )
        base_index = req.base_indices[slot]
        reads.append(
            SlotReads(
                indices, tags, entries, base_index, tables.read_base(base_index)
            )
        )
    return tuple(reads)


@dataclass(frozen=True)
class TageV2Cfg:
    num_tables: int = TAGE_NUM_TABLES
    table_size: int = TAGE_TAGGED_TABLES
    banks: int = TAGE_BANKS
    train_buf_depth: int = TAGE_TRAIN_BUF_DEPTH


class TageV2CL(Component):
    """L2 TAGE_v2 with the four-stage request/result pipeline (phase 2B).

    Stage 1 computes the 16 slots' indices and expected tags at the call;
    stage 2 reads the nine arrays; stage 3 selects.  The result is held until
    the caller consumes it (`window_result`), and a full pipeline lowers
    `window_at.rdy()`.  The BPU's finalize is the fourth stage.
    """

    def _read_ckpt_payload(s, idx):
        """The L1-owned map at `idx` (read through the port, tid implicit)."""
        if s.chkpt_reader.rdy.method is None:
            return None
        return s.chkpt_reader(0, idx)

    def construct(s, cfg: TageV2Cfg = TageV2Cfg()):
        if cfg.num_tables != TAGE_NUM_TABLES:
            raise ValueError(
                f"TageV2CL: {TAGE_NUM_TABLES} tagged tables are required by "
                f"the history ladder, got {cfg.num_tables}"
            )
        s._cfg_num_tables = cfg.num_tables
        s._cfg_table_size = cfg.table_size
        s._cfg_banks = cfg.banks
        s._cfg_train_buf_depth = cfg.train_buf_depth
        # The L1 store owns the checkpoint list; the train and the
        # squash restore read it through this caller port
        # (`(tid, idx) -> map or None`), wired by the BPU.
        s.chkpt_reader = CallerIfcCL()  # @export
        s._cfg_arrays = cfg.num_tables + 1
        s._cfg_window_slots = TAGE_WINDOW_SLOTS
        s._tables = TageTables(
            cfg.num_tables, cfg.table_size, cfg.banks, cfg.train_buf_depth
        )

        s._state_stage1_req = None
        s._state_stage1_id = 0
        s._state_stage1_valid = False
        s._state_stage2_reads = None
        s._state_stage2_id = 0
        s._state_stage2_valid = False
        s._state_stage3_result = None
        s._state_stage3_valid = False
        s._state_accept_seq = 0

        s._next_stage1_req = None
        s._next_stage1_id = 0
        s._next_stage1_valid = False
        s._next_stage2_reads = None
        s._next_stage2_id = 0
        s._next_stage2_valid = False
        s._next_stage3_result = None
        s._next_stage3_valid = False
        s._next_accept_seq = 0

        s._pending_window_req = None
        s._pending_window_valid = False
        s._pending_train_writes = None
        s._pending_train_valid = False
        s._pending_result_consumed = False
        s._state_last_consumed_result = None
        # A squash/retry kills every accepted-but-unfinalized window.  The flag
        # is a command, not state: `up_process` applies it to the pipeline view
        # and clears it in the same pass, so the accept issued after the kill
        # (the BPU buffers it across the same pass) still enters stage 1.
        s._pending_flush = False

        # Path registers and the stage-1 image (TAGE-6c.2a).
        s._state_path_front = 0
        s._state_path_lookahead = 0
        s._next_path_lookahead = 0
        s._state_stage2_h_i = None
        s._next_stage2_h_i = None
        s._pending_path_branch_keys = None
        s._pending_path_branch_count = 0
        s._pending_path_branch_valid = False
        s._pending_finalize_keys = None
        s._pending_finalize_count = 0
        s._pending_finalize_valid = False
        s._pending_retry_path = False
        s._pending_squash = None
        s._pending_squash_valid = False

        # -- local helpers (the CL update blocks may not call construct-external
        #    functions; these are the only entry points into the table model) --

        def _pad_keys(keys):
            padded = [0] * TAGE_WINDOW_SLOTS
            total = len(keys)
            if total > TAGE_WINDOW_SLOTS:
                total = TAGE_WINDOW_SLOTS
            for i in range(s._cfg_window_slots):
                if i < total:
                    padded[i] = keys[i]
            return tuple(padded), total

        def _push_many(path, keys, count):
            for i in range(s._cfg_window_slots):
                if i < count:
                    path = path_push(path, keys[i])
            return path

        def _folds(path):
            return path_folds(path)

        def _corrective(ckpt, leading_keys, z_key):
            path = ckpt.p
            for i in range(s._cfg_window_slots):
                if i < len(leading_keys):
                    path = path_push(path, leading_keys[i])
            return path_push(path, z_key)

        def _chkpt_path_method(tid, idx):
            payload = s._read_ckpt_payload(idx)
            if payload is None:
                return None
            return (payload.p, tuple(payload.h_i))

        def _buffer_window_request(keys, count, h_i, branch_keys):
            padded_keys, _ = _pad_keys(keys)
            s._pending_window_req = _make_request(padded_keys, count, h_i)
            if branch_keys is None:
                s._pending_path_branch_keys = None
                s._pending_path_branch_count = 0
                s._pending_path_branch_valid = False
            else:
                padded, total = _pad_keys(branch_keys)
                s._pending_path_branch_keys = padded
                s._pending_path_branch_count = total
                s._pending_path_branch_valid = True
            s._pending_window_valid = True

        def _fresh_tables():
            return TageTables(
                s._cfg_num_tables,
                s._cfg_table_size,
                s._cfg_banks,
                s._cfg_train_buf_depth,
            )

        def _make_request(keys, count, h_i) -> WindowRequest:
            return _make_window_request(keys, count, h_i)

        def _read_stage(req):
            return _read_request(s._tables, req)

        def _select_reads(reads):
            return select_window_reads(reads)

        def _make_result(in_flight_id, slots, h_i) -> WindowResult:
            return WindowResult(in_flight_id, slots, h_i)

        def _plan_train(
            key,
            taken,
            predicted_taken,
            h_i,
            provider,
            alternate,
            base_index,
            d6_sat,
        ):
            return plan_train(
                s._tables,
                key,
                taken,
                predicted_taken,
                h_i,
                provider,
                alternate,
                base_index,
                d6_sat,
            )

        def _can_enqueue(writes):
            return s._tables.can_enqueue(  # cl_check: allow=R26
                writes
            )

        def _enqueue(writes):
            return s._tables.enqueue_atomic(  # cl_check: allow=R26
                writes
            )

        def _drain_all():
            for array in range(s._cfg_arrays):
                for bank in range(s._cfg_banks):
                    s._tables.drain(array, bank)  # cl_check: allow=R26

        def _select_value(key, h_i):
            return select_slot(s._tables, key, h_i)

        # -- ports ---------------------------------------------------------

        def _window_at_rdy():
            if s._pending_flush:
                # The flush frees every stage in this pass; the accept the BPU
                # issues after the kill is the first window of the new stream.
                return not s._pending_window_valid
            state1 = s._state_stage1_valid
            state2 = s._state_stage2_valid
            state3 = s._state_stage3_valid
            consumed = s._pending_result_consumed
            stage3_accept = state2 and (not state3 or consumed)
            stage2_free = (not state2) or stage3_accept
            stage1_free = (not state1) or stage2_free
            return (not s._pending_window_valid) and stage1_free

        def _window_at_method(keys, count, image, path_mode=False):
            assert not s._pending_window_valid, (
                "TageV2CL: window_at called while a request is pending"
            )
            if path_mode:
                _buffer_window_request(
                    keys, count, _folds(s._state_path_lookahead), image
                )
            else:
                _buffer_window_request(keys, count, image, None)

        def _window_accept_method(keys: List[int], count: int,
                                  member_keys: List[int],
                                  path_mode: bool = False):
            # BT5 (T3-delta, cpred_l2 port split): the BPU's accept
            # read rides its own port -- its third argument is the
            # request's member-key list, a different kind of thing
            # from the vetting read's int H0, and one caller port
            # cannot carry both shapes to one callee signature.  The
            # accept is the path-mode entry to this same window
            # pipeline, so the method forwards into
            # `_window_at_method` unchanged.
            return _window_at_method(keys, count, member_keys,
                                     path_mode)

        def _finalize_path_rdy():
            return not s._pending_finalize_valid

        def _finalize_path_method(keys):
            padded, total = _pad_keys(keys)
            s._pending_finalize_keys = padded
            s._pending_finalize_count = total
            s._pending_finalize_valid = True

        def _retry_path_rdy():
            return not s._pending_retry_path

        def _retry_path_method():
            s._pending_retry_path = True

        def _squash_path_rdy():
            return not s._pending_squash_valid

        def _squash_path_method(ckpt, leading_keys, z_key):
            s._pending_squash = (ckpt, tuple(leading_keys), z_key)
            s._pending_squash_valid = True

        def _flush_pipeline_method():
            # Discard what is in flight BEFORE a same-pass accept: the pending
            # request slot is callee-written like this flag, and the caller's
            # order (flush, then `window_at`) is what keeps a new accept alive.
            s._pending_window_req = None
            s._pending_window_valid = False
            s._pending_flush = True

        def _checkpoint_image_method():
            return (s._state_path_front, _folds(s._state_path_front))

        def _window_result_rdy():
            return (
                s._state_stage3_valid
                and not s._pending_result_consumed
                and s._state_stage3_result is not s._state_last_consumed_result
            )

        def _window_result_method():
            if (
                not s._state_stage3_valid
                or s._pending_result_consumed
                or s._state_stage3_result is s._state_last_consumed_result
            ):
                return None
            s._pending_result_consumed = True
            return s._state_stage3_result

        def _train_req_rdy():
            return not s._pending_train_valid

        def _train_req_method(key, taken, ckpt_idx, d6_sat=False):
            """§3.8/§5: one resolve event, training at the row's checkpoint image.

            `ckpt_idx` names the L1-owned map: its `H_i` is the image the
            window's read used (I1), so the member indexes the same cells the
            prediction did.  Provider/alternate identity is recomputed from the
            tables (S16's accepted risk), and `predicted_taken` is the TAGE's
            own answer for this member (the selected counter's MSB).  A false
            return changes nothing; the caller holds and re-offers it (D5).
            """
            if s._pending_train_valid:
                return False
            payload = s._read_ckpt_payload(ckpt_idx)
            if payload is None:
                return False
            h_i = tuple(payload.h_i)
            predicted_taken = _select_value(key, h_i).value >= 2
            plan = _plan_train(
                key,
                taken,
                predicted_taken,
                h_i,
                None,
                None,
                None,
                d6_sat,
            )
            if not _can_enqueue(plan.writes):
                return False
            s._pending_train_writes = plan.writes
            s._pending_train_valid = True
            return True

        def _train_tage_method(key: int, taken: bool, ckpt_idx: int,
                               d6_sat: bool = False) -> bool:
            # BT5 (T3-delta, cpred_l2 port split): the BPU's TAGE-leg
            # training write rides its own port -- four scalars with
            # ADR-0050 D5's bool refusal -- where the record form
            # (spec 1.6.2) rides `train_req` on the non-TAGE engines.
            # This port is that leg's entry to the same train slot,
            # so the method forwards into `_train_req_method`
            # unchanged.
            return _train_req_method(key, taken, ckpt_idx, d6_sat)

        def _train_req_record_method(req: CPredTrainReqV2):
            # BT5 (T3-delta) facade: the record form of the training
            # write is the non-TAGE engines' leg.  In a TAGE tree the
            # BPU's record leg is the not-taken branch of
            # `_train_both_tables` and never fires; the port exists
            # so the BPU's record port has a stated home in every
            # tree, and it refuses (rdy False) rather than accept a
            # write this engine cannot take in that form.  The
            # record's field set is ADR-0050 D4/D6-frozen and is
            # stated here, not extended.
            pass

        def _counter_at_method(key, h_i):
            return _select_value(key, h_i).value

        # cl_check: allow=R20  (rdy checks the pending slot and stage availability)
        s.window_at = CalleeIfcCL(
            Type=None, method=_window_at_method, rdy=_window_at_rdy
        )
        # cl_check: allow=R20  (the accept shares the window slot and its rdy)
        s.window_accept = CalleeIfcCL(
            Type=None, method=_window_accept_method, rdy=_window_at_rdy
        )
        # cl_check: allow=R20  (one pending finalize-path command slot)
        s.finalize_path = CalleeIfcCL(
            Type=None, method=_finalize_path_method, rdy=_finalize_path_rdy
        )
        # cl_check: allow=R20  (one pending retry-path command)
        s.retry_path = CalleeIfcCL(
            Type=None, method=_retry_path_method, rdy=_retry_path_rdy
        )
        # cl_check: allow=R20  (one pending squash-path command)
        s.squash_path = CalleeIfcCL(
            Type=None, method=_squash_path_method, rdy=_squash_path_rdy
        )
        # cl_check: allow=R20  (the flush is a command: always accepted)
        s.flush_pipeline = CalleeIfcCL(
            Type=None, method=_flush_pipeline_method, rdy=lambda: True
        )
        s.checkpoint_image = CalleeIfcCL(
            Type=None, method=_checkpoint_image_method, rdy=lambda: True
        )
        s.chkpt_path_at = CalleeIfcCL(
            Type=None, method=_chkpt_path_method, rdy=lambda: True
        )
        s.window_result = CalleeIfcCL(
            Type=None, method=_window_result_method, rdy=_window_result_rdy
        )
        # cl_check: allow=R20  (the rdy is the single pending-train slot)
        s.train_req = CalleeIfcCL(
            Type=None, method=_train_req_method, rdy=_train_req_rdy
        )
        # cl_check: allow=R20  (the TAGE leg shares the train slot and its rdy)
        s.train_tage = CalleeIfcCL(
            Type=None, method=_train_tage_method, rdy=_train_req_rdy
        )
        # cl_check: allow=R20  (a facade: never ready, never called in this tree)
        s.train_req_record = CalleeIfcCL(
            Type=CPredTrainReqV2, method=_train_req_record_method,
            rdy=lambda: False
        )
        s.counter_at = CalleeIfcCL(
            Type=None, method=_counter_at_method, rdy=lambda: True
        )

        # -- pipeline ------------------------------------------------------

        @update_once
        def up_process():
            # A kill (squash/retry) presents an EMPTY pipeline to the regular
            # flow below.  The same pass's accept, buffered after the kill,
            # then enters stage 1 through the ordinary pending branch — which
            # is why the flag is a view override instead of a separate reset
            # path: one accept per pass stays one register write.
            flushed = s._pending_flush
            s._pending_flush = False
            state1_valid = s._state_stage1_valid and not flushed
            state2_valid = s._state_stage2_valid and not flushed
            state3_valid = s._state_stage3_valid and not flushed
            consumed = s._pending_result_consumed and not flushed

            stage3_accept = state2_valid and (not state3_valid or consumed)
            if stage3_accept:
                s._next_stage3_result = _make_result(
                    s._state_stage2_id,
                    tuple(_select_reads(s._state_stage2_reads)),
                    s._state_stage2_h_i,
                )
                s._next_stage3_valid = True
            elif state3_valid and not consumed:
                s._next_stage3_result = s._state_stage3_result
                s._next_stage3_valid = True
            else:
                s._next_stage3_result = None
                s._next_stage3_valid = False

            stage2_free = (not state2_valid) or stage3_accept
            if state1_valid and stage2_free:
                req = s._state_stage1_req
                s._next_stage2_reads = _read_stage(req)
                s._next_stage2_id = s._state_stage1_id
                s._next_stage2_h_i = req.h_i
                s._next_stage2_valid = True
            elif state2_valid and not stage3_accept:
                s._next_stage2_reads = s._state_stage2_reads
                s._next_stage2_id = s._state_stage2_id
                s._next_stage2_h_i = s._state_stage2_h_i
                s._next_stage2_valid = True
            else:
                s._next_stage2_reads = None
                s._next_stage2_id = 0
                s._next_stage2_h_i = None
                s._next_stage2_valid = False

            stage1_free = (not state1_valid) or stage2_free
            pending_consumed = False
            if s._pending_window_valid and stage1_free:
                s._next_stage1_req = s._pending_window_req
                s._next_stage1_id = s._state_accept_seq
                s._next_stage1_valid = True
                s._next_accept_seq = s._state_accept_seq + 1
                s._next_path_lookahead = (
                    _push_many(
                        s._state_path_lookahead,
                        s._pending_path_branch_keys,
                        s._pending_path_branch_count,
                    )
                    if s._pending_path_branch_valid
                    else s._state_path_lookahead
                )
                pending_consumed = True
            elif state1_valid and not stage2_free:
                s._next_stage1_req = s._state_stage1_req
                s._next_stage1_id = s._state_stage1_id
                s._next_stage1_valid = True
                s._next_accept_seq = s._state_accept_seq
                s._next_path_lookahead = s._state_path_lookahead
            else:
                s._next_stage1_req = None
                s._next_stage1_id = 0
                s._next_stage1_valid = False
                s._next_accept_seq = s._state_accept_seq
                s._next_path_lookahead = s._state_path_lookahead

            # The pending request and the result-consumed flag are consumed
            # HERE (Layer 4), not by the ff: the ff runs before this block in
            # the CL schedule and would destroy the flag a callee set.
            if pending_consumed:
                s._pending_window_req = None
                s._pending_window_valid = False
                s._pending_path_branch_keys = None
                s._pending_path_branch_count = 0
                s._pending_path_branch_valid = False
            s._pending_result_consumed = False

        @update_ff
        def up_tage():
            if s.reset:
                s._tables = _fresh_tables()
                s._state_stage1_req = None
                s._state_stage1_id = 0
                s._state_stage1_valid = False
                s._state_stage2_reads = None
                s._state_stage2_id = 0
                s._state_stage2_h_i = None
                s._state_stage2_valid = False
                s._state_stage3_result = None
                s._state_stage3_valid = False
                s._state_accept_seq = 0
                s._next_stage1_req = None
                s._next_stage1_id = 0
                s._next_stage1_valid = False
                s._next_stage2_reads = None
                s._next_stage2_id = 0
                s._next_stage2_h_i = None
                s._next_stage2_valid = False
                s._next_stage3_result = None
                s._next_stage3_valid = False
                s._next_accept_seq = 0
                s._pending_window_req = None
                s._pending_window_valid = False
                s._pending_train_writes = None
                s._pending_train_valid = False
                s._pending_result_consumed = False
                s._state_last_consumed_result = None
                s._pending_flush = False
                s._state_path_front = 0
                s._state_path_lookahead = 0
                s._next_path_lookahead = 0
                s._pending_path_branch_keys = None
                s._pending_path_branch_count = 0
                s._pending_path_branch_valid = False
                s._pending_finalize_keys = None
                s._pending_finalize_count = 0
                s._pending_finalize_valid = False
                s._pending_retry_path = False
                s._pending_squash = None
                s._pending_squash_valid = False
                return

            # Path commands are ff-consumed (the callee only buffers them).  A
            # retry/squash is the last writer of the lookahead/front, so it
            # runs after the stage-1 lookahead commit below.
            if s._pending_finalize_valid:
                s._state_path_front = _push_many(
                    s._state_path_front,
                    s._pending_finalize_keys,
                    s._pending_finalize_count,
                )
                s._pending_finalize_keys = None
                s._pending_finalize_count = 0
                s._pending_finalize_valid = False

            if s._pending_train_valid:
                assert _enqueue(s._pending_train_writes)
                s._pending_train_valid = False
                s._pending_train_writes = None

            _drain_all()

            if s._pending_result_consumed:
                # The consumer saw the OLD stage-3 result; remember it before
                # committing the next one so a second read cannot duplicate it.
                s._state_last_consumed_result = s._state_stage3_result

            s._state_stage1_req = s._next_stage1_req
            s._state_stage1_id = s._next_stage1_id
            s._state_stage1_valid = s._next_stage1_valid
            s._state_stage2_reads = s._next_stage2_reads
            s._state_stage2_id = s._next_stage2_id
            s._state_stage2_h_i = s._next_stage2_h_i
            s._state_stage2_valid = s._next_stage2_valid
            s._state_stage3_result = s._next_stage3_result
            s._state_stage3_valid = s._next_stage3_valid
            s._state_accept_seq = s._next_accept_seq
            s._state_path_lookahead = s._next_path_lookahead

            # A retry/squash is the last writer of the path registers.
            if s._pending_retry_path:
                s._state_path_lookahead = s._state_path_front
                s._pending_retry_path = False
            if s._pending_squash_valid:
                ckpt, leading_keys, z_key = s._pending_squash
                s._state_path_front = _corrective(ckpt, leading_keys, z_key)
                s._state_path_lookahead = s._state_path_front
                s._pending_squash = None
                s._pending_squash_valid = False

        s.up_process = up_process
        s.up_tage = up_tage

        s.add_constraints(
            M(s.window_at) < U(up_process),
            M(s.window_accept) < U(up_process),
            M(s.window_result) < U(up_process),
            M(s.train_req) < U(up_process),
            M(s.train_tage) < U(up_process),
        )
