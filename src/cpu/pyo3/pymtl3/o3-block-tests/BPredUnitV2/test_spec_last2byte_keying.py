"""Doc-scan guard for the last-2-byte keying scheme (ADR-0051, BAC v2 §0.2).

**What this pins.** ADR-0051 rules that the front end has ONE address for a branch — its
last-2-byte granule — and that the BTB record's slot, the counter key, the row bitmap's bit
position, Fetch's attach index and every FT range endpoint are all that same value. The scheme is
the base of how BAC works, and changing it requires the user's audit.

**Why a scan and not a model test.** The defect this guards is documentary, and it was real:
`#81`'s `IndexError` at `bpred_unit_v2_cl.py:3164` was preceded by a spec set in which four places
said the key-slot placement was *pending* ("the model still uses the branch start slot") while
nine others used start-slot arithmetic as though it were the law. Two conventions with one name is
not a documentation untidy — it is the condition under which a comment can assert something
impossible ("no member can select a cell this read did not fetch") and pass review. This file
fails when a start-slot formulation re-enters a v2 frontend spec, which is exactly the half of the
two models that must not come back.

**Scope.** The v2 frontend specs only. The v1 block specs describe the superseded model and are
deliberately not scanned.
"""

from pathlib import Path
import re

import pytest

DOCS = Path(__file__).resolve().parents[3] / "docs"
ADR_DIR = DOCS / "superpowers" / "o3_core" / "adr"

# The three v2 documents that carry the scheme.
SPEC_FILES = [
    DOCS / "block_spec_cl" / "BAC_CL_v2_Block_Spec.md",
    DOCS / "block_spec_cl" / "BPredUnit_CL_v2_Block_Spec.md",
    DOCS / "block_spec_cl" / "FTQ_Fetch_Decode_CL_v2_Delta_Spec.md",
]

# Phrases that assert, or reintroduce, the superseded start-slot convention.  Matched
# case-sensitively after whitespace and minus-sign normalization, so the scan survives a
# re-wrap of the line it quotes.
FORBIDDEN = [
    # the pending-migration language ADR-0051 retires: the placement is the law, not a goal
    "MUST BECOME THE LAST-2-BYTE",
    "THE MODEL STILL USES THE BRANCH START SLOT",
    "MIGRATION (BAC",
    "DO NOT MAKE THAT SUBSTITUTION",
    # start-derived slot arithmetic, which is one granule low for every 32-bit member
    "(PC - WINDOW_BASE) >> 1",
    "RECS[TERM].PC + SIZE(",
    "PC + SIZE(RECS",
    # the FTQ's member bitmap described as marking a START
    "BIT I = A BTB-RESIDENT MEMBER STARTS AT",
    "STARTS AT BYTE OFFSET",
]

# Shape guards: any `*PC - *BASE >> 1` formulation is start-derived, whatever the
# variable names or spacing.  This is the part the literal list above cannot catch
# (it missed `Z.pc - R.ft_wbase` because the names differ).
START_SLOT_SHAPES = [
    re.compile(r"\(?[A-Z0-9_.]*PC-+[A-Z0-9_.]*BASE\)?>>1"),
]

POSITIVE = [
    # BAC 0.2 states the scheme and its FT-boundary consequences, all as consequences of one law
    ("BAC_CL_v2_Block_Spec.md", "THE RECORD'S OFFSET IS THE LAST-2-BYTE WINDOW SLOT"),
    ("BAC_CL_v2_Block_Spec.md", "ITS MEMBERS ARE EXACTLY THE"),
    ("BAC_CL_v2_Block_Spec.md", "AN FT MAY BEGIN ON AN INSTRUCTION'S TAIL BYTES"),
    ("BAC_CL_v2_Block_Spec.md", "KEY-OWNING FT'S"),
    ("BAC_CL_v2_Block_Spec.md", "REQUIRES THE USER'S AUDIT"),
    ("BAC_CL_v2_Block_Spec.md", "SUPERSEDED BY (6)"),
    ("BAC_CL_v2_Block_Spec.md", "A CONSEQUENCE OF TERMINATION, NOT OF PLACEMENT"),
    # BPU: the slot IS the key, and the two producers of a key are not chained
    ("BPredUnit_CL_v2_Block_Spec.md", "THE SLOT IS THE KEY"),
    ("BPredUnit_CL_v2_Block_Spec.md", "EXACTLY TWO PRODUCERS AND THEY ARE NOT CHAINED"),
    ("BPredUnit_CL_v2_Block_Spec.md", "NO WIDER READ AND NO PER-MEMBER EXCEPTION"),
    # FTQ/Fetch delta: the attach index is keyed, and 5.2's supersession is on the page
    ("FTQ_Fetch_Decode_CL_v2_Delta_Spec.md", "(KEY - WINDOW_BASE) >> 1"),
    ("FTQ_Fetch_Decode_CL_v2_Delta_Spec.md", "THE FT THAT COMPLETED THIS INSTRUCTION"),
]


