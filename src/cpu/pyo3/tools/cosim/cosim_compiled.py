#!/usr/bin/env python3
"""cosim_compiled - the Codon-compiled core as the cosim DUT.

The compiled-core variant of tools/cosim's strict-lockstep
Spike co-simulation (compiled-cosim landing, Option A of
compiled_cosim_pricing.md; architectural rulings 2026-12-16:
cosim is a backdoor/auxiliary function, never a model
interface; the translator carries only the generic
auxiliary-observer hook arm, all cosim content lives here +
the aux module + its manifest).

Shape: ``CompiledCosimDriver`` subclasses cosim's
``CosimDriver`` and overrides ONLY construction (build) and
the committed-CSR oracle (_committed_csrs /
_committed_mideleg). The run loop, compare(), Spike stepping,
verdict and report plumbing are inherited untouched.

The DUT side:

  * ``CompiledCoreHost`` - the engine (ctypes, split tick,
    BareMetalServices phase) exactly as run_compiled_core
    drives it, plus the aux drain exports and the extended
    backdoor. The store stream is captured by wrapping the
    same services handler the engine's host callback binds -
    the identical observation point the Python readout's
    store spy wraps.
  * ``CompiledReadout`` - a CosimClReadout whose capture half
    is replaced by the auxiliary-observer stream (the aux
    module compiled into the engine by the hook arm). It
    subclasses the readout so the assembly half - the
    module-level read_committed_write_set plus this class's
    C4 ownership-tagged drain and P26 re-shape - is reused
    verbatim; only the capture-side methods and the event
    recorders are replaced. Dest values arrive as observed
    write events and are joined through the assembly's
    value_source seam.

Publication protocol: a retire batch's records are complete
only when the ROB drop payloads (ff phase of the next tick)
have joined the retire-walk payloads (update phase of the
walk tick), so the readout publishes each batch one driver
iteration after its walk - capture_retire_window() returns
the last published batch and last_committed_seqnum() its
tail. The engine's operation stream is identical to
run_compiled_core's; only the compare consumes one iteration
behind. At halt, the facade runs one extra ff-only tick to
collect the final batch's drop payloads before reporting
halted, and reports halted only once every batch is
published and consumed.

F1 repair (2026-12-17, compiled_cosimv_diagnosis.md): an
empty update drain no longer discards a pending batch - the
trap-redirect tick of the -v- preamble did exactly that and
silently lost the demand-page-fault record at commit 1053.
_try_complete reads batch membership as committed-ness (a
member's ENTRY may carry the trap-flush squash flavor), and
halted_and_drained reconciles the retire accounting before
reporting halted, so any future silent batch loss fails
loudly instead of vanishing.

S1 repair (2026-12-17, fp_dirty_diagnosis.md): the
completion snapshot travels with its batch into the
completed slot and is installed as the oracle snapshot
atomically with the window it was taken for. The pre-S1
latest-wins slot let a younger batch completing during the
processing tick - in -v-, the next demand-page trap -
overwrite the snapshot before the published window's
records were settled against it; the oracle now always
answers the state as of the processed window's own batch,
the Python oracle's discipline.

Committed CSR state (the M11 oracle): scalar slots are read
live through the regulated backdoor, snapshotted at each
batch's completion (the ff edge that applies the walk tick's
pending writes - exactly the state the Python oracle reads
during that batch's compare); the two list-backed slot
families (mhpmevent, pmpaddr) are served from a driver-side
fold over the stream's resolved CSR-write events (every
post-reset CSR state change arrives as one); the FP views
come from the record-stream fcsr composite fold, and the
sstatus/sie/sip views are derived from the raw leaves -
probe P-3 of the pricing record proved both derivations
exact at every query point of the D22 seed set.
"""

import ctypes
import json
import os
import sys
from typing import Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_CODON_CL = os.path.join(_HERE, "..", "codon_cl")
if _CODON_CL not in sys.path:
    sys.path.insert(0, _CODON_CL)

