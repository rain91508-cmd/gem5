# A5 — ADR §20 裁决跨文件保真度

**Baseline:** `27a31556db` (HEAD, worktree clean, 2026-10-08)
**Authority:** `superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` §20, lines 217–254
**Scope:** 15 `LSQv2_*` specs under `block_spec_cl/` (4238 lines). Read-only; no file modified except this report.

## Summary

§20 contains ~24 distinct rulings (M1–M6, W4a/W4b, ORBSize, UnalignQueue tombstone, G‑n/g‑n, mdp_wakeup, uops→ls_insts/VecUopEntries DELETED, elem_to_cflow, xlate_epoch, stale_count/has_stale, link list, entries[i].fault, mark_store_addr_ready shrink, NSQ head priority, LRQ scheduled, MergeBuffer has_mask, ring‑distance, nuke_out, write_data, closing‑process gates). **Every enumerated ruling is present in ALL its named homes** — no live contradiction, no absent home, no half‑applied rename that breaks the interface. The spec set is in unusually tight agreement with §20.

Two genuine defects are residue, not mechanism: (1) in‑spec `grep = 0` attestations survive contrary to the §20 closing‑process ruling that they be *deleted*; (2) Block retains the deleted `has_mask` name for the MergeBuffer slot. Plus three nits (deleted name `VecUopEntries` in TB test text; ADR's own dangling `PSQ §3.1a` cite, self‑corrected in specs).

**Counts: B=0, M=2, m=3.** Surviving `grep=0/verified` attestations (in‑spec class): **3**. Plus ~4 prose "verified" mentions (not the formal attestation class).

## 1. Ruling → home landing matrix (ruling | home | landed? | evidence)

| Ruling | Named home(s) | Landed? | Evidence (file:line) |
|---|---|---|---|
| M1 `sta_done` conjunct | Block §0 fact rows; PSQ §3.1/§3.4/§3.8; parent §3.4 | YES | Block:45‑49; PSQ:40,130,249; parent:50,54 |
| M2 `reserve_credits` keyed `vsq_id` | PSQ §1.1/§2/§3.0/§3.7; VSQ §1.1; parent W1 | YES | PSQ:39,69; VSQ (reserve_credits present); parent:50 |
| M3 placeholder 2nd FREE trigger = retire edge | VSQ §3.2#1a/§3.6#4; PSQ §3.5 | YES | VSQ:17,129,244; PSQ §3.5 |
| M4 shape carrier on both vec execute ports | Block §3.5(a); LoadUnit §1.1; StoreUnit §1.1; VectorLSQ §1.1 | YES | StoreUnit:53,255; LoadUnit §1.1; Block §3.5(a); VectorLSQ §1.1 |
| M5 `is_frag1` = cross‑line line index | StoreUnit §3.1#3; Block §2.1 | YES | StoreUnit:66,116,172,219; Block §2.1 |
| M6 `write_addr` per‑cflow, 1 slot/call | PSQ §1.1/§3.1; StoreUnit | YES | PSQ:40,130; StoreUnit:53,114,232 |
| W4a/W4b reconciliation | parent §1.2b; StoreUnit §1.2/§3.2#1b; PSQ §1.3/§3.6/§3.9; VSQ §8 | YES | parent:79‑80; PSQ:323; StoreUnit §1.2 |
| ORBSize = PSQSize/4 (size); ≤MaxFlowNum is perf‑only | ADR §2.3; Block §2.2/§2.3/§2.4/§2.6 | YES | Block:195,225,236,645 |
| UnalignQueue tombstone reaches ADR | ADR §7/§11/§14 G‑13 | YES | specs: 10 files = deletion notes only |
| G‑n vs g‑n disambiguation | set‑wide | YES (sampled) | consistent G‑ (§14) vs g‑ (grill) usage |
| `mdp_wakeup.vsq_ids` | parent W14; LRQ §1.2; StoreSetCL §1.2 | YES | parent:69; LRQ(LoadQueueReplay):46; StoreSetCL:231 |
| `uops[]`→`ls_insts[]`; `VecUopEntries` DELETED | all 15 | YES (live defs gone; see m1) | Block:195,225,236,726; VectorLSQ:245 |
| `elem_to_cflow` per‑PSQ/ORB entry | PSQ/ORB entry data buffer | YES | PSQ:23,97,130; Block §3.5(a) |
| `xlate_epoch` stored on PSQ entry | PSQ entry ctrl | YES | PSQ:40,237,323 |
| `stale_count[tid]`/`has_stale[tid]` export | PSQ; parent W16; Block §6.7 | YES | PSQ:54,237; parent:71; Block §6.7 |
| cflow link list explicit | PSQ `link_next`; VSQ `link_head`; `vsq_id` re‑doc | YES | PSQ:73,106; VSQ:80,90 |
| `entries[i].fault` KEPT + producer | VSQ §3.2#3 | YES | VSQ:40,82,285,317 |
| `mark_store_addr_ready`→`(vsq_id)`; `ssid`/`storeSetHit` DELETED | StoreSetCL/StoreUnit | YES | StoreUnit:53,69; StoreSetCL:19,48 |
| NSQ head priority on vector‑store admission | Block §0 I1/admission | YES | Block:52,64 |
| LRQ `scheduled` set at gen_alloc, clear at s3 fate | LRQ(LoadQueueReplay) | YES | LoadQueueReplay:31,71,86 |
| MergeBuffer `has_mask` not 2nd field; loser re‑arbitrates | MergeBuffer §0/§2/§3.2 | YES (Block residue → M2) | MergeBuffer:12,20,69,189,233; Block:56,175,388 |
| ring‑distance constructed (Lemma R/V); `<VSQSize/2` stays ASSERT w/ residual | VSQ §3.3b/§8 `[ring-distance-sizing]` | YES | VSQ:155,173‑174,244,319 |
| `nuke_out.store_vsq_id` | RAW §1.1/§3.4/§6; StoreSetCL §3.2#0; parent W7 | YES | RAW:56; StoreSetCL:19; parent:62 |
| `write_data` signature = PSQ §1.1 | PSQ §1.1; StoreUnit ×3 | YES | PSQ:41; StoreUnit §1.2/§3.3/§3.5 |
| closing‑process gates (i) open‑flag census, (ii) W‑row seam | set‑wide | YES (see Gates) | see §2 |

## 2. Findings (B / M / m)

### B findings (none)
No live §20 ruling is contradicted, absent from a named home, or half‑applied into a wrong/deadlocking interface. All M1–M6, W4a/W4b, ORBSize, UnalignQueue, mdp_wakeup, uops→ls_insts, elem_to_cflow, xlate_epoch, stale export, link list, entries[i].fault, mark_store_addr_ready, NSQ head, LRQ scheduled, MergeBuffer has_exec_context, ring‑distance residual, nuke_out, write_data landed across every cited file.

### M findings
**A5‑M1 — Surviving in‑spec `grep = 0` attestations contrary to §20 closing‑process ruling (gate not fully applied).**
- §20 line 254 commands in‑spec `grep = 0 / verified` attestations be *deleted rather than re‑certified* ("four of seven were false and two were unachievable"). They survive in the delivered specs:
  - `StoreUnit §1.1`: "**grep ssid** over this spec returns this row, §1.2's callee row and §3.2 #1c — all three are the same call's signature…" (in‑spec attestation of absence).
  - `TestbenchInjection §18` and `§20`: "**grep G‑1|G‑3|G‑12** in this file returned 0 before it" / "was **0** before it" (two sites, same claim).
- Authority ref: §20 closing‑process ruling. file:line: StoreUnit:53; TestbenchInjection:18,20. Homes to fix: those three sentences should be struck (per the ruling that authored them) — not re‑certified. Verified. Severity M: the §20 gate (ii) intent is unmet for this class; a reader inherits false‑confidence attestations the authority itself withdrew.

**A5‑M2 — Block retains deleted field name `has_mask` for the MergeBuffer slot, contradicting MergeBuffer's §20‑ruled deletion.**
- ADR §20 (MergeBuffer `has_mask` ruling) and MergeBuffer §0/§2/§1.1/§8 explicitly **DELETE** `has_mask` (="has_exec_context" under a second name; unmasked = `vma_mask = all‑ones`). Block still names the field in three sizing/overview rows: `mask/has_mask via vec_exec_context` (Block:56, Block:175) and `gains mask/has_mask` (Block:388).
- Authority ref: §20 MergeBuffer `has_mask`. file:line: Block:56,175,388. Homes to fix: Block §3.6/§2 MergeBuffer‑slot rows → `has_exec_context` (MergeBuffer is the normative home and is already correct). Verified. Severity M (mild): cross‑file naming residue; the only authoritative consumer (MergeBuffer) is correct, but an implementer reading Block could re‑introduce a deleted field.

### m findings
**A5‑m1 — Testbench obligations still reference the deleted name `VecUopEntries`.**
- `TestbenchInjection §18`: "asserts the **VecUopEntries** slot is released there"; `§158`: "the **VecUopEntries** record + VLQ entry + MB slot all free". The record is now `ls_insts[rob_idx]` (per‑instruction) per §20; the name survives only in TB test prose. Authority ref: §20 uops→ls_insts/VecUopEntries DELETED. file:line: TestbenchInjection:18,158. Verified. Nit — update TB obligation wording to `ls_insts[]`.

**A5‑m2 — ADR §20's own citation "PSQ §3.1a" does not exist (specs self‑corrected).**
- §20 M1 home lists "PSQ §3.1a/§3.4/§3.8"; PSQ has §3.1 (no §3.1a). StoreUnit:140 explicitly notes the dangling cite: "the former 'PSQ §3.1a' cite **dangled**, the PSQ having no such section". Authority ref: §20 M1. file:line: ADR §20 line 221 (home list); StoreUnit:140. Verified. Nit — the spec is right, the authority citation is wrong; fix the ADR home list to "PSQ §3.1".

**A5‑m3 — `mdp_wakeup` seam fully landed (verification note, no defect).**
- Confirmed parent W14 (parent:69), LRQ §1.2 (LoadQueueReplay:46), StoreSetCL §1.2 (StoreSetCL:231) all carry `vsq_ids`; the old `sq_idxs` spelling survives only in tombstone/explanation sentences (parent:69, LoadQueueReplay:46, StoreSetCL:231) — correctly framed as superseded, not live. No action; recorded so the seam is not re‑flagged.

## Coverage & limits

- **Rulings fully traced:** all ~24 enumerated §20 rulings; every named home grepped and spot‑read.
- **Gate (i) live‑open‑flag census (semantic):** grep for `still open` / `OPEN ITEM` / `open flag` / `remains open` / `left open` / `not yet ruled` / `owed` across all 15 files → hits are exclusively within tombstone phrases ("No open item — CLOSED", "No genuine open architect ruling remains", "owed by the ADR rulings" as forward‑pointers). **Zero live "STILL OPEN" presentations for a ruled flag.** The six‑review ~21‑site recurrence did not survive into the delivered specs.
- **Gate (ii) W‑row seam matrix:** checked the 5 key seams — `mdp_wakeup` (W14/LRQ/StoreSetCL), `nuke_out` (W7/RAW/StoreSetCL), `write_data` (PSQ callee authoritative, StoreUnit ×3), `W4a`/`W4b` (parent rows present at parent:79‑80), `stale_count`/`has_stale` (W16 aggregates LRQ+PSQ). All producer/consumer payloads agree. No seam defect found.
- **What could NOT be exhaustively verified:**
  1. M4 shape fields on *every* file's execute‑port table row — confirmed in StoreUnit/LoadUnit/Block §3.5(a)/VectorLSQ; sibling rows read by grep but not every port‑row expanded.
  2. G‑n vs g‑n disambiguation consistency *enumerated* across all 15 files — sampled (consistent), not exhaustively cross‑checked token‑by‑token.
  3. parent §3.4 frontier rows for M1 `sta_done` — confirmed via grep + Block:49/81; VSQ/member expansions not all read.
  4. The W‑row seam matrix beyond the 5 key seams (all 28 W‑rows × child ports) was not exhaustively paired.
- **Other limits:** wide lines (>2000 chars) read via targeted `grep -n` + `Read offset/limit`; no test run, no sub‑agents (per constraints).

## Counts
**B = 0 | M = 2 | m = 3**

Surviving `grep = 0 / verified` attestations (in‑spec class, contrary to §20): **3** (StoreUnit §1.1 ssid; TestbenchInjection §18 & §20 G‑1|G‑3|G‑12). Separate ~4 prose "verified" mentions (e.g. "adversarially verified", "grep‑verified") are not the formal attestation class and are not counted as findings.
