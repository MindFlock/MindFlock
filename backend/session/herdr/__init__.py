"""MindFlock sessions in herdr (https://herdr.dev) instead of tmux
(docs/herdr.md).

The tmux command layer, client, wire format and in-session ``tmux`` shim are
the Windows session host's (:mod:`backend.session.winmux`). What differs is
where a pane lives: :class:`.host.HerdrHost` keeps the names, options, hooks
and buffers, and each session's program runs in a herdr pane, reached over
herdr's local socket (:mod:`.api`). herdr owns the processes, so sessions
outlive this host as well as the MindFlock server.

This ``__init__`` imports nothing, as :mod:`backend.session.winmux` does not.
"""
