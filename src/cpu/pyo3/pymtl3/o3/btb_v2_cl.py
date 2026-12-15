"""BTB_v2 — the v2 branch-target buffer as `cfg_num_banks` ported banks.

Spec reference: BPredUnit_CL_v2_Block_Spec.md §3.6 (storage — primary),
§1.2 (`btb_window_req / resp`), §1.6.1 (sub-block ports), §7 (parameters).
Plan: docs/superpowers/plans/2026-09-28-plan-2a-l1-l2-transport.md §2A.8b/#52,
ADR-0050 D1 ("the bank IS the port boundary").

This component owns NO storage and NO read or write port.  It is the partition:
`cfg_num_banks` `BTBBankV2CL` children, each holding whole sets of the array
with its own 1R1W, plus the pure address law that names the child a PC belongs
to.  Everything else about a BTB — record layout, admission, the slot pool, the
per-set LRU, the install and fill buffers — lives in the bank and is addressed
by a LOCAL set index there.

Why the array-level `window_req`/`update_req`/`fill_req` ports are gone (all
three used to live here).  A CL `rdy()` takes no argument, so a port that spans
banks can answer only "SOME bank has room" or "EVERY bank has room".  The first
is the §1(a) silent drop: a read accepted on the strength of an unrelated free
bank is routed to a busy one and its buffered MRU promotion vanishes without a
signal.  The second is honest but buys nothing — one full bank stops the array,
which is exactly the serialization banking exists to remove.  Per-bank ports
move the choice to the requester, which is the only party holding the address,
and `bank_of()` is what lets it route.  The bank asserts on a misrouted request,
so an un-routed caller fails by name instead of returning a wrong answer.

What stays array-wide is precisely the traffic that has no address to route on:
`flush`, a broadcast.  The two committed-state queries the `L1 ⊆ L2` invariant
needs are also exposed here, but they are routed conveniences, not ports: a
window lives in one bank, so each query is answered by exactly one child.

`cfg_num_banks=1` is the degenerate default: the array is one bank holding every
set, and the local set index equals the global one, so the pre-banking behaviour
is reproducible through the new structure rather than beside it.
"""

from dataclasses import dataclass

from pymtl3 import *

from .btb_bank_v2_cl import (
    BTB_V2_MIN_INST_SIZE,
    BTB_V2_TYPE_CALL,
    BTB_V2_TYPE_COND,
    BTB_V2_TYPE_DIRECT,
    BTB_V2_TYPE_INDIRECT,
    BTB_V2_TYPE_RETURN,
    BTBBankV2CL,
    BTBBankV2Cfg,
    BTBInstallV2,
    BTBWayV2,
    BTBWindowRecord,
)
from .interfaces.bpu_btb_ifc_v2 import BTBUpdateReqV2

__all__ = [
    "BTB_V2_MIN_INST_SIZE",
    "BTB_V2_TYPE_CALL",
    "BTB_V2_TYPE_COND",
    "BTB_V2_TYPE_DIRECT",
    "BTB_V2_TYPE_INDIRECT",
    "BTB_V2_TYPE_RETURN",
    "BTBBankV2CL",
    "BTBInstallV2",
    "BTBv2CL",
    "BTBWayV2",
    "BTBWindowRecord",
]


@dataclass(frozen=True)
class BTBv2Cfg:
    num_sets: int = 16
    ways: int = 4
    tag_bits: int = 16
    ft_size: int = 32
    num_threads: int = 1
    num_banks: int = 1


