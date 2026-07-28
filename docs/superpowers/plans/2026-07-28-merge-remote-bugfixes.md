# Merge Remote Bugfixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fast-forward merge 14 commits from `mygithub/pycpu` (other agent's bug fixes) into local `pycpu` branch, then verify no regressions.

**Architecture:** The local HEAD (`8d610bac90`) is a direct ancestor of the remote (`cc8b9f730c`). This is a clean fast-forward with no conflicts. After merge, run block tests, PendingVarCheckPass, and ISA smoke tests to verify.

**Tech Stack:** Git, PyMTL3, pytest, riscv-tests

---

### Task 1: Pre-merge verification

**Files:** None (read-only checks)

- [ ] **Step 1: Confirm fast-forward is still valid**

Run: `git merge-base --is-ancestor pycpu mygithub/pycpu && echo "FF OK" || echo "NOT FF"`
Expected: `FF OK`

- [ ] **Step 2: Confirm no modified tracked files**

Run: `git diff --name-only`
Expected: empty output (only untracked files + submodule untracked content allowed)

- [ ] **Step 3: Confirm no file conflicts with remote's new files**

Run: `comm -12 <(git diff --name-only 8d610bac90 mygithub/pycpu | sort) <(git ls-files --others --exclude-standard | sort)`
Expected: empty output

### Task 2: Fast-forward merge

**Files:** None (git operation)

- [ ] **Step 1: Execute fast-forward merge**

Run: `git merge --ff-only mygithub/pycpu`
Expected: `Updating 8d610bac90..cc8b9f730c` with `Fast-forward` and the file list

- [ ] **Step 2: Verify HEAD moved to remote**

Run: `git log --oneline -1`
Expected: `cc8b9f730c bump pymtl3_submodule: PendingVarCheckPass bidirectional/alias-write/transitive-closure enhancements`

- [ ] **Step 3: Verify pymtl3 submodule is at expected commit**

Run: `git submodule status pymtl3_submodule`
Expected: `8a5128e0...` (matching what remote expects)

### Task 3: Block-level test verification

**Files:**
- Test: `src/cpu/pyo3/pymtl3/o3-block-tests/FUPool/`
- Test: `src/cpu/pyo3/pymtl3/o3-block-tests/IEW/`
- Test: `src/cpu/pyo3/pymtl3/o3-block-tests/LSQParent/`

- [ ] **Step 1: Run FUPool block tests**

Run: `python -m pytest src/cpu/pyo3/pymtl3/o3-block-tests/FUPool/ -x -q 2>&1 | tail -5`
Expected: `51 passed`

- [ ] **Step 2: Run IEW block tests**

Run: `python -m pytest src/cpu/pyo3/pymtl3/o3-block-tests/IEW/ -x -q 2>&1 | tail -5`
Expected: `111 passed`

- [ ] **Step 3: Run LSQParent block tests**

Run: `python -m pytest src/cpu/pyo3/pymtl3/o3-block-tests/LSQParent/ -x -q 2>&1 | tail -5`
Expected: `265 passed`

### Task 4: PendingVarCheckPass verification

**Files:**
- Test: `run_pending_var_check.py`

- [ ] **Step 1: Run PendingVarCheckPass on the O3 model**

Run: `python run_pending_var_check.py 2>&1 | tail -20`
Expected: 6 remaining violations (all intentional direct-write patterns per status.md)

### Task 5: ISA smoke test (bge)

**Files:**
- Test: `run_bge_quick.py`

- [ ] **Step 1: Run bge quick test**

Run: `PYTHONHASHSEED=0 PYMTL3_SEED=0 python run_bge_quick.py 2>&1 | tail -10`
Expected: exit_code=1 (PASS per status.md). If TIMEOUT, note as pre-existing.

### Task 6: Post-merge status update

**Files:**
- Modify: `src/cpu/pyo3/docs/status.md`

- [ ] **Step 1: Update status.md with merge completion note**

Add a session log entry documenting the fast-forward merge and verification results.

- [ ] **Step 2: Commit status update**

Run: `git add src/cpu/pyo3/docs/status.md && git commit -m "docs: log remote bugfix merge + verification results"`
