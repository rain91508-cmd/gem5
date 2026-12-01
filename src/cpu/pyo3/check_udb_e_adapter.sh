#!/usr/bin/env bash
# check_udb_e_adapter.sh
# ----------------------
# Post-generation assertions for the UDB-E view adapter
# (udb-e-view-adapter.patch, applied by build_riscv_arch_tests.sh).
#
# Temporary bridge for riscv-unified-db#2643: the pinned UDB has no E
# extension, so E configs are generated through an I view and the
# generated artifacts are translated back to E by string replacement.
# Those replacements are anchored on exact upstream spellings; if an
# upstream ACT/UDB bump changes a spelling, a replacement silently
# no-ops and the build would produce an I-flavored rv64e tree. These
# assertions make that failure loud instead.
#
# Usage: check_udb_e_adapter.sh <ACT_WORK>
#   <ACT_WORK> is the ACT4 work dir of an E-config build (the directory
#   holding env/ and elfs/). Exits non-zero on any failed assertion.
#
# RETIREMENT: delete this script together with udb-e-view-adapter.patch
# and its call sites in build_riscv_arch_tests.sh when an E-carrying
# UDB ships via an upstream ACT bump (riscv-unified-db#2643).
set -u

ACT_WORK="${1:-}"
[ -n "$ACT_WORK" ] || { echo "usage: $0 <ACT_WORK>" >&2; exit 2; }

fail() {
  printf '\033[1;31m[act-build]\033[0m %s\n' \
    "UDB-E view adapter assertion FAILED: $*" >&2
  printf '\033[1;31m[act-build]\033[0m %s\n' \
    "Suspect adapter drift: a back-translation anchor in udb-e-view-adapter.patch no longer matches upstream's generated spelling. Refresh the patch anchors, or retire the adapter if UDB now carries E (riscv-unified-db#2643)." >&2
  exit 1
}

ENV_DIR="$ACT_WORK/env"
EXT_FILE="$ENV_DIR/extensions.txt"

[ -f "$EXT_FILE" ] || fail "extensions.txt not found at $EXT_FILE"
grep -qx 'E' "$EXT_FILE" \
  || fail "$EXT_FILE has no line exactly 'E' (the E back-translation of the extension list did not take)"

for hdr in rvtest_config.h rvtest_config.svh; do
  f="$ENV_DIR/$hdr"
  [ -f "$f" ] || fail "generated DUT header not found at $f"
  # Anchored on the define keyword so ZIFENCEI_SUPPORTED etc. cannot
  # false-positive the I checks.
  grep -Eq 'define E_SUPPORTED([[:space:]]|$)' "$f" \
    || fail "$f lacks an E_SUPPORTED define (I->E header back-translation did not take)"
  grep -Eq 'define E2P0_SUPPORTED([[:space:]]|$)' "$f" \
    || fail "$f lacks an E2P0_SUPPORTED define (I2P1->E2P0 header back-translation did not take)"
  grep -Eq 'define I_SUPPORTED([[:space:]]|$)' "$f" \
    && fail "$f still carries an I_SUPPORTED define (stale I-flavored output)"
  grep -Eq 'define I2P1_SUPPORTED([[:space:]]|$)' "$f" \
    && fail "$f still carries an I2P1_SUPPORTED define (stale I-flavored output)"
done

printf '\033[1;34m[act-build]\033[0m %s\n' \
  "UDB-E view adapter assertions passed for $ACT_WORK"
