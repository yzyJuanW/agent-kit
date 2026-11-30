#!/usr/bin/env bash
# Local integration check: only the random private server below is affected.
set -euo pipefail
TASK_DIR=$(mktemp -d "${TMPDIR:-/tmp}/agent-tmux-test.XXXXXX")
SOCKET="$TASK_DIR/socket"
cleanup() {
  tmux -S "$SOCKET" kill-server 2>/dev/null || true
  rm -rf "$TASK_DIR"
}
trap cleanup EXIT
TMUX_CMD=(tmux -S "$SOCKET")
"${TMUX_CMD[@]}" -f /dev/null new-session -d -s smoke 'bash --noprofile --norc'
PANE=$("${TMUX_CMD[@]}" list-panes -t smoke -F '#{pane_id}')

send() {
  "${TMUX_CMD[@]}" send-keys -t "$PANE" -l -- "$1"
  "${TMUX_CMD[@]}" send-keys -t "$PANE" Enter
}
# Test-only bounded observer; failure preserves the captured state in stderr.
wait_line() {
  local pattern=$1 deadline=$((SECONDS + $2))
  while true; do
    "${TMUX_CMD[@]}" capture-pane -p -J -t "$PANE" -S - > "$TASK_DIR/capture"
    if grep -E -- "$pattern" "$TASK_DIR/capture" > /dev/null; then return 0; fi
    if (( SECONDS >= deadline )); then return 1; fi
    sleep 0.1
  done
}

# Echoed source lacks the complete expected line, so it cannot satisfy the wait.
send "printf '%s%s\\n' 'READY_' 'smoke'"
wait_line '^READY_smoke$' 5
send "printf '%s\\n' 'literal C-c ; \$HOME'"
wait_line '^literal C-c ; \$HOME$' 5

TOKEN=$(python3 -c 'import uuid; print(uuid.uuid4().hex)')
cmd="false; printf '\\n%s%s:%s\\n' 'TMUX_DONE_' '$TOKEN' \"\$?\""
send "$cmd"
wait_line "^TMUX_DONE_${TOKEN}:1$" 5

# Retained scrollback is saved, not emitted in full to the test output.
send "i=1; while [ \"\$i\" -le 300 ]; do printf 'capture-row-%s\\n' \"\$i\"; i=\$((i+1)); done"
wait_line '^capture-row-300$' 5
CAPTURE=$(mktemp "$TASK_DIR/output.XXXXXX")
"${TMUX_CMD[@]}" capture-pane -p -J -t "$PANE" -S - > "$CAPTURE"
rows=$(grep -c '^capture-row-[0-9]*$' "$CAPTURE")
[[ "$rows" -eq 300 ]]

# A zero-second observation expires while the command still runs.
send "sleep 2; printf '%s%s\\n' 'AFTER_' 'timeout'"
if wait_line '^AFTER_timeout$' 0; then
  printf 'Expected observation to expire before task completion\n' >&2
  exit 1
fi
wait_line '^AFTER_timeout$' 5
printf 'PASS: literal input, exit-status marker, 300 captured rows, timeout without interruption\n'
