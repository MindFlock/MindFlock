/** Each shipped agent's product name (GLOSSARY: "agent" — Claude Code, Codex,
 * Aider…), for anywhere a provider id would otherwise be shown as words.
 *
 * The ids ("claude", "codex") stay the stored values and API keys; only what a
 * person reads changes. A custom agent (a user TOML) has no product name and
 * reads as its own id, capitalised.
 *
 * The server's agent-card sentences use the same names
 * (backend/web/addons/connections.py AGENT_NAMES). */
export const AGENT_NAMES: Record<string, string> = {
  claude: "Claude Code",
  codex: "Codex",
  aider: "Aider",
  antigravity: "Antigravity",
  opencode: "OpenCode",
  cline: "Cline",
  goose: "Goose",
  copilot: "GitHub Copilot",
  gemini: "Gemini CLI",
  cursor: "Cursor CLI",
  kiro: "Kiro CLI",
  grok: "Grok Build",
  devin: "Devin",
  droid: "Factory Droid",
  qoder: "Qoder",
  codebuddy: "CodeBuddy Code",
  qwen: "Qwen Code",
  kimi: "Kimi Code",
  "minimax-code": "MiniMax Code",
  openclaude: "OpenClaude",
  autohand: "Autohand Code",
  ante: "Ante",
  "mimo-code": "MiMo Code",
  pi: "Pi",
  omp: "Oh My Pi",
  "prime-agent": "Prime Agent",
  "qoder-cn": "Qoder CN",
  amp: "Amp",
  auggie: "Auggie",
  kilo: "Kilo Code",
  crush: "Crush",
  freebuff: "Freebuff",
  continue: "Continue CLI",
  "mistral-vibe": "Mistral Vibe",
  rovo: "Rovo Dev",
  hermes: "Hermes Agent",
  openclaw: "OpenClaw",
  muse: "Muse Code",
  dsh: "DeepSeek Harness",
  zcode: "ZCode",
  jcode: "jcode",
  reasonix: "Reasonix",
  "command-code": "Command Code",
  trae: "TRAE CLI",
};

export function agentName(provider: string): string {
  return AGENT_NAMES[provider] || (provider ? provider.charAt(0).toUpperCase() + provider.slice(1) : "Agent");
}
