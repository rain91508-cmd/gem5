# Test Coverage Review: test_generated.py vs Generated Instructions

## Summary

- **Total generated instructions**: 919
- **Tested instructions**: 130 (14.1%)
- **Untested instructions**: 789 (85.9%)

The test file (`test_generated.py`) provides **decode-only tests** for most instructions and **execution tests** for a small subset. Coverage is concentrated on basic integer operations, basic FP single-precision, and a sampling of vector instructions.

---

## Test Structure

The test file contains 26 test functions:

| Test Function | Type | Instructions Covered |
|--------------|------|---------------------|
| `test_bitfield_functions` | Unit | Bitfield extraction (RD, RS1, RS2, FUNCT3, OPCODE5) |
| `test_instruction_classes_exist` | Structure | Add, Sub, And, Or, Xor, Addi, Lui, Jal, Beq, Fadd_s, Fmul_s, C_addi, C_lw |
| `test_decoder_structure` | Structure | Decoder class exists |
| `test_basic_integer_decode` | Decode | add, addi, lui |
| `test_floating_point_decode` | Decode | fadd_s, fsub_s, fmul_s |
| `test_compressed_decode` | Decode | c_addi4spn, c_lw, c_sw |
| `test_more_instructions` | Decode | 47 instructions (see below) |
| `test_integer_execution` | Execute | add, sub, sll, slt, sltu, xor, srl, sra, or, and, addi, slti, xori, ori, andi, slli, srli, srai |
| `test_load_store_execution` | Execute | lb, lbu, lh, lhu, lw, lwu, ld, sb, sh, sw, sd |
| `test_branch_execution` | Execute | beq, bne, blt, bge, bltu, bgeu |
| `test_jump_execution` | Execute | jal, jalr, auipc, lui |
| `test_vector_config_execution` | Execute | vsetvli, vsetvl, vsetivli |
| `test_vector_load_store_execution` | Execute | vle8.v, vse8.v, vle32.v |
| `test_vector_arith_execution` | Execute | vadd.vv, vsub.vv, vand.vv, vor.vv, vxor.vv, vmul.vv |
| `test_scalar_float_execution` | Execute | fadd.s, fsub.s, fmul.s, fdiv.s, fsqrt.s, fsgnj.s, fsgnjn.s, fsgnjx.s, fmin.s, fmax.s, feq.s, flt.s, fle.s, fclass.s, fcvt.s.w, fcvt.w.s, fmv.w.x, fmv.x.w, fmadd.s |
| `test_zcd_decode` | Decode | c_fld, c_fsd, c_fldsp, c_fsdsp |
| `test_zcd_execution` | Execute | c_fld, c_fsd |
| `test_zcmp_decode` | Decode | cm_push, cm_pop, cm_popret, cm_popretz, cm_mvsa01, cm_mva01s |
| `test_zcmp_execution` | Execute | cm_push, cm_pop |
| `test_compressed_decode` | Decode | c_addi, c_slli, c_jr, c_jalr, c_j, c_jal, c_lui, c_bnez |
| `test_vector_extension_execution` | Execute | vzext.vf2, vsext.vf2 |
| `test_vector_mask_execution` | Execute | vmseq.vv, vmsltu.vv, vmand.mm, vmxor.mm, vcpop.m, vfirst.m, viota.m, vid.v |
| `test_vector_reduction_execution` | Execute | vredsum.vs, vredand.vs, vredor.vs, vredxor.vs |
| `test_vector_slide_execution` | Execute | vslideup.vi, vslidedown.vi |
| `test_vector_widening_execution` | Execute | vwaddu.vv, vwmulu.vv |
| `test_vector_float_execution` | Execute | vfadd.vv, vfsub.vv, vfdiv.vv, vfmul.vv, vmfeq.vv, vmflt.vv, vfredusum.vs, vfcvt.xu.f.v, vfslide1up.vf, vfslide1down.vf |
| `test_vector_compress_gather_execution` | Execute | vcompress.vm, vrgather.vv, vrgather.vi |

---

## Tested Instructions (130 total)

### Integer ALU (tested by decode AND execution)
add, addi, and, andi, or, ori, xor, xori, sll, slli, srl, srli, sra, srai, sub, slt, slti, sltiu, sltu, lui, auipc

### Branch (tested by decode AND execution)
beq, bne, blt, bge, bltu, bgeu

