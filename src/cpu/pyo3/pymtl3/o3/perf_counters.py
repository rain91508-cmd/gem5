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
