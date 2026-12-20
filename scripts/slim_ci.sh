#!/usr/bin/env bash
# Slim CI (R2-02): on a pull request, build only what the change touches.
#
#   1. Fetch the dbt manifest from the latest successful `dbt build` run on the
#      base branch (the dbt-results artifact uploaded by .github/workflows/dbt.yml).
#   2. The CI warehouse starts empty on each run, so there is nothing to --defer
#      to. Build the parents the change needs first, without testing them
#      (`@state:modified` minus `state:modified+`: models only).
#   3. Build and test the changed nodes and everything downstream
#      (`state:modified+`). `--indirect-selection buildable` keeps only the tests
#      whose every input was built: a relationships test that also reads an
#      unchanged model outside the set waits for the full build on push.
#   4. With no usable manifest (first run, artifact expired), build everything.
#
# Usage: scripts/slim_ci.sh <base-branch>    (needs GH_TOKEN and the gh CLI)
# The run's choice is written to target/slim_ci.txt for the job summary.
set -euo pipefail

BASE_BRANCH="${1:-main}"
STATE_DIR="state"
WORKFLOW="dbt.yml"
mkdir -p target

full_build() {
  echo "Full build: $1" | tee target/slim_ci.txt
  dbt build --target ci
}

run_id="$(gh run list --workflow "$WORKFLOW" --branch "$BASE_BRANCH" --status success \
            --event push --limit 1 --json databaseId --jq '.[0].databaseId' 2>/dev/null || true)"
if [[ -z "$run_id" || "$run_id" == "null" ]]; then
  full_build "no successful $WORKFLOW run on $BASE_BRANCH to compare with"
  exit 0
fi

rm -rf "$STATE_DIR"
if ! gh run download "$run_id" --name dbt-results --dir "$STATE_DIR" 2>/dev/null \
   || [[ ! -f "$STATE_DIR/manifest.json" ]]; then
  full_build "the dbt-results artifact of run $run_id is missing or expired"
  exit 0
fi

changed="$(dbt ls --target ci --select state:modified --state "$STATE_DIR" \
             --resource-types model seed snapshot --quiet 2>/dev/null | wc -l | tr -d ' ')"
echo "Slim build against $BASE_BRANCH run $run_id: $changed changed models" | tee target/slim_ci.txt
if [[ "$changed" == "0" ]]; then
  # Tests or YAML may still have changed: run what changed, no parents needed beyond them.
  echo "No model changes." | tee -a target/slim_ci.txt
fi

# Parents first, built but not tested (they are unchanged and were tested on the base branch).
dbt build --target ci --select @state:modified --exclude state:modified+ \
  --exclude-resource-type test unit_test --state "$STATE_DIR"
# The change and everything downstream, built and tested.
dbt build --target ci --select state:modified+ --indirect-selection buildable --state "$STATE_DIR"