### Jump (tested by decode AND execution)
jal, jalr

### Load/Store (tested by decode AND execution)
lb, lbu, lh, lhu, lw, lwu, ld, sb, sh, sw, sd

### FP Single-Precision (tested by decode AND execution)
fadd_s, fsub_s, fmul_s, fdiv_s, fsqrt_s, fsgnj_s, fsgnjn_s, fsgnjx_s, fmin_s, fmax_s, feq_s, flt_s, fle_s, fclass_s, fcvt_s_w, fcvt_w_s, fmv_w_x, fmv_x_w, fmadd_s

### FP Half-Precision (tested by decode only)
fadd_h, fclass_h, fcvt_h_s

### Compressed (tested by decode; some by execution)
c_addi4spn, c_lw, c_sw, c_addi, c_slli, c_jr, c_jalr, c_j, c_jal (RV32), c_lui, c_bnez

### Zcd (tested by decode AND execution)
c_fld, c_fsd, c_fldsp, c_fsdsp

### Zcmp (tested by decode; some by execution)
cm_push, cm_pop, cm_popret, cm_popretz, cm_mvsa01, cm_mva01s

### Vector Config (tested by decode AND execution)
vsetvli, vsetvl, vsetivli

### Vector Load/Store (tested by decode AND execution)
vle8_v, vse8_v, vle32_v

### Vector Arithmetic (tested by decode AND execution)
vadd_vv, vsub_vv, vand_vv, vor_vv, vxor_vv, vmul_vv, vmseq_vv, vmsltu_vv

### Vector FP (tested by decode AND execution)
vfadd_vv, vfsub_vv, vfdiv_vv, vfmul_vv, vmfeq_vv, vmflt_vv, vfredusum_vs, vfcvt_xu_f_v, vfslide1up_vf, vfslide1down_vf

### Vector Widening (tested by decode AND execution)
vwaddu_vv, vwmulu_vv

### Vector Extension (tested by decode AND execution)
vzext_vf2, vsext_vf2

### Vector Mask (tested by decode AND execution)
vmand_mm, vmxor_mm, vcpop_m, vfirst_m, viota_m, vid_v

### Vector Reduction (tested by decode AND execution)
vredsum_vs, vredand_vs, vredor_vs, vredxor_vs

### Vector Slide (tested by decode AND execution)
vslideup_vi, vslidedown_vi

### Vector Compress/Gather (tested by decode AND execution)
vcompress_vm, vrgather_vv, vrgather_vi

### System (tested by decode only)
prefetch_i

---

## Untested Instructions (789 total)

### RV32/64M - Multiply/Divide Extension (14 instructions)
**NONE tested.**

| Instruction | Description |
|-------------|-------------|
| mul | Multiply |
| mulh | Multiply high (signed x signed) |
| mulhsu | Multiply high (signed x unsigned) |
| mulhu | Multiply high (unsigned x unsigned) |
| div | Divide (signed) |
| divu | Divide (unsigned) |
| divw | Divide word (signed) |
| divuw | Divide word (unsigned) |
| rem | Remainder (signed) |
| remu | Remainder (unsigned) |
| remw | Remainder word (signed) |
| remuw | Remainder word (unsigned) |
| mulw | Multiply word |

### RV32/64A - Atomic Extension (18 instructions)
**NONE tested.**

| Instruction | Description |
|-------------|-------------|
| lr_w, lr_d | Load-reserved |
| sc_w, sc_w | Store-conditional |
| amoadd_w, amoadd_d | Atomic add |
| amoand_w, amoand_d | Atomic AND |
| amoor_w, amoor_d | Atomic OR |
| amoxor_w, amoxor_d | Atomic XOR |
| amoswap_w, amoswap_d | Atomic swap |
| amomax_w, amomax_d | Atomic max (signed) |
| amomaxu_w, amomaxu_d | Atomic max (unsigned) |
| amomin_w, amomin_d | Atomic min (signed) |
| amominu_w, amominu_d | Atomic min (unsigned) |

### RV64I - Word-width Instructions (8 instructions)
**NONE tested.**

| Instruction | Description |
|-------------|-------------|
| addiw | Add immediate word |
| addw | Add word |
| subw | Subtract word |
| sllw | Shift left logical word |
| srlw | Shift right logical word |
| sraw | Shift right arithmetic word |
| slliw | Shift left logical immediate word |
| srliw | Shift right logical immediate word |
| sraiw | Shift right arithmetic immediate word |