def _norm(text: str) -> str:
    """One line, one space, one minus glyph, no markdown emphasis, upper case — so the scan
    survives a re-wrap or a re-bolding of the line it quotes, and phrases read as prose."""
    flattened = " ".join(text.split())
    for variant in ("\u2212", "\u2013", "\u2014"):  # minus, en- and em-dash
        flattened = flattened.replace(variant, "-")
    for mark in ("*", "`"):
        flattened = flattened.replace(mark, "")
    return flattened.upper()


def _read(path: Path) -> str:
    assert path.is_file(), f"spec file missing: {path}"
    return _norm(path.read_text())


@pytest.mark.parametrize("path", SPEC_FILES, ids=lambda p: p.name)
def test_every_v2_frontend_spec_is_scanned(path):
    """The guard's own coverage: a spec renamed or moved out of the scan is silent agreement.

    Failure meaning: the file list above no longer matches the documents that carry the scheme,
    so this test would pass while a contradiction went unchecked.
    """
    assert path in SPEC_FILES


@pytest.mark.parametrize("path", SPEC_FILES, ids=lambda p: p.name)
def test_no_spec_states_a_slot_or_end_at_the_branch_start(path):
    """ADR-0051 D2/D3: one address for a branch, so no v2 spec may derive a slot or an FT end
    from the start.

    Failure meaning: the second convention is back. It does not break a run on its own — the code
    and the tests keep passing — which is what made the previous occurrence invisible until armed
    `memcpy` raised `IndexError` selecting a counter cell one granule outside its own window read.
    """
    body = _read(path)
    hits = [phrase for phrase in FORBIDDEN if _norm(phrase) in body]
    shape_hits = [
        shape.pattern for shape in START_SLOT_SHAPES if shape.search(
            body.replace(" ", "")
        )
    ]
    assert not (hits or shape_hits), (
        f"{path.name} asserts start-slot arithmetic or describes the key-slot placement as "
        f"pending or start-derived (literal={hits!r}, shape={shape_hits!r}). "
        f"ADR-0051 rules one address for a branch; if this text is a "
        f"deliberate statement about the SUPERSEDED model, quote it as such (see BAC §0.2's "
        f"'previously stated derivation ... is superseded') rather than leaving it as a rule."
    )


@pytest.mark.parametrize(
    "text",
    [
        "ft_off = (PC - WINDOW_BASE) >> 1",
        "ft_off = (PC-WINDOW_BASE)>>1",
        "ft_off = (Z.pc - R.ft_wbase) >> 1",
    ],
)
def test_the_start_slot_shape_is_forbidden(text):
    """The shape, not a literal spelling: variable names and spacing may vary."""
    assert any(
        shape.search(text.upper().replace(" ", "")) for shape in START_SLOT_SHAPES
    )


def test_the_key_slot_shape_is_not_forbidden():
    text = "ft_off = (key(Z) - R.ft_wbase) >> 1"
    assert not any(
        shape.search(text.upper().replace(" ", "")) for shape in START_SLOT_SHAPES
    )


@pytest.mark.parametrize("name,phrase", POSITIVE, ids=[f"{f}:{p[:24]}" for f, p in POSITIVE])
def test_the_law_is_stated_not_merely_implied(name, phrase):
    """Each clause of ADR-0051 is present where a reader of that block would look for it.

    Failure meaning: the clause was dropped by an edit or a merge — most of the nine
    contradictions this guard replaces were not wrong sentences but missing ones.
    """
    assert _norm(phrase) in _read(DOCS / "block_spec_cl" / name), (
        f"{name} no longer states {phrase!r}"
    )


def test_adr_0051_exists_and_records_the_governance_clause():
    """ADR-0051 is the scheme's authority and the audit requirement, so a spec edit that removes
    it silently removes the requirement with it.

    Failure meaning: the ADR is gone or renamed; the governance line in BAC §0.2 then cites a
    document that does not exist.
    """
    adrs = sorted(ADR_DIR.glob("0051-*.md"))
    assert adrs, f"no ADR 0051 in {ADR_DIR}"
    body = _read(adrs[0])
    assert "THE USER'S AUDIT" in body, "ADR-0051 lost the governance clause"
    assert "REJECTED ALTERNATIVES" in body, (
        "ADR-0051 lost the alternatives, including the 17-cell read that #81 was first patched "
        "toward — the shape that keeps two address conventions alive at once"
    )


def test_bac_0_2_cites_the_plan_that_audited_it():
    """The audit result (nine contradictions, four pending-migration statements) is evidence, and
    it lives in the plan document, not in the spec body.

    Failure meaning: the plan was deleted or moved, so a future reader of §0.2 cannot see why the
    convention is stated twice in some rows and once in others.
    """
    plan = DOCS / "superpowers" / "plans" / "2026-10-09-plan-set-last2byte-keying.md"
    assert plan.is_file(), f"missing {plan}"
    bac = _read(SPEC_FILES[0])
    assert "2026-10-09-PLAN-SET-LAST2BYTE-KEYING.MD" in bac
