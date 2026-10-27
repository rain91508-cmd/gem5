# SUPERSEDED — do not cite as current
This folder reviews the **pre-wave-2** state (`f06637c911`). Its findings were responded to in
[`../response_2026-10-06-lsqv2-wave2-reviews.md`](../response_2026-10-06-lsqv2-wave2-reviews.md).
**It is NOT current** — cite [ADR 0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md)
§1–§20 and the post-grill reviews instead.
Two superseded claims, named: **G-10 "VSQ computes [the credit_return]"** (→ §15 R1: the PSQ computes it; §20 M2 keys it by `vsq_id`)
and **G-13's `xhold`** (→ §15 R4: the UnalignQueue and `xhold` are deleted — a cross-line scalar store is two ordinary cflows).