### Compressed Instructions (37 untested out of 53)
**Tested: 16. Untested: 37.**

| Instruction | Description |
|-------------|-------------|
| c_add | Add |
| c_addi16sp | Add 16-byte-aligned immediate to SP |
| c_addiw | Add immediate word (RV64) |
| c_addw | Add word |
| c_and | AND |
| c_andi | AND immediate |
| c_beqz | Branch if equal zero |
| c_ebreak | Environment break |
| c_flw | Load float word (RV32) |
| c_flwsp | Load float word from stack |
| c_fsw | Store float word (RV32) |
| c_fswsp | Store float word to stack |
| c_lbu | Load byte unsigned |
| c_ld | Load doubleword |
| c_ldsp | Load doubleword from stack |
| c_lh | Load halfword |
| c_lhu | Load halfword unsigned |
| c_li | Load immediate |
| c_lwsp | Load word from stack |
| c_mul | Multiply |
| c_mv | Move |
| c_not | Bitwise NOT (Zcb) |
| c_or | OR |
| c_sb | Store byte (Zcb) |
| c_sd | Store doubleword |
| c_sdsp | Store doubleword to stack |
| c_sext_b | Sign-extend byte (Zcb) |
| c_sext_h | Sign-extend halfword (Zcb) |
| c_sh | Store halfword (Zcb) |
| c_srai | Shift right arithmetic immediate |
| c_srli | Shift right logical immediate |
| c_sub | Subtract |
| c_subw | Subtract word |
| c_swsp | Store word to stack |
| c_xor | XOR |
| c_zext_b | Zero-extend byte (Zcb) |
| c_zext_h | Zero-extend halfword (Zcb) |
| c_zext_w | Zero-extend word (Zcb) |

### CSR Instructions (6 instructions)
**NONE tested.**

| Instruction | Description |
|-------------|-------------|
| csrrw | CSR read-write |
| csrrs | CSR read-set |
| csrrc | CSR read-clear |
| csrrwi | CSR read-write immediate |
| csrrsi | CSR read-set immediate |
| csrrci | CSR read-clear immediate |

### System Instructions (16 instructions)
**NONE tested** (except prefetch_i by decode).

| Instruction | Description |
|-------------|-------------|
| ecall | Environment call |
| ebreak | Environment break |
| mret | Machine return |
| sret | Supervisor return |
| mnret | Machine non-maskable return |
| wfi | Wait for interrupt |
| fence | Fence |
| fence_i | Fence instruction stream |
| sfence_vma | Supervisor fence VMA |
| sfence_w_inval | Supervisor fence write invalidate |
| sfence_inval_ir | Supervisor fence invalidate IR |
| sinval_vvma | Supervisor invalidate VMA |
| hfence_gvma | Hypervisor fence GVMA |
| hfence_vvma | Hypervisor fence VVMA |
| hinval_gvma | Hypervisor invalidate GVMA |
| hinval_vvma | Hypervisor invalidate VVMA |
| prefetch_r | Prefetch read |
| prefetch_w | Prefetch write |
| cbo_clean | Cache block clean |
| cbo_flush | Cache block flush |
| cbo_inval | Cache block invalidate |
| cbo_zero | Cache block zero |

### Hypervisor Load/Store (14 instructions)
**NONE tested.**

| Instruction | Description |
|-------------|-------------|
| hlv_b | Hypervisor load byte |
| hlv_bu | Hypervisor load byte unsigned |
| hlv_h | Hypervisor load halfword |
| hlv_hu | Hypervisor load halfword unsigned |
| hlv_w | Hypervisor load word |
| hlv_wu | Hypervisor load word unsigned |
| hlv_d | Hypervisor load doubleword |
| hlvx_hu | Hypervisor load halfword unsigned exec |
| hlvx_wu | Hypervisor load word unsigned exec |
| hsv_b | Hypervisor store byte |
| hsv_h | Hypervisor store halfword |
| hsv_w | Hypervisor store word |
| hsv_d | Hypervisor store doubleword |

### Bit Manipulation Zba (8 instructions)
**NONE tested.**