import cosim  # noqa: E402
from cosim import CosimDriver  # noqa: E402

U64 = (1 << 64) - 1
W = ctypes.c_int64

# Aux stream record kinds (the contract with
# tools/codon_cl/aux/cosim_aux.py).
K_RETIRE = 1
K_ENTRY = 2
K_RFWRITE = 3
K_FFLAGSWRITE = 4
K_WBWRITE = 5
K_TRAPWRITE = 6
K_FPDIRTY = 7


def _derive_status_view(val: int) -> int:
    """The model's sstatus view derivation (csr_file_cl
    _read_method): SD set iff FS == Dirty, over the view
    mask."""
    fs = (val >> 13) & 0x3
    sd = 1 if fs == 3 else 0
    return (val & 0x80000003000DE122) | (sd << 63)


def _slot_leaf_table():
    """slot index -> ("scalar", leaf) | ("list", csr_key).

    The storage layout is the CSRState declaration order with
    the two list fields expanded in place (the layout
    csr_state_read/write implement, and CSR_STORAGE_KEYS'
    positions match it slot for slot - cross-checked by the
    length assertion and by the census in the landing
    record). Scalar slots name their backdoor leaf; the two
    list families are reported by CSR key so the driver
    serves them from the event fold.
    """
    import dataclasses

    from o3.csr_file_cl import CSR_STORAGE_KEYS, CSRState

    table = []
    for f in dataclasses.fields(CSRState):
        if f.name in ("present_lo", "present_hi"):
            continue
        if f.type is int:
            table.append(("scalar", f.name))
        else:
            n = len(getattr(CSRState(), f.name))
            table.extend(("list", None) for _ in range(n))
    if len(table) != len(CSR_STORAGE_KEYS):
        raise RuntimeError(
            f"CSRState layout has {len(table)} slots, "
            f"CSR_STORAGE_KEYS has {len(CSR_STORAGE_KEYS)}")
    return [
        (kind, leaf if kind == "scalar" else CSR_STORAGE_KEYS[i])
        for i, (kind, leaf) in enumerate(table)
    ]


# The readout subclasses CosimClReadout; its import needs the
# pymtl3 path setup cosim performs, so it happens lazily in
# _make_readout_class().
_READOUT_CLS = None


