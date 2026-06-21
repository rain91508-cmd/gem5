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

    # Input mappings: CL CalleeIfcCL methods → RTL input signals
    "input_mappings": [
        {
            "cl_method": "access_req",
            "rtl_signals": {
                "access_req_val": "req_valid",
                "access_req_msg_pc": "pc",
                "access_req_msg_branch_type": "branch_type",
            },
        },
        {
            "cl_method": "update_req",
            "rtl_signals": {
                "update_req_val": "update_valid",
                "update_req_msg_pc": "pc",
                "update_req_msg_target": "target",
                "update_req_msg_branch_type": "branch_type",
            },
        },
        {
            "cl_method": "flush_req",
            "rtl_signals": {
                "flush_val": "flush_valid",
            },
        },
    ],

    # Extra RTL state not in CL (pipeline registers, etc.)
    # For BTB, both models have the same effective state
    "extra_rtl_state": [],
}