| Instruction | Description |
|-------------|-------------|
| add_uw | Add unsigned word |
| sh1add | Shift 1 and add |
| sh1add_uw | Shift 1 and add unsigned word |
| sh2add | Shift 2 and add |
| sh2add_uw | Shift 2 and add unsigned word |
| sh3add | Shift 3 and add |
| sh3add_uw | Shift 3 and add unsigned word |
| slli_uw | Shift left logical immediate unsigned word |

### Bit Manipulation Zbb (16 instructions)
**NONE tested.**

| Instruction | Description |
|-------------|-------------|
| andn | AND NOT |
| orn | OR NOT |
| xnor | XOR NOT |
| clz | Count leading zeros |
| clzw | Count leading zeros word |
| ctz | Count trailing zeros |
| ctzw | Count trailing zeros word |
| cpop | Count population |
| cpopw | Count population word |
| max | Maximum (signed) |
| maxu | Maximum (unsigned) |
| min | Minimum (signed) |
| minu | Minimum (unsigned) |
| sext_b | Sign-extend byte |
| sext_h | Sign-extend halfword |
| orc_b | OR-combine byte |
| rev8 | Reverse bytes |

### Bit Manipulation Zbc (3 instructions)
**NONE tested.**

| Instruction | Description |
|-------------|-------------|
| clmul | Carry-less multiply |
| clmulh | Carry-less multiply high |
| clmulr | Carry-less multiply reverse |

### Bit Manipulation Zbs (8 instructions)
**NONE tested.**

| Instruction | Description |
|-------------|-------------|
| bclr | Bit clear |
| bclri | Bit clear immediate |
| bext | Bit extract |
| bexti | Bit extract immediate |
| binv | Bit invert |
| binvi | Bit invert immediate |
| bset | Bit set |
| bseti | Bit set immediate |

### Bit Manipulation Zbkb/Zbkx (8 instructions)
**NONE tested.**

| Instruction | Description |
|-------------|-------------|
| brev8 | Bit-reverse bytes |
| zip | Zip |
| unzip | Unzip |
| xperm4 | Crossbar permute nibble |
| xperm8 | Crossbar permute byte |
| pack | Pack |
| packh | Pack high |
| packw | Pack word |

### Bit Manipulation Rotation (4 instructions)
**NONE tested.**

| Instruction | Description |
|-------------|-------------|
| rol | Rotate left |
| rolw | Rotate left word |
| ror | Rotate right |
| rori | Rotate right immediate |
| roriw | Rotate right immediate word |
| rorw | Rotate right word |

### Cryptographic Extensions (31 instructions)
**NONE tested.**

| Instruction | Description |
|-------------|-------------|
| aes64es | AES encrypt final round |
| aes64esm | AES encrypt middle round |
| aes64ds | AES decrypt final round |
| aes64dsm | AES decrypt middle round |
| aes64im | AES inverse mix columns |
| aes64ks1i | AES key schedule 1 |
| aes64ks2 | AES key schedule 2 |
| aes32esi | AES encrypt sub-word |
| aes32esmi | AES encrypt sub-word middle |
| aes32dsi | AES decrypt sub-word |
| aes32dsmi | AES decrypt sub-word middle |
| sha256sum0 | SHA-256 Sigma 0 |
| sha256sum1 | SHA-256 Sigma 1 |
| sha256sig0 | SHA-256 sigma 0 |
| sha256sig1 | SHA-256 sigma 1 |
| sha512sum0 | SHA-512 Sigma 0 |
| sha512sum1 | SHA-512 Sigma 1 |
| sha512sig0 | SHA-512 sigma 0 |
| sha512sig1 | SHA-512 sigma 1 |
| sha512sum0r | SHA-512 Sigma 0 (RV32) |
| sha512sum1r | SHA-512 Sigma 1 (RV32) |
| sha512sig0l | SHA-512 sigma 0 low (RV32) |
| sha512sig0h | SHA-512 sigma 0 high (RV32) |
| sha512sig1l | SHA-512 sigma 1 low (RV32) |
| sha512sig1h | SHA-512 sigma 1 high (RV32) |
| sm3p0 | SM3 permutation 0 |
| sm3p1 | SM3 permutation 1 |
| sm4ed | SM4 encrypt/decrypt |
| sm4ks | SM4 key schedule |

### FP Double-Precision (68 instructions)
**NONE tested** (only single-precision FP is tested).

