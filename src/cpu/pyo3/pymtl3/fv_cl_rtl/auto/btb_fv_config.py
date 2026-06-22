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
    "state_mappings": [
        # 2D array: entries[set][way] — 9 fields per entry
        {
            "cl_name": "entries",
            "rtl_name": "entries",
            "width": 0,  # Array — width per field specified in array_spec
            "is_array": True,
            "array_spec": "entries",
        },
        # 2D array: lru[set][position] — way index (1 bit for assoc=2)
        {
            "cl_name": "lru",
            "rtl_name": "lru",
            "width": 1,  # WayBits = 1 for assoc=2
            "is_array": True,
            "array_spec": "lru",
        },
    ],

    # Array specs: dimensions and field layouts for Z3 flattening
    "array_specs": [
        {
            "cl_name": "entries",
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
        {
            "cl_name": "lru",
            "rtl_name": "lru",
            "dim1": 2,   # num_sets
            "dim2": 2,   # assoc
            "fields": ["way"],  # Single field: way index
            "field_widths": {
                "way": 1,  # WayBits = 1 for assoc=2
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

    # Extra RTL state not in CL (pipeline registers, etc.)
    # For BTB, both models have the same effective state
    "extra_rtl_state": [],
}
