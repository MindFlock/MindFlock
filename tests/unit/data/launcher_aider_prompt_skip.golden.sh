#!/usr/bin/env bash
cd /WORKDIR
{ echo 500 >/proc/self/oom_score_adj; } 2>/dev/null || :
exec bash -ilc 'export TESTMON_ENV=shared
mf_seed_prompt() {
  [ -n "$TMUX_PANE" ] || return 0
  local prev= cur= i=0 q=0
  while [ $i -lt 60 ]; do
    sleep 1
    cur=$(tmux capture-pane -p -t "$TMUX_PANE" 2>/dev/null)
    printf "%s\n" "$cur" | grep -Eq -e "^[[:alnum:]_-]*> ?\$" && break
    cur=$(printf "%s" "$cur" | tr -dc "[:graph:]")
    if [ -n "$cur" ] && [ "$cur" = "$prev" ]; then q=$((q+1)); else q=0; fi
    [ $q -ge 15 ] && break
    prev=$cur
    i=$((i+1))
  done
  tmux load-buffer -b mf_prompt .mindflock_prompt.md 2>/dev/null || return 0
  tmux paste-buffer -b mf_prompt -p -d -t "$TMUX_PANE" 2>/dev/null || return 0
  sleep 1
  tmux send-keys -t "$TMUX_PANE" Enter 2>/dev/null || true
}
if [ -f .mindflock_started ]; then
  aider --foo --no-check-update --no-show-release-notes --yes-always --restore-chat-history
else
  : > .mindflock_started
  mf_seed_prompt & aider --foo --no-check-update --no-show-release-notes --yes-always
fi
if [ $? -eq 137 ]; then exit 137; fi
while true; do
  cs_code=$?
  case "$cs_code" in 0|130) break;; esac
  echo "[agent died (code $cs_code) — resuming in 3s; press Ctrl-C for a shell]"
  sleep 3 || break
  aider --foo --no-check-update --no-show-release-notes --yes-always --restore-chat-history
done
exec bash -i
'