| Instruction | Description |
|-------------|-------------|
| fadd_d, fsub_d, fmul_d, fdiv_d | Basic arithmetic |
| fsqrt_d | Square root |
| fsgnj_d, fsgnjn_d, fsgnjx_d | Sign injection |
| fmin_d, fmax_d | Min/max |
| fminm_d, fmaxm_d | Min/max with NaN propagation |
| fmadd_d, fmsub_d, fnmadd_d, fnmsub_d | Fused multiply-add |
| feq_d, flt_d, fle_d | Comparisons |
| fleq_d, fltq | Quiet comparisons |
| fclass_d | Classify |
| fcvt_d_s, fcvt_d_w, fcvt_d_wu, fcvt_d_l, fcvt_d_lu | Conversions to D |
| fcvt_s_d, fcvt_w_d, fcvt_wu_d, fcvt_l_d, fcvt_lu_d | Conversions from D |
| fmv_d_x, fmv_x_d | Move |
| fmvh_x_d, fmvp_d_x | Move high/pair |
| fld, fsd | Load/store |
| fround_d, froundnx_d | Round |
| fcvtmod_w_d | FCVTMOD |

### FP Half-Precision (44 instructions)
**Only 3 tested by decode** (fadd_h, fclass_h, fcvt_h_s). Rest untested.

| Instruction | Description |
|-------------|-------------|
| fsub_h, fmul_h, fdiv_h | Basic arithmetic |
| fsqrt_h | Square root |
| fsgnj_h, fsgnjn_h, fsgnjx_h | Sign injection |
| fmin_h, fmax_h | Min/max |
| fminm_h, fmaxm_h | Min/max with NaN propagation |
| fmadd_h, fmsub_h, fnmadd_h, fnmsub_h | Fused multiply-add |
| feq_h, flt_h, fle_h | Comparisons |
| fleq_h, fltq_h | Quiet comparisons |
| fcvt_h_w, fcvt_h_wu, fcvt_h_l, fcvt_h_lu | Conversions to H |
| fcvt_s_h, fcvt_d_h | Conversions from H |
| fcvt_w_h, fcvt_wu_h, fcvt_l_h, fcvt_lu_h | Integer from H |
| fmv_h_x, fmv_x_h | Move |
| flh, fsh | Load/store |
| fli_h | Load immediate |
| fround_h, froundnx_h | Round |

### FP Additional (15 instructions)
| Instruction | Description |
|-------------|-------------|
| fli_s, fli_d | FP load immediate |
| fmaxm_s, fminm_s | Max/min with NaN propagation |
| fleq_s, fltq_s | Quiet comparisons |
| fround_s, froundnx_s | Round |
| fcvt_s_h, fcvt_h_d | More conversions |
| fcvt_l_s, fcvt_lu_s, fcvt_s_l, fcvt_s_lu | 64-bit int conversions |
| fcvt_s_wu | Unsigned word to float |

### M5Ops (1 instruction)
**Not tested.** M5Op is a no-op stub in the Python version.

### Vector Instructions (514 untested out of 529)
**Only 15 vector instructions are tested by execution.** 514 are untested.

