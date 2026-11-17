#!/usr/bin/env bash
# Publish the pyo3 CI report to the rolling `pyo3-ci-report` pre-release.
#
# Exactly one release exists, tagged `pyo3-ci-report`, and every CI run replaces
# it wholesale: the body is the summary + failures table, and the three assets
# are the full markdown report, the TSV of every test result, and the dedicated
# perf-counters TSV (one counter per column for the O3 core tests). Overwriting
# is done by delete-then-create rather than editing in place, which is what
# guarantees the tag ends up on THIS run's commit and that no stale assets
# survive.
#
# The release ID changes every run, so link the tag instead -- it is stable:
#     https://github.com/<owner>/<repo>/releases/tag/pyo3-ci-report
#
# Usage: publish_ci_report.sh BODY_MD FULL_MD TSV PERF_TSV [TAG]
# Needs GH_TOKEN (or `gh auth login`) and contents:write on the repository.
set -euo pipefail

BODY=${1:?usage: publish_ci_report.sh BODY_MD FULL_MD TSV PERF_TSV [TAG]}
FULL=${2:?usage: publish_ci_report.sh BODY_MD FULL_MD TSV PERF_TSV [TAG]}
TSV=${3:?usage: publish_ci_report.sh BODY_MD FULL_MD TSV PERF_TSV [TAG]}
PERF_TSV=${4:?usage: publish_ci_report.sh BODY_MD FULL_MD TSV PERF_TSV [TAG]}
TAG=${5:-pyo3-ci-report}
TITLE="pyo3 CI report"

# GitHub rejects a release body longer than this.
MAX_BODY=125000
body_len=$(wc -c < "$BODY")
if [ "$body_len" -gt "$MAX_BODY" ]; then
  echo "::error::release body is $body_len bytes, over the $MAX_BODY limit" >&2
  exit 1
fi

REPO=${GITHUB_REPOSITORY:-$(gh repo view --json nameWithOwner -q .nameWithOwner)}

# Delete only if it exists; a first run has nothing to remove. `--cleanup-tag`
# removes the git tag too, so the create below can re-point it at this commit.
if gh api "repos/$REPO/releases/tags/$TAG" --jq .id >/dev/null 2>&1; then
  echo "replacing existing release '$TAG'"
  gh release delete "$TAG" --repo "$REPO" --cleanup-tag --yes
else
  echo "release '$TAG' does not exist yet -- creating"
fi

# --target must be explicit: without it gh anchors the tag on the repository's
# DEFAULT branch, which for a local run would be `stable` rather than the commit
# the report describes.
TARGET=${GITHUB_SHA:-$(git rev-parse HEAD)}
# CI run 44041587852: a 0-byte perf TSV (no perf-counter rows -- e.g. the
# shard jobs died in setup) makes `gh release create` fail AFTER the old
# release was already deleted, taking the rolling report down with it.
# Upload only non-empty assets; a missing perf TSV is legitimate.
ASSETS=()
for f in "$FULL" "$TSV" "$PERF_TSV"; do
    if [ -s "$f" ]; then
        ASSETS+=("$f")
    else
        echo "::warning::skipping empty report asset: $f"
    fi
done
[ "${#ASSETS[@]}" -gt 0 ] || { echo "::error::no non-empty report assets to publish" >&2; exit 1; }
gh release create "$TAG" "${ASSETS[@]}" \
    --repo "$REPO" \
    --title "$TITLE" \
    --notes-file "$BODY" \
    --prerelease \
    --target "$TARGET"

url=$(gh api "repos/$REPO/releases/tags/$TAG" --jq .html_url)
echo "published $url"
echo "stable link: https://github.com/$REPO/releases/tag/$TAG"
