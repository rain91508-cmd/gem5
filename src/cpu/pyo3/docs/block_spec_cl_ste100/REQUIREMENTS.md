# Requirements — the LSQv2 STE100 implementation spec set

This document states what this set is and the rules every writer of it
follows. It is a program document, not a spec file. The method (how to
rewrite a file) is the `ste100` skill
(`~/workspace/custom-skills/ste100/SKILL.md`); this document is the
authority for what the set must be. If the two disagree, this document
governs and the skill is corrected.

## What this set is

A second set of the LSQv2 specification, written to guide implementation.
It is a derived view of the source set in `../block_spec_cl/`. The source
set and ADR 0043 are the authority: on any conflict, the source text
wins, and the twin is corrected. The set is living — when a ruling lands
in a source file, the corresponding twin is updated in the same landing,
with coverage-ledger entries. A source change with no twin update is an
incomplete landing.

## The four requirements (user, 2026-12-04)

1. The language is strictly ASD-STE100.
2. The files are in 1:1 mapping with the current spec.
3. The new spec directly specifies the functionality of the block. It
   contains no history and no legacy information that contributes
   nothing for an implementer, and no statement of what rule or ADR
   determined the specification.
4. The new spec contains all functional statements of the old spec, and
   is as concise as possible.

## Rulings that interpret the requirements (user, 2026-12-04 / 12-05)

- **Q1 (a) — STE binds prose.** Every ordinary sentence obeys
  ASD-STE100 (Issue 9). Notation is exempt and keeps its form: payload
  tuples, formulas, predicates, tables, identifiers, port names, test
  names. Coined terms are Technical Names / Technical Verbs, registered
  once in `PROJECT_DICTIONARY.md` with one meaning and one part of
  speech, then used exactly as registered in every file. Never coin a
  second term for a concept that has one.
- **Q2 (c) — no test sections in the twins.** Test obligations are not
  carried as spec text. Each source test row is mapped in
  `COVERAGE_LEDGER.md` (the test map) to the twin sections whose
  statements the test verifies.
- **Q3 (a) — the 1:1 is the file mapping** (corrected 2026-12-05: the
  1:1 binds files, not sentences). Each source file has exactly one
  twin, and every functional statement of the source file is covered by
  its twin. A statement is stated once, at its mechanism home; a source
  restatement of the same fact inside the same file is carried as a
  reference to the stating section, not as a second statement.
  Concision (requirement 4) is won by the strip, by STE, and by this
  within-file de-duplication. Statements never move between files: a
  fact whose home is another file is stated in that file's twin and
  reached by the short-name reference.
- **Q4 (a) — one coverage ledger.** Every source unit (numbered rule,
  bullet, paragraph, table row) has a ledger entry with a disposition:
  CARRIED (to a twin section), TEST-MAPPED, DROPPED-provenance, or
  DROPPED-rationale. No unit is dropped without an entry. A unit that
  cannot be classified is reported, never silently dropped.
- **Q5 (c) — the set has 16 spec files** (the list below). There is no
  twin for ADR 0043 and no twin for WriteBack.
- **Q6 (a) — pilot first.** MergeBuffer was the pilot (done 2026-12-04);
  its form is the precedent for the sweep of the other 15.

## The files

Spec files (identical names to the source set): LSQv2_Block,
LSQv2_LSQParentCL (Parent), LSQv2_LQSupport, LSQv2_LoadQueueReplay
(LRQ), LSQv2_LoadQueueRAR (RAR), LSQv2_LoadQueueRAW (RAW),
LSQv2_LoadUnit, LSQv2_MergeBuffer, LSQv2_PhysicalStoreQueue (PSQ),
LSQv2_StoreSetCL, LSQv2_StoreUnit, LSQv2_TestbenchInjection,
LSQv2_VectorLSQ, LSQv2_VirtualLoadQueue (VLQ),
LSQv2_VirtualStoreQueue (VSQ), DTLBProbeCL.

Program documents in this folder: this file, `PROJECT_DICTIONARY.md`,
`COVERAGE_LEDGER.md`. Program documents are not spec files and are not
written in STE.

## References (ruled (a), 2026-12-05)

- Form: document short name + chapter + section + identifier —
  `LRQ §3.2 generation_alloc`, `Block §2.3`, `Parent §3.6 rule 0`. A
  reference to the same document is a bare `§3.2`. The identifier is
  spelled as the target document spells it. The identifier is
  required when the target is a mechanism, a port, or a row: the
  number locates the target and the name verifies it (ruled
  2026-12-06). A structural section (for example §0 or §2) takes a
  number-only reference.
- Short names: Block, Parent, LQSupport, LRQ, RAR, RAW, LoadUnit,
  MergeBuffer, PSQ, StoreSetCL, StoreUnit, TestbenchInjection,
  VectorLSQ, VLQ, VSQ, DTLBProbeCL. Documents outside the 16 that have
  no twin (Commit, IQ, ROB, MMU, ReadOperand, WriteBack) use the same
  short-name form.
- **Numbering is preserved.** A twin keeps its source's chapter and
  section numbers for every carried section. A dropped section leaves a
  gap. Never renumber a twin. A removed section's number is retired
  and is never reused. A new section takes a fresh number or a
  lettered insertion (the §3.2a form), never a retired number (ruled
  2026-12-06).
- **Removal tombstone.** A landing that removes a section records the
  removal in the coverage ledger: the number, what the section held,
  and where the content went. No tombstone text stands in a twin
  (ruled 2026-12-06).
- **The final set never references the source set.** No source file
  names, no markdown links to spec files, no "the source spec" phrasing
  in a twin. While a referenced document has no twin yet, its short-name
  reference resolves against the source set (the numbers are the same);
  that is a resolution rule for the reader, not a form in the text.