def _make_readout_class():
    global _READOUT_CLS
    if _READOUT_CLS is not None:
        return _READOUT_CLS
    from o3.interfaces.types import REG_CLASS_FFLAGS, REG_CLASS_FLOAT
    from o3_testbench.cosim_cl_readout import (
        CLCsrEvent,
        CLHeadSnapshot,
        CLRegWriteEvent,
        CosimClReadout,
        CosimReadoutInvariant,
        TRAP_WRITE_KEYS,
    )

    class CompiledReadoutImpl(CosimClReadout):
        """CosimClReadout with the capture half replaced by the
        auxiliary-observer stream. __init__ does NOT call the
        Python constructor (which installs port spies on a TB);
        it initializes the same pools and its own stream
        state. The assembly method, the store recorder, the
        event indexers and the C4 loss check are inherited."""

        def __init__(self, host, tid: int = 0):
            self.tb = host.facade
            self.tid = tid
            self.max_threads = 1
            self.store_stream = []
            self.csr_events = []
            self.rf_events = []
            self._store_seq = 0
            self._csr_seq = 0
            self._rf_seq = 0
            self._csr_by_tag = {}
            self._restore = []
            self.host = host
            # -- stream state --------------------------------
            self._h1_pending = []     # in-flight batch (RETIRE)
            self._entries = {}        # seqnum -> ENTRY payload
            self._completed = None    # (window, tail,
            #                             snapshot) to publish
            self._published = {}
            # The model's _state_last_committed_seqnum starts
            # at 0 (probed on the Python DUT); the published
            # tail starts there too.
            self._published_tail = 0
            self._event_values = {}   # (owner, phys_flat) -> value
            self._csr_fold = {}       # csr_num -> resolved value
            self._fflags_fold = 0     # committed fcsr composite
            self._csr_snapshot = {}   # committed dict of the
            #                             ACTIVE published
            #                             window, installed by
            #                             capture_retire_window
            #                             from that window's own
            #                             completion snapshot
            #                             (S1); seeded at build
            self.accounting = {
                "retire_records": 0,
                "published_records": 0,
                "entry_records": 0,
                "squashed_entries": 0,
                "rf_events": 0,
                "wb_events": 0,
                "trap_events": 0,
                "fpd_events": 0,
                "batches": 0,
            }

        # -- inherited-surface overrides ----------------------
        def _cyc(self) -> int:
            return self.host.cycle

        def capture_head(self, tid: Optional[int] = None):
            if not self._published:
                return None
            return self._published[min(self._published)]

        def capture_retire_window(self, tid: Optional[int] = None):
            if self._completed is not None:
                # S1: the window and its completion snapshot
                # are installed atomically - the oracle serves
                # this window's records from this snapshot
                # until the next window publishes, whatever
                # younger batch completes in between.
                (self._published, self._published_tail,
                 self._csr_snapshot) = self._completed
                self._completed = None
            return self._published

        def last_committed_seqnum(self,
                                  tid: Optional[int] = None) -> int:
            return self._published_tail

        def read_committed_write_set(self, head_entry,
                                     include_excluded_csrs=False):
            sn = head_entry.seqnum

            def _vs(cls, pidx, pflat, _sn=sn):
                return self._event_values.get((_sn, pflat))

            return super().read_committed_write_set(
                head_entry, include_excluded_csrs,
                value_source=_vs)

        # -- stream ingestion ---------------------------------
        def ingest(self, words, phase):
            """Consume one drain (a phase's worth of aux
            records). words is the flatten stream: [nrec,
            (kind, nwords, payload...) x nrec]."""
            if not words:
                return
            nrec = words[0]
            pos = 1
            recs = []
            for _ in range(nrec):
                kind, nw = words[pos], words[pos + 1]
                recs.append((kind, words[pos + 2: pos + 2 + nw]))
                pos += 2 + nw
            if pos != len(words):
                raise CosimReadoutInvariant(
                    f"aux stream framing error: consumed {pos} "
                    f"of {len(words)} words")
            retire_batch = [p for k, p in recs if k == K_RETIRE]
            if phase == "update":
                if retire_batch:
                    if self._h1_pending:
                        raise CosimReadoutInvariant(
                            "aux stream: a retire batch arrived "
                            "while the previous batch never "
                            "completed")
                    # F1(i): only a non-empty batch may replace
                    # the pending one. An empty update drain -
                    # the trap-redirect tick, which retires
                    # nothing while the fault batch still waits
                    # for its ENTRY join - must leave a pending
                    # batch untouched; assigning [] here was
                    # the silent record loss of
                    # compiled_cosimv_diagnosis.md.
                    self._h1_pending = list(retire_batch)
                    self.accounting["retire_records"] += len(
                        retire_batch)
            elif retire_batch:
                raise CosimReadoutInvariant(
                    "aux stream: RETIRE records in an ff drain")
            deferred = []  # TRAPWRITE / FPDIRTY of this drain
            for kind, p in recs:
                if kind == K_RETIRE:
                    continue
                if kind == K_ENTRY:
                    self.accounting["entry_records"] += 1
                    self._entries[p[0]] = p
                elif kind in (K_RFWRITE, K_FFLAGSWRITE):
                    owner, flat, value = p
                    self.rf_events.append(CLRegWriteEvent(
                        seq=self._rf_seq, cycle=self._cyc(),
                        kind=("rf_write" if kind == K_RFWRITE
                              else "fflags_write"),
                        phys_flat=flat, value=value & U64,
                        owner_seqnum=owner))
                    self._rf_seq += 1
                    self._event_values[(owner, flat)] = value & U64
                    self.accounting["rf_events"] += 1
                elif kind == K_WBWRITE:
                    owner, tid, raw_num, raw_val, rnum, rval = p
                    if owner < 0:
                        raise CosimReadoutInvariant(
                            "aux stream: CSRFile write with no "
                            "WriteBack stash (owner -1)")
                    ev = CLCsrEvent(
                        seq=self._csr_seq, cycle=self._cyc(),
                        source="wb_write", tid=tid,
                        csr_num=raw_num, value=raw_val & U64,
                        resolved_num=rnum,
                        resolved_value=rval & U64,
                        updates=None, owner_seqnum=owner)
                    self._index_csr_event(ev, owner)
                    self._csr_fold[rnum] = rval & U64
                    self.accounting["wb_events"] += 1
                elif kind in (K_TRAPWRITE, K_FPDIRTY):
                    deferred.append((kind, p))
                else:
                    raise CosimReadoutInvariant(
                        f"aux stream: unknown record kind {kind}")
            for kind, p in deferred:
                if not retire_batch:
                    raise CosimReadoutInvariant(
                        "aux stream: trap/fp_dirty event in a "
                        "drain with no retire batch")
                if kind == K_TRAPWRITE:
                    tid, mask = p[0], p[1]
                    updates = {
                        TRAP_WRITE_KEYS[i]: p[2 + i] & U64
                        for i in range(14) if mask & (1 << i)
                    }
                    owner = retire_batch[0][0]
                    ev = CLCsrEvent(
                        seq=self._csr_seq, cycle=self._cyc(),
                        source="trap_write", tid=tid,
                        csr_num=None, value=0,
                        resolved_num=None, resolved_value=None,
                        updates=updates, owner_seqnum=owner)
                    self._index_csr_event(ev, owner)
                    for k2, v2 in updates.items():
                        self._csr_fold[k2] = v2
                    self.accounting["trap_events"] += 1
                else:
                    tid, value = p
                    owner = retire_batch[-1][0]
                    for cand in retire_batch:
                        if any(
                            cand[6 + 5 * d] in (
                                REG_CLASS_FLOAT, REG_CLASS_FFLAGS)
                            for d in range(cand[5])
                        ):
                            owner = cand[0]
                    ev = CLCsrEvent(
                        seq=self._csr_seq, cycle=self._cyc(),
                        source="fp_dirty", tid=tid,
                        csr_num=0x300, value=value & U64,
                        resolved_num=0x300,
                        resolved_value=value & U64,
                        updates=None, owner_seqnum=owner)
                    self._index_csr_event(ev, owner)
                    self._csr_fold[0x300] = value & U64
                    self.accounting["fpd_events"] += 1
            self._try_complete()

        def _try_complete(self):
            if not self._h1_pending:
                return
            batch = self._h1_pending
            if any(p[0] not in self._entries for p in batch):
                return
            prev_tail = self._published_tail \
                if self._completed is None else \
                self._completed[1]
            tail = batch[-1][0]
            members = {p[0] for p in batch}
            dropped = {
                sn for sn, e in self._entries.items()
                if prev_tail < sn <= tail and not e[17]
            }
            # F1(ii): batch members are committed by H1
            # construction, so a member's ENTRY may carry the
            # squash flavor - the trap-flush drop marks the
            # committing head entry squashed_only=1 - and drop
            # flavor does not bear on committed-ness. What
            # must hold is the converse direction: every
            # non-squashed drop in the range is a member.
            # Anything else is a committed-looking record with
            # no RETIRE payload - a genuine loss, still loud.
            if not dropped <= members:
                raise CosimReadoutInvariant(
                    f"aux stream: non-squashed ROB drops "
                    f"{sorted(dropped - members)} outside the "
                    f"retire batch {sorted(members)}")
            window = {}
            for i, p in enumerate(batch):
                sn = p[0]
                e = self._entries[sn]
                num_dests = p[5]
                flat_dest = []
                phys_dest = []
                for d in range(num_dests):
                    b = 6 + 5 * d
                    flat_dest.append((p[b], p[b + 1]))
                    phys_dest.append((p[b + 2], p[b + 3],
                                      p[b + 4]))
                if i == 0:
                    trap_updates = (
                        {0x80000001: p[29], 0x300: p[30]}
                        if p[28] else None
                    )
                else:
                    mask = e[2]
                    trap_updates = (
                        {TRAP_WRITE_KEYS[j]: e[3 + j] & U64
                         for j in range(14) if mask & (1 << j)}
                        if mask else None
                    )
                window[sn] = CLHeadSnapshot(
                    valid=True, tid=p[1], seqnum=sn, pc=p[3] & U64,
                    inst_size=p[4], inst_word=e[1] & U64,
                    num_dests=num_dests, flat_dest=flat_dest,
                    phys_dest=phys_dest,
                    dest_values=[None] * num_dests, priv=p[2],
                    is_store=bool(p[21]), is_load=bool(p[22]),
                    is_lr=bool(p[23]),
                    is_store_conditional=bool(p[24]),
                    is_atomic=bool(p[25]),
                    fault_valid=bool(p[16]), fault_code=p[17],
                    fault_addr=p[18] & U64,
                    fault_addr2=p[19] & U64,
                    fault_inst=p[20] & U64,
                    trap_updates=trap_updates,
                    dest_fflags_val=p[27] & 0xFF,
                    has_fflags_dest=bool(p[26]),
                )
                if p[26]:
                    self._fflags_fold = p[27] & 0xFF
            for sn in [s for s in self._entries
                       if s <= tail]:
                e = self._entries.pop(sn)
                if e[17] and sn not in members:
                    self.accounting["squashed_entries"] += 1
            # S1: the completion snapshot is stored WITH
            # the batch; it becomes the oracle snapshot only
            # when capture_retire_window publishes this
            # window (the pre-S1 code assigned it to the
            # oracle slot here, at completion - the
            # latest-wins pairing defect of
            # fp_dirty_diagnosis.md).
            self._completed = (window, tail,
                               self.host.committed_csr_dict(self))
            self._h1_pending = []
            self.accounting["published_records"] += len(batch)
            self.accounting["batches"] += 1

        def reconcile_finish(self):
            """F1(iii): the finish-time accounting
            reconciliation. At finish every ingested RETIRE
            payload has been published: nothing is still
            pending, nothing sits completed-but-unconsumed,
            and the published count balances the ingested
            count. A silent batch loss - the
            compiled_cosimv_diagnosis failure shape - breaks
            the balance and fails loudly here, naming the
            counts, instead of vanishing."""
            pending = len(self._h1_pending)
            if self._completed is not None:
                pending += len(self._completed[0])
            published = self.accounting["published_records"]
            ingested = self.accounting["retire_records"]
            if pending or published != ingested:
                raise CosimReadoutInvariant(
                    f"aux stream: retire accounting unbalanced "
                    f"at finish: ingested {ingested}, "
                    f"published {published}, still pending "
                    f"{pending}")

        def committed_fflags(self) -> int:
            return self._fflags_fold

    _READOUT_CLS = CompiledReadoutImpl
    return _READOUT_CLS


