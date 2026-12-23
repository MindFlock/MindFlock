#!/usr/bin/env bash
cd /WORKDIR
{ echo 500 >/proc/self/oom_score_adj; } 2>/dev/null || :
exec bash -ilc 'export TESTMON_ENV=shared
if [ -f .mindflock_started ]; then
  codex -c check_for_update_on_startup=false --dangerously-bypass-approvals-and-sandbox resume --last || if [ $? -eq 137 ]; then (exit 137); else sleep 3; codex -c check_for_update_on_startup=false --dangerously-bypass-approvals-and-sandbox resume --last; fi || if [ $? -eq 137 ]; then (exit 137); else if [ -n "$MINDFLOCK_START_CHECK" ] && sh "$MINDFLOCK_START_CHECK"; then echo "[mindflock] could not start for a reason outside the task; no fresh session started"; (exit 1); else echo "[mindflock] resume failed twice; starting a fresh session WITHOUT re-sending the ticket prompt (kept in .mindflock_prompt.md)"; codex -c check_for_update_on_startup=false --dangerously-bypass-approvals-and-sandbox; fi; fi
else
  : > .mindflock_started
  codex -c check_for_update_on_startup=false --dangerously-bypass-approvals-and-sandbox "$(cat .mindflock_prompt.md)"
fi
if [ $? -eq 137 ]; then exit 137; fi
while true; do
  cs_code=$?
  case "$cs_code" in 0|130) break;; esac
  echo "[agent died (code $cs_code) — resuming in 3s; press Ctrl-C for a shell]"
  sleep 3 || break
  codex -c check_for_update_on_startup=false --dangerously-bypass-approvals-and-sandbox resume --last || if [ $? -eq 137 ]; then (exit 137); else sleep 3; codex -c check_for_update_on_startup=false --dangerously-bypass-approvals-and-sandbox resume --last; fi || if [ $? -eq 137 ]; then (exit 137); else if [ -n "$MINDFLOCK_START_CHECK" ] && sh "$MINDFLOCK_START_CHECK"; then echo "[mindflock] could not start for a reason outside the task; no fresh session started"; (exit 1); else echo "[mindflock] resume failed twice; starting a fresh session WITHOUT re-sending the ticket prompt (kept in .mindflock_prompt.md)"; codex -c check_for_update_on_startup=false --dangerously-bypass-approvals-and-sandbox; fi; fi
done
exec bash -i
'
