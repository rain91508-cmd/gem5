# ADR 0001: StorageManager Pending-Buffer-All Pattern

## Status: Superseded by ADR 0004

This ADR was superseded by ADR 0004. The "pop-on-reserve" approach was incorrect — it would modify `free_head` in the combinational phase, violating CL discipline. The correct approach is "pending-buffer-all": keep the reserve pattern for `alloc()`, and extend the pending buffer pattern to ALL CalleeIfcCL methods including `squash_to()`, `release_head()`, `pop_front()`, `clear()`, and `reset()`.
