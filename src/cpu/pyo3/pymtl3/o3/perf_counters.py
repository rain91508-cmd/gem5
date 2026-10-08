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
    "fetch_resteer_to_bac": {
        "label": "fetch resteers to BAC",
        "owner": "fetch_cl",
        "desc": "total fetch resteer requests sent to BAC",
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
    "all_squashes": {
        "label": "ALL squashes",
        "owner": "rob_cl",
        "desc": "total of every squash event the ROB handles",
    },
}


def get_counter_names():
    """Return the ordered list of registry counter names."""
    return list(REGISTRY.keys())
