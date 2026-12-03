#!/usr/bin/env bash
# Run the local refactor phase while the CRAP total falls.
#
# CRAP(m) = complexity(m)^2 * (1 - coverage(m))^2 + complexity(m)
#
# After every committed pass the maximum and the mean CRAP are compared with
# the previous state. A rise in either reverts the commit and stops. Otherwise
# a fall in the mean continues the loop, and anything else stops it with the
# commit kept. A pass that commits nothing also stops.
#
# The suite must be green before the baseline and after every pass, because a
# CRAP score over a red suite means nothing.
#
# Environment:
#   CRAP_EPSILON    |delta| this small counts as no change (default 0.000001)
#   CRAP_THRESHOLD  per-function CRAP reported as a breach (default 8)
#   CRAP_PYTHON     interpreter with coverage and pytest (default: $HOME/.local/share/crap-venv/bin/python)
#   CRAP_SCRIPT     scorer path (default: crap.py beside this script)
#   MAX_PASSES      pass limit (default 10)
set -uo pipefail

repo="${1:-$(git rev-parse --show-toplevel)}"
script_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
prompt="$repo/.opencode/commands/local-refactor.md"
log_dir="${LOG_DIR:-/tmp/opencode}"
crap_dir="$log_dir/crap"
max_passes="${MAX_PASSES:-10}"
epsilon="${CRAP_EPSILON:-0.000001}"
threshold="${CRAP_THRESHOLD:-8}"
crap_python="${CRAP_PYTHON:-$HOME/.local/share/crap-venv/bin/python}"
crap_script="${CRAP_SCRIPT:-$script_dir/crap.py}"

cd "$repo" || exit 1
mkdir -p "$crap_dir"
[[ -f "$prompt" ]] || { echo "missing prompt: $prompt"; exit 1; }
command -v "$crap_python" >/dev/null || { echo "missing interpreter: $crap_python"; exit 1; }
[[ -f "$crap_script" ]] || { echo "missing script: $crap_script"; exit 1; }
"$crap_python" -c 'import coverage, pytest' 2>/dev/null ||
  { echo "interpreter lacks coverage or pytest: $crap_python"; exit 1; }

if [[ -n "$(git status --porcelain)" ]]; then
  echo "working tree is not clean; commit or stash first."
  exit 1
fi

measure() {
  local label="$1"
  "$crap_python" "$crap_script" measure \
    --root "$repo" \
    --data-file "$crap_dir/$label.coverage" \
    --out "$crap_dir/$label.json"
}

echo "=== baseline ==="
measure baseline || { echo "suite is not green; stopping."; exit 1; }
previous=baseline

for ((pass = 1; pass <= max_passes; pass++)); do
  before=$(git rev-parse HEAD)
  log="$log_dir/local-refactor-$pass.log"
  printf '\n=== pass %d  base %s ===\n' "$pass" "$before"

  pi --no-session --print "$(cat "$prompt")" 2>&1 | tee "$log"
  status=${PIPESTATUS[0]}
  if ((status != 0)); then
    printf '\npi exited %d on pass %d; stopping.\n' "$status" "$pass"
    exit "$status"
  fi

  after=$(git rev-parse HEAD)
  if [[ "$after" == "$before" ]]; then
    printf '\nNo commit on pass %d; stopping at %s.\n' "$pass" "$after"
    exit 0
  fi
  git --no-pager log -1 --format='%h %s'

  if ! measure "pass-$pass"; then
    printf '\nThe committed refactoring left the suite red; stopping at %s.\n' "$after"
    printf 'Review or discard it before continuing.\n'
    exit 3
  fi

  "$crap_python" "$crap_script" trend \
    --epsilon "$epsilon" \
    --threshold "$threshold" \
    "$crap_dir/$previous.json" "$crap_dir/pass-$pass.json"
  verdict=$?

  case "$verdict" in
    0)
      printf 'Mean CRAP fell; continuing.\n'
      previous="pass-$pass"
      ;;
    1)
      printf 'mean CRAP did not fall and the maximum did not rise; stopping at %s.\n' "$after"
      exit 0
      ;;
    2)
      printf 'max or mean CRAP rose; reverting %s and stopping.\n' "$after"
      git reset --hard "$before"
      exit 2
      ;;
    *)
      printf 'The CRAP comparison failed; stopping at %s.\n' "$after"
      exit 4
      ;;
  esac
done

printf '\nReached the %d pass limit; stopping at %s.\n' "$max_passes" "$(git rev-parse HEAD)"
