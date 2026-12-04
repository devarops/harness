#!/usr/bin/env bash
# Drive the local TDD loop, routing on the markers each phase prints.
#
# One item at a time: acceptance, red, fail, green, the CRAP refactor loop,
# acceptance. When an item closes, the next item starts. The script stops when
# the backlog is empty, when a phase needs a human, or at the item limit.
#
# Markers (printed alone on a line by the phase, read here by grep):
#   fail  <pin>required</pin>   rejected over a thorn that already holds
#   fail  <green>ready</green>  the Red is committed, so Green can start
#
# A phase that advances HEAD committed, and the script routes from that too.
set -uo pipefail

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
log_dir="${LOG_DIR:-/tmp/opencode}"
max_steps="${MAX_STEPS:-20}"
max_items="${MAX_ITEMS:-20}"

cd "$repo" || exit 1
mkdir -p "$log_dir"

[[ -f "$repo/TODO.md" ]] || { echo "missing TODO.md"; exit 1; }

for ((item = 1; item <= max_items; item++)); do
  if ! grep -q '^- \[' "$repo/TODO.md"; then
    printf '\nBacklog is empty; stopping at %s.\n' "$(git rev-parse --short HEAD)"
    exit 0
  fi

  closed=0
  phase=acceptance
  printf '\n### item %d from %s\n' "$item" "$(git rev-parse --short HEAD)"

  for ((step = 1; step <= max_steps; step++)); do
    prompt="$repo/.opencode/commands/local-$phase.md"
    [[ -f "$prompt" ]] || { echo "missing prompt: $prompt"; exit 1; }

    marked=$(grep -c '^- \[\*\]' "$repo/TODO.md" 2>/dev/null || true)
    closed_items=$(grep -c '^- \[x\]' "$repo/TODO.md" 2>/dev/null || true)
    if [[ "${marked:-0}" != "1" ]] &&
       ! [[ "$phase" == acceptance && "${marked:-0}" == 0 && "${closed_items:-0}" == 1 ]]; then
      printf '\nTODO.md has %s active items; stopping for a human.\n' "${marked:-0}"
      exit 2
    fi

    before=$(git rev-parse HEAD)
    log="$log_dir/chain-$item-$step-$phase.log"
    printf '\n=== step %d  %s  base %s ===\n' "$step" "$phase" "${before:0:7}"

    pi --no-session --print "$(cat "$prompt")" 2>&1 | tee "$log"
    status=${PIPESTATUS[0]}
    if ((status != 0)); then
      printf '\npi exited %d on %s; stopping.\n' "$status" "$phase"
      exit "$status"
    fi

    after=$(git rev-parse HEAD)
    moved=0
    [[ "$after" != "$before" ]] && moved=1
    ran=$phase

    case "$phase" in
      acceptance)
        if ((moved)); then
          closed=1
          break
        fi
        phase=red
        ;;
      red)
        phase=fail
        ;;
      fail)
        if ((moved)); then
          phase=green
        elif grep -qF '<pin>required</pin>' "$log"; then
          phase=pin
        elif grep -qF '<green>ready</green>' "$log"; then
          phase=green
        else
          printf '\nfail rejected without a marker; stopping for a human.\n'
          exit 2
        fi
        ;;
      pin)
        phase=red
        ;;
      green)
        if ((moved)); then
          printf '\n=== refactor after step %d (CRAP loop) ===\n' "$step"
          "$repo/src/refactor-loop.sh" "$repo" 2>&1 |
            tee "$log_dir/chain-$item-$step-refactor.log"
          refactor_status=${PIPESTATUS[0]}
          case "$refactor_status" in
            0 | 2) phase=acceptance ;;
            *)
              printf '\nrefactor loop exited %d; stopping for a human.\n' "$refactor_status"
              exit 2
              ;;
          esac
        else
          printf '\ngreen made no commit; stopping for a human.\n'
          exit 2
        fi
        ;;
    esac
    printf -- '--- %s moved=%d; next %s ---\n' "$ran" "$moved" "$phase"
  done

  if ((closed)); then
    printf '\n=== item %d closed at %s ===\n' "$item" "$(git rev-parse --short HEAD)"
    continue
  fi

  printf '\nItem %d did not close within %d steps; stopping for a human.\n' "$item" "$max_steps"
  exit 2
done

printf '\nReached the %d item limit; stopping at %s.\n' "$max_items" "$(git rev-parse --short HEAD)"
