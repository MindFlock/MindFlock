# A MindFlock home written by 0.24.0

Made by T-125 (docs/qa/1.0-migration.md): the v0.24.0 tag's own server ran in a
sealed scratch home, a person's choices were set through its API (settings,
keys, hidden bars, accounts, notify rules, placement, the hidden limit swap,
ideas starting by themselves, templates and saved routes on a schedule, notes,
a rename, Recently closed), then it was stopped.

- `home/`: the stores a person's choices live in, as 0.24.0 wrote them.
  Scrubbed: the scratch path is `/home0`, the person id is a fixed fake, the
  install wizard's timestamps and Recently closed's engine copy are left out,
  and only the saved routes the person made are kept (not the built-ins).
- `plain/settings.json`: a 0.24.0 home where the person changed nothing.
- `expect-0.24.json`: what 0.24.0's own API answered about `home/` (and the
  plain home's notify rules), read while it ran.

`tests/unit/test_update_from_024.py` points 1.0's stores at a copy and checks
that 1.0 reads every choice the same and starts nothing new by itself.
