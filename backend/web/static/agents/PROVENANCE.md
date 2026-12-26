# Agent logos: where each file came from

Each file is the vendor's own logo, used unmodified (no recolouring, no
redrawing, no tile or tint behind it) and only to identify that vendor's
agent. A file is named by the provider id and is used by the provider whose
`logo` key names it (`backend/providers/config.py`, or a custom agent's
TOML). An agent with no file here shows a grey monogram.

Rules:

- Every file in this folder has a row below, and every row has a file. A
  vitest (`frontend/src/__tests__/agentLogos.test.ts`) checks both.
- A logo from a vendor's own site, press kit or official repo records the URL,
  the fetch date and the licence or brand-use terms that come with it.
- An agent added later takes its logo from the vendor's own brand page, press
  kit or official repo, recorded the same way. With no such source it stays a
  monogram.

| Agent | File | Where it came from | Date | sha256 (first 12) | Licence or brand-use terms |
|---|---|---|---|---|---|
| claude | claude.svg | Collected by the owner (`assets/agent-marks/claude-logo.svg`) | 2026-12-21 | 609957f16f4c | Not recorded when collected (T-004) |
| codex | codex.svg | OpenAI's own site mark, https://openai.com/favicon.svg | 2026-12-21 | ed615b8fd970 | Not recorded when collected (T-004) |
| aider | aider.svg | Aider's own site icon, https://aider.chat/assets/icons/safari-pinned-tab.svg | 2026-12-21 | 145269573c29 | Not recorded when collected (T-004) |
| amp | amp.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 198387c8a1a4 | Not recorded when collected (T-004) |
| antigravity | antigravity.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 837e7b113fba | Not recorded when collected (T-004) |
| cline | cline.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 6b336ccf89d4 | Not recorded when collected (T-004) |
| copilot | copilot.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 1a81fbfbf0a8 | Not recorded when collected (T-004) |
| crush | crush.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | d5e18d2b2156 | Not recorded when collected (T-004) |
| cursor | cursor.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 1910c1c724f7 | Not recorded when collected (T-004) |
| droid | droid.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | d13379f67874 | Not recorded when collected (T-004) |
| gemini | gemini.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 69ddb188bf37 | Not recorded when collected (T-004) |
| goose | goose.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | a3abfdd2734d | Not recorded when collected (T-004) |
| grok | grok.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 1828c6052fef | Not recorded when collected (T-004) |
| hermes | hermes.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | e98359f8ebfc | Not recorded when collected (T-004) |
| kiro | kiro.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 357403d2cf34 | Not recorded when collected (T-004) |
| mistral-vibe | mistral-vibe.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | 629301790349 | Not recorded when collected (T-004) |
| opencode | opencode.png | A public agent directory, collected by the owner on 2026-12-21 | 2026-12-21 | c76c2913b058 | Not recorded when collected (T-004) |
| qwen | qwen.png | A public agent directory, collected by the owner on 2026-12-21 (collected as `qwen-code.png`) | 2026-12-21 | f9a49592809c | Not recorded when collected (T-004) |
| ante | ante.png | Ante's own site icon, https://ante.run/favicon.png | 2026-12-24 | 9ff9ea039f3c | Antigma Labs' mark. No licence comes with the file; used only to identify Ante. |
| auggie | auggie.svg | Augment Code's own site icon, https://www.augmentcode.com/favicon.svg | 2026-12-24 | 5151bb83fc6e | Augment Code's mark. No licence comes with the file; used only to identify Auggie. |
| autohand | autohand.svg | Autohand's own site icon, https://autohand.ai/favicon.svg | 2026-12-24 | 9c729ca1e70a | Autohand's mark. No licence comes with the file; used only to identify Autohand Code. |
| codebuddy | codebuddy.svg | CodeBuddy's own site icon, linked from https://copilot.tencent.com/ and https://www.codebuddy.cn/ as https://download.codebuddy.cn/web/website/0510937c661fa6a0581b0b9388b22a0278e75da3/assets/logo.svg | 2026-12-24 | 149baa45b9f9 | Tencent's CodeBuddy mark. No licence comes with the file; used only to identify CodeBuddy Code. |
| command-code | command-code.png | Command Code's own site icon, https://commandcode.ai/favicon/2024/android-chrome-192x192.png | 2026-12-24 | 27eab59595aa | Command Code's mark. No licence comes with the file; used only to identify Command Code. |
| continue | continue.png | Continue's own site icon, https://continue.dev/favicon.png | 2026-12-24 | 0476a2b17815 | Continue's mark. No licence comes with the file; used only to identify Continue CLI. |
| devin | devin.png | Devin's own site icon, https://devin.ai/icon.png (its favicon.svg is black only and would vanish on the dark theme) | 2026-12-24 | f348baaa6bf8 | Cognition's Devin mark. No licence comes with the file; used only to identify Devin. |
| dsh | dsh.png | DeepSeek's own repo, https://github.com/deepseek-ai/deepseek-harness/blob/master/apps/web/public/icon-192.png (its favicon.svg is black only) | 2026-12-24 | 1c9743b57541 | In a repo licensed MIT; the mark is DeepSeek's. Used only to identify DeepSeek Harness. |
| freebuff | freebuff.png | Freebuff's own site icon, https://freebuff.com/favicon/apple-touch-icon.png | 2026-12-24 | d6b764732e2d | Freebuff's mark. No licence comes with the file; used only to identify Freebuff. |
| jcode | jcode.png | jcode's own site icon, https://jcode.sh/favicon-192.png (its favicon.svg is 438 KB of traced hatching) | 2026-12-24 | 4ddd423162c4 | jcode's mark. No licence comes with the file; used only to identify jcode. |
| kilo | kilo.svg | Kilo Code's own site icon, https://kilo.ai/favicon/favicon.svg | 2026-12-24 | 729bf088d9a1 | Kilo Code's mark. No licence comes with the file; used only to identify Kilo Code. |
| kimi | kimi.png | Moonshot AI's own Kimi Code repo, https://github.com/MoonshotAI/kimi-code/blob/main/apps/desktop/build/icon.png | 2026-12-24 | cbe393b54eab | In a repo licensed MIT; the mark is Moonshot AI's. Used only to identify Kimi Code. |
| omp | omp.svg | Oh My Pi's own site icon, https://omp.sh/favicon.svg | 2026-12-24 | d66cd359fe20 | Oh My Pi's mark. No licence comes with the file; used only to identify Oh My Pi. |
| openclaude | openclaude.svg | OpenClaude's own repo, https://github.com/Twigpine/openclaude/blob/main/web/public/openclaude-logo.svg | 2026-12-24 | 99b23bd353d8 | In a repo whose LICENSE offers its own additions under MIT; the mark is OpenClaude's. Used only to identify OpenClaude. |
| openclaw | openclaw.svg | OpenClaw's own site icon, https://openclaw.ai/favicon.svg | 2026-12-24 | 87d87ee7bb4e | OpenClaw's mark. No licence comes with the file; used only to identify OpenClaw. |
| pi | pi.svg | Pi's own site icon, https://pi.dev/favicon.svg | 2026-12-24 | d266b2c1d2c7 | Pi's mark. No licence comes with the file; used only to identify Pi. |
| prime-agent | prime-agent.png | Prime Intellect's own repo, https://github.com/PrimeIntellect-ai/prime-rl/blob/main/docs/assets/logos/prime-intellect.png | 2026-12-24 | b5da8e448900 | In a repo licensed Apache-2.0; the mark is Prime Intellect's. Used only to identify Prime Agent. |
| qoder | qoder.svg | Qoder's own site icon, https://qoder.com/favIcon.svg | 2026-12-24 | 5e1843cb50c4 | Qoder's mark. No licence comes with the file; used only to identify Qoder. |
| qoder-cn | qoder-cn.svg | Qoder CN's own site icon, https://qoder.com.cn/favIcon.svg (the same file as qoder.com's) | 2026-12-24 | 5e1843cb50c4 | Qoder's mark. No licence comes with the file; used only to identify Qoder CN. |
| reasonix | reasonix.svg | Reasonix's own repo, https://github.com/esengine/DeepSeek-Reasonix/blob/studio/desktop/electron/assets/icon.svg | 2026-12-24 | 44dcfc66e1c4 | In a repo licensed MIT; the mark is Reasonix's own. Used only to identify Reasonix. |
| trae | trae.png | TRAE's own site icon, linked from https://www.trae.ai/ as https://lf-static.traecdn.us/obj/trae-ai-tx/trae_website/favicon.png (trae.cn refused the fetch) | 2026-12-24 | 49d523938a22 | TRAE's mark. No licence comes with the file; used only to identify TRAE CLI. |
| zcode | zcode.png | Z.ai's own ZCode site icon, https://zcode.z.ai/favicon-192x192.png | 2026-12-24 | 089bdfa74910 | Z.ai's ZCode mark. No licence comes with the file; used only to identify ZCode. |

## No logo found: these keep the grey monogram

Looked for on 2026-12-24. Each vendor publishes its mark only in a form
that would have to be converted, cropped or rebuilt to fit here, so none is
used.

- **minimax-code** (MiniMax Code): minimax.io and minimaxi.com give only a
  32 px bitmap `favicon.ico`; github.com/MiniMax-AI/minimax-code and
  MiniMax-AI/MiniMax-M2 hold only wide wordmarks; agent.minimax.io's icon is
  a different product's.
- **mimo-code** (MiMo Code): mimo.xiaomi.com gives only a 32 px bitmap
  `mimo.ico` and a wide "Xiaomi MiMo" wordmark; github.com/XiaomiMiMo/MiMo-Code
  holds only a banner.
- **muse** (Muse Code): dev.meta.ai gives only a bitmap `favicon.ico`; Meta's
  brand resources page refused the fetch.
- **rovo** (Rovo Dev): atlassian.com's Rovo and Rovo Dev pages show no logo
  file; Atlassian's `@atlaskit/logo` package (npm, Apache-2.0) carries the
  Rovo Dev icon only as an SVG string inside JavaScript, not as a file.