class BTBv2CL(Component):
    """The window-organized BTB (v2) as an array of independently-ported banks.

    Ports (spec §1.6.1): `flush_req` only — the one request with no address to
    route on.  A caller reaches a read, install or fill port through
    `s.banks[ bank_of(pc) ]`, whose `rdy()` is then exact for the bank it gates.

    Accessors (pure, no port, no state): `bank_of`, `local_of`, `_win_index`,
    `_win_tag`, `_find_way`, `committed_window`, `agrees_committed`,
    `total_port_defer_cycles`, `total_fill_port_defer_cycles`.
    """

    def construct(s, cfg: BTBv2Cfg = BTBv2Cfg()):
        # ------------------------------------------------------------------
        # The partition.  These four asserts are the whole legality of banking:
        # the bank count is a power of two (the split is bitfield, not
        # arithmetic), it does not exceed the set count, the set count is a power
        # of two (§3.6 indexes with `%`), and the division is exact — a bank owns
        # WHOLE sets because the target pool, the per-set LRU row and every slot
        # claim are set-local, and a sub-set bank would put two banks inside one
        # pool and re-couple exactly what banking exists to separate (ADR-0050
        # D1).  The geometry of a window (FT_SIZE, slots) is asserted by the bank
        # that holds it.
        # ------------------------------------------------------------------
        assert (
            cfg.num_banks > 0 and (cfg.num_banks & (cfg.num_banks - 1)) == 0
        ), (
            f"BTBv2CL: cfg_num_banks={cfg.num_banks} must be a power of 2 "
            "(the bank field is the low bits of the set index)"
        )
        assert (
            cfg.num_sets > 0 and (cfg.num_sets & (cfg.num_sets - 1)) == 0
        ), f"BTBv2CL: cfg_num_sets={cfg.num_sets} is not a power of 2"
        assert cfg.num_banks <= cfg.num_sets, (
            f"BTBv2CL: cfg_num_banks={cfg.num_banks} exceeds cfg_num_sets="
            f"{cfg.num_sets}; every bank must own at least one whole set"
        )
        assert cfg.num_sets % cfg.num_banks == 0, (
            f"BTBv2CL: cfg_num_sets={cfg.num_sets} not divisible by "
            f"cfg_num_banks={cfg.num_banks}; a bank owns whole sets, so the "
            "partition must be exact"
        )

        s._cfg_num_sets = cfg.num_sets
        s._cfg_ways = cfg.ways
        s._cfg_tag_bits = cfg.tag_bits
        s._cfg_ft_size = cfg.ft_size
        s._cfg_num_threads = cfg.num_threads
        s._cfg_num_banks = cfg.num_banks
        s._cfg_slots = cfg.ft_size // BTB_V2_MIN_INST_SIZE
        s._cfg_bank_mask = cfg.num_banks - 1

        # `log2(cfg_num_banks)`, derived by explicit division so it is a plain
        # compile-time constant (R_FV02 forbids a parameterised loop bound; the
        # bound here is the literal 32).
        s._cfg_bank_shift = 0
        t = cfg.num_banks
        for _i in range(32):
            if t > 1:
                s._cfg_bank_shift = s._cfg_bank_shift + 1
                t = t // 2

        # ------------------------------------------------------------------
        # The banks.  Each is a complete BTB restricted to its own sets, with
        # literal `window_req`/`update_req`/`fill_req`/`flush_req` ports; the
        # child is constructed with the ARRAY's geometry plus its own bank id, so
        # the global→local set translation happens once, at its boundary.
        # ------------------------------------------------------------------
        # `banks` is a child-component collection, not a state variable: R_VAR's
        # prefix taxonomy and R14's "@update_ff must write it" both describe the
        # `_pending_/_next_/_state_` arrays.  R_FV12 rejects a comprehension on the
        # assignment itself but accepts a `const_func` call, which is also the
        # honest description: this builds constant structure, once, at elaboration.
        # The children MUST be produced by one assignment to `s.banks` — PyMTL3
        # registers Components when the container is bound to the parent, so a
        # template list filled element-by-element later elaborates as bare Python
        # objects with no `construct()` run on them.
        # cl_check: const_func
        def _make_banks():
            return [
                BTBBankV2CL(
                    cfg=BTBBankV2Cfg(
                        num_sets=cfg.num_sets,
                        ways=cfg.ways,
                        tag_bits=cfg.tag_bits,
                        ft_size=cfg.ft_size,
                        num_threads=cfg.num_threads,
                        num_banks=cfg.num_banks,
                        bank_id=b,
                        pool_evict_debug=False,
                    )
                )
                for b in range(cfg.num_banks)
            ]

        s.banks = _make_banks()  # cl_check: allow=R_VAR,R14

        # ------------------------------------------------------------------
        # The one array-wide port: a flush has no address, so it is a broadcast
        # and there is nothing to route.  `rdy()` is the AND over the banks,
        # which is the honest form of a broadcast guard — refusing because some
        # other bank is busy costs a cycle and says nothing false, whereas the
        # OR form would accept a broadcast that only half the array received.
        # The call drives every bank in the same cycle, so the array is invalid
        # on one edge or on none; a flush that landed on part of the array would
        # be an invariant the `L1 ⊆ L2` check cannot express.
        #
        # THE GUARD IS EXACT, and not by luck.  A bank's flush latch is set by
        # this broadcast and cleared by the same cycle's `up_process`, so
        # `flush_req.rdy()` can only be False because a flush is ALREADY
        # buffered in that bank this cycle — which, with the one caller this
        # array has, means the AND refuses the whole broadcast rather than
        # admitting a partial one.  No per-bank retry is needed for that, and
        # per-bank flush CALLERS must not be added: they would let a caller
        # invalidate a strict SUBSET of banks, which is the one state §1.6.1's
        # "carries no address" carve-out exists to make unrepresentable.
        # (ADR-0050 #54, decided 2026-10-04: keep the broadcast, do not
        # componentize it.)
        #
        # WIRED, NOW DRIVEN — by the serialize-after leg.  §1.6.1 names the
        # port and §3.6 says what it does ("clear all ways").  The event is a
        # committed serialize-after (fence.i / CSR / sfence): Commit raises a
        # level while its FSM sits in `SquashAfterPending`, BAC turns that
        # level into ONE pulse at the `_squash` it is applying, and the BPU
        # fans the pulse out to BOTH arrays (ADR-0049: a stale L2 window
        # would re-install on the next probe, so L1-only is not a flush).  A
        # stale BTB target was already caught by mispredict recovery; this
        # closes the accuracy gap, and it is also the destination `L1 ⊆ L2`
        # and the reset law want.
        # ------------------------------------------------------------------

        def _buffer_flush(req):
            """Broadcast an invalidate-all to every bank (§1.6.1).

            Driven by the serialize-after redirect (see the block above); the
            BPU is the one caller and issues at most one pulse per cycle.
            """
            for b in range(s._cfg_num_banks):
                s.banks[b].flush_req(req)

        def _flush_free():
            """`flush_req.rdy()` — every bank's flush latch free (AND, not ANY)."""
            for b in range(s._cfg_num_banks):
                if not s.banks[b].flush_req.rdy():
                    return False
            return True

        s.flush_req = CalleeIfcCL(
            method=_buffer_flush, rdy=_flush_free, Type=None
        )

        # The bank's own `M(flush_req) < U(up_process)` edge orders a call made
        # ON that bank's port, but this array's method reaches the banks from
        # Python: the scheduler would only see this array's callee node and
        # could run `up_process` first, applying the flush one pass late —
        # exactly too late for the first post-redirect read at R+1.  One edge
        # per bank is required because `rdy()`/the broadcast is the AND over
        # all of them; they are not a cycle (the array method has no other
        # successor).
        for _b in range(s._cfg_num_banks):
            s.add_constraints(M(s.flush_req) < U(s.banks[_b].up_process))

        # ------------------------------------------------------------------
        # The address law, written once in the bank and routed from here.
        # ------------------------------------------------------------------

        def _global_set_of(pc):
            """§3.6's set index of `pc` in the ARRAY's numbering."""
            return s.banks[0]._global_set_of(pc)

        def _bank_of(pc):
            """The bank that owns `pc` — a pure function of the address.

            This is the accessor a requester uses to choose among the per-bank
            ports.  It takes a PC and not a set index because the caller holds a
            PC: an FT's window base, an install's branch pc, a fill's window.
            """
            return _global_set_of(pc) & s._cfg_bank_mask

        def _local_of(gset):
            """A bank's LOCAL row for a global set index (§3.6's split)."""
            return gset >> s._cfg_bank_shift

        def _win_index(pc):
            """§3.6 `index = win % num_sets`, in the ARRAY's numbering.

            Deliberately GLOBAL here and LOCAL in the bank: a test pins the
            keying of the array it configured, and only the routing code needs
            the bank's row.  `_bank_of(pc)`/`_local_of()` are the pair that turns
            one into the other.
            """
            return _global_set_of(pc)

        def _win_tag(pc):
            """§3.6 `tag = (win >> log2(num_sets)) & mask` — bank-independent."""
            return s.banks[0]._win_tag(pc)

        def _find_way(set_idx, tag):
            """Way holding `tag` in the ARRAY's set `set_idx`, or -1."""
            bank = set_idx & s._cfg_bank_mask
            return s.banks[bank]._find_way(_local_of(set_idx), tag)

        def _committed_window(start_pc):
            """The window of `start_pc` as COMMITTED, with no MRU side effect.

            A window lives in one bank, so this is one child's pure read.  It
            takes a PC rather than a set index because that is what the
            `L1 ⊆ L2` check has.
            """
            return s.banks[_bank_of(start_pc)].committed_window(start_pc)

        def _agrees_committed(inst: BTBUpdateReqV2):
            """Does the COMMITTED cell at `inst.key` already say exactly `inst`?

            The array's own update-if-disagreeing predicate, asked of settled
            state — routed to the bank that holds the record, so the invariant
            and the admission rule cannot drift apart.
            """
            # The ROUTING and the ROW both come from the key, so the bank that is
            # asked is the bank whose window holds the record (§0.2(1)).  Routing
            # by a start while the bank derives its row from the key would put a
            # straddling branch in one bank and look for it in another.
            #
            # BT4 (companion to T3-alpha): the caller hands the array
            # the port record (BTBUpdateReqV2); the bank's predicate
            # speaks its buffered-install record (BTBInstallV2) -- the
            # same §1.6.1 message under its internal name, field for
            # field.  The restatement happens here, at the array's
            # boundary, so each side keeps its own record.
            return s.banks[_bank_of(inst.key)].agrees_committed(
                BTBInstallV2(
                    valid=inst.valid,
                    key=inst.key,
                    target=inst.target,
                    tid=inst.tid,
                    br_type=inst.br_type,
                    is_call=inst.is_call,
                    is_return=inst.is_return,
                    is_indirect=inst.is_indirect,
                    is_uncond=inst.is_uncond,
                )
            )

        # ------------------------------------------------------------------
        # Census aggregation.  The per-bank port counters stay per-bank (a
        # deferral is a fact about one bank's one port); these two sums exist so
        # a run-level diagnostic can still print one number for the array.
        # ------------------------------------------------------------------

        def _total_port_defer_cycles():
            """Install-port deferrals summed over the banks."""
            n = 0
            for b in range(s._cfg_num_banks):
                n = n + s.banks[b]._state_port_defer_cycles
            return n

        def _total_fill_port_defer_cycles():
            """Fill-port deferrals summed over the banks."""
            n = 0
            for b in range(s._cfg_num_banks):
                n = n + s.banks[b]._state_fill_port_defer_cycles
            return n

        def _total_way_hit_evictions():
            """#76 ruling: way-hit writes that took pool slots from OTHER ways.

            The cost side of the law — every event is a window destroyed to keep a
            different window alive.  Zero means the branch never fired; it is not
            evidence the branch is unreachable, which is why the bank asserts.
            """
            n = 0
            for b in range(s._cfg_num_banks):
                n = n + s.banks[b]._state_way_hit_evictions
            return n

        # Bind the construct-local helpers on `s`: PyMTL3 resolves every
        # `s.<name>` written inside a block or method to a component attribute,
        # so a closure-local helper is invisible to the AST passes otherwise.
        s._global_set_of = _global_set_of
        s.bank_of = _bank_of
        s.local_of = _local_of
        s._win_index = _win_index
        s._win_tag = _win_tag
        s._find_way = _find_way
        s.committed_window = _committed_window
        s.agrees_committed = _agrees_committed
        s.total_port_defer_cycles = _total_port_defer_cycles
        s.total_fill_port_defer_cycles = _total_fill_port_defer_cycles
        s.total_way_hit_evictions = _total_way_hit_evictions

    def num_banks(s):
        """The bank count — the size of every per-bank port array a caller needs."""
        return s._cfg_num_banks

    def find_bank(s, pc):
        """The child component that owns `pc`.

        One expression for the whole routing act:
        `s.btb.find_bank(pc).window_req.rdy()` asks exactly the port the read
        would use, which is what an array-wide guard could never honestly answer.
        """
        return s.banks[s.bank_of(pc)]
