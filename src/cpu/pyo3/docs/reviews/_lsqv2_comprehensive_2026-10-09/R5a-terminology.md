# R5a — Terminology Census (LSQv2 CL block-spec set, 19 files)

Panel: R5a (short-scope terminology / cross-file seam audit)
Corpus (19 files under `src/cpu/pyo3/docs/block_spec_cl/`):
`LSQv2_Block_Spec.md`, `LSQv2_LQSupport_SubBlock_Spec.md`, `LSQv2_LSQParentCL_SubBlock_Spec.md`,
`LSQv2_LoadQueueRAR_SubBlock_Spec.md`, `LSQv2_LoadQueueRAW_SubBlock_Spec.md`, `LSQv2_LoadQueueReplay_SubBlock_Spec.md`,
`LSQv2_LoadUnit_SubBlock_Spec.md`, `LSQv2_MergeBuffer_SubBlock_Spec.md`, `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`,
`LSQv2_StoreSetCL_SubBlock_Spec.md`, `LSQv2_StoreUnit_SubBlock_Spec.md`, `LSQv2_TestbenchInjection_Spec.md`,
`LSQv2_VectorLSQ_SubBlock_Spec.md`, `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`, `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`,
`DTLBProbeCL_SubBlock_Spec.md`, `IQ_Block_Spec.md`, `ReadOperand_Block_Spec.md`, `WriteBack_Block_Spec.md`

Adjudicated by other panels (out of scope, not re-reported here):
(a) VLQ `boundary_pos`/`alloc_pos` with no named producer in parent squash fan-out;
(b) `execute_vec_store` missing `field_idx`/`chunk_idx` in the parent W2 row;
(c) `ls_insts_free` missing from store-side admission conjunctions;
(d) TB pre-G-10 `level ≠ stale_epoch` re-arm rule.

---

## Findings

<!-- findings appended below -->

---

## Severity tally

_To be finalized._