class CompiledCoreHost:
    """The compiled engine + services, driven exactly as
    run_compiled_core drives them, plus the aux drain and the
    extended backdoor."""

    def __init__(self, engine_dir, elf, exit_addr):
        import run_compiled_core as rcc

        self.rcc = rcc
        # cfg's exit_addr is the pre-adoption default: the
        # services adopt the ELF's tohost symbol at load_elf
        # (bare_metal_services), exactly as the Python TB
        # adopts it into _cfg_exit_addr; the effective value
        # is read back from the services after the load.
        meta = json.load(
            open(os.path.join(engine_dir, "fields.json")))
        if "aux" not in meta:
            raise RuntimeError(
                "engine was not generated with an aux "
                "manifest (fields.json has no aux section)")
        self.meta = meta
        eng = ctypes.CDLL(os.path.join(engine_dir, "engine.so"))
        self.eng = eng
        rcc._bind_export(eng, "eng_create", 0, W)
        rcc._bind_export(eng, "eng_reset", 1, None)
        self._f_tick_ff = rcc._bind_export(
            eng, "eng_tick_ff", 1, None)
        self._f_tick_update = rcc._bind_export(
            eng, "eng_tick_update", 1, None)
        self._aux_drain = rcc._bind_export(
            eng, meta["aux"]["drain_export"], 1, W)
        self._aux_word = rcc._bind_export(
            eng, meta["aux"]["word_export"], 2, W)
        self.h = eng.eng_create()
        from o3_testbench.o3_core_bare_metal_tb_cl import (
            read_elf_entry,
        )

        entry_pc = read_elf_entry(elf)
        import re

        m = re.search(r"initial_pc=(\d+)",
                      meta["params"].get("cfg", ""))
        baked_pc = int(m.group(1)) if m else 0
        if baked_pc != entry_pc:
            raise RuntimeError(
                f"engine baked initial_pc={baked_pc:#x} != "
                f"ELF entry {entry_pc:#x}")
        eng.eng_reset(self.h)

        sv = rcc._new_services()
        self.sv = sv
        deliver, rdy = rcc._make_deliver(eng, self.h)
        sv.deliver = deliver
        sv.rdy = rdy
        # Backdoor: the (extended) _state_csr census entry.
        bd = next(
            e for e in meta["backdoor"]
            if e["field"] == "_state_csr")
        self._bd = {
            leaf: rcc._bind_export(eng, sym, 2, W)
            for leaf, sym in bd["symbols"].items()
        }
        self._slot_table = _slot_leaf_table()

        def _bd_leaf(tid, leaf):
            return ctypes.c_int64.from_address(
                self._bd[leaf](self.h, tid)).value

        self._bd_leaf = _bd_leaf
        csr_keys = {
            0x80000001: ("prv", 89),
            0x302: ("medeleg", 3),
            0x105: ("stvec", 18),
            0x142: ("scause", 22),
            0x305: ("mtvec", 6),
            0x342: ("mcause", 13),
        }

        def csr_source(tid, key):
            leaf, slot = csr_keys[key]
            if slot < 64:
                present = (_bd_leaf(tid, "present_lo")
                           >> slot) & 1
            else:
                present = (_bd_leaf(tid, "present_hi")
                           >> (slot - 64)) & 1
            return (present == 1, _bd_leaf(tid, leaf))

        sv.csr_source = csr_source

        self.readout = None
        self.facade = _CompiledFacade(self)
        keepalive = []
        for entry in meta["host_callbacks"]:
            key = entry.get("alias") or entry["port"]
            if key not in rcc.BINDINGS:
                continue
            handler = rcc.BINDINGS[key](sv)
            if key == "lsq_dcache_store_pa_req":
                handler = self._wrap_store(handler)
            cb = rcc._make_callback(entry, handler)
            rdy_cb = rcc._make_rdy_callback(
                rcc.RDY_BINDINGS.get(key, rcc._true_rdy)(sv))
            keepalive += [cb, rdy_cb]
            rcc._bind_export(eng, entry["setter"], 2, None)(
                self.h, ctypes.cast(cb, ctypes.c_void_p).value)
            rcc._bind_export(eng, entry["rdy_setter"], 2, None)(
                self.h,
                ctypes.cast(rdy_cb, ctypes.c_void_p).value)
        self._keepalive = keepalive
        sv.load_elf(elf)
        self.cycle = 0
        self._flush_done = False
        # The aux queue must start empty in this process.
        stale = self.drain_aux()
        if stale != [0]:
            raise RuntimeError(
                f"aux stream not empty at engine start "
                f"({stale[:8]}...) - the engine .so was "
                f"already used in this process")

    def _wrap_store(self, handler):
        def wrapped(req):
            if self.readout is not None:
                self.readout._record_store(req)
            return handler(req)

        return wrapped

    def drain_aux(self):
        n = self._aux_drain(self.h)
        return [self._aux_word(self.h, i) for i in range(n)]

    def bd_read(self, leaf, tid=0):
        return self._bd_leaf(tid, leaf)

    def committed_csr_dict(self, readout):
        """The committed-CSR dict, read_committed_csrs'
        contract: present slots only (live backdoor scalars;
        event-fold values for the list families), with the
        FP views overwritten from the composite fold."""
        from o3.csr_file_cl import CSR_STORAGE_KEYS

        d = {}
        lo = self.bd_read("present_lo")
        hi = self.bd_read("present_hi")
        for slot, key in enumerate(CSR_STORAGE_KEYS):
            present = (lo >> slot) & 1 if slot < 64 else \
                (hi >> (slot - 64)) & 1
            if not present:
                continue
            kind, leaf = self._slot_table[slot]
            if kind == "scalar":
                d[key] = self.bd_read(leaf) & U64
            else:
                d[key] = readout._csr_fold.get(key, 0) & U64
        comp = readout.committed_fflags()
        d[0x001] = comp & 0x1F
        d[0x002] = (comp >> 5) & 0x7
        d[0x003] = comp & 0xFF
        return d

    # -- the split-tick loop (run_compiled_core's sequence) --
    def sim_tick(self):
        sv = self.sv
        if sv.halted:
            if not self._flush_done:
                # One ff-only tick collects the final batch's
                # ROB drop payloads; nothing else advances.
                self._f_tick_ff(self.h)
                self._flush_done = True
                self.readout.ingest(self.drain_aux(), "ff")
            return
        self._f_tick_ff(self.h)
        self.readout.ingest(self.drain_aux(), "ff")
        sv.process_dcache()
        sv.process_icache()
        sv.process_interrupt()
        sv.process_tlb()
        sv.process_va_probe()
        self._f_tick_update(self.h)
        self.readout.ingest(self.drain_aux(), "update")
        sv.tick_ff(False)
        self.cycle += 1

    def halted_and_drained(self):
        if not self.sv.halted:
            return False
        ro = self.readout
        if (
            ro is None
            or ro._h1_pending
            or ro._completed is not None
        ):
            return False
        if not self._flush_done:
            # The readout is already drained, but the finish
            # reconciliation (F1(iii)) must see the flush
            # tick's drain ingested. Run the ff-only tick
            # here rather than reporting not-halted and
            # spending a driver iteration on it: the
            # driver's cycle count is its iteration count,
            # and an extra iteration would break the D22
            # counter equivalence with the Python DUT. The
            # tick retires nothing, and with no batch pending
            # its drain cannot complete or publish anything.
            self._f_tick_ff(self.h)
            self._flush_done = True
            ro.ingest(self.drain_aux(), "ff")
            if ro._h1_pending or ro._completed is not None:
                return False
        # The stream is finished: reconcile the retire
        # accounting before reporting halted, so a silently
        # lost batch fails loudly here instead of passing as
        # a clean halt (F1(iii)).
        ro.reconcile_finish()
        return True


