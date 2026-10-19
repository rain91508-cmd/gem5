# DTLBProbeCL — DTLB Translation + VIPT Speculative L1 Probe Sub-Block Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (the one width home — `ReqTagW`, `DTLBPorts`), §3.1 (the frozen port census — the `translate_req` / `translate_result` rows), §3.3 (E2), §5 (the `memory_type` encoding + classification authority), §3.6 (the status publication table)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2a (the `translate_result` fan-out) + §3.4 (the two `tlb_walk_done` carriers)
> **Consumers:** [LSQv2_LoadUnit_SubBlock_Spec.md](LSQv2_LoadUnit_SubBlock_Spec.md) §3.1/§3.2, [LSQv2_StoreUnit_SubBlock_Spec.md](LSQv2_StoreUnit_SubBlock_Spec.md) §3.1, [LSQv2_LoadQueueReplay_SubBlock_Spec.md](LSQv2_LoadQueueReplay_SubBlock_Spec.md) §3.2 (`C_TM`) + §3.6 (the stale re-arm — the wake is the `tlbi_inv` mark, not the walk-drain event — ADR §20 G-10)
> **Behavioral reference:** ADR 0015 (VIPT speculative L1 load); XS `TLB` / `L1D` probe path
> **Implementation:** `pymtl3/o3/dtlb_probe_cl.py`
> **ADRs carried:** [0005](../superpowers/o3_execute/adr/0005-full-split-unaligned-support.md) (split fragments), [0015](../superpowers/o3_execute/adr/0015-vipt-speculative-l1-load.md) (VIPT probe), [0021](../superpowers/o3_execute/adr/0021-lsq-gap-resolution-tlbi-snoop-split.md) (stale re-translation), [0022](../superpowers/o3_execute/adr/0022-bit-field-dcache-dtlb-tag-scheme.md) (bit-field request tag), [0039](../superpowers/o3_execute/adr/0039-mmu-interface-outside-core.md) (`FaultInfo` descriptors + the self-contained VM context), [0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §11 (epoch-stamped translate responses), **§14 G-7** (the two `tlb_walk_done` carriers), §15 **R4** (no UnalignQueue), §17 **`g-P4`** (the walk-drain signal's name), **§20 G-6** (this file's E2 addendum — the authority for §1.1's `cmd`, §1.6's `memory_type`/`epoch`/`tlb_hint`, §3.1's miss arm, §0's tag re-spec, `DTLBPorts = 7`, and §3.5), **§20 G-11** + **G-11a** (`tlb_hint` is a real field on **both** ports — §1.1/§1.6 — and the miss arm's id is **the requester-supplied hint**, §3.1; the store side's transaction table is PSQ §1.3/§2), **§20 G-16** (a requester's identity is **held** until the response it issued has landed and been matched-and-dropped — §3.1), **§20 G-29** (the two internal tables are indexed **`(is_sq, tlb_hint)`** — identity, not routing — and ~~`state_next_tag`~~ is deleted; the tag stays on the wire as routing only, `ReqTagW` untouched — §2, §3.1/§3.2, §1.6, §6)

The DTLBProbeCL is a sub-block of the LSQ responsible for DTLB translation and VIPT speculative L1 D-Cache probing. It manages in-flight translation state, sends DTLB requests with virtual addresses, sends speculative L1 probes (VA-indexed), and routes physical addresses back for tag comparison and re-issue.

This file is a **v1 sub-block kept + amended** at the LSQv2 cutover (Block §8's disposition row). Its E2/§20 G-6 content — §0's tag re-spec, §1.1's `cmd`, §1.6's `memory_type`/`epoch`/`tlb_hint`, §3.1's miss arm, the `DTLBPorts = 7` census and §3.5's walk-drain name — is authored **scope-locked** under **ADR 0043 §20 G-6**; a wholesale DTLBProbeCL rewrite is out of scope for that ruling.

---

## 0. Inherited Frozen Decisions (no re-litigation)

Variant: LSQv2 variant declared at Block §0 (Variant statement); this file's §0/§§ structure and §9.2 follow that declaration.

- **ADR 0022 — the request-tag re-spec (realised here by ADR 0043 §20 G-6).** The request tag is the **bit field `[is_sq:1][is_frag1:1][idx:N]`**, with `N = IdxW(max(VLQSize, VSQSize))` and **`ReqTagW = N + 2`** — the width Block §2.1's one-width-home table declares; this spec carries no local width definition. Decoding is **pure bit extraction** (`idx = tag & ((1 << N) − 1)`, `is_frag1 = (tag >> N) & 1`, `is_sq = (tag >> (N + 1)) & 1`) — no offset arithmetic — and the same encoding keys the D-Cache tag and every `translate_result` / `dcache_resp` routing decision.
  - **Amended by ADR §20 G-11 (i) — routing is not identification.** The tag still *routes* a `translate_result` to its consumer, but it does **not** identify the entry the `C_TM` wake matches: that is the response's **`tlb_hint`** (§1.1/§1.6), supplied by the requester and echoed unchanged, and the pre-§20 G-11 reading `tlb_hint_id := tag` is **superseded** (§3.1/§7). `ReqTagW` is unchanged (§2.1 — the hint is off-tag).
  - **Amended by ADR §20 G-29 — the tables key on identity; the wire carries routing only.** The tag stays on `translate_req` / `translate_result` / `dtlb_resp` unchanged (`ReqTagW` untouched, the wire protocol unchanged) and is **routing only** — it carries no identification duty. This block's own in-flight state keys on identity: both §2 tables are indexed **`(is_sq, tlb_hint)`**, so two requests sharing one tag (a bank-conflict split on the load side; any `MaxFlowNum`-cflow vector store on the store side) hold independent entries and each response echoes its own request's `{epoch, tlb_hint}` (§2, §3.1/§3.2, §1.6). **Rejected:** widening `ReqTagW` to make the tag unique · retagging inside the DTLB · a separate outstanding-request queue (ADR §20 G-29).
  - **`idx` is the requesting entry's id in its own queue: `is_sq = 0` ⇒ the VLQ id `lq_idx` (LoadUnit §3.1 #2); `is_sq = 1` ⇒ the VSQ id `vsq_id` (StoreUnit §3.1 #3).** The store-side half is the premise ADR §20 M5's cross-line line index is built on: a cross-line scalar store's two `translate_req`s sit under **one VSQ entry**, so they carry **the same `idx`**, and the responses are told apart by `is_frag1` alone (`0` = low line, `1` = high line). The load side uses the same bit as its **fragment-splice** selector (its high-side pass), so the bit is live on both sides and is **kept** in the encoding by ADR §16 `g-frag1`.
  - **This replaces the pre-ADR-0022 form `tag = LQ index (loads) or LQSize + SQ index (stores)`**, which required arithmetic to decode and conflated the class bits into the index.
- **ADR 0015 (VIPT speculative L1 probe).** The probe channel and its mechanics belong to this block; LoadUnit owns only the `l1_hit` speculation consumer (ADR 0033 §12) — the probe-skip *decision* port is STRUCK (CG-1 ruling); the L1 probe fires regardless of `isCacheable` (VA-indexed, never reaches the bus). The probe is issued **in parallel** with the DTLB request (§3.1), which is what makes it speculative.
- **ADR 0039.** `fault` on both `dtlb_resp` and `translate_result` is a **fault descriptor** (`fault_code`/`fault_addr`/`fault_addr2`/`fault_inst`), never a bare int; the DTLB request carries a per-request self-contained VM context.
- **E2 (Block §3.3 / §5 — the classification authority).** `classify()` runs **here, in the DTLB/TB responder, at translation time**, and its result is `translate_result.memory_type`. Block §5 owns the encoding, the PMA+PBMT precedence and the `isCacheable` predicate; this block owns only the call site and the field, and restates neither the encoding nor the pseudocode.
- **C-10 / ADR §20 G-6 — the 3-valued command class.** `translate_req`'s command class is **`cmd ∈ {ld, st, atom_w}`**, not a boolean. `atom_w` gives **non-LR atomics (and SC)** and the **`is_amo_half` load cflow** the store class, so a store-only page faults with the store class at both halves — XS `TlbCmd.atom_write` parity. **`is_load: bool` is retired everywhere it appears in this file.**
- **ADR §14 G-7 / §20 G-10 — the two carriers under the one old name.** (i) **`C_TM`'s wake is the per-request match**: the returning `translate_result` whose `tlb_hint` equals the entry's `tlb_hint_id` (§1.6, §3.1). (ii) The per-tid `state_tlb_walk_epoch[tid]` **epoch LEVEL** is the stale re-arm's **generation tag**, advanced ~~at a walk-drain event (§3.5) and published as `tlb_walk_done[tid]`~~ **AT THE MARK — the TLBI router increments it at the mark, before the consumer latches `stale_epoch` (ADR §20 G-30) — and it is no longer published as `tlb_walk_done[tid]`, which keeps only its outstanding-set-empty meaning (§3.5)**. **The two are separate signals; neither is an epoch/event pulse, and an epoch cannot name which walk completed.**
- **ADR §15 R4 — no UnalignQueue.** A cross-line scalar store is **two ordinary cflows under one VSQ entry**, each with its own PA and its own `memory_type`; there is no second-address home, no high-side `translate_req` pass and no `is_frag1` "class discriminator" story on the store side (the bit is the line index, §0). This block never sees a "second address" — it sees two ordinary requests with two ordinary tags.
- **ADR §15 R3 / §20 G-6 — `DTLBPorts = 7`** (stated at §1.1), a true per-cycle **service width**, not a port-pair sum.
- **Scope lock (ADR 0043 §20 G-6).** This file's addendum content is the seven obligations the LSQv2 set consumes (§8's register). Anything a consumer declares that §20 G-6 does not name is **out of scope here** and is recorded as such at §8, not silently decided. **ADR §20 G-20 later added ONE more obligation to this file — the request-side carrier of `epoch` (§1.1 intake, §1.6 echo) — so that field is in scope here by §20 G-20, not by §20 G-6; everything else a consumer declares remains out of scope and stays recorded at §8.**

---

## 1. Interfaces

### 1.1 LSQ Parent → DTLBProbe: Translation Request (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `translate_req` | `(tag, vaddr, tid, cmd, epoch, tlb_hint, force_virt = False)` | Request DTLB translation + speculative L1 probe. **`tlb_hint` is a real field of this request (ADR §20 G-11 (i))** — the per-request **match datum** the `C_TM` wake compares against, carried **in addition to** `tag` and off-tag (Block §2.1: `ReqTagW` is unchanged — the hint does not ride the tag). It is supplied **by the requester**, and it is **not** `tag`: `tag = [is_sq][is_frag1][idx]` cannot identify one cflow of a multi-cflow uop (`idx` is per-uop and `is_frag1` is 1 bit), so two cflows of one vector uop on different pages would return indistinguishably. The load side supplies `tlb_hint := lrq_idx` (LRQ §1.1/§3.2, LoadUnit §3.1 #2); the store side supplies a **transaction-table slot id** (PSQ §1.3/§2, StoreUnit §3.1). This block **echoes it unchanged** on the response (§1.6). **`cmd` is the 3-valued command class `cmd ∈ {ld, st, atom_w}`** (ADR §10 C-10, realised here per §20 G-6): `ld` for an ordinary load cflow (LoadUnit §3.1 #2); `st` for an ordinary store cflow (StoreUnit §3.1 #3); `atom_w` for a **non-LR atomic and for SC** (StoreUnit §3.1 #3) and for the **`is_amo_half` load cflow** (LoadUnit §3.1 #2), so a store-only page faults with the **store** class at both halves (XS `TlbCmd.atom_write` parity). **`is_load: bool` is retired in favour of `cmd`.** `tag` is the ADR-0022 bit field of §0 (`[is_sq:1][is_frag1:1][idx:N]`, `ReqTagW = IdxW(max(VLQSize, VSQSize)) + 2`). `force_virt` (ADR 0039) overrides the CSR-derived `VMContext.force_virt` so the TB walker keys on it for hlv/hsv. **`epoch` is a real field of this request (ADR §20 G-20) — the era the requester asked in.** The **requester stamps it on the in-flight entry at issue** (LoadUnit §3.1 #2 on the load side, StoreUnit §3.1 #3 on the store side, PSQ §3.9 for the entry-driven re-issue), this block **latches it on the in-flight entry at accept (§2) and echoes it unchanged on the response (§1.6)** — it never recomputes the value and never assigns a generation of its own. It sits **between `cmd` and `tlb_hint`**, the payload order Block §3.1 states and both files keep identical (and the same relative order as the response's last two fields, `… memory_type, epoch, tlb_hint`); its width is Block §2's `EpochW`. **`epoch` and `tlb_hint` are complementary, not substitutable:** the epoch answers *which era* and the hint answers *which request* — several in-flight translates of one uop share a tid and an era, so the epoch alone cannot route, while the load-side hint *is* `lrq_idx`, stable across a re-issue, so a stale response and a fresh one carry the same hint and only the epoch separates them. **Probe groups (2026-09-30, Q1-1/G7):** requests issue as per-consumer **probe groups** — the LQ VA-probe group is `DcacheReadPorts` (= 3) wide and the SQ VA-probe group is `storeAddrPorts` (= 2) wide (independent groups, Block §3.1). The shared DTLB serves `min(DTLBPorts, count)/cycle`; excess slots wait in place and retry. |

**`DTLBPorts` = 7 — the upper bound on `translate_req` calls/cycle (ADR 0043 §15 R3; carried into this file by §20 G-6).** This **replaces** the earlier `≤ LoadPorts + storeAddrPorts` (= 5), which under-counted the declared requesters. The census of a legal cycle is:

| # | Requester | Count |
|---|-----------|-------|
| 1 | `LoadPorts` — the scalar load instances | 3 |
| 2 | `storeAddrPorts` — the scalar STA instances | 2 |
| 3 | `VStoreAddrPorts` — the vector STA instance | 1 |
| 4 | the **entry-driven re-translation** (a Nacked / TLBI-staled cflow's own retry, ADR 0043 §11) | 1 |
| | **total** | **7** |

Two properties of that count are normative (Block §2.3):

1. **The load side contributes `LoadPorts`, and nothing more.** `LoadPorts` is *the scalar load instances, one of which also serves the vector cflow path* — so a **vector load's translate is not a separate requester**: the Vector-LDU cflow former issues through those same instances (LoadUnit §3.1a), and the count is **not** `VLoadPorts + LoadPorts`.
2. **`DTLBPorts` bounds the call rate, not the DTLB's own service latency.** This block owns the **arbitrated service** — `min(DTLBPorts, count)` requests accepted per cycle, the rest waiting in place. A legal cycle never presents more than 7, and the `DTLBPorts = 1` legacy default is superseded (Block §2.6).

### 1.2 DTLBProbe → DTLB: DTLB Request (CallerIfcCL)

| Signal | Width | Description |
|--------|-------|-------------|
| `dtlb_req(tag, vaddr, tid, cmd)` | — | DTLB translation request (VA → PA). **The command class `cmd ∈ {ld, st, atom_w}` is carried through verbatim** (§1.1) so the MMU applies the access class the request was made under. **ADR 0039:** the request carries a per-request self-contained VM context (`LSQToDTLBReq` extended with size/cur_priv/MPRV/MPP/SUM/MXR/v/force_virt/satp/vsatp/hgatp/hade_m/hade_h). |

### 1.3 DTLB → DTLBProbe: DTLB Response (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `dtlb_resp` | `tag: int, paddr: int, fault: FaultInfo, miss: bool` | DTLB response. `miss=True` → page walk in progress; `fault` is a **fault descriptor** (ADR 0039) — `fault.fault_code` (mcause 12/13/15 single-stage, 0x14–0x17 two-stage), `fault_addr` (mtval), `fault_addr2` (mtval2), `fault_inst` (htinst/mtinst). The bare `fault:int` is replaced; `fault_code!=0` → translation fault. The TB MMU must emit at most one `dtlb_resp` per cycle. |

### 1.4 DTLBProbe → D-Cache: Speculative L1 Probe (CallerIfcCL)

| Signal | Width | Description |
|--------|-------|-------------|
| `dcache_va_probe_req(tag, vaddr)` | — | Speculative L1 probe with VA (cycle N, no refill) |
| `dcache_va_probe_pa(tag, paddr)` | — | PA for L1 tag comparison (cycle N+1, if DTLB hit) |

### 1.5 D-Cache → DTLBProbe: L1 Probe Response (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `dcache_va_probe_resp` | `tag: int, hit: bool, data: int` | L1 probe result. `hit=True` → data available; `hit=False` → L1 miss (no data). |

### 1.6 DTLBProbe → LSQ Parent: Translation Result (CallerIfcCL)

| Signal | Width | Description |
|--------|-------|-------------|
| `translate_result(tag, paddr, fault, l1_hit, l1_data, memory_type, epoch, tlb_hint)` | — | Translation + L1 probe result — **8 fields** (ADR §20 G-6's seven **plus `tlb_hint`**, §20 G-11 (i)). If `l1_hit=True` → load data available (bypass L2). If `l1_hit=False` → parent sends `dcache_pa_req`. `fault` is a **fault descriptor** (ADR 0039); `fault.fault_code!=0` → translation fault. The two added fields (`memory_type`, `epoch`) and the `tlb_hint` match datum are specified below. |

- **`memory_type` (E2).** The `classify(paddr, pbmt)` result computed **at translation time** in this block (§0). It is **valid whenever `fault` is None**, and it is what the consumer's PA-access decision reads (`isCacheable`, Block §5) — the consumer's probe-skip decision is STRUCK (CG-1 ruling). On a fault arm it carries no meaning and the consumer must not key on it.
- **`epoch` — the walk-generation stamp of the request this response answers.** The stamp names the **generation** (re-translate-invariant — ADR §16 `g-PE`'s three-mechanism split: the tag names the *entry*, the epoch names the *generation*, the reader-guard covers the same-cycle swap race). It is held on the in-flight entry for the life of the request (§2) — **latched from the request's own `epoch` field at accept (§1.1)** — and **echoed unchanged**, so a response can never carry a generation other than its own request's. A consumer whose latched generation differs **rejects** the result; **stale-clear is the fresh result** (Block §3.3/§6.7). The store side spells the same field `xlate_epoch` (StoreUnit §2, PSQ §2 — `write_addr`'s per-cflow slot payload), and PSQ §3.9's deferred RAW fire keys on it **once per (cflow, epoch)** (ADR §14 G-1 / §20 F1-B). The **request-side carrier is `translate_req`'s own `epoch` field** (ADR §20 G-20): payload `(tag, vaddr, tid, cmd, epoch, tlb_hint, force_virt)`, the order Block §3.1 states and §1.1 carries — the stamp is taken at **issue** and is fixed at **accept**, never at arrival, so a response issued in era N and returning after a TLBI has moved the entry's era on still carries **N** and mismatches, and is rejected — which is exactly what PSQ §3.9 asserts (*"an epoch-stamped response can never be consumed by a pre-invalidation re-issue"*). **Out-of-order responses change nothing:** the hint routes each response independently of arrival order, and the epoch rides the *request*, so it reports "asked in era N" whenever it returns.
- **`tlb_hint` — the per-request match datum (the `C_TM` wake key), and a real field (ADR §20 G-11 (i)).** The response **echoes the `tlb_hint` its request carried** (§1.1) as **its own eighth field** — distinct from `tag`, on a field of the hint's own width (`IdxW(LRQSize)` on the load side, `n` bits on the store side; Block §2 declares both together with the `n` parameter). **It is not `tag`, and the former reading that made them one field under two names is superseded:** `tag = [is_sq][is_frag1][idx]` is per-uop plus a single `is_frag1` bit, so it cannot identify one cflow of a multi-cflow uop, and `ReqTagW` is unchanged by this ruling (the hint is **off-tag**, Block §2.1). `tlb_hint_id` is what the same value is called once the **miss arm** has latched it (§3.1), and on the store side it is a **transaction-table slot id** naming the entry's current PSQ/ORB location (PSQ §1.3/§2). The `C_TM` wake predicate is therefore **`entry.tlb_hint_id == translate_result.tlb_hint`** — an equality between two hints, formable on a returning response, and the reason an entry that missed can be woken at all (ADR §14 G-7 (i); LRQ §3.2; the parent's carrier-(i) row, Parent §3.4, matches **by `tlb_hint`**, never by `tag`). **The echo reads the identity-keyed entry (ADR §20 G-29):** the in-flight entry this response's `{epoch, tlb_hint}` are echoed from is the `state_in_flight[(is_sq, tlb_hint)]` slot of §2 — so two in-flight requests sharing one routing `tag` each echo **their own** request's fields, and neither can present the survivor's.

---

## 2. Internal State

| Variable | Type | Description |
|----------|------|-------------|
| `state_in_flight[(is_sq, tlb_hint)]` | dict | In-flight translations: `{vaddr, tid, cmd, epoch, tlb_hint, l1_probed, l1_hit, l1_data}` per **`(is_sq, tlb_hint)`** — the requester-identity key, not the routing `tag` (ADR §20 G-29; the §20 G-11 (i) demotion of `tag` applied to this block's own tables). `is_sq` because the two hint namespaces are disjoint (load ≤ `LRQSize`, store ≤ `2^TLBTxnN`), and the pair is unique per in-flight request by construction: an LRQ entry is per-cflow and held per §20 G-16, and a transaction slot is never shared because table-full retries instead of aliasing. `cmd` is the 3-valued class the request went out under (§1.1), `epoch` is the generation stamp **latched from the request's `epoch` field at accept (§1.1)** and echoed on every response for this request (§1.6), `tlb_hint` is the requester-supplied match datum latched at accept and echoed unchanged on every response for this request (§1.1/§1.6) |
| `state_pending_pa[(is_sq, tlb_hint)]` | dict | PA awaiting L1 tag comparison: `{paddr, fault, memory_type, miss}` per **`(is_sq, tlb_hint)`** — the same identity key as the in-flight table (ADR §20 G-29), so two same-tag requests never overwrite each other's staged PA |
| ~~`state_next_tag`~~ | int | **DELETED (ADR §20 G-29 — tombstone).** Round-robin tag allocation (if needed) — declared here, referenced nowhere else; the tag is requester-supplied routing and this block never allocates one |

---

## 3. Functionalities

### 3.1 `translate_req(tag, vaddr, tid, cmd, epoch, tlb_hint)` — Translation + Speculative L1 Probe

1. Save in-flight entry: `state_in_flight[(is_sq, tlb_hint)] = {vaddr, tid, cmd, epoch, tlb_hint}` — keyed by the request's **identity** pair `(is_sq, tlb_hint)`, not its routing `tag` (ADR §20 G-29), so two requests sharing a tag hold two independent entries; `epoch` and `tlb_hint` are the **request's own fields**, latched at accept (§1.1) and echoed on every response for this request (§1.6)
2. Send DTLB request: `dtlb_req(tag, vaddr, tid, cmd)` — the command class rides the request so the MMU applies `ld` / `st` / `atom_w` as the requester made it
3. Send speculative L1 probe: `dcache_va_probe_req(tag, vaddr)`

**The miss arm (ADR §20 G-6 — the producer `C_TM` was missing; its id source is §20 G-11 (ii)).** When the DTLB reports `miss=True` (§3.2) this block does **not** emit a completing `translate_result`; it holds the request in flight until the walk answers, and the **arm it exposes to the requester is `miss(tlb_hint_id)`**, where

```text
tlb_hint_id := tlb_hint    # the requester-supplied hint of the request that missed
```

so the miss arm has a **producer** and the id it yields is a value the **returning** `translate_result` carries back as its `tlb_hint` (§1.6) — the same value, echoed. **The id is the hint the requester supplied, never the ADR-0022 `tag`** (ADR §20 G-11 (i): a tag cannot identify one cflow of a multi-cflow uop, so `tlb_hint_id := tag` would make two cflows of one vector uop on different pages indistinguishable — the defect that ruling closed). LoadUnit §3.2 #4 latches this id at s1 and states *"the encoding is DTLBProbeCL's"* — this is that encoding: the hint arrives **on the request**, so the LRQ entry that stores it (LRQ §2, written by the s3 `enqueue` `C_TM` replay kind) holds `tlb_hint_id := lrq_idx` (LRQ §1.1/§3.2) and the store side holds a transaction-table slot id (PSQ §1.3/§2). **The miss arm never emits an epoch, and the `C_TM` wake never compares one** (§0, ADR §14 G-7 (i)). **§20 G-16 (the identity outlives the kill):** the requester's id — `lrq_idx` on the load side, a table slot on the store side — is **held until the response this request issued has landed and been matched-and-dropped**; this block neither allocates nor frees it, it only echoes it, and a response arriving after its requester recycled the id would alias (an `epoch` does not bump on slot reuse), which is exactly the hazard §20 G-16 closes.

### 3.2 `dtlb_resp(tag, paddr, fault, miss)` — DTLB Response

1. If `miss=True`: page walk in progress — keep entry in-flight, wait for re-response, and surface the **miss arm** to the requester (§3.1)
2. If `fault!=0`: translation fault — `classify()` is **not** reached (there is no valid `paddr`); send `translate_result(tag, paddr=0, fault, l1_hit=False, l1_data=0, memory_type, epoch, tlb_hint)` to parent
3. If `miss=False, fault=0`: translation complete
   - Run **`classify(paddr, pbmt)`** (Block §5 — the authority owns the encoding and precedence; this block owns the call) and stage `memory_type` on the response
   - If L1 probe was sent (cycle N): send PA for tag comparison: `dcache_va_probe_pa(tag, paddr)`
   - Save PA: `state_pending_pa[(is_sq, tlb_hint)] = {paddr, fault, memory_type}` — the same identity key as §2 (ADR §20 G-29)

Every response for a request carries **that request's** `epoch` (§1.6) **and that request's `tlb_hint`** (§1.1/§1.6 — the hint is latched on the in-flight entry at accept and echoed unchanged) — the generation is fixed at accept, not at arrival, which is what makes a pre-invalidation result unconsumable, and the hint is fixed with it, which is what makes the returning response attributable to the one requester that asked.

### 3.3 `dcache_va_probe_resp(tag, hit, data)` — L1 Probe Response

1. If `hit=True`: L1 hit! Send `translate_result(tag, paddr, fault=0, l1_hit=True, l1_data=data, memory_type, epoch, tlb_hint)` to parent
2. If `hit=False`: L1 miss. Send `translate_result(tag, paddr, fault=0, l1_hit=False, l1_data=0, memory_type, epoch, tlb_hint)` to parent (parent will send `dcache_pa_req`)

> **Registered single-slot result output + same-cycle arbitration (2026-08-14, round-3 fix):** `translate_result` is a **registered, single-slot** output — staged in `up_process` (`pending_result_*`), committed by `@update_ff`, fired by `up_fire_result` (one result per cycle). When a DTLB fault/miss-recovery result and an L1 probe result for **different** entries arrive in the same cycle, the **DTLB result takes the slot** (block order in `up_process`) and the **L1 result is deferred**, not dropped: it is latched in the entry (`l1_result_ready`) and staged by a drain pass at the top of `up_process` whenever the slot is free (held in the entry, `result_sent=False`). The slot is released at the cycle boundary by `up_clear`. Without this arbitration, the L1 path would overwrite the DTLB fault, silently dropping it (store page fault lost → ROB stall → TIMEOUT).

> **SUPERSEDED (2026-09-30, Q1-1/G9 — multi-slot result):** the registered single-slot output above is superseded by a **multi-slot `translate_result`** — ≥ `DTLBPorts` pending result slots/cycle (coupling constraint, Block §3.1). Per-slot arbitration semantics are preserved: when more results contend than slots, DTLB fault/miss-recovery results take slots before deferred L1 results (same block order as `up_process`); deferred L1 results stay latched (`l1_result_ready`) and drain when slots free — delay, never drop. With `DTLBPorts = 7` (§1.1) the slot count is taken against 7.

### 3.4 DTLB Miss Recovery

If DTLB misses (multi-cycle page walk):
1. L1 probe fails (no PA at cycle N+1 for tag comparison)
2. D-Cache returns `hit=False` (or no response — needs timeout)
3. The requester is holding `tlb_hint_id = tlb_hint` from the miss arm (§3.1), waiting on the per-request match
4. When DTLB finally returns PA: send `translate_result(tag, paddr, fault=0, l1_hit=False, l1_data=0, memory_type, epoch, tlb_hint)` — parent re-issues via `dcache_pa_req`, and the returning `tlb_hint` (= the hint this request went out with) satisfies the waiter's predicate. **Under §20 G-16 the waiter still holds that id** — its slot/entry has not been recycled on any kill in the interim, so the match cannot land on a recycled identity.

### 3.5 Walk-drain signal — name and state (ADR §17 `g-P4`; named here per §20 G-6)

ADR §17 `g-P4` ratified the **carrier shape** (`tlb_walk_done` = the epoch LEVEL plus the consumer's latched `stale_epoch` — **as amended by ADR §20 G-30: one quantity became two — `state_tlb_walk_epoch[tid]` is the mark-advanced generation tag, `tlb_walk_done[tid]` keeps only the outstanding-set-empty meaning**) and assigned **the name of the walk-drain signal to this addendum**. The name is:

**`tlb_walk_drain(tid)`**

| Aspect | Statement |
|---|---|
| **Definition** | A one-cycle **event** raised when `tid`'s outstanding-`translate_req` set **becomes empty** — the thread's last unanswered `translate_req` has received its `translate_result`, so every DTLB walk the thread had in flight has drained. The predicate is *"no outstanding `translate_req` of `tid` unanswered"*; it is evaluated on the **transition to empty**, not published as a level. |
| **Naming home** | This addendum (ADR §17 `g-P4` assigned the name here; §20 G-6 carried the assignment across). |
| **Producer** | The **parent**, from its per-tid outstanding-`translate_req` aggregation — the `tlb_walk_done[tid]` publication (§3.4 carrier (ii) / §1.2a W16) of `LSQv2_LSQParentCL_SubBlock_Spec.md` — **plus `state_tlb_walk_epoch[tid]` (§2), which this aggregation does NOT advance: W16 bumps it at the `tlbi_inv` mark (ADR §20 G-30 — one quantity becomes two)**. This block does **not** drive it; its `state_in_flight` table — keyed `(is_sq, tlb_hint)` (§2, ADR §20 G-29) — is the DTLB-side view of the same fact. |
| **Effect** | On each `tlb_walk_drain(tid)` the parent republishes the **level** `tlb_walk_done[tid]` — the *outstanding-set-empty* quantity — and ~~advances the monotone `state_tlb_walk_epoch[tid]`~~ **does NOT advance `state_tlb_walk_epoch[tid]`: that counter's only advance site is the `tlbi_inv` mark, where the TLBI router increments it at the mark, before the consumer latches `stale_epoch` (ADR §20 G-30 — one quantity becomes two)**. The counters never wrap, so a latched epoch can never alias a later one. |
| **Consumers** | ~~The **walk-drain event** the LRQ re-arm keys on — `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §3.6/§3.10 reads the resulting level as a **generation tag** under ADR §20 G-10 (the epoch compare is no longer the wake condition; the load side re-arms on the mark).~~ **The LRQ re-arm does NOT key on this event (ADR §20 G-10 — the wake is the `tlbi_inv` mark): `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §3.6 reads `state_tlb_walk_epoch[tid]` only as a **generation tag** carried on the re-issue. `C_TM` is not a consumer** (§0, ADR §14 G-7 (i)). |
| **Not the same as `tlb_walk_done`** | `tlb_walk_drain` is the **event**; `tlb_walk_done[tid]` is the **level** it advances — the *outstanding-set-empty* quantity **only; under ADR §20 G-30 `state_tlb_walk_epoch[tid]` is a further distinct quantity, advanced at the `tlbi_inv` mark, never here (one quantity becomes two)**. Under ADR §14 G-7 the single old name split into these two carriers plus the per-request `tlb_hint` match — and ADR §20 G-30 splits the level further — and all of them are distinct signals. |

---

## 4. Timing

| Scenario | Latency |
|----------|---------|
| DTLB hit + L1 hit | 1 cycle (DTLB_CYCLES, parallel access) |
| DTLB hit + L1 miss | 1 cycle + L2 latency (parent sends dcache_pa_req) |
| DTLB miss | DTLB_miss_latency + 1 cycle (re-issue) |

---

## 5. Simplifications and Explicitly Out of Scope

- **`DTLBPorts` is a TRUE per-cycle service width (2026-09-30, Q1-1/G7; bound raised by ADR §15 R3, carried here by §20 G-6):** the shared DTLB serves `min(DTLBPorts, count)` requests/cycle (three-way shared: LQ demand, SQ demand/re-translate, eager scans) — see the census at §1.1. **Upper bound = 7**, replacing `LoadPorts + storeAddrPorts` = 5. The `DTLBPorts=1` legacy default is superseded (Block §2.6).
- DTLB miss modeled as multi-cycle latency (no page walk FSM)
- ~~No split/unaligned translation~~ — **IMPLEMENTED** (parent issues two translate_reqs, ADR 0005/0022)
- ~~No TLBI invalidation handling~~ — **IMPLEMENTED** (stale re-translation wired, ADR 0021 C3)

---

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/DTLBProbe/`

| File | Obligation |
|---|---|
| `test_translate_req_tag.py` | The ADR-0022 tag round-trips on `translate_req`/`translate_result`/`dtlb_resp`: bit-extraction decoding recovers `is_sq`/`is_frag1`/`idx` for every value in `0 .. (1 << ReqTagW) − 1`, with `ReqTagW = IdxW(max(VLQSize, VSQSize)) + 2`. Two requests of one cross-line scalar store share **`idx` (the VSQ id)** and differ **only** in `is_frag1`, and their two responses are attributable to the right line (ADR §20 M5). A load tag decodes `is_sq = 0` with `idx = lq_idx`; a store tag decodes `is_sq = 1` with `idx = vsq_id`. **Kept intact by ADR §20 G-29** — the tag stays on the wire and the round-trip is unchanged; the ruling re-keys this block's internal tables, not the port. |
| `test_duplicate_request_identity.py` | **NEW (ADR §20 G-29 — the duplicate-request / shared-tag test):** drives **two same-line cflows** — two in-flight `translate_req`s of one line that can share a routing `tag` (e.g. two LRQ entries / a `MaxFlowNum`-cflow store's two transactions on the same line, distinct `tlb_hint`s) — and asserts **two independently matchable responses**: each `translate_result` echoes **its own** request's `(epoch, tlb_hint)` (never the co-resident request's), each request's in-flight entry survives the other's accept (the `(is_sq, tlb_hint)`-keyed slots of §2 do not overwrite), and each `C_TM` predicate `entry.tlb_hint_id == translate_result.tlb_hint` is true for exactly one of the two waiters per response. Cross-assert `test_tlb_hint_wake.py`'s two-hint row; the negative control is a tag-keyed table, which this test fails by construction (ADR §20 G-29). |
| `test_cmd_class.py` | `cmd` is three-valued end to end: `ld` on an ordinary load, `st` on an ordinary store, `atom_w` on a non-LR atomic / SC **and** on the `is_amo_half` load cflow; the value reaching `dtlb_req` equals the value accepted on `translate_req`. Negative: no accepted request carries a boolean `is_load`, and an `atom_w` request against a store-only page is reported with the **store** fault class rather than the load class. |
| `test_translate_result_fields.py` | `translate_result` presents all **eight** fields; `memory_type` equals `classify()`'s result whenever `fault` is None and is not keyed on when `fault` is set; `epoch` on the response equals the `epoch` field the request itself carried (§1.1), as held on its in-flight entry (the generation is fixed at accept and never changes between accept and answer); a response whose `epoch` differs from its request's fails the test; `tlb_hint` on the response equals the `tlb_hint` on **that request** (echoed, never recomputed from `tag`); a fault arm still carries a valid `FaultInfo` descriptor. |
| `test_tlb_hint_wake.py` | The miss arm yields `tlb_hint_id = tlb_hint` — the **requester-supplied** hint of the request that missed (ADR §20 G-11 (ii): `lrq_idx` on the load side, a store transaction-table slot id on the store side), **and never the request's `tag`** — and the `translate_result` that later answers it carries the same value as its `tlb_hint` — so the `C_TM` predicate `entry.tlb_hint_id == translate_result.tlb_hint` is **evaluable and true** exactly when that request's walk completes, and **false** for any other outstanding request's response (ADR §14 G-7 (i); cross-assert LRQ §6's `C_TM` row). **Two requests of one multi-cflow uop on different pages — identical `tag` (same `idx`, differing only in `is_frag1`) — must yield two distinguishable hints and two independently matchable responses** (the defect §20 G-11 closes: a `tag`-keyed hint would make `C_TM` wake the wrong entry). A miss arm that emits an epoch, and a wake keyed on the epoch level, are both rejected by the same test. |
| `test_service_width.py` | A cycle presenting 7 `translate_req` edges (3 load + 2 scalar STA + 1 vector STA + 1 entry-driven re-translation) is accepted in full and an 8th is held in place for the next cycle; a cycle presenting 5 is accepted in full; **a vector load's translate does not appear as an eighth requester** (it rides a `LoadPorts` instance — Block §2.3's census clause). Cross-assert Block §7's `DTLBPorts = LoadPorts + storeAddrPorts + VStoreAddrPorts + 1 = 7`. |
| `test_walk_drain_event.py` | `tlb_walk_drain(tid)` asserts exactly once on the transition of `tid`'s outstanding-`translate_req` count to zero, never while a request of that tid is unanswered, and never twice for one drain; each assertion advances the published `tlb_walk_done[tid]` level (the *outstanding-set-empty* quantity) — and ~~advances `state_tlb_walk_epoch[tid]` by one~~ **leaves `state_tlb_walk_epoch[tid]` unmoved: under ADR §20 G-30 that counter's only advance site is the `tlbi_inv` mark (the TLBI router increments it at the mark, before the consumer latches `stale_epoch`), so the epoch bump is re-scoped from this drain to the mark path**. A second cycle with the count already at zero asserts nothing. Cross-assert the parent's publication-table test (`LSQv2_LSQParentCL_SubBlock_Spec.md` §6, `test_status_aggregation.py`). |

---

## 7. v1 Delta (what this retires)

| v1 form in this file | LSQv2 form | Authority |
|---|---|---|
| `translate_req(..., is_load: bool, ...)` | `translate_req(..., cmd ∈ {ld, st, atom_w}, ...)`; `is_load` retired at §1.1, §1.2, §2, §3.1 | ADR §10 C-10, realised by §20 G-6; LoadUnit §3.1 #2, StoreUnit §3.1 #3 |
| `dtlb_req(tag, vaddr, tid, is_load)` | `dtlb_req(tag, vaddr, tid, cmd)` | as above |
| `tag = LQ index (loads) or LQSize + SQ index (stores)` | `[is_sq:1][is_frag1:1][idx:N]`, `ReqTagW = IdxW(max(VLQSize, VSQSize)) + 2`, `idx` = the VLQ id / the **VSQ id** | ADR 0022, re-specified at §0 by §20 G-6; §20 M5's line index rests on it |
| `translate_result(tag, paddr, fault, l1_hit, l1_data)` — 5 fields | `translate_result(tag, paddr, fault, l1_hit, l1_data, memory_type, epoch, tlb_hint)` — **8 fields**, with `tlb_hint` an **eighth field echoed from the request** (never an alias of `tag`) | Block §3.1/§3.3 (E2), realised by §20 G-6; the eighth field by §20 G-11 (i) |
| no miss-arm producer (`tlb_hint_id` had no encoding here) | `miss(tlb_hint_id)` with **`tlb_hint_id := tlb_hint`** (§3.1) — the requester-supplied hint, not the `tag` | §20 G-6 (the arm), §20 G-11 (ii) (the id source); LoadUnit §3.2 #4 ("the encoding is DTLBProbeCL's"); LRQ §3.2 |
| `DTLBPorts ≤ LoadPorts + storeAddrPorts` (= 5) | `DTLBPorts = 7` (§1.1 census) | ADR §15 R3, carried by §20 G-6; Block §2.3 |
| walk-drain signal unnamed | `tlb_walk_drain(tid)` (§3.5) | ADR §17 `g-P4`, named here per §20 G-6 |
| parent citation `LSQ_Block_Spec.md` | parent = `LSQv2_Block_Spec.md` (Block §8: `LSQ_Block_Spec.md` **deleted — replaced by this spec**) | LSQv2 Block header + §8 disposition |

---

## 8. Open Items

**Register — what ADR 0043 §20 G-6 scoped into this file (all seven, with their homes here):**

| Obligation | Where this file states it |
|---|---|
| 1. `translate_req`'s `cmd ∈ {ld, st, atom_w}` (C-10) | §0, §1.1, §1.2, §3.1, §7 |
| 2. `translate_result`'s `memory_type` + `epoch` — the response's E2 fields (ADR §20 G-6) | §1.6, §2, §3.2, §3.3, §6 `test_translate_result_fields.py`, §7 |
| 3. `tlb_hint` **on both ports** (the `C_TM` match datum) | §0 (ADRs carried), §1.1 (the request's field), §1.6 (the response's eighth field + the echo), §2 (latched on the in-flight entry), §3.2/§3.3/§3.4 (echoed on every response), §6 `test_translate_result_fields.py`/`test_tlb_hint_wake.py`, §7 |
| 4. the `tlb_hint_id` miss arm (the `C_TM` root cause), **id source = the requester-supplied hint** | §3.1, §6 `test_tlb_hint_wake.py`, §7 |
| 5. the ADR-0022 tag re-spec `[is_sq][is_frag1][idx]` | §0, §1.1, §6 `test_translate_req_tag.py`, §7 |
| 6. `DTLBPorts = 7` | §0, §1.1, §5, §6 `test_service_width.py`, §7 |
| 7. `g-P4`'s walk-drain signal name | §3.5 (`tlb_walk_drain(tid)`), §6 `test_walk_drain_event.py`, §7 |

**Closed after §20 G-6 — decided by ADR §20 G-20, not by §20 G-6:**

- **The request-side carrier of `epoch` — RESOLVED by ADR §20 G-20 (it was open only under §20 G-6's response-only scope lock).** `translate_req` **now carries `epoch`** (§1.1, between `cmd` and `tlb_hint` — the payload Block §3.1 states, identical in both files): the requester stamps it on the in-flight entry at issue, this block latches it at accept (§2) and echoes it unchanged on every response (§1.6/§3.1), and the consumer compares it — `LoadUnit §2`'s `s1_l` outcome `{…, epoch}`, `StoreUnit §2`'s `xlate_epoch`, `PSQ §3.9`'s once-per-`(cflow, epoch)` fire. **The `tlb_hint` field is NOT that carrier** (ADR §20 G-11 (i) adds it as the match datum, §1.1) and must not be read as one; the two are separate fields with separate jobs — the epoch answers *which era*, the hint answers *which request*. The ADR §20 G-10 phrase *"carried on the re-issue"* now describes this port directly. Homes here: §1.1 (intake + order), §1.6 (echo), §2 (latched on the in-flight entry), §3.1 (saved with the entry), §6 `test_translate_result_fields.py` (echo assert).

**Closed after §20 G-6 — decided by ADR §20 G-29, not by §20 G-6:**

- **The in-flight tables' key — RESOLVED by ADR §20 G-29 (identity, not routing).** `state_in_flight` and `state_pending_pa` were indexed by the routing `tag` — the field §20 G-11 (i) had already demoted with *"routing is not identification"* — while the unique per-request datum, `tlb_hint`, sat one column inside the row; two requests sharing a tag overwrote each other's `{epoch, tlb_hint}` and both responses echoed the survivor's. Both tables are now indexed **`(is_sq, tlb_hint)`** (§2; the save sites at §3.1/§3.2; the echo at §1.6 reads the identity-keyed slot). ~~`state_next_tag`~~ is **deleted** (§2's struck row — it was declared and referenced nowhere). The tag stays on the wire unchanged (`ReqTagW` untouched — routing only), and `test_translate_req_tag.py` keeps its round-trip (§6), with the new `test_duplicate_request_identity.py` driving two same-line cflows and asserting two independent responses. Homes here: §0 (the tag bullet's §20 G-29 amendment), §2, §3.1/§3.2, §1.6, §6.

**Open — not decided by §20 G-6:**

- **~~Out of §20 G-6's scope lock — declared by a consumer, absent here, not realised by this pass.~~ STRUCK (CG-1 ruling):** the `probe-skip decision` port `(tag, skip)` and the I3 zero-`VAProbeReq` check no longer exist — LoadUnit §1.2's port row and §3.2 #2's assert are struck, and the L1 probe fires regardless (VA-indexed, never reaches the bus). E3's `memory_type` on `VAProbeReq`/`VAProbePA` (Block §3.4) is unaffected by the strike.
