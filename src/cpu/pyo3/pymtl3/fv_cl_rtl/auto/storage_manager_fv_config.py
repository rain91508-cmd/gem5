"""FV Config for StorageManager CL ↔ RTL formal equivalence verification.

This config maps StorageManagerCL (o3/storage_manager_cl.py) to
StorageManagerRTL (o3_rtl/storage_manager_rtl.py).

Mapping challenges:
  1. INVALID encoding: CL uses -1, RTL uses all-ones in ptr_bits.
     Both represent "no next entry"; the bit-vector value of -1 is
     all-ones, so the encodings coincide at the bit level.
  2. CL state variables use the `_state_*` prefix; RTL registers use
     `state_*` (no leading underscore).  Scalar mappings are used for
     per-thread arrays when num_threads=1.
  3. CL entry payload is an arbitrary Python object from
     cfg_entry_factory (default `{}`); RTL stores a fixed-width
     `Bits[entry_nbits]` per entry.  For verification we treat the
     payload as an opaque `entry_nbits` value and map it through the
     "data" array field.
  4. CL pending buffers are parallel arrays indexed by slot; the
     auto-translator models the presence/absence of each operation
     with a single valid input.
"""

# Model class paths
CONFIG = {
    "cl_class_path": "o3.storage_manager_cl.StorageManagerCL",
    "rtl_class_path": "o3_rtl.storage_manager_rtl.StorageManagerRTL",

    # Concrete parameters for small-config proof.
    # These are passed directly to the RTL constructor; the CL analyzer
    # overlays the same values onto the CL model's config_params.
    "params": {
        "cfg_depth": 4,
        "cfg_num_threads": 1,
        "entry_nbits": 8,
        "cfg_support_squash_at_idx": False,
        "cfg_max_allocs_per_cycle": 1,
        "cfg_max_inserts_per_cycle": 0,
        "cfg_max_squashes_per_cycle": 0,
        "cfg_max_releases_per_cycle": 1,
        "cfg_max_pops_per_cycle": 1,
        "cfg_max_clears_per_cycle": 1,
        "cfg_max_resets_per_cycle": 1,
        "cfg_max_write_entries_per_cycle": 1,
    },

    # Z3 solver timeout (ms)
    "timeout_ms": 60000,

    # State mappings: CL variable → RTL variable
    # Arrays are flattened by the FV framework using array_specs below.
    "state_mappings": [
        # Entry payload SRAM: CL `_state_data[i]` ↔ RTL `state_data[i]`
        {
            "cl_name": "_state_data",
            "rtl_name": "state_data",
            "width": 0,  # Array — width per field in array_spec
            "is_array": True,
            "array_spec": "_state_data",
        },
        # Link SRAM: CL `_state_nxt_ptr[i]` ↔ RTL `state_nxt_ptr[i]`
        {
            "cl_name": "_state_nxt_ptr",
            "rtl_name": "state_nxt_ptr",
            "width": 0,
            "is_array": True,
            "array_spec": "_state_nxt_ptr",
        },
        # Per-thread head (scalar for num_threads=1)
        {
            "cl_name": "_state_head",
            "rtl_name": "state_head",
            "width": 2,  # ptr_bits for depth=4
            "is_array": False,
        },
        # Per-thread tail (scalar for num_threads=1)
        {
            "cl_name": "_state_tail",
            "rtl_name": "state_tail",
            "width": 2,
            "is_array": False,
        },
        # Per-thread count (scalar for num_threads=1)
        {
            "cl_name": "_state_count",
            "rtl_name": "state_count",
            "width": 3,  # count_bits for depth=4
            "is_array": False,
        },
        # Global free-list head
        {
            "cl_name": "_state_free_head",
            "rtl_name": "state_free_head",
            "width": 2,  # ptr_bits for depth=4
            "is_array": False,
        },
    ],

    # Array specs: dimensions and field layouts for Z3 flattening.
    # The FV framework currently flattens every array element as
    # {cl_name}_{i}_{j}_{field}.  1D arrays are represented with dim2=1
    # and a single field.
    "array_specs": [
        {
            "cl_name": "_state_data",
            "rtl_name": "state_data",
            "dim1": 4,   # cfg_depth
            "dim2": 1,   # single "way"
            "fields": ["data"],
            "field_widths": {
                "data": 8,  # entry_nbits
            },
        },
        {
            "cl_name": "_state_nxt_ptr",
            "rtl_name": "state_nxt_ptr",
            "dim1": 4,   # cfg_depth
            "dim2": 1,
            "fields": ["value"],
            "field_widths": {
                "value": 2,  # ptr_bits for depth=4
            },
        },
        # Next-state shadow for nxt_ptr (computed in @update_once)
        {
            "cl_name": "_next_nxt_ptr",
            "rtl_name": "next_nxt_ptr",
            "dim1": 4,
            "dim2": 1,
            "fields": ["value"],
            "field_widths": {
                "value": 2,  # ptr_bits
            },
        },
        # Data-update index buffer (intermediate, used inside _compute_next)
        {
            "cl_name": "_next_data_upd_idx",
            "rtl_name": "next_data_upd_idx",
            "dim1": 8,   # _cfg_max_next_data_upd for current params
            "dim2": 1,
            "fields": ["idx"],
            "field_widths": {
                "idx": 2,  # ptr_bits
            },
        },
        # Data-update value buffer (intermediate)
        {
            "cl_name": "_next_data_upd_val",
            "rtl_name": "next_data_upd_val",
            "dim1": 8,
            "dim2": 1,
            "fields": ["data"],
            "field_widths": {
                "data": 8,  # entry_nbits
            },
        },
        # RTL next-state wires (not shared CL state, but needed by the
        # RTL translator for combinational reads and @update_ff mapping).
        {
            "cl_name": "next_head",
            "rtl_name": "next_head",
            "dim1": 1,   # cfg_num_threads
            "dim2": 1,
            "fields": ["value"],
            "field_widths": {
                "value": 2,  # ptr_bits
            },
        },
        {
            "cl_name": "next_tail",
            "rtl_name": "next_tail",
            "dim1": 1,
            "dim2": 1,
            "fields": ["value"],
            "field_widths": {
                "value": 2,
            },
        },
        {
            "cl_name": "next_count",
            "rtl_name": "next_count",
            "dim1": 1,
            "dim2": 1,
            "fields": ["value"],
            "field_widths": {
                "value": 3,  # count_bits
            },
        },
        {
            "cl_name": "next_nxt_ptr",
            "rtl_name": "next_nxt_ptr",
            "dim1": 4,   # cfg_depth
            "dim2": 1,
            "fields": ["value"],
            "field_widths": {
                "value": 2,  # ptr_bits
            },
        },
        {
            "cl_name": "next_data",
            "rtl_name": "next_data",
            "dim1": 4,
            "dim2": 1,
            "fields": ["data"],
            "field_widths": {
                "data": 8,  # entry_nbits
            },
        },
    ],

    # Input mappings: CL CalleeIfcCL methods → RTL input signals.
    # The dict key is the RTL signal name; the value is the CL-side
    # input name used to create the shared Z3 input variable.
    # For max_*=1, all interface arrays have a single element [0].
    "input_mappings": [
        {
            "cl_method": "alloc",
            "rtl_signals": {
                "alloc_recv_0_val": "alloc_val",
                "alloc_recv_0_msg_tid": "alloc_tid",
                "alloc_recv_0_msg_data_valid": "alloc_data_valid",
                "alloc_recv_0_msg_data": "alloc_data",
            },
        },
        {
            "cl_method": "push_back",
            "rtl_signals": {
                "push_back_recv_0_val": "push_back_val",
                "push_back_recv_0_msg_tid": "push_back_tid",
            },
        },
        {
            "cl_method": "release_head",
            "rtl_signals": {
                "release_head_recv_0_val": "release_val",
                "release_head_recv_0_msg_tid": "release_tid",
            },
        },
        {
            "cl_method": "write_entry",
            "rtl_signals": {
                "write_entry_recv_0_val": "write_val",
                "write_entry_recv_0_msg_idx": "write_idx",
                "write_entry_recv_0_msg_data": "write_data",
            },
        },
        {
            "cl_method": "pop_front",
            "rtl_signals": {
                "pop_front_recv_0_val": "pop_val",
                "pop_front_recv_0_msg_tid": "pop_tid",
            },
        },
        {
            "cl_method": "clear",
            "rtl_signals": {
                "clear_recv_0_val": "clear_val",
                "clear_recv_0_msg_tid": "clear_tid",
            },
        },
        {
            "cl_method": "reset_storage",
            "rtl_signals": {
                "reset_recv_0_val": "reset_val",
                "reset_recv_0_msg_reset_all": "reset_all",
                "reset_recv_0_msg_tid": "reset_tid",
            },
        },
        ],

    # Output mappings (ADR-0006): CL method return values ↔ RTL output signals.
    # Output and rdy equivalence are proof GOALS (negated and checked),
    # not assumptions.  Only val consistency is an assumption.
    # For cfg_num_threads=1, all per-thread arrays collapse to [0].
    "output_mappings": [
        # alloc returns an int (the allocated index) — scalar return
        {
            "cl_method": "alloc",
            "return_fields": {
                "_return": "alloc_out_idx_0",
            },
            "rtl_rdy": "alloc_recv_0_rdy",
            # alloc_out_valid mirrors alloc_recv_0_rdy — covered by rdy goal
        },
        # push_back returns an int (the allocated index) — scalar return
        {
            "cl_method": "push_back",
            "return_fields": {
                "_return": "push_back_out_idx_0",
            },
            "rtl_rdy": "push_back_recv_0_rdy",
        },
        # release_head — void method, only rdy
        {
            "cl_method": "release_head",
            "return_fields": {},
            "rtl_rdy": "release_head_recv_0_rdy",
        },
        # write_entry — void method, always-ready (rdy=lambda: True)
        # The RTL drives write_entry_recv_0_rdy to active (always 1 for slot 0)
        {
            "cl_method": "write_entry",
            "return_fields": {},
            "rtl_rdy": "write_entry_recv_0_rdy",
        },
        # pop_front — void method, only rdy
        {
            "cl_method": "pop_front",
            "return_fields": {},
            "rtl_rdy": "pop_front_recv_0_rdy",
        },
        # clear — void method, only rdy
        {
            "cl_method": "clear",
            "return_fields": {},
            "rtl_rdy": "clear_recv_0_rdy",
        },
        # reset_storage — void method, only rdy
        {
            "cl_method": "reset_storage",
            "return_fields": {},
            "rtl_rdy": "reset_recv_0_rdy",
        },
        # is_full returns bool — scalar return
        {
            "cl_method": "is_full",
            "return_fields": {
                "_return": "is_full_out",
            },
            # No rdy — always-available combinational read
        },
        # is_empty returns bool — scalar return
        {
            "cl_method": "is_empty",
            "return_fields": {
                "_return": "is_empty_out_0",
            },
            "method_args": {"tid": 0},  # cfg_num_threads=1 → tid always 0
        },
        # head returns int — scalar return
        {
            "cl_method": "head",
            "return_fields": {
                "_return": "head_out_0",
            },
            "method_args": {"tid": 0},
        },
        # tail returns int — scalar return
        {
            "cl_method": "tail",
            "return_fields": {
                "_return": "tail_out_0",
            },
            "method_args": {"tid": 0},
        },
        # free_head returns int — scalar return
        {
            "cl_method": "free_head",
            "return_fields": {
                "_return": "free_head_out",
            },
        },
        # count returns int — scalar return (FTQ mode only)
        {
            "cl_method": "count",
            "return_fields": {
                "_return": "count_out_0",
            },
            "method_args": {"tid": 0},
        },
        # get_oldest returns entry data — maps to get_oldest_data[0] (Bits[entry_nbits])
        # Note: CL returns the entry dict; we compare the "data" field of the entry
        # to the RTL get_oldest_data[0] OutPort.  The CL return is a dict, so we
        # use the "data" key as the return field.
        {
            "cl_method": "get_oldest",
            "return_fields": {
                "data": "get_oldest_data_0",
            },
            "method_args": {"tid": 0},
            # Also verify get_oldest_valid mirrors CL's "is not None" semantics
            # (CL returns None when empty, RTL drives get_oldest_valid to 0)
        },
        # next_ptr returns int — maps to next_ptr_resp (RTL uses index input)
        # The CL method takes idx as a runtime argument; the RTL reads
        # next_ptr_req to index the array.  We map the CL idx argument
        # to the shared input next_ptr_req.
        {
            "cl_method": "next_ptr",
            "return_fields": {
                "_return": "next_ptr_resp",
            },
            "method_args": {
                "idx": "write_idx",  # reuse write_idx as the index input
            },
        },
    ],

    # Extra RTL state not in CL (pipeline registers, etc.)
    "extra_rtl_state": [],

    # Module-specific state invariants applied to the pre-state.
    # The prover dispatches by "type" to a registered invariant builder.
    "state_invariants": [
        {"type": "storage_manager"},
    ],

    # Explicit input field widths (0 = Bool)
    "input_widths": {
        "alloc_val": 0,
        "alloc_tid": 1,
        "alloc_data_valid": 0,
        "alloc_data": 8,
        "push_back_val": 0,
        "push_back_tid": 1,
        "release_val": 0,
        "release_tid": 1,
        "write_val": 0,
        "write_idx": 2,  # ptr_bits for depth=4
        "write_data": 8,
        "pop_val": 0,
        "pop_tid": 1,
        "clear_val": 0,
        "clear_tid": 1,
        "reset_val": 0,
        "reset_all": 0,
        "reset_tid": 1,
    },

    # Pending variable → input mappings.
    # Each CL pending buffer variable is mapped to the valid input that
    # indicates "this operation is present" and, for data-carrying
    # buffers, the fields that hold the operation's payload.
    "pending_mappings": {
        "_pending_pa_count": {
            "valid_input": "alloc_val",
            "fields": {},
        },
        "_pending_pa_tid": {
            "valid_input": "alloc_val",
            "fields": {"tid": "alloc_tid"},
        },
        "_pending_pa_data": {
            "valid_input": "alloc_val",
            "fields": {"data": "alloc_data"},
        },
        "_pending_pb_count": {
            "valid_input": "push_back_val",
            "fields": {},
        },
        "_pending_pb_tid": {
            "valid_input": "push_back_val",
            "fields": {"tid": "push_back_tid"},
        },
        "_pending_pr_count": {
            "valid_input": "release_val",
            "fields": {},
        },
        "_pending_pr_tid": {
            "valid_input": "release_val",
            "fields": {"tid": "release_tid"},
        },
        "_pending_we_count": {
            "valid_input": "write_val",
            "fields": {},
        },
        "_pending_we_idx": {
            "valid_input": "write_val",
            "fields": {"idx": "write_idx"},
        },
        "_pending_we_data": {
            "valid_input": "write_val",
            "fields": {"data": "write_data"},
        },
        "_pending_pp_count": {
            "valid_input": "pop_val",
            "fields": {},
        },
        "_pending_pp_tid": {
            "valid_input": "pop_val",
            "fields": {"tid": "pop_tid"},
        },
        "_pending_pc_count": {
            "valid_input": "clear_val",
            "fields": {},
        },
        "_pending_pc_tid": {
            "valid_input": "clear_val",
            "fields": {"tid": "clear_tid"},
        },
        "_pending_prst_count": {
            "valid_input": "reset_val",
            "fields": {},
        },
        "_pending_prst_tid": {
            "valid_input": "reset_val",
            "fields": {"tid": "reset_tid"},
        },
    },

    # Scalar mappings: CL per-thread arrays → scalar state vars.
    # For num_threads=1, `_state_head[0]` maps to `state_head`, etc.
    # The `_next_*` shadows map to the same scalar names because the
    # one-step transition function treats the shadow as the post-state.
    "scalar_mappings": {
        "_state_head": {0: "_state_head"},
        "_state_tail": {0: "_state_tail"},
        "_state_count": {0: "_state_count"},
        "_next_head": {0: "_state_head"},
        "_next_tail": {0: "_state_tail"},
        "_next_count": {0: "_state_count"},
    },
}
