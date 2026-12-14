#!/usr/bin/env python3
"""csr_decode_guard.py - the CSR Form B decode-coverage guard
(dict elimination F1 / Route D; csr_formb_fieldcensus.md section 7).

The census's standing risk: CSRFileCL's storage decode
(csr_file_cl.csr_state_read / csr_state_write / csr_slot_index)
is a hand-written switch over the CSR numbers in pyisa's
_CSR_INFO table (166 entries).  A future table entry with no
field/arm would silently read 0 / drop writes instead of
failing.  This guard ties the decode to the table mechanically:

1. Every _CSR_INFO entry is accounted for in exactly one
   class: storage-backed (has a CSRState slot), FP view
   (0x001/0x002), fold view (0x100/0x104/0x144), trigger
   module (0x7A0-0x7A4, separate state), computed/rebase
   counter (0xC00/0xC01/0xC02 composed; 0xB00/0xB02 rebase),
   or read-0 (the 62 with no storage and no view).
2. Every storage slot round-trips: write a distinctive value
   through csr_state_write on a fresh CSRState, read it back
   through csr_state_read, see it in csr_state_lookup (present)
   and csr_state_to_dict (exact singleton), and confirm the
   three decode functions agree on the slot index.
3. Every storage key not in _CSR_INFO is one of the five
   synthetic MISCREG keys {MISCREG_PRV_KEY, 2, 4, 5, 16}.
4. Sample unimplemented numbers (Smrnmi 0x744-0x746, tcontrol
   0x7A5, mseccfg 0x747, 0x3A4, 0x000, 0xFFF) have no slot:
   read 0, write dropped, lookup absent.
5. The census counts hold: _CSR_INFO 166 (96 writable /
   70 read-only), 94 storage slots, 51 CSRState value fields.

Usage: csr_decode_guard.py
Exit status 0 = all assertions hold.
"""
import dataclasses
import os
import sys

GUARD_DIR = os.path.dirname(os.path.abspath(__file__))
PYO3_DIR = os.path.normpath(os.path.join(GUARD_DIR, "..", ".."))
GEM5_DIR = os.path.normpath(os.path.join(PYO3_DIR, "..", "..", ".."))
sys.path.insert(0, os.path.join(PYO3_DIR, "pymtl3"))
sys.path.insert(0, os.path.join(GEM5_DIR, "pymtl3_submodule"))

from o3.csr_file_cl import (  # noqa: E402
    CSR_STORAGE_KEYS,
    CSRState,
    MISCREG_PRV_KEY,
    csr_slot_index,
    csr_state_lookup,
    csr_state_read,
    csr_state_to_dict,
    csr_state_write,
)
from pyisa.riscv.riscv_isa import RiscvISA  # noqa: E402

FAIL = []


def fail(msg):
    FAIL.append(msg)
    print("FAIL:", msg)


# The named non-storage classes (assertion 1).  Every _CSR_INFO
# entry not storage-backed must appear in exactly one of these.
FP_VIEWS = {0x001}  # fflags: view of the 0x003 composite
FOLD_VIEWS = {0x100, 0x104, 0x144}  # sstatus/sie/sip: folded views
# Namespace collision (the MISCREG_PRV_KEY relocation story):
# 0x002 is BOTH the frm FP view in _CSR_INFO (its accesses fold to
# the 0x003 composite before storage) AND the synthetic
# MISCREG_STATUS storage key (seed-only; the raw-storage compare
# carries it).  It is accounted in both classes, deliberately.
COLLISION_KEYS = {0x002}
TRIGGER_MODULE = {0x7A0, 0x7A1, 0x7A2, 0x7A3, 0x7A4}  # separate state
COMPUTED_COUNTERS = {0xC00, 0xC01, 0xC02}  # composed in _read_method
REBASE_COUNTERS = {0xB00, 0xB02}  # writes rebase, never stored
READ_ZERO = (
    set(range(0xC03, 0xC20))  # hpmcounter3-31
    | set(range(0xC23, 0xC40))  # counter high halves
    | {0xF11, 0xF13, 0xF14, 0xF15}  # ID registers (marchid is stored)
)
NON_STORAGE = (
    FP_VIEWS | FOLD_VIEWS | TRIGGER_MODULE | COMPUTED_COUNTERS
    | REBASE_COUNTERS | READ_ZERO
)
SYNTHETIC_KEYS = {MISCREG_PRV_KEY, 2, 4, 5, 16}
UNIMPLEMENTED_SAMPLES = (0x744, 0x745, 0x746, 0x7A5, 0x747,
                         0x3A4, 0x000, 0xFFF)


