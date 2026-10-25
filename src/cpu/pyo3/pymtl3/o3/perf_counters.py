"""Extensible O3 performance-counter registry.

Every O3 block that owns a counter of interest registers its own counter
here (a per-source-of-truth collection). The bare-metal testbench aggregates
the registry and prints a labeled table at the end of every run.

Adding a future counter = one entry in `REGISTRY` + one increment site in the
owning block. No other code changes.

Counter names are stable identifiers (snake_case); `label` is the human
readable name printed by the TB.
"""

# name -> {"label": str, "owner": str, "desc": str}
REGISTRY = {
    # v2 frontend (ADR-0047) BPredUnit_v2 pulses — BPU v2 spec §1.5 + I4
    # accounting. The v1-era cpred/ras/indirect counters were deleted with v1
    # (commit "v2 frontend — unified squash, BAC owns BPU/FTQ, v1 removed");
    # these are read through the BPU's `get_perf()` accessor.
    "predicted_ft": {
        "label": "FTs predicted",
        "owner": "bpred_unit_v2_cl",
        "desc": "accepted predict_ft calls (FTs formed with a prediction)",
    },
    "multimember_ft": {
        "label": "FTs with >=2 members",
        "owner": "bpred_unit_v2_cl",
        "desc": "member-bearing FTs with count>1 — liveness proof that the k>=2 folding path is exercised",
    },
    "k_cnt_nonzero": {
        "label": "correctives with k_cnt>0",
        "owner": "bpred_unit_v2_cl",
        "desc": "type-1 correctives whose derived k_cnt>0 — proves corrections actually fold leading members",
    },
    "mispred_squash": {
        "label": "mispredict squashes",
        "owner": "bpred_unit_v2_cl",
        "desc": "BPU v2 §1.5: type-1 corrective squashes ACCEPTED at the BPU's drain (BAC §3.2 merge/retry means only the accepted issue is unique)",
    },
    "btb_window_hit": {
        "label": "BTB window hits",
        "owner": "bpred_unit_v2_cl",
        "desc": "BPU v2 §1.5: btb_window_req responses with count>0 (window reads that found at least one member)",
    },
    "alloc_total": {
        "label": "BB rows allocated",
        "owner": "bpred_unit_v2_cl",
        "desc": "total hist BB-row allocations (I4 accounting)",
    },
    "rel_commit": {
        "label": "BB rows released by commit",
        "owner": "bpred_unit_v2_cl",
        "desc": "rows freed by the commit release rule (I4; alloc_total == rel_commit + rel_squash)",
    },
    "rel_squash": {
        "label": "BB rows released by squash",
        "owner": "bpred_unit_v2_cl",
        "desc": "rows freed by squash truncation (I4)",
    },
    "i1_violation": {
        "label": "I1 parity violations (want 0)",
        "owner": "bpred_unit_v2_cl",
        "desc": "should-never-fire: a predict whose live _ghr != its BB row's checkpoint image",
    },
    "release_accounting_mismatch": {
        "label": "row release residual (want 0)",
        "owner": "bpred_unit_v2_cl",
        "desc": "I4 leak assert residual: alloc_total - (rel_commit + rel_squash); evaluated from settled state",
    },
    "assertion_a_violation": {
        "label": "assertion A violations (want 0)",
        "owner": "bpred_unit_v2_cl",
        "desc": "should-never-fire: a commit named a BB row not reachable from the hist head",
    },
    "accept_count": {
        "label": "FTs accepted (armed)",
        "owner": "bpred_unit_v2_cl",
        "desc": "§1.5/#33: accepted predict_ft calls counted at the ONE post-refusal site, so dark and armed mean the same unit",
    },
    "finalize_count": {
        "label": "FTs finalized",
        "owner": "bpred_unit_v2_cl",
        "desc": "§3.9: records the finalize stage emitted; accept == finalize + voided + live is the transport law",
    },
    "triple_compared": {
        "label": "3.9 triples compared",
        "owner": "bpred_unit_v2_cl",
        "desc": "ADR-0049 §7: finalize decisions taken, == finalize_count + retry_total (T7b: a veto also compares)",
    },
    "retry_total": {
        "label": "§3.9 retries raised",
        "owner": "bpred_unit_v2_cl",
        "desc": "T7b B2b: vetoes that reached the RETRY arm. ZERO on every -p- ELF means the armed regression never exercised the retry leg, and this row is what says so",
    },
    "retry_shape": {
        "label": "retries: shape reason",
        "owner": "bpred_unit_v2_cl",
        "desc": "§3.9's first retry arm: the L2-vetted triple's terminal/end_pc differs from stage 1's",
    },
    "retry_target": {
        "label": "retries: target reason",
        "owner": "bpred_unit_v2_cl",
        "desc": "§3.9's second retry arm: same shape, differing pred_target (iPred/RAS). Pinned by construction only — no composed evidence yet",
    },
    "fill_count": {
        "label": "BTB L1<-L2 fills",
        "owner": "bpred_unit_v2_cl",
        "desc": "§3.9's capacity-driven fill, fired independently of the retry decision (ADR-0049 §9)",
    },
    "retry_fill_btb": {
        "label": "fills issued by a retry (BTB)",
        "owner": "bpred_unit_v2_cl",
        "desc": "T7b B2b: the re-form half of the repair, one window-wide write per bank (ADR-0050 D1/R3)",
    },
    "retry_fill_cpred": {
        "label": "cPred cells installed by retry",
        "owner": "bpred_unit_v2_cl",
        "desc": "T7b B2b ruling: the counter leg of the repair, a WRITE and not an RMW; T7d composes it with a same-cell train instead of overwriting",
    },
    "btb_l1_fill_port_lost": {
        "label": "L1 update lost to a fill",
        "owner": "bpred_unit_v2_cl",
        "desc": "ADR-0050 D5's PORT leg on the BTB — §3.9's fill -> update, counted at the loser; recoverable, which is why it is counted not asserted",
    },
    "btb_dual_install_queue_full": {
        "label": "atomic dual install refused",
        "owner": "bpred_unit_v2_cl",
        "desc": "ADR-0050 D5's QUEUE leg, counted ONCE for the pair; L1 subset-of-L2 holds because neither leg lands alone",
    },
    "provisional_alloc": {
        "label": "provisional allocations (want 0)",
        "owner": "bpred_unit_v2_cl",
        "desc": "ADR-0049 §5: allocation happens at finalize only, so any non-zero value is a rollback the model does not have",
    },
    "l1_subset_violation": {
        "label": "L1-subset-L2 viol (want 0)",
        "owner": "bpred_unit_v2_cl",
        "desc": "ADR-0049 §9/S19: sampled on BOTH finalize exits since T7b, which is the exit where an unrepairable disagreement has to name itself",
    },
    "l2_abstain_fallback": {
        "label": "L2 abstain fallbacks",
        "owner": "bpred_unit_v2_cl",
        "desc": "2A.7e: finalizes where L2 carried NO answer for the window, so §3.9's authority abstained and stage 1's own triple was adopted. Zero at any legal geometry; non-zero says a window L1 holds is missing from L2 — the state ADR-0050 R11's laws forbid, now survivable instead of a hang",
    },
    "member_disagreements": {
        "label": "member direction mismatches",
        "owner": "bpred_unit_v2_cl",
        "desc": "T7a's census by reason: the quantity that became load-bearing when T7b made a direction mismatch a VETO rather than a report",
    },
    "resolve_train": {
        "label": "training events at the resolve",
        "owner": "bpred_unit_v2_cl",
        "desc": "ADR-0048: the resolve is the only training event; D5's identity is built on this count",
    },
    "cpred_train_filtered": {
        "label": "trains withheld by D6",
        "owner": "bpred_unit_v2_cl",
        "desc": "ADR-0050 D6: a saving, never a refusal — it shares no name with any of the three refusal legs",
    },
    "finalize_stalled": {
        "label": "finalize stalls (FTQ/pools)",
        "owner": "bpred_unit_v2_cl",
        "desc": "§3.9/§6.1 FinalizeStall: the level, with finalize_stall_cycles as the duration",
    },
    "predict_refused": {
        "label": "predicts refused at the bound",
        "owner": "bpred_unit_v2_cl",
        "desc": "§1.8 ready: the bound is reached, so stage 1 holds; distinct from finalize_stalled by which stage is waiting",
    },
    "pair_pop_releases": {
        "label": "FTQ/buffer pair pops",
        "owner": "fetch_cl",
        "desc": "fetch targets released together with their prefetch-buffer entry (ADR-0052 D9.3)",
    },
    "pair_pop_stale_release": {
        "label": "releases with no entry to pair (want 0)",
        "owner": "fetch_cl",
        "desc": "the walk released an FTQ head that no prefetch entry named, so the pair pop freed nothing; a broken FTQ<->PDB 1:1 (ADR-0052 D9.3/D11). Closed by D11: it was a release taken against a cached head the same cycle's squash had already destroyed",
    },
    "stage_unstamped": {
        "label": "valid stages with no FT stamp",
        "owner": "fetch_cl",
        "desc": "must be 0: a stage is usable by the identity of the target its bytes were fetched for (ADR-0052 D9.3c), and an unstamped valid stage would bypass that gate",
    },
    "pair_pop_undelivered": {
        "label": "releases against an entry with no response (want 0)",
        "owner": "fetch_cl",
        "desc": "the pair pop found the chain head still Allocated (or Discarded, which is a chain defect) and took nothing: the release is owed and retried. A non-zero count is legal only at a site that ran past a target it never assembled; every site that emitted bytes from the head asserts instead (ADR-0052 D9.4)",
    },
    "straddle_emitted": {
        "label": "straddles completed in the predecessor's cycle",
        "owner": "fetch_cl",
        "desc": "instructions whose last-2-byte key is the successor's slot 0, assembled from AB1 while AB0's target was still the queue head (ADR-0052 D9.4); 0 on a program means the straddle path is untested there",
    },
    "straddle_waited": {
        "label": "straddles that waited on the successor's bytes",
        "owner": "fetch_cl",
        "desc": "the successor's first granule was not in AB1, so the walk stopped the target instead of guessing an attribution (ADR-0052 D9.4); the design's honest cost, expected to be rare",
    },
    "pair_pop_mismatch": {
        "label": "pair-pop name mismatches",
        "owner": "fetch_cl",
        "desc": "releases whose FIFO head entry was not the released target — the positional pairing broken; required to be 0 in both configurations",
    },
    # --- ADR-0052 D15: the 1:1 FTQ <-> prefetch buffer <-> assemble stage law ---
    # Three residuals, each evaluated by the block that owns both of its terms, so
    # the pairing is a number a gate can require to be 0 instead of a stream
    # comparison read backwards from a hang.
    "ftq_inserts": {
        "label": "fetch targets the queue accepted",
        "owner": "ftq_cl",
        "desc": "every insert that reached the SM's push_back, both the BAC-facing and the bac_to_ftq site (ADR-0052 D15)",
    },
    "ftq_pops": {
        "label": "queue pops applied",
        "owner": "ftq_cl",
        "desc": "positional pops that found a head and freed it — the only one being an assemble stage's fill (ADR-0052 D13 ruling 3, D14 rule 3)",
    },
    "ftq_pops_suppressed": {
        "label": "pops skipped by a same-cycle squash",
        "owner": "ftq_cl",
        "desc": "a fill raised the pop and this cycle's clear already destroyed the entry, so the pop had nothing to pop: the law's one legal difference from one-pop-per-fill (ADR-0052 D15)",
    },
    "ftq_pops_dropped": {
        "label": "pops applied to a headless queue (want 0)",
        "owner": "ftq_cl",
        "desc": "a pop that passed the squash gate and still found no SM head: the queue lost an entry between the raise's assert and the apply, so a fill's claim freed nothing (ADR-0052 D15)",
    },
    "ftq_cleared": {
        "label": "entries destroyed while still queued",
        "owner": "ftq_cl",
        "desc": "what each squash/reset clear destroyed, counted from the queue length it zeroes, so the residual stays 0 across a squash instead of going negative (ADR-0052 D15)",
    },
    "ftq_live": {
        "label": "entries still queued",
        "owner": "ftq_cl",
        "desc": "the registered queue length summed over threads — the residual's fourth term, committed in the same update as the counters",
    },
    "ftq_pairing_residual": {
        "label": "inserts - pops - cleared - live (want 0)",
        "owner": "ftq_cl",
        "desc": "an entry that vanished without being popped or cleared moves it up; a pop past empty moves it down. The per-cycle form of 'every fetch target the queue accepted leaves the queue exactly once' (ADR-0052 D15)",
    },
    "ftq_term_taken_no_target": {
        "label": "FTs taken-terminal with no target (want 0)",
        "owner": "ftq_cl",
        "desc": "an FTQ entry whose TermKind is TAKEN while pred_target is 0. Want 0 because the producer demotes such a terminal before publishing the triple (BPU v2 §1.8 step 4b), which is the licence ADR-0052 D16 used to delete the assembly-side re-check: a non-zero value says the guard was a safeguard, not a duplicate, and `build_inst` must take it back.",
    },
    "pdb_allocs": {
        "label": "prefetch-buffer claims opened",
        "owner": "fetch_cl",
        "desc": "_icache_buf_allocate grants, the only place a fetch target's claim begins (ADR-0052 D15)",
    },
    "ab_fills": {
        "label": "assemble-stage fills",
        "owner": "fetch_cl",
        "desc": "fills that took the FIFO head, freed it and raised its pop — one per fetch target and the queue's only pop source (ADR-0052 D13 ruling 3, D14 rule 3, D15)",
    },
    "pdb_discarded": {
        "label": "claims destroyed before any fill",
        "owner": "fetch_cl",
        "desc": "entries a ledger clear removed while still claimed; they never become stages, so the residual needs them as its own term (ADR-0052 D15)",
    },
    "pdb_live": {
        "label": "claims neither staged nor destroyed",
        "owner": "fetch_cl",
        "desc": "the registered chain length: in-flight transactions and delivered-but-unstaged targets, both of which are live claims",
    },
    "peek_consumes": {
        "label": "FTQ cursor consumptions",
        "owner": "fetch_cl",
        "desc": "pt_ftq_peek_advance raises, which D15's handshake law permits only together with an allocation — so this equaling pdb_allocs is 'no queue entry passed over, none asked for twice'",
    },
    "icache_requests": {
        "label": "I-cache window requests raised",
        "owner": "fetch_cl",
        "desc": "the foundation law stated on the port side: one request per fetch target the queue presented (ADR-0052 D15; the user's 'prefetch keeps icache request 1:1 to the FTQ entries')",
    },
    "pdb_full_refusals": {
        "label": "targets the ledger refused (#129, measure)",
        "owner": "per_thread_fetch_cl",
        "desc": "cycles a presented target could not be asked for because no ledger entry was free (free_list_head == 0). Not want-0: it is the measurement that says whether the ledger depth, not the port cap, is the binding limit",
    },
    "pdb_live_peak": {
        "label": "ledger chain high-water mark (#129)",
        "owner": "per_thread_fetch_cl",
        "desc": "peak of the registered chain length over the run; with a port cap above the depth, peak == depth is the evidence that the ledger is the binding limit",
    },
    "pdb_pairing_residual": {
        "label": "allocs - fills - discarded - live (want 0)",
        "owner": "fetch_cl",
        "desc": "every claim ends as a fill or as a discard; anything else is a leak or a double stage (ADR-0052 D15)",
    },
    "fetch_fault_seal_cycles": {
        "label": "cycles a valid AB0 went unassembled: fetch fault sealed (not want 0)",
        "owner": "fetch_cl",
        "desc": "ADR-0052 D17: a synchronous fetch fault DynInst is an exit, and the cycle that surfaces or delivers one seals the assembly until the trap's squash un-seats it. This is the seal replacing D14's address arm (`pc_below_stage`, deleted with it): the count should read about what that one did, and it is a fault consequence, never a range accident.",
    },
    "fill_pop_residual": {
        "label": "fills - pops - suppressed - dropped (want 0)",
        "owner": "frontend_cl",
        "desc": "the fill is the only pop, so the fetch side's fills and the queue side's pops are one act seen from two children; only their parent can compare them (ADR-0052 D15)",
    },
    "pop_name_mismatch": {
        "label": "fill name vs queue head disagreements",
        "owner": "ftq_cl",
        "desc": "reported, never gated: a fetch target's two endpoints are not identities, so a re-formed target legitimately names a different end_pc while the ORDER still holds (ADR-0052 D13)",
    },
    "load_committed": {
        "label": "loads executed",
        "owner": "commit_cl",
        "desc": "total loads architecturally executed (committed)",
    },
    "lr_committed": {
        "label": "LR executed",
        "owner": "commit_cl",
        "desc": "total load-reserved (LR) executed",
    },
    "store_committed": {
        "label": "stores executed",
        "owner": "commit_cl",
        "desc": "total stores architecturally executed (committed)",
    },
    "sc_committed": {
        "label": "SC executed",
        "owner": "commit_cl",
        "desc": "total store-conditional (SC) executed",
    },
    "store_violation_squash": {
        "label": "store-violation-check squashes",
        "owner": "lq_core_cl",
        "desc": "LQ_VIOL-class store-violation squashes",
    },
    "decode_continuity_squashes": {
        "label": "Decode stream-discontinuity squashes (want 0)",
        "owner": "decode_cl",
        "desc": "ADR-0052 D16 #101, the ownership transfer: Fetch used to catch a control miss itself (its one PC-judging assembly site); with assembly no longer computing or judging program counters, Decode checks every consecutive fetch-target pair (a, b) for b.pc == expected_next(a) (pred_pc if a.pred_taken else a.pc+a.size) and resteers at the break without training the BPU. Any non-zero value says Fetch assembled a target that does not follow the prediction the front is carrying",
    },
    "all_squashes": {
        "label": "ALL squashes",
        "owner": "rob_cl",
        "desc": "total of every squash event the ROB handles",
    },
}


def get_counter_names():
    """Return the ordered list of registry counter names."""
    return list(REGISTRY.keys())
