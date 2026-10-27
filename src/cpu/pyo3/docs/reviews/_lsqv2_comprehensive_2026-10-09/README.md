# LSQv2 review 2026-10-09 — panel evidence index

Staging folder for the six-panel comprehensive review of the LSQv2 spec set.
The consolidated deliverable is the parent folder
[review_2026-10-09-lsqv2-spec-comprehensive.md](../review_2026-10-09-lsqv2-spec-comprehensive.md).

| Panel | Scope | Findings | Output |
|---|---|---|---|
| R1 | ADR 0043 authority: ruling -> named home -> applied, plus ADR self-consistency | 0 F1 / 9 F2 / 5 C1 | [R1-adr-authority.md](R1-adr-authority.md) |
| R2 | Parent tier: Block spec, LSQParentCL, LQSupport, TestbenchInjection | 2 F1 / 6 F2 / 5 C1 | [R2-parent-tier.md](R2-parent-tier.md) |
| R3 | Load side: LoadUnit, VLQ, RAR, RAW, Replay, MergeBuffer, VectorLSQ | 2 F1 / 3 F2 / 1 C1 | [R3-load-side.md](R3-load-side.md) |
| R4 | Store side: StoreUnit, VSQ, PSQ/ORB, StoreSetCL | 1 F1 / 4 F2 / 4 C1 | [R4-store-side.md](R4-store-side.md) |
| R5a | Terminology census | FAILED (model error) — checks done by the orchestrator | [R5a-terminology.md](R5a-terminology.md) |
| R5b | Flag, status and reference hygiene | 0 F1 / 3 F2 / 1 C1 | [R5b-flags-refs.md](R5b-flags-refs.md) |
| R5c | Self-containment test on LQSupport, StoreSetCL, TB, VectorLSQ | 2 F1 / 6 F2 / 6 C1 | [R5c-self-containment.md](R5c-self-containment.md) |
| R6 | Plans, delta maps, record layer | 0 F1 / 3 F2 / 3 C1 | [R6-plans-authority.md](R6-plans-authority.md) |

**Corpus:** 15 LSQv2 sub-block specs + LSQv2_Block_Spec.md + DTLBProbeCL + IQ/ReadOperand/WriteBack
in docs/block_spec_cl/, against ADR 0043 and the three 2026-10-02/03 plan-set docs, at tip bf212dfa9d.