def main():
    info = RiscvISA._CSR_INFO

    # ---- assertion 5: census counts ----
    writable = sum(1 for v in info.values() if not v[1])
    if len(info) != 166:
        fail(f"_CSR_INFO has {len(info)} entries, census says 166")
    if writable != 96 or len(info) - writable != 70:
        fail(f"_CSR_INFO writable/read-only = {writable}/"
             f"{len(info) - writable}, census says 96/70")
    if len(CSR_STORAGE_KEYS) != 94:
        fail(f"CSR_STORAGE_KEYS has {len(CSR_STORAGE_KEYS)} keys, "
             f"census says 94")
    value_fields = [
        f.name for f in dataclasses.fields(CSRState)
        if f.name not in ("present_lo", "present_hi")
    ]
    if len(value_fields) != 51:
        fail(f"CSRState has {len(value_fields)} value fields, "
             f"census says 51")
    if len(READ_ZERO) != 62:
        fail(f"READ_ZERO class has {len(READ_ZERO)} entries, "
             f"census says 62")

    # ---- assertion 1: every table entry accounted for ----
    storage_keys = set(CSR_STORAGE_KEYS)
    for num in info:
        in_storage = num in storage_keys
        in_named = num in NON_STORAGE
        if in_storage and in_named and num not in COLLISION_KEYS:
            fail(f"CSR {num:#x}: in both the storage decode and a "
                 f"named non-storage class")
        if not in_storage and not in_named:
            fail(f"CSR {num:#x}: in _CSR_INFO but has neither a "
                 f"storage slot nor a named non-storage class - "
                 f"the decode does not cover it")
    if COLLISION_KEYS - storage_keys:
        fail("collision keys must keep their storage slot (the "
             "synthetic MISCREG key is seed-carried in raw storage)")

    # ---- assertion 3: storage keys beyond the table ----
    for key in storage_keys:
        if key not in info and key not in SYNTHETIC_KEYS:
            fail(f"storage key {key:#x} is neither a _CSR_INFO "
                 f"entry nor a named synthetic MISCREG key")

    # ---- assertion 2: every slot round-trips ----
    for slot, key in enumerate(CSR_STORAGE_KEYS):
        if csr_slot_index(key) != slot:
            fail(f"csr_slot_index({key:#x}) = "
                 f"{csr_slot_index(key)}, table position is {slot}")
            continue
        st = CSRState()
        val = (0x5A5A5A5A5A5A5A5A ^ (key * 0x101)) & \
            0xFFFFFFFFFFFFFFFF
        csr_state_write(st, key, val)
        if csr_state_read(st, key) != val:
            fail(f"slot {key:#x}: read {csr_state_read(st, key):#x} "
                 f"after writing {val:#x}")
        present, got = csr_state_lookup(st, key)
        if not present or got != val:
            fail(f"slot {key:#x}: lookup = ({present}, {got:#x}), "
                 f"want (True, {val:#x})")
        if csr_state_to_dict(st) != {key: val}:
            fail(f"slot {key:#x}: to_dict = "
                 f"{csr_state_to_dict(st)}, want {{{key:#x}: "
                 f"{val:#x}}}")
        # A never-written neighbour stays absent.
        other = CSR_STORAGE_KEYS[(slot + 1) % len(CSR_STORAGE_KEYS)]
        if csr_state_lookup(st, other)[0]:
            fail(f"slot {key:#x}: write leaked presence to "
                 f"{other:#x}")

    # ---- named non-storage classes behave at the storage layer ----
    for num in sorted(NON_STORAGE - COLLISION_KEYS):
        st = CSRState()
        if csr_slot_index(num) != -1:
            fail(f"non-storage CSR {num:#x} has slot "
                 f"{csr_slot_index(num)}")
        if csr_state_read(st, num) != 0:
            fail(f"non-storage CSR {num:#x} reads "
                 f"{csr_state_read(st, num):#x} from storage, want 0")
        csr_state_write(st, num, 0xDEADBEEF)
        if csr_state_to_dict(st) != {}:
            fail(f"non-storage CSR {num:#x}: write landed in "
                 f"storage {csr_state_to_dict(st)}")

    # ---- assertion 4: unimplemented samples ----
    for num in UNIMPLEMENTED_SAMPLES:
        if num in info:
            fail(f"sample {num:#x} is in _CSR_INFO - not an "
                 f"unimplemented sample anymore")
        st = CSRState()
        if csr_slot_index(num) != -1 or csr_state_read(st, num) != 0:
            fail(f"unimplemented {num:#x} has storage presence")
        csr_state_write(st, num, 0xDEADBEEF)
        if csr_state_to_dict(st) != {} \
                or csr_state_lookup(st, num) != (False, 0):
            fail(f"unimplemented {num:#x}: write was absorbed")

    print(f"csr_decode_guard: {len(info)} _CSR_INFO entries, "
          f"{len(CSR_STORAGE_KEYS)} storage slots, "
          f"{len(FAIL)} failure(s)")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
