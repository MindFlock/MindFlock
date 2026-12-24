# Agent logos: where each file came from

Each file is the vendor's own logo, used unmodified (no recolouring, no
redrawing, no tile or tint behind it) and only to identify that vendor's
agent. A file is named by the provider id and is used by the provider whose
`logo` key names it (`backend/providers/config.py`, or a custom agent's
TOML). An agent with no file here shows a grey monogram.

Rules:

- Every file in this folder has a row below, and every row has a file. A
  vitest (`frontend/src/__tests__/agentLogos.test.ts`) checks both.
- A logo from a vendor's own site, press kit or official repo records the URL
  and the fetch date.
- An agent added later takes its logo from the vendor's own brand page, press
  kit or official repo, recorded the same way. With no such source it stays a
  monogram.

| Agent | File | Where it came from | Date | sha256 (first 12) |
|---|---|---|---|---|
| claude | claude.svg | Collected by the owner (`assets/agent-marks/claude-logo.svg`) | 2026-12-21 | 609957f16f4c |
| codex | codex.svg | OpenAI's own site mark, https://openai.com/favicon.svg | 2026-12-21 | ed615b8fd970 |
| aider | aider.svg | Aider's own site icon, https://aider.chat/assets/icons/safari-pinned-tab.svg | 2026-12-21 | 145269573c29 |
| amp | amp.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 198387c8a1a4 |
| antigravity | antigravity.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 837e7b113fba |
| cline | cline.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 6b336ccf89d4 |
| copilot | copilot.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 1a81fbfbf0a8 |
| crush | crush.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | d5e18d2b2156 |
| cursor | cursor.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 1910c1c724f7 |
| droid | droid.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | d13379f67874 |
| gemini | gemini.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 69ddb188bf37 |
| goose | goose.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | a3abfdd2734d |
| grok | grok.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 1828c6052fef |
| hermes | hermes.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | e98359f8ebfc |
| kiro | kiro.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 357403d2cf34 |
| mistral-vibe | mistral-vibe.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 629301790349 |
| opencode | opencode.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | c76c2913b058 |
| qwen | qwen.png | A public agent directory, collected by the owner on 2026-12-21 (collected as `qwen-code.png`) | 2026-12-21 | f9a49592809c |
