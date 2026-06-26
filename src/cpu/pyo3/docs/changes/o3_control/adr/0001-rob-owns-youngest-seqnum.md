# ADR 0001: ROB Owns `youngest_seqnum` (Not Commit)

## Status: Accepted

In gem5 C++, `youngestSeqNum[tid]` is owned by **Commit** — written by `Commit::getInsts()` at `commit.cc:1318` (insert), `:515` (`squashAll` empty-ROB fallback), and `:818` (IEW squash). The ROB has no `youngestSeqNum` member; Commit reads it for the squash-validation invariant at `commit.cc:788` (`squashedSeqNum <= youngestSeqNum`).

The CL model moves `getInsts()` out of Commit (direct Rename→ROB insert, per ROB §1.1 and O3_Control §3.1). This means the insert-writer of `youngestSeqNum` must move to either the ROB (which observes every insert) or be sent to Commit via a new Rename/ROB→Commit port.

## Considered Options

- **Option A — ROB owns `rob_youngest_seqnum[MaxThreads]` (adopted).** The ROB already tracks `youngest_seqnum` at insert (ROB §3.1). On Commit-initiated squash, Commit drives `rob_squash_seqnum`; the ROB updates its `youngest_seqnum` to that boundary (squashed entries are no longer "valid youngest"). When the ROB is empty, Commit falls back to `lastCommitedSeqNum[tid]` and passes it as `rob_squash_seqnum` so the ROB stays consistent. **Pros:** single source of truth; the ROB sees both inserts and squashes; no duplicate state; matches the ROB spec and O3_Control §2.4 as written. **Cons:** the ROB must update `youngest_seqnum` on squash (small additional ROB logic); diverges from gem5 C++ ownership.
- **Option B — Commit owns; ROB/Rename forwards insertion seqnums to Commit (rejected).** Commit maintains `youngestSeqNum` and the ROB/Rename must forward each inserted seqnum to Commit via a new port. **Pros:** matches gem5 C++ literally. **Cons:** introduces a new Rename/ROB→Commit port solely for this; duplicates state the ROB already tracks; contradicts the ROB spec and O3_Control §2.4 as written.

## Decision

Adopt **Option A (ROB owns).** It matches the ROB spec and O3_Control §2.4 as already written, requires edits only to the Commit spec, and avoids duplicate state. The CL model's direct Rename→ROB insert architecture makes the ROB the natural single owner.

## Consequences

### Positive
- Single source of truth — no duplicate state that can drift.
- Insert-time update is local to the ROB (no cross-stage round-trip).
- Matches the ROB spec and O3_Control §2.4 as written (no spec edits needed there).

### Negative
- The ROB must add a Commit-driven write path for `youngest_seqnum` covering: (a) IEW squash → set to `rob_squash_seqnum`; (b) `squashAll` → set to `lastCommitedSeqNum` (passed by Commit as `rob_squash_seqnum`). This is small additional ROB logic.
- Diverges from gem5 C++ ownership — implementers cross-reading the C++ must be aware of this.

### Spec Changes Required
- **Commit §2.1**: Remove the `youngestSeqNum[tid]` row.
- **Commit §1.2**: Add `rob_youngest_seqnum[MaxThreads]` input row.
- **Commit §3.7**: Replace `youngestSeqNum[tid]` reads with `rob_youngest_seqnum[tid]`.
- **Commit §8 Reset**: Remove `youngestSeqNum[tid]` (the ROB resets its own per ROB §6.3).
- **ROB §1.6/§3.1**: Add the Commit-driven write path for IEW-squash and `squashAll` scenarios (the insert-time update is already specified).
