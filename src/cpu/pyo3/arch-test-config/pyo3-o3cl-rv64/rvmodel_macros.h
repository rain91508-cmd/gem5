/* rvmodel_macros.h for the pyo3 O3CoreCL bare-metal testbench.
 *
 * Termination: the TB exits on a magic store to the `tohost` symbol
 * (auto-detected from the ELF symbol table; exit_code == 1 => PASS,
 * anything else => FAIL), so RVMODEL_HALT_PASS writes 1 and
 * RVMODEL_HALT_FAIL writes 3 -- exactly the Sail/HTIF convention the
 * upstream sail-RVI20U64 config uses.
 *
 * Console: RVMODEL_IO_WRITE_STR appends to a fixed RAM buffer instead of
 * touching tohost, so the summary line can never collide with the
 * magic-store exit detector (tohost is watched for exit_code captures).
 * The TB prints the buffer contents on halt: "\nRVCP-SUMMARY: TEST
 * PASSED/FAILED - Test File ..." is preserved for the harness log.
 * The buffer is a fixed 4 KiB region at 0x807FF000 (inside RAM, above the
 * linker-script _end budget; fresh TB instance per test process).
 *
 * NOTE: `la <reg>, <numeric-constant>` does NOT assemble ("offset too
 * large" -- GNU as treats a bare constant in la as PC-relative with no
 * anchor). Use `li` for constant addresses, exactly like the upstream
 * configs do for their MMIO addresses (.EQU + li).
 *
 * Derived from config/sail/sail-RVI20U64/rvmodel_macros.h (upstream). */

#ifndef _RVMODEL_MACROS_H
#define _RVMODEL_MACROS_H

#define RVMODEL_DATA_SECTION \
        .pushsection .tohost,"aw",@progbits;                \
        .balign 8; .global tohost; tohost: .dword 0;         \
        .balign 8; .global fromhost; fromhost: .dword 0;     \
        .popsection

##### STARTUP #####

# Perform boot operations. Can be empty.
#define RVMODEL_BOOT

##### TERMINATION #####

// The pyo3 bare-metal TB terminates on a magic store to `tohost`;
// exit_code 1 = pass, anything else = fail (HTIF convention).
#define RVMODEL_HALT_PASS  \
  li x1, 1                ;\
  li t0, 0                ;\
  la t0, tohost           ;\
  write_tohost_pass:      ;\
    sw x1, 0(t0)          ;\
    sw x0, 4(t0)          ;\
  self_loop_pass:         ;\
    j self_loop_pass      ;\

#define RVMODEL_HALT_FAIL \
  li x1, 3                ;\
  li t0, 0                ;\
  la t0, tohost           ;\
  write_tohost_fail:      ;\
    sw x1, 0(t0)          ;\
    sw x0, 4(t0)          ;\
  self_loop_fail:         ;\
    j self_loop_fail      ;\

##### IO #####

// RAM console: append bytes to a fixed buffer at CONSOLE_BUF, then NUL.
// No UART, no HTIF console device -- the TB dumps this buffer on halt.
// _R1 = char, _R2 = buffer base/cursor, _R3 = bound scratch. The buffer
// starts NUL-terminated (RVMODEL_IO_INIT) and every append re-scans to the
// terminating NUL, bounded by CONSOLE_MAX bytes, then overwrites the NUL
// and re-terminates.
#define CONSOLE_BUF  0x807FF000
#define CONSOLE_MAX  4096

#define RVMODEL_IO_INIT(_R1, _R2, _R3) \
  li _R1, CONSOLE_BUF                  ;\
  sb zero, 0(_R1)                      ;\

#define RVMODEL_IO_WRITE_STR(_R1, _R2, _R3, _STR_PTR)               \
1:                           ;                       \
  lbu _R1, 0(_STR_PTR)        ;/* Load byte */        \
  beqz _R1, 3f                ;/* Exit if null */     \
2: /* console_putc */        ;                      \
  li _R2, CONSOLE_BUF         ;/* buffer base */      \
  li _R3, CONSOLE_MAX         ;/* remaining budget */ \
4: /* scan to NUL */         ;                      \
  lbu _R2, 0(_R2)             ;/* read cursor byte into _R2 */ \
  beqz _R2, 5f                ;/* NUL found: _R2 IS the slot */ \
  addi _R2, _R2, 1            ;/* advance cursor */   \
  addi _R3, _R3, -1           ;/* decrement budget */ \
  bnez _R3, 4b                ;/* budget left: keep scanning */ \
  j 1b                        ;/* buffer full: drop this char */ \
5: /* _R2 = append slot */    ;                      \
  sb _R1, 0(_R2)              ;/* write the char */   \
  addi _R2, _R2, 1            ;/* next slot */        \
  sb zero, 0(_R2)             ;/* re-terminate */     \
  addi _STR_PTR, _STR_PTR, 1  ;/* Next char */        \
  j 1b                        ;/* Loop */             \
3:

#endif // _RVMODEL_MACROS_H