class _CompiledFacade:
    """The TB-shaped surface CosimDriver.run() touches:
    halted / sim_tick / exit_code / _cfg_exit_addr."""

    def __init__(self, host):
        self._host = host
        self._dbg_cycle = 0

    @property
    def _cfg_exit_addr(self):
        # The services' adopted exit address (the ELF's
        # tohost symbol, adopted at load_elf).
        return self._host.sv._cfg_exit_addr

    @property
    def halted(self):
        return self._host.halted_and_drained()

    @property
    def exit_code(self):
        return self._host.sv.exit_code

    def sim_tick(self):
        self._host.sim_tick()
        self._dbg_cycle = self._host.cycle


class CompiledCosimDriver(CosimDriver):
    """CosimDriver with the compiled core as the DUT. Only
    build() and the committed-CSR oracle differ."""

    def build(self):
        cfg, m = self.cfg, self.mods
        entry = m["read_elf_entry"](cfg.elf)
        if entry == 0:
            entry = cfg.start_pc
        engine_dir = os.environ.get(
            "PYO3_COSIM_ENGINE_DIR", "/Local/chenpeng/cc_bake")
        host = CompiledCoreHost(engine_dir, cfg.elf,
                                cfg.exit_addr)
        self.host = host
        self.tb = host.facade
        readout_cls = _make_readout_class()
        self.ro = readout_cls(host, tid=0)
        host.readout = self.ro
        self.ro._csr_snapshot = host.committed_csr_dict(self.ro)
        self.spk = self.spm.Cosim(
            cfg.elf,
            isa=cfg.isa,
            start_pc=entry,
            priv=cfg.priv,
            dtb=True,
            log_path="/dev/null",
            capture=True,
        )
        if self.spk.entry_point() != entry:
            raise RuntimeError(
                f"config mismatch: spike start_pc="
                f"{self.spk.entry_point():#x} != elf entry "
                f"{entry:#x}"
            )
        self.entry = entry
        self.exit_pa = self.norm_pa(
            int(host.sv._cfg_exit_addr))
        spk_tohost = self.norm_pa(int(self.spk.tohost_addr()))
        if spk_tohost and spk_tohost != self.exit_pa:
            raise RuntimeError(
                f"config mismatch: spike tohost={spk_tohost:#x} "
                f"!= exit_addr={self.exit_pa:#x}"
            )
        self.res.verdict = "ERROR"
        return self

    def _committed_csrs(self, num: int):
        d = self.ro._csr_snapshot
        if num in cosim.VIEW_MASKS and \
                num not in cosim.FP_VIEW_MASKS:
            if num == 0x100:
                c_val = _derive_status_view(d.get(0x300, 0))
            elif num == 0x104:
                c_val = d.get(0x304, 0) & 0x222 & \
                    self._committed_mideleg()
            elif num == 0x144:
                c_val = d.get(0x344, 0) & 0x222 & \
                    self._committed_mideleg()
            else:
                c_val = int(d.get(num, 0)) & U64
            return (c_val & U64, self._spike_csr(num), True)
        return (
            int(d.get(num, 0)) & U64,
            self._spike_csr(num),
            num in d,
        )

    def _committed_mideleg(self) -> int:
        return int(self.ro._csr_snapshot.get(0x303, 0)) & U64