- **Landing scan.** When a twin lands, scan every existing twin for
  references to the new twin's document. Each reference must resolve to
  a real section, and identifier where named, in the new twin. Fix
  failures in the referencing twin and note the fix in the ledger. A
  landing that removes or moves a section scans twice: before the
  change, to find every reference that points at the section, and
  after, to confirm that every reference still resolves (ruled
  2026-12-06).
- **Wiring-row mentions.** A mention that points at a wiring row's
  definition takes the anchored form (`Parent §1.2b W2a`). A passing
  mention that names an edge with its owner in words ("the parent W5
  row", "the W46 fault_state_free edge") may use the bare identifier.

## What never appears in a twin

- Ruling provenance: ruling ids, "(RULED …)" tags, dates, option
  letters, "as amended by", ADR citations as authority, grill and
  review references.
- History: carried-ADR banners, delta registers, change logs,
  superseded or struck forms, "formerly / previously" narratives.
- Rationale: why a mechanism was chosen, what was rejected, cost
  arguments, proof sketches. A bound is functional and is carried; the
  derivation that justifies it is rationale.
- External implementations: another implementation's name (for
  example XS) and identity or equivalence claims about it (ruled
  2026-12-06). The functionality such a claim pointed at is stated
  in the set's own terms, so the removal loses no function.
- Meta-commentary about the spec set (gate names, census counts,
  landing records).

What is not stripped: prohibitions are functional and stay. A condition
or an exception stays attached to its statement. A fact sourced from an
external architecture stays as a statement of the fact, without the
citation wrapper.

## The writer's checklist (per file)

1. Enumerate the source file's units, section by section, and classify
   each: FUNCTION, NOTATION, TEST, PROVENANCE, RATIONALE. Split a mixed
   unit at the class boundary.
2. Draft the twin in the source's section structure and numbering.
   Open it with the requirements declaration (the pilot's first
   paragraph is the form).
3. Write the prose in STE: descriptive sentences of at most 25 words,
   one idea per sentence, active voice, simple tenses, no semicolons,
   no contractions, no omitted words. The sentence discipline governs
   table-cell prose as it governs body prose (ruled 2026-12-06). Keep each condition and exception
   attached to its statement; a quantifier keeps its original scope.
4. Carry notation character-for-character. Tables keep their rows and
   their order; only prose cells are rewritten.
5. Register new coined terms in the dictionary. Write the ledger
   entries, including the test map for the source's test rows.
6. Run the landing scan for this document (above).
7. Self-check mechanically: sentence-length scan, and a banned-token
   scan (`RULED`, `ADR §`, dates, ruling tags, source file names,
   markdown links). Report unit counts by disposition, new dictionary
   terms, and every judgment call.

## Status

Baseline source: the source set at commit e39528ed87. Pilot
(MergeBuffer) done 2026-12-04, references conformed 2026-12-05. Batch 1
(Block, Parent) landed 2026-12-05. Batch 2 (LoadUnit, StoreUnit,
VectorLSQ) landed 2026-12-05. Batch 3 (LRQ, VLQ, VSQ, PSQ) landed
2026-12-05. Batch 4 (RAW, RAR, LQSupport, StoreSetCL) landed
2026-12-05: dictionary at 140 terms, ledger covers 14 files. Batch 5
(TestbenchInjection, DTLBProbeCL) in flight — the last two files.
COMPLETE 2026-12-05: all 16 twins landed (3,091 source units, zero
unclassified), the dictionary holds 151 terms, the ledger covers all
16 files, and the full-set final audit passed — 5,502 cross-references
checked, the seven dangling pointers to dropped sections fixed, no
ruling tags, ADR cites, or file links in any twin. From here the set
lives under the Q4 rule: a source landing updates its twin in the same
step.
FIX BATCH 2026-12-05: the Gemini audit validation's fix batch landed
in the twins (content restorations in LRQ and Block, clause
restorations in MergeBuffer, reference and strip corrections across
15 files; ledger corrections appended to the ledger).
RE-AUDIT FIX BATCH 2026-12-05: a full re-audit of the set (every
de-dup merge verified against its home, zero losses; 5,543 references,
zero real dangles) found two fabrication-class defects the first audit
did not reach — invented responder payload tuples in
TestbenchInjection §4 #6(i) and invented fields on LRQ's `tlbi_inv` —
plus a small residue list (F1–F16 in the re-audit record). All landed
in the twins the same day; the ledger entry for TestbenchInjection
§4 #6(i) is corrected in place.
DE-DUP PASS 2026-12-05: the within-file de-duplication under the
corrected Q3 landed — about 177 restatements converted to references
to their mechanism homes, plus about 55 §0 bullets compressed where
fully homed (partial bullets keep their own content; bullets with no
in-file home stand as statements). Ledger entries appended.

REVIEW AND CHANGE DISCIPLINE (ruled 2026-12-06): reviews of the
spec are carried on this rewritten set. Rationale and history are
recorded in the original set, not here. A change to this set
conforms with these requirements. The VSQ §0 decision-label strip
and the RAW/RAR heading-semicolon removal stand as landed.
2ND-ROUND FIX BATCH AND REPAIR 2026-12-06: a second Gemini audit
(baseline 816795bd9d; graded A- on validation) found deeper
fabrication classes in LRQ, PSQ, StoreUnit, StoreSetCL, and
TestbenchInjection §4. Fix commits 16fcc11c96, 0b6bb96028, and
a191e65442 resolved them and were audited the same day (record in
docs/reviews). The audit's repair list then landed: Block §0 I19's
matched-or-dropped form restored, ten MergeBuffer statements
restored, ledger dispositions corrected (I7, §3.7), Block §3.5(a)
comment semicolons removed, and the named over-length prose
sentences split.
