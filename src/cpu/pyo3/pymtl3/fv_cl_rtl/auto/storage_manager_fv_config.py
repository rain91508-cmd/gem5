"""FV Config for StorageManager CL ↔ RTL formal equivalence verification.

This config maps the simplified StorageManagerCL (o3/storage_manager_cl.py)
to StorageManagerRTL (o3_rtl/storage_manager_rtl.py).

Key mapping challenges:
  1. INVALID encoding: CL uses -1, RTL uses depth (4). This mismatch
     means the coupling invariant (CL state == RTL state) will fail for
     pointer variables unless a value transformation is applied.
  2. Array structure: CL uses 1D arrays (data[i], _next_ptr[i]),
     RTL uses 2D arrays (entries[i][0], next_ptr[i][0]).
  3. CL variable naming: _next_ptr is classified as "next_" prefix by
     the CL analyzer (intermediate), but it's actually persistent state.
  4. CL entry type: CL uses Python dicts from cfg_entry_factory,
     RTL uses StorageEntryBits BitStruct.
  5. CL processing: CL uses _process_pending() in @update_ff (impure
     helper that writes state), RTL uses inline if/for in @update_ff.
"""

# Model class paths
CONFIG = {
    "cl_class_path": "o3.storage_manager_cl.StorageManagerCL",
    "rtl_class_path": "o3_rtl.storage_manager_rtl.StorageManagerRTL",

    # Concrete parameters for small-config proof
    # Include _cfg_* variants because the CL model stores params as s._cfg_*
    # and the CL analyzer extracts them with None values (since cfg_depth is
    # a required param with no default). The prover updates cfg_depth but not
    # _cfg_depth, so we provide both.
    "params": {
        "cfg_depth": 4,
        "_cfg_depth": 4,
        "cfg_num_threads": 1,
        "_cfg_num_threads": 1,
        "cfg_entry_factory": None,  # Handled specially — entry has {valid, data}
        "cfg_support_squash_at_idx": False,
        "_cfg_support_squash_at_idx": False,
        "cfg_max_allocs_per_cycle": 1,
        "_cfg_max_allocs": 1,
        "cfg_max_releases_per_cycle": 1,
        "_cfg_max_releases": 1,
        "cfg_max_write_entries_per_cycle": 1,
        "_cfg_max_write_entries": 1,
        "_cfg_max_inserts": 0,     # 0 because squash=False
        "_cfg_max_squashes": 0,    # 0 because squash=False
        "_cfg_max_pops": 1,
        "_cfg_max_clears": 1,
        "_cfg_max_resets": 1,
    },

    # Z3 solver timeout (ms) — longer for more complex model
    "timeout_ms": 60000,

    # State mappings: CL variable → RTL variable
    # CL uses 'data' for entries, '_next_ptr' for links, '_state_head[0]' for head
    # RTL uses 'entries', 'next_ptr', 'head', 'tail'
    "state_mappings": [
        # 2D array: entries[depth][1] — fields: valid, data
        # CL: s.data[i] (dict with valid, data)
        # RTL: s.entries[i][0] (StorageEntryBits)
        {
            "cl_name": "data",
            "rtl_name": "entries",
            "width": 0,
            "is_array": True,
            "array_spec": "data",
        },
        # 2D array: next_ptr[depth][1] — single field: value
        # CL: s._next_ptr[i] (int, INVALID=-1)
        # RTL: s.next_ptr[i][0] (IdxBits, INVALID=4)
        {
            "cl_name": "next_ptr",
            "rtl_name": "next_ptr",
            "width": 3,
            "is_array": True,
            "array_spec": "next_ptr",
        },
        # Scalar: free_head
        {
            "cl_name": "free_head",
            "rtl_name": "free_head",
            "width": 3,
            "is_array": False,
        },
        # Scalar: head (thread 0)
        {
            "cl_name": "head",
            "rtl_name": "head",
            "width": 3,
            "is_array": False,
        },
        # Scalar: tail (thread 0)
        {
            "cl_name": "tail",
            "rtl_name": "tail",
            "width": 3,
            "is_array": False,
        },
    ],

    # Array specs: dimensions and field layouts for Z3 flattening
    "array_specs": [
        {
            "cl_name": "data",
            "rtl_name": "entries",
            "dim1": 4,   # cfg_depth
            "dim2": 1,   # single way (2D for translator compatibility)
            "fields": ["valid", "data"],
            "field_widths": {
                "valid": 0,   # Bool
                "data": 8,    # Bits8
            },
        },
        {
            "cl_name": "next_ptr",
            "rtl_name": "next_ptr",
            "dim1": 4,   # cfg_depth
            "dim2": 1,   # single way
            "fields": ["value"],
            "field_widths": {
                "value": 3,   # idx_bits = 3 for depth=4
            },
        },
    ],

    # Input mappings: CL CalleeIfcCL methods → RTL input signals
    "input_mappings": [
        {
            "cl_method": "alloc",
            "rtl_signals": {
                "alloc_req_val": "alloc_val",
                "alloc_req_msg_data": "alloc_data",
            },
        },
        {
            "cl_method": "release_head",
            "rtl_signals": {
                "release_req_val": "release_val",
            },
        },
        {
            "cl_method": "write_entry",
            "rtl_signals": {
                "write_req_val": "write_val",
                "write_req_msg_idx": "write_idx",
                "write_req_msg_data": "write_data",
            },
        },
        {
            "cl_method": "get_oldest",
            "rtl_signals": {
                "get_oldest_req_val": "get_oldest_val",
            },
        },
    ],

    # Extra RTL state not in CL (pipeline registers, etc.)
    "extra_rtl_state": [],

    # Explicit input field widths
    "input_widths": {
        "alloc_val": 0,       # Bool
        "alloc_data": 8,      # Bits8
        "release_val": 0,     # Bool
        "write_val": 0,       # Bool
        "write_idx": 3,       # idx_bits = 3
        "write_data": 8,      # Bits8
        "get_oldest_val": 0,  # Bool
    },

    # Pending variable → input mappings
    # CL model uses _pending_pa_* for alloc, _pending_pr_* for release,
    # _pending_we_* for write_entry.
    "pending_mappings": {
        # _pending_pa_count is the alloc pending counter (scalar int)
        # It maps to alloc_val (Bool) for "is there a pending alloc?"
        "_pending_pa_count": {
            "valid_input": "alloc_val",
            "fields": {},
        },
        # _pending_pa_data holds the alloc data (field of the alloc request)
        # Map it directly to the alloc_data input
        "_pending_pa_data": {
            "valid_input": "alloc_val",
            "fields": {},
        },
        "_pending_pa_idx": {
            "valid_input": "alloc_val",
            "fields": {},
        },
        "_pending_pa_tid": {
            "valid_input": "alloc_val",
            "fields": {},
        },
        "_pending_pr_count": {
            "valid_input": "release_val",
            "fields": {},
        },
        "_pending_pr_tid": {
            "valid_input": "release_val",
            "fields": {},
        },
        "_pending_we_count": {
            "valid_input": "write_val",
            "fields": {},
        },
        "_pending_we_idx": {
            "valid_input": "write_val",
            "fields": {},
        },
        "_pending_we_data": {
            "valid_input": "write_val",
            "fields": {},
        },
    },

    # Scalar mappings: CL per-thread arrays → scalar state vars
    # For num_threads=1, _state_head[0] → "head", _state_tail[0] → "tail"
    "scalar_mappings": {
        "_state_head": {0: "head"},
        "_state_tail": {0: "tail"},
        "_state_count": {0: "count"},  # Not in shared state — writes dropped
    },
}
