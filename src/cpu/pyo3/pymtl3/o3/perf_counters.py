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
    "cpred_predicted": {
        "label": "cpred predicted",
        "owner": "bpred_unit_cl",
        "desc": "conditional branches predicted (cpred direction predictor)",
    },
    "cpred_mispred_squash": {
        "label": "cpred mispred squash",
        "owner": "bpred_unit_cl",
        "desc": "conditional branch mispredict squashes (real type-1 corrective squashes only; type-2 placeholder/promoted rows excluded — grill 2026-09-09)",
    },
    "cpred_btb_miss_redirect": {
        "label": "cpred BTB-miss redirect",
        "owner": "bpred_unit_cl",
        "desc": "real BTB-miss-then-taken fetch redirects (type-1 corrective squashes of placeholder/promoted rows resolved taken) — the coverage cost the honest mispredict counter must not hide (grill 2026-09-09)",
    },
    "ras_predicted": {
        "label": "return predicted (RAS)",
        "owner": "bpred_unit_cl",
        "desc": "function returns predicted by the Return Address Stack",
    },
    "ras_mispred": {
        "label": "RAS mispredicts",
        "owner": "bpred_unit_cl",
        "desc": "return mispredicts (RAS)",
    },
    "indirect_predicted": {
        "label": "indirect predicted",
        "owner": "bpred_unit_cl",
        "desc": "indirect branches predicted",
    },
    "indirect_mispred": {
        "label": "indirect mispredicts",
        "owner": "bpred_unit_cl",
        "desc": "indirect branch mispredicts",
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