#### Untested Vector Categories:
- **Vector load variants**: vle16, vle64, vle8ff, vle16ff, vle32ff, vle64ff, whole register loads (vl1re8 through vl8re64), indexed loads (vloxei*, vluxei*), stride loads (vlse*), mask loads (vlm_v)
- **Vector store variants**: vse16, vse64, whole register stores (vs1r through vs8r), indexed stores (vsoxei*, vsuxei*), stride stores (vsse*), mask stores (vsm_v)
- **Vector segment loads/stores**: All vlseg* and vsseg* (2-8 segments), strided segment loads (vlsseg*), indexed segment loads (vloxseg*, vluxseg*)
- **Vector arithmetic variants**: vadd.vx, vadd.vi, vsub.vx, vand.vx/vi, vor.vx/vi, vxor.vx/vi, vmul.vx, vmulh*, vdiv*, vrem*, vmin*, vmax*, vsll*, vsra*, vsrl*, vssrl*, vssra*, vnclip*, vnsra*, vnsrl*
- **Vector widening**: vwadd*.vx, vwadd*.wv, vwadd*.wx, vwsub*, vwmul*, vwmacc*
- **Vector FP variants**: vfadd.vf, vfsub.vf, vfdiv.vf, vfmul.vf, vfmin*, vfmax*, vfsgnj*, vfmacc*, vfmadd*, vfmsac*, vfmsub*, vfnmacc*, vfnmadd*, vfnmsac*, vfnmsub*, vfmerge*, vfmv*, vfclass*, vfrec7*, vfrsqrt7*
- **Vector FP widening/narrowing**: vfwadd*, vfwsub*, vfwmul*, vfwmacc*, vfncvt*, vfwcvt*
- **Vector reductions**: vredmax*, vredmin*, vwredsum*
- **Vector mask**: vmadc*, vmsbc*, vmseq.vx/vi, vmsne*, vmslt*.vx, vmsle*, vmsgt*, vmsgtu*, vmsbf*, vmsof*, vmsif*
- **Vector slide**: vslideup.vx, vslidedown.vx, vslide1up.vx, vslide1down.vx
- **Vector permutation**: vmv* (whole register, scalar), vmerge*, vcompress*, vrgather.vx
- **Vector crypto**: All vgaes*, vsha2*, vsm3*, vsm4*, vbclmul*, vrol*, vror*
- **Vector misc**: vsadd*, vssub*, vaadd*, vasub*, vsmul*, vnclip*, vwcvt*, vadc*, vsbc*

### Zcmp Additional (5 untested)
| Instruction | Description |
|-------------|-------------|
| cm_jt | Jump table |
| cm_jalt | Jump and link table |

### Zcmt (2 instructions)
**NONE tested.**
| Instruction | Description |
|-------------|-------------|
| cm_jt | Jump table |
| cm_jalt | Jump and link table |

### Conditional Zero (2 instructions)
**NONE tested.**
| Instruction | Description |
|-------------|-------------|
| czero_eqz | Conditional zero if equal zero |
| czero_nez | Conditional zero if not equal zero |

### Other HINT Instructions
| Instruction | Description |
|-------------|-------------|
| ori_hint | ori x0 encoding as HINT |

---

## Test Quality Assessment

### Decode Tests
- Test only that `decoder.decode_inst(encoding, rv_type)` returns an object with the correct `mnemonic`
- Do NOT verify the instruction class type or that the encoding is correct
- Some encodings may decode to wrong instructions without being caught

### Execution Tests
- Use a fresh `ExecContext` per test case
- Verify register/memory state after execution
- Do NOT test fault/exception behavior
- Do NOT test edge cases (overflow, underflow, NaN handling)
- Do NOT test RV32 mode (all execution tests use rv_type=1)

### Missing Test Categories
1. **No fault/exception tests** - illegal instructions, FP exceptions, access faults
2. **No RV32-specific tests** - word-width operations in 32-bit mode
3. **No privilege mode tests** - ecall, ebreak, mret, sret behavior
4. **No CSR tests** - csrrw, csrrs, etc.
5. **No atomic tests** - lr/sc reservation, amo operations
6. **No FP double-precision tests** - 68 instructions untested
7. **No FP half-precision execution tests** - 44 instructions untested
8. **No vector masked operation tests** - vm=0 variants
9. **No vector segment load/store tests**
10. **No vector narrowing/widening execution tests** (only 2 widening tested)

---

## Priorities for Adding Tests

### Critical (Core functionality)
1. **Multiply/Divide** (M extension) - 14 instructions, fundamental arithmetic
2. **Word-width instructions** (RV64I) - 8 instructions, essential for RV64
3. **Atomics** (A extension) - 18 instructions, required for threading
4. **CSR instructions** - 6 instructions, essential for system programming
5. **System instructions** (ecall, ebreak, fence, etc.) - 16 instructions

### High (Common usage)
6. **Compressed instructions** - 37 untested, most commonly used extension
7. **FP double-precision** - 68 instructions, widely used
8. **FP half-precision execution** - 44 instructions
9. **Bit manipulation** - 51 instructions, increasingly common
10. **Vector load/store variants** - 200+ untested

### Medium (Specialized)
11. **Vector arithmetic variants** - 300+ untested
12. **Vector FP operations** - 80+ untested
13. **Cryptographic extensions** - 31 instructions
14. **Hypervisor instructions** - 14 instructions
15. **Zcmp/Zcmt execution** - remaining instructions
