"""FV Config for BTB CL ↔ RTL formal equivalence verification.

This config file is the product of the CL→RTL conversion process.
It captures the mapping between BTBCL (Python dataclass) state and
BTBRTL (PyMTL3 Wire/BitStruct) state.

Generated during CL→RTL conversion; consumed by the automated Z3 prover.
"""

# Model class paths
CONFIG = {
    "cl_class_path": "o3.btb_cl.BTBCL",
    "rtl_class_path": "o3_rtl.btb_rtl.BTBRTL",

    # Concrete parameters for small-config proof
    "params": {
        "cfg_num_entries": 4,
        "cfg_assoc": 2,
        "cfg_tag_bits": 4,
        "cfg_inst_shift": 2,
        "cfg_num_threads": 1,
        "cfg_addr_bits": 8,
    },

    # Z3 solver timeout (ms)
    "timeout_ms": 30000,

    # State mappings: CL variable → RTL variable
    # For arrays, the is_array flag triggers flat variable generation
    # CL uses _state_ prefix (cl_checker naming convention); RTL uses bare names
    "state_mappings": [
        # 2D array: _state_entries[set][way] → entries[set][way] — 9 fields per entry
        {
            "cl_name": "_state_entries",
            "rtl_name": "entries",
            "width": 0,  # Array — width per field specified in array_spec
            "is_array": True,
            "array_spec": "_state_entries",
        },
        # 2D array: _state_lru[set][position] → lru[set][position] — way index (1 bit for assoc=2)
        {
            "cl_name": "_state_lru",
            "rtl_name": "lru",
            "width": 1,  # WayBits = 1 for assoc=2
            "is_array": True,
            "array_spec": "_state_lru",
        },
    ],

    # Array specs: dimensions and field layouts for Z3 flattening
    "array_specs": [
        # Committed state: _state_entries ↔ entries
        {
            "cl_name": "_state_entries",
            "rtl_name": "entries",
            "dim1": 2,   # num_sets = cfg_num_entries // cfg_assoc = 4 // 2
            "dim2": 2,   # assoc = cfg_assoc = 2
            "fields": [
                "valid", "tag", "target", "branch_type",
                "is_call", "is_return", "is_indirect", "is_uncond",
                "inst_size",
            ],
            "field_widths": {
                "valid": 0,        # Bool
                "tag": 4,          # cfg_tag_bits
                "target": 8,       # cfg_addr_bits
                "branch_type": 3,  # BranchTypeWidth
                "is_call": 0,      # Bool
                "is_return": 0,    # Bool
                "is_indirect": 0,  # Bool
                "is_uncond": 0,    # Bool
                "inst_size": 0,    # Bool
            },
        },
        # Committed state: _state_lru ↔ lru
        {
            "cl_name": "_state_lru",
            "rtl_name": "lru",
            "dim1": 2,   # num_sets
            "dim2": 2,   # assoc
            "fields": ["way"],  # Single field: way index
            "field_widths": {
                "way": 1,  # WayBits = 1 for assoc=2
            },
        },
        # Next-state shadow: _next_entries (computed by @update_once, committed by @update_ff)
        {
            "cl_name": "_next_entries",
            "rtl_name": "entries",
            "dim1": 2,
            "dim2": 2,
            "fields": [
                "valid", "tag", "target", "branch_type",
                "is_call", "is_return", "is_indirect", "is_uncond",
                "inst_size",
            ],
            "field_widths": {
                "valid": 0, "tag": 4, "target": 8, "branch_type": 3,
                "is_call": 0, "is_return": 0, "is_indirect": 0,
                "is_uncond": 0, "inst_size": 0,
            },
        },
        # Next-state shadow: _next_lru
        {
            "cl_name": "_next_lru",
            "rtl_name": "lru",
            "dim1": 2,
            "dim2": 2,
            "fields": ["way"],
            "field_widths": {
                "way": 1,
            },
        },
    ],

    # Input mappings: CL CalleeIfcCL methods → RTL input signals.
    # The CL→Z3 translator expects these CL-side input names:
    #   update_val, update_pc, update_target, update_type,
    #   update_call, update_ret, update_ind, update_unc, update_isz,
    #   access_val, access_pc,
    #   flush_val.
    # Mapping RTL signal names to those CL names ensures both translations
    # share the same Z3 input variables.
    "input_mappings": [
        {
            "cl_method": "access_req",
            "rtl_signals": {
                "access_req_val": "access_val",
                "access_req_msg_pc": "access_pc",
            },
        },
        {
            "cl_method": "update_req",
            "rtl_signals": {
                "update_req_val": "update_val",
                "update_req_msg_pc": "update_pc",
                "update_req_msg_target": "update_target",
                "update_req_msg_branch_type": "update_type",
                "update_req_msg_is_call": "update_call",
                "update_req_msg_is_return": "update_ret",
                "update_req_msg_is_indirect": "update_ind",
                "update_req_msg_is_uncond": "update_unc",
                "update_req_msg_inst_size": "update_isz",
            },
        },
        {
            "cl_method": "flush_req",
            "rtl_signals": {
                "flush_val": "flush_val",
            },
        },
    ],

    # Output mappings (ADR-0006): CL method return values ↔ RTL output signals.
    # Output and rdy equivalence are proof GOALS (negated and checked),
    # not assumptions.  Only val consistency is an assumption.
    "output_mappings": [
        # access_req returns BTBAccessResp — 8 fields mapped to access_resp.msg.*
        # The _access method takes `req` (a BTBAccessReq dataclass) as argument.
        # We inject req as a dict of field→shared input so req.btb_access_pc
        # resolves to the shared access_pc input.
        {
            "cl_method": "access_req",
            "return_fields": {
                "btb_access_hit": "access_resp_msg_hit",
                "btb_access_target": "access_resp_msg_target",
                "btb_access_type": "access_resp_msg_branch_type",
                "btb_access_is_call": "access_resp_msg_is_call",
                "btb_access_is_return": "access_resp_msg_is_return",
                "btb_access_is_indirect": "access_resp_msg_is_indirect",
                "btb_access_is_uncond": "access_resp_msg_is_uncond",
                "btb_access_inst_size": "access_resp_msg_inst_size",
            },
            # SendIfcRTL.val — the module-driven valid for the response
            "rtl_val": "access_resp_val",
            # RecvIfcRTL.rdy — the module-driven ready on the input side
            "rtl_rdy": "access_req_rdy",
            # Method arguments: req is a BTBAccessReq struct with one field
            # we care about (btb_access_pc).  Map it to the shared access_pc input.
            "method_args": {
                "req": {
                    "btb_access_pc": "access_pc",
                },
            },
        },
        # update_req has no return value (void method) — only rdy to verify
        # The _buffer_update method takes `req` (a BTBUpdateReq dataclass).
        {
            "cl_method": "update_req",
            "return_fields": {},
            "rtl_rdy": "update_req_rdy",
            "method_args": {
                "req": {
                    "btb_update_pc": "update_pc",
                    "btb_update_target": "update_target",
                    "btb_update_type": "update_type",
                    "btb_update_is_call": "update_call",
                    "btb_update_is_return": "update_ret",
                    "btb_update_is_indirect": "update_ind",
                    "btb_update_is_uncond": "update_unc",
                    "btb_update_inst_size": "update_isz",
                },
            },
        },
        # flush_req has no return value (void method) — only rdy to verify
        {
            "cl_method": "flush_req",
            "return_fields": {},
            "rtl_rdy": "flush_rdy",
        },
    ],

    # Extra RTL state not in CL (pipeline registers, etc.)
    # For BTB, both models have the same effective state
    "extra_rtl_state": [],

    # Module-specific state invariants applied to the pre-state.
    # The prover dispatches by "type" to a registered invariant builder.
    "state_invariants": [
        {"type": "lru"},
    ],

    # Pending variable → input mappings (config-driven, replaces hardcoded
    # BTB-specific patterns in the CL-to-Z3 translator).
    # Each pending variable maps to:
    #   valid_input: the input Z3 var name for "is not None" checks
    #   fields: dict of CL dataclass field → input Z3 var name (empty for bools)
    "pending_mappings": {
        "_pending_flush": {
            "valid_input": "flush_val",
            "fields": {},
        },
        "_pending_update": {
            "valid_input": "update_val",
            "fields": {
                "btb_update_pc": "update_pc",
                "btb_update_target": "update_target",
                "btb_update_type": "update_type",
                "btb_update_is_call": "update_call",
                "btb_update_is_return": "update_ret",
                "btb_update_is_indirect": "update_ind",
                "btb_update_is_uncond": "update_unc",
                "btb_update_inst_size": "update_isz",
            },
        },
    },
}