def _ensure_isa_library_path():
    """The engine carries a DT_NEEDED for libstatic_isa.so
    with no rpath (the translator's extern seam); glibc fixes
    the search path at process start, so re-exec once with
    LD_LIBRARY_PATH pointing at the pyisa output directory -
    the same mechanism run_compiled_core uses."""
    isa_dir = os.path.join(cosim.PYMTL3_DIR, "pyisa", "out",
                           "riscv")
    ld = os.environ.get("LD_LIBRARY_PATH", "")
    if isa_dir in ld.split(":") or \
            os.environ.get("_COSIM_CC_REEXEC"):
        return
    os.environ["LD_LIBRARY_PATH"] = isa_dir + \
        (":" + ld if ld else "")
    os.environ["_COSIM_CC_REEXEC"] = "1"
    os.execvpe(sys.executable,
               [sys.executable] + sys.argv, os.environ)


def run_cosim_compiled(cfg, verbose: bool = True):
    """cosim.run_cosim with the compiled DUT: swap the driver
    class for the duration of the call (run_cosim resolves it
    from the module global at call time)."""
    _ensure_isa_library_path()
    orig = cosim.CosimDriver
    cosim.CosimDriver = CompiledCosimDriver
    try:
        return cosim.run_cosim(cfg, verbose=verbose)
    finally:
        cosim.CosimDriver = orig
