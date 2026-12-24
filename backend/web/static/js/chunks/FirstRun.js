import { _p as require_jsx_runtime, bp as __toESM, ci as useWsTerm, d as queryClient, fp as useQuery, ko as copyText, np as agentName, ud as api, vd as toast, vp as require_react } from "./queries.js";
import { $r as Button, An as useLoginWatch, Dn as loginTerminalPath, En as closeLoginTerminal, Hn as AgentLogo, In as controlNaming, Ln as useRowLabels, Mn as INSTALL_SLOW_S, Nn as fmtElapsed, On as signInSteps, Pn as manualCommands, _n as ModalPortal, ar as refreshSetup, bn as useModalFocus, cr as FIRST_RUN_STEPS, ir as chooseSetupAgent, jn as notifyConnectionsChanged, kn as termStateText, lr as FIRST_RUN_WELCOME, mr as clampStep, rr as SETUP_KEY, sr as FIRST_RUN_QUESTIONS, ti as Icon, ur as FIRST_RUN_WELCOME_LINE, vn as enterRunsVerb, yn as trapTab } from "../../app.js";
//#region src/components/ui/Field.tsx
var import_react = /* @__PURE__ */ __toESM(require_react(), 1);
var import_jsx_runtime = require_jsx_runtime();
function Field({ value, onChange, icon, end, label, invalid, inputRef, className, disabled, type = "text", ...rest }) {
	const row = useRowLabels();
	const naming = controlNaming({
		label,
		labelledBy: rest["aria-labelledby"],
		describedBy: rest["aria-describedby"]
	}, row);
	return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("label", {
		className: "ui-field" + (invalid ? " is-invalid" : "") + (disabled ? " is-disabled" : "") + (className ? " " + className : ""),
		children: [
			icon ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(Icon, {
				name: icon,
				size: 14
			}) : null,
			/* @__PURE__ */ (0, import_jsx_runtime.jsx)("input", {
				...rest,
				ref: inputRef,
				type,
				className: "ui-field-input",
				value,
				disabled,
				"aria-invalid": invalid || void 0,
				onChange: (e) => onChange(e.target.value),
				...naming
			}),
			end ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", {
				className: "ui-field-end",
				children: end
			}) : null
		]
	});
}
//#endregion
//#region src/components/firstrun/StepAgent.tsx
var CONSENT_LINE = "It installs into your home folder and may ask for your password once.";
var GO_ON_LINE = "You can go on — sign-in waits for you.";
var SIGN_IN_LINE = "A browser opens; come back here when it says you're in.";
var FEATURED = [
	"claude",
	"codex",
	"gemini",
	"opencode"
];
var TILE_COUNT = 4;
function agentTiles(status, run = {}) {
	const logins = new Map((status?.logins || []).map((l) => [l.name, l]));
	return (status?.agents || []).map((a) => {
		const login = logins.get(a.name);
		const installed = a.installed || !!login?.installed;
		let state;
		if (run.installing === a.name && !installed) state = "installing";
		else if (run.failed === a.name && !installed) state = "failed";
		else if (!installed) state = "missing";
		else if (login?.logged_in === true) state = "signed-in";
		else if (run.keyFor === a.name) state = "api-key";
		else if (login?.logged_in === false) state = "sign-in";
		else state = "installed";
		return {
			name: a.name,
			label: a.label || agentName(a.name),
			state
		};
	});
}
function isInstalled(t) {
	return !!t && (t.state === "signed-in" || t.state === "sign-in" || t.state === "installed" || t.state === "api-key");
}
function shownTiles(tiles, pick = "") {
	const out = tiles.filter(isInstalled);
	for (const name of FEATURED) {
		if (out.length >= TILE_COUNT) break;
		const t = tiles.find((x) => x.name === name);
		if (t && !out.includes(t)) out.push(t);
	}
	for (const t of tiles) {
		if (out.length >= TILE_COUNT) break;
		if (!out.includes(t)) out.push(t);
	}
	const picked = tiles.find((t) => t.name === pick);
	if (picked && !out.includes(picked)) out.push(picked);
	return out;
}
function defaultPick(tiles) {
	return tiles.find((t) => t.state === "signed-in")?.name || tiles.find(isInstalled)?.name || tiles.find((t) => t.name === "claude")?.name || tiles[0]?.name || "";
}
function stateWords(t, elapsed) {
	switch (t.state) {
		case "signed-in": return {
			text: "Signed in",
			icon: "st-landed"
		};
		case "api-key": return {
			text: "Uses your API key",
			icon: "st-landed"
		};
		case "sign-in": return {
			text: "Installed · sign in",
			icon: "st-asks"
		};
		case "installed": return { text: "Installed" };
		case "installing": return {
			text: "Installing…" + (elapsed != null ? " " + fmtElapsed(elapsed) : ""),
			icon: "st-working"
		};
		case "failed": return {
			text: "The install didn't finish",
			icon: "st-failed"
		};
		default: return { text: "Not installed — we'll install it" };
	}
}
var API_KEY_AGENTS = [
	"claude",
	"codex",
	"aider",
	"goose"
];
function apiKeyProfile(provider, key) {
	return {
		id: provider + "-api-key",
		label: agentName(provider) + " API key",
		kind: "api_key",
		provider,
		api_key: key.trim()
	};
}
var INSTALL_WS = "/api/doctor/install-terminal";
var keeper = null;
function startInstallSocket() {
	if (keeper && keeper.readyState <= WebSocket.OPEN) return;
	try {
		const proto = location.protocol === "https:" ? "wss" : "ws";
		keeper = new WebSocket(proto + "://" + location.host + INSTALL_WS);
		const mine = keeper;
		mine.onclose = () => {
			if (keeper === mine) keeper = null;
		};
		watchKeeper(mine);
	} catch {
		keeper = null;
	}
}
function watchKeeper(sock) {
	let saw = false;
	const started = Date.now();
	const t = window.setInterval(async () => {
		if (keeper !== sock) return window.clearInterval(t);
		try {
			const s = await api("/api/doctor/install-state");
			if (s?.running) saw = true;
			else if (saw && s?.exit_code != null || !saw && Date.now() - started > 6e4) {
				window.clearInterval(t);
				if (keeper === sock) stopInstallSocket();
			}
		} catch {}
	}, 2e3);
}
function stopInstallSocket() {
	try {
		keeper?.close();
	} catch {}
	keeper = null;
}
var START_WAIT_MS = 45e3;
function runVerdict(s, saw, waitedMs) {
	if (s.running) return "running";
	if (!saw) return waitedMs < START_WAIT_MS ? "wait" : "failed";
	return s.exit_code === 0 ? "done" : "failed";
}
var remembered = "";
function StepAgent({ setReady, setOnNext }) {
	const { data: status, isError, refetch } = useQuery({
		queryKey: SETUP_KEY,
		queryFn: () => api("/api/setup"),
		staleTime: 3e4
	}, queryClient);
	const { data: profiles } = useQuery({
		queryKey: ["auth-profiles"],
		queryFn: () => api("/api/settings/auth-profiles"),
		staleTime: 3e4
	}, queryClient);
	const [pick, setPickState] = (0, import_react.useState)(remembered);
	const [showAll, setShowAll] = (0, import_react.useState)(false);
	const [installing, setInstalling] = (0, import_react.useState)("");
	const [failed, setFailed] = (0, import_react.useState)("");
	const [run, setRun] = (0, import_react.useState)(null);
	const [now, setNow] = (0, import_react.useState)(() => Date.now());
	const since = (0, import_react.useRef)(Date.now());
	const choosing = (0, import_react.useRef)(null);
	(0, import_react.useEffect)(() => setReady(true), [setReady]);
	const tiles = agentTiles(status, {
		installing,
		failed,
		keyFor: (profiles?.profiles || []).find((p) => p.id === profiles?.default_profile && p.kind === "api_key")?.provider || ""
	});
	const chosen = pick || defaultPick(tiles);
	const tile = tiles.find((t) => t.name === chosen);
	const setPick = (name) => {
		remembered = name;
		setPickState(name);
	};
	const makeDefault = (0, import_react.useCallback)((name) => {
		const pending = choosing.current;
		if (pending?.name === name) return pending.done;
		if (!name || !pending && status?.default_provider === name) return Promise.resolve();
		const done = (pending ? pending.done : Promise.resolve()).then(() => chooseSetupAgent(name)).catch(() => {}).finally(() => {
			if (choosing.current?.done === done) choosing.current = null;
		});
		choosing.current = {
			name,
			done
		};
		return done;
	}, [status?.default_provider]);
	const install = (0, import_react.useCallback)(async (name) => {
		setFailed("");
		setInstalling(name);
		since.current = Date.now();
		await makeDefault(name);
		startInstallSocket();
	}, [makeDefault]);
	const checked = (0, import_react.useRef)(false);
	(0, import_react.useEffect)(() => {
		if (checked.current || !status) return;
		checked.current = true;
		api("/api/doctor/install-state").then((s) => {
			const def = tiles.find((t) => t.name === status.default_provider);
			if (s?.running && def && def.state === "missing") {
				setInstalling(def.name);
				setRun(s);
				if (!remembered) setPick(def.name);
			}
		}).catch(() => {});
	}, [status, tiles]);
	(0, import_react.useEffect)(() => {
		if (!installing) return;
		let live = true;
		let saw = false;
		const t = window.setInterval(async () => {
			setNow(Date.now());
			try {
				const s = await api("/api/doctor/install-state");
				if (!live) return;
				const verdict = runVerdict(s, saw, Date.now() - since.current);
				if (verdict === "running") {
					saw = true;
					setRun(s);
					return;
				}
				if (verdict === "wait") return;
				live = false;
				window.clearInterval(t);
				stopInstallSocket();
				await refreshSetup(true);
				notifyConnectionsChanged();
				const name = installing;
				setInstalling("");
				setRun(null);
				if (verdict === "failed") setFailed(name);
			} catch {}
		}, 1e3);
		return () => {
			live = false;
			window.clearInterval(t);
		};
	}, [installing]);
	const choose = (name) => {
		setPick(name);
		const t = tiles.find((x) => x.name === name);
		if ((t?.state === "missing" || t?.state === "failed") && !installing) install(name);
		else if (isInstalled(t)) makeDefault(name);
	};
	const latest = (0, import_react.useRef)({
		chosen,
		tile,
		installing,
		install,
		makeDefault
	});
	latest.current = {
		chosen,
		tile,
		installing,
		install,
		makeDefault
	};
	(0, import_react.useEffect)(() => {
		setOnNext(async () => {
			const cur = latest.current;
			const t = cur.tile;
			if (t && (t.state === "missing" || t.state === "failed") && !cur.installing) await cur.install(cur.chosen);
			else await cur.makeDefault(cur.chosen);
			return true;
		});
		return () => setOnNext(null);
	}, [setOnNext]);
	return /* @__PURE__ */ (0, import_jsx_runtime.jsx)(StepAgentBody, {
		status,
		loadFailed: isError && !status,
		onRetry: () => void refetch(),
		tiles,
		chosen,
		showAll,
		onShowAll: () => setShowAll(true),
		onChoose: choose,
		elapsed: installing ? elapsedSecs(run, since.current, now) : null,
		installing,
		onRetryInstall: (n) => void install(n)
	});
}
function elapsedSecs(run, seenAt, now) {
	const from = run?.started_at ? run.started_at * 1e3 : seenAt;
	return Math.max(0, (now - from) / 1e3);
}
function StepAgentBody({ status, loadFailed, onRetry, tiles, chosen, showAll, onShowAll, onChoose, elapsed, installing, onRetryInstall }) {
	const tile = tiles.find((t) => t.name === chosen);
	const shown = showAll ? tiles : shownTiles(tiles, chosen);
	const found = tiles.some(isInstalled);
	const steps = status?.doctor?.install?.steps;
	return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
		className: "fr-agent-step",
		children: [!status ? loadFailed ? /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("p", {
			className: "fr-agent-note",
			children: [
				"Couldn't look for coding agents.",
				" ",
				/* @__PURE__ */ (0, import_jsx_runtime.jsx)("button", {
					type: "button",
					className: "linklike",
					onClick: onRetry,
					children: "Try again"
				})
			]
		}) : /* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
			className: "fr-agent-note",
			"aria-busy": "true",
			children: "Looking for coding agents…"
		}) : /* @__PURE__ */ (0, import_jsx_runtime.jsxs)(import_jsx_runtime.Fragment, { children: [
			/* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
				className: "fr-agent-note",
				children: found ? "Found on this computer" : "None found on this computer yet. Pick one and MindFlock installs it."
			}),
			/* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", {
				className: "fr-agents" + (showAll ? " fr-agents-all" : ""),
				role: "radiogroup",
				"aria-label": "Who does the work?",
				children: shown.map((t) => /* @__PURE__ */ (0, import_jsx_runtime.jsx)(AgentTileButton, {
					tile: t,
					on: t.name === chosen,
					small: showAll,
					elapsed: t.state === "installing" ? elapsed : null,
					onPick: () => onChoose(t.name)
				}, t.name))
			}),
			!showAll && tiles.length > shown.length ? /* @__PURE__ */ (0, import_jsx_runtime.jsxs)(Button, {
				variant: "quiet",
				className: "fr-agent-more",
				onClick: onShowAll,
				children: ["Another agent · Show all ", tiles.length]
			}) : null,
			tile && tile.state === "installing" && elapsed !== null && elapsed >= INSTALL_SLOW_S ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(RunItYourself, {
				steps,
				lead: "Taking a while — it may be stuck on the network."
			}) : null,
			tile && tile.state === "failed" ? /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
				className: "fr-agent-panel",
				role: "status",
				children: [
					/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("p", {
						className: "fr-agent-line",
						children: [
							/* @__PURE__ */ (0, import_jsx_runtime.jsx)(Icon, {
								name: "st-failed",
								size: 14
							}),
							" The install of ",
							tile.label,
							" didn't finish."
						]
					}),
					/* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", {
						className: "fr-agent-row",
						children: /* @__PURE__ */ (0, import_jsx_runtime.jsx)(Button, {
							onClick: () => onRetryInstall(tile.name),
							children: "Try again"
						})
					}),
					/* @__PURE__ */ (0, import_jsx_runtime.jsx)(RunItYourself, {
						steps,
						lead: ""
					})
				]
			}) : null,
			tile && needsSignIn(tile) ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(SignInPanel, {
				tile,
				busy: !!installing
			}, tile.name) : null
		] }), /* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
			className: "fr-agent-consent",
			children: CONSENT_LINE
		})]
	});
}
function needsSignIn(t) {
	return t.state === "sign-in" || t.state === "missing" || t.state === "installing";
}
function AgentTileButton({ tile, on, small, elapsed, onPick }) {
	const w = stateWords(tile, elapsed);
	return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("button", {
		type: "button",
		role: "radio",
		"aria-checked": on,
		className: "fr-agent" + (on ? " is-on" : ""),
		"data-agent": tile.name,
		"data-state": tile.state,
		onClick: onPick,
		children: [
			/* @__PURE__ */ (0, import_jsx_runtime.jsx)(AgentLogo, {
				agent: tile.name,
				name: tile.label,
				size: small ? 22 : 40,
				decorative: true
			}),
			/* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", {
				className: "fr-agent-name",
				children: tile.label
			}),
			/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("span", {
				className: "fr-agent-state",
				children: [w.icon ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(Icon, {
					name: w.icon,
					size: 12
				}) : null, w.text]
			})
		]
	});
}
function RunItYourself({ steps, lead }) {
	const cmds = manualCommands(steps);
	const [open, setOpen] = (0, import_react.useState)(false);
	return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
		className: "fr-agent-slow",
		children: [/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("p", {
			className: "fr-agent-line",
			children: [lead ? lead + " " : null, cmds ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)("button", {
				type: "button",
				className: "linklike",
				"aria-expanded": open,
				onClick: () => setOpen(!open),
				children: "Run it yourself"
			}) : null]
		}), open && cmds ? /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
			className: "fr-agent-cmds",
			children: [/* @__PURE__ */ (0, import_jsx_runtime.jsx)("pre", {
				className: "fr-agent-pre",
				children: cmds
			}), /* @__PURE__ */ (0, import_jsx_runtime.jsx)(Button, {
				size: "sm",
				icon: "copy",
				onClick: async () => {
					if (await copyText(cmds)) toast("Copied — paste it into a terminal");
				},
				children: "Copy"
			})]
		}) : null]
	});
}
function SignInPanel({ tile, busy }) {
	const [term, setTerm] = (0, import_react.useState)(false);
	const [keyOpen, setKeyOpen] = (0, import_react.useState)(false);
	const ready = tile.state === "sign-in";
	const name = tile.label;
	return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("section", {
		className: "fr-agent-panel",
		"aria-label": "Sign in to " + name,
		children: [
			/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("p", {
				className: "fr-agent-title",
				children: ["Sign in to ", name]
			}),
			ready ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
				className: "fr-agent-line",
				children: SIGN_IN_LINE
			}) : /* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
				className: "fr-agent-line",
				children: busy ? "Once it's installed, sign in. Here's what happens:" : "After the install, you sign in. Here's what happens:"
			}),
			!term ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)("ol", {
				className: "fr-agent-steps",
				children: signInSteps(tile.name).map((s) => /* @__PURE__ */ (0, import_jsx_runtime.jsx)("li", { children: s }, s))
			}) : null,
			term ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(SignInTerm, {
				provider: tile.name,
				onClose: () => setTerm(false)
			}) : /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
				className: "fr-agent-row",
				children: [/* @__PURE__ */ (0, import_jsx_runtime.jsx)(Button, {
					onClick: () => setTerm(true),
					disabled: !ready,
					title: ready ? void 0 : "Waits for the install",
					children: "Sign in"
				}), API_KEY_AGENTS.includes(tile.name) && !keyOpen ? /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("span", {
					className: "fr-agent-aside",
					children: [
						"Using an API key instead?",
						" ",
						/* @__PURE__ */ (0, import_jsx_runtime.jsx)("button", {
							type: "button",
							className: "linklike fr-agent-key",
							onClick: () => setKeyOpen(true),
							children: "Add a key"
						})
					]
				}) : null]
			}),
			keyOpen && !term ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(ApiKeyForm, {
				provider: tile.name,
				onCancel: () => setKeyOpen(false)
			}) : null,
			/* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
				className: "fr-agent-aside",
				children: GO_ON_LINE
			})
		]
	});
}
function SignInTerm({ provider, onClose }) {
	const host = (0, import_react.useRef)(null);
	const state = useWsTerm(host, loginTerminalPath(provider), true);
	const signedIn = useLoginWatch(provider);
	const closed = (0, import_react.useRef)(false);
	const close = (0, import_react.useCallback)(async () => {
		if (closed.current) return;
		closed.current = true;
		await closeLoginTerminal(provider);
		await refreshSetup(true);
		notifyConnectionsChanged();
		onClose();
	}, [provider, onClose]);
	(0, import_react.useEffect)(() => {
		if (!signedIn) return;
		const t = window.setTimeout(() => void close(), 1200);
		return () => window.clearTimeout(t);
	}, [signedIn, close]);
	(0, import_react.useEffect)(() => () => {
		if (!closed.current) closeLoginTerminal(provider);
	}, [provider]);
	const line = signedIn ? "Signed in." : state === "disconnected" ? "The terminal closed. If you didn't finish, close it and sign in again." : termStateText(state);
	const stop = (e) => e.stopPropagation();
	return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
		className: "fr-agent-signin",
		children: [
			/* @__PURE__ */ (0, import_jsx_runtime.jsx)("ol", {
				className: "fr-agent-steps",
				children: signInSteps(provider).map((s) => /* @__PURE__ */ (0, import_jsx_runtime.jsx)("li", { children: s }, s))
			}),
			/* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", {
				className: "fr-agent-term",
				ref: host,
				onKeyDown: stop
			}),
			/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
				className: "fr-agent-row",
				children: [
					/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("span", {
						className: "fr-agent-aside",
						role: "status",
						children: [
							signedIn ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(Icon, {
								name: "st-landed",
								size: 12
							}) : null,
							" ",
							line
						]
					}),
					/* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: "fr-grow" }),
					/* @__PURE__ */ (0, import_jsx_runtime.jsx)(Button, {
						variant: "quiet",
						size: "sm",
						onClick: () => void close(),
						children: signedIn ? "Done" : "Close"
					})
				]
			})
		]
	});
}
function ApiKeyForm({ provider, onCancel }) {
	const [key, setKey] = (0, import_react.useState)("");
	const [error, setError] = (0, import_react.useState)("");
	const [saving, setSaving] = (0, import_react.useState)(false);
	const save = async () => {
		if (!key.trim() || saving) return;
		setSaving(true);
		setError("");
		try {
			const cur = await api("/api/settings/auth-profiles");
			const mine = apiKeyProfile(provider, key);
			const others = (cur?.profiles || []).filter((p) => p.id !== mine.id);
			const r = await api("/api/settings/auth-profiles", {
				method: "PUT",
				json: {
					profiles: [...others, mine],
					default_profile: mine.id
				}
			});
			queryClient.setQueryData(["auth-profiles"], r);
			setKey("");
			onCancel();
		} catch (err) {
			setError(err.message || "Couldn't save the key");
		} finally {
			setSaving(false);
		}
	};
	return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
		className: "fr-agent-keyform",
		children: [/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
			className: "fr-agent-row",
			children: [
				/* @__PURE__ */ (0, import_jsx_runtime.jsx)(Field, {
					type: "password",
					className: "fr-agent-keyfield",
					value: key,
					onChange: setKey,
					label: agentName(provider) + " API key",
					placeholder: "Paste your " + agentName(provider) + " API key",
					autoComplete: "off",
					autoFocus: true,
					spellCheck: false,
					invalid: !!error,
					onKeyDown: (e) => {
						if (e.key === "Enter") {
							e.preventDefault();
							e.stopPropagation();
							save();
						} else if (e.key === "Escape") {
							e.stopPropagation();
							onCancel();
						}
					}
				}),
				/* @__PURE__ */ (0, import_jsx_runtime.jsx)(Button, {
					onClick: () => void save(),
					disabled: !key.trim() || saving,
					children: "Use this key"
				}),
				/* @__PURE__ */ (0, import_jsx_runtime.jsx)(Button, {
					variant: "quiet",
					onClick: onCancel,
					children: "Cancel"
				})
			]
		}), error ? /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("p", {
			className: "fr-agent-aside",
			role: "alert",
			children: [
				/* @__PURE__ */ (0, import_jsx_runtime.jsx)(Icon, {
					name: "st-failed",
					size: 12
				}),
				" Couldn't save the key: ",
				error
			]
		}) : /* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
			className: "fr-agent-aside",
			children: "Sessions use it instead of a sign-in. It stays on this computer."
		})]
	});
}
//#endregion
//#region src/components/firstrun/FirstRun.tsx
var STEP_BODIES = {
	1: StepAgent,
	2: null,
	3: null
};
function readyByDefault(step) {
	return step < 3;
}
function cardKey(e) {
	if (e.isComposing) return null;
	if (e.key === "Escape") return "skip";
	if (e.key !== "Enter" || e.altKey || e.shiftKey) return null;
	if (e.ctrlKey || e.metaKey || enterRunsVerb(e.target ?? null)) return "next";
	return null;
}
var HEIGHT_EASE_MS = 250;
function reducedMotion() {
	return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}
function FirstRun({ initialStep, onStep, onClose, inline }) {
	const [step, setStep] = (0, import_react.useState)(() => clampStep(initialStep));
	const [ready, setReady] = (0, import_react.useState)(() => readyByDefault(clampStep(initialStep)));
	const [busy, setBusy] = (0, import_react.useState)(false);
	const onNextRef = (0, import_react.useRef)(null);
	const card = (0, import_react.useRef)(null);
	const body = (0, import_react.useRef)(null);
	const uid = (0, import_react.useId)();
	useModalFocus(card);
	const go = (0, import_react.useCallback)((to) => {
		onNextRef.current = null;
		setReady(readyByDefault(to));
		setStep(to);
		onStep(to);
	}, [onStep]);
	const next = (0, import_react.useCallback)(async () => {
		if (!ready || busy) return;
		const work = onNextRef.current;
		if (work) {
			setBusy(true);
			let ok = false;
			try {
				ok = await work();
			} catch {
				ok = false;
			}
			setBusy(false);
			if (!ok) return;
		}
		if (step < 3) go(step + 1);
		else onClose("done");
	}, [
		ready,
		busy,
		step,
		go,
		onClose
	]);
	const back = () => {
		if (step > 1 && !busy) go(step - 1);
	};
	const skip = () => onClose("skipped");
	const onKeyDown = (e) => {
		const act = cardKey({
			...e,
			isComposing: e.nativeEvent.isComposing,
			target: e.target
		});
		if (act === "skip") {
			e.preventDefault();
			e.stopPropagation();
			skip();
		} else if (act === "next") {
			e.preventDefault();
			next();
		} else if (e.key === "Tab" && card.current) trapTab(e, card.current);
	};
	(0, import_react.useEffect)(() => {
		(body.current?.querySelector("input:not([disabled]), textarea:not([disabled])") ?? card.current)?.focus({ preventScroll: true });
	}, [step]);
	const lastHeight = (0, import_react.useRef)(null);
	(0, import_react.useLayoutEffect)(() => {
		const el = card.current;
		if (!el) return;
		const to = el.getBoundingClientRect().height;
		const from = lastHeight.current;
		lastHeight.current = to;
		if (from === null || Math.abs(from - to) < 2 || reducedMotion()) return;
		el.style.height = from + "px";
		el.style.overflow = "hidden";
		el.offsetHeight;
		el.style.transition = `height ${HEIGHT_EASE_MS}ms ease`;
		el.style.height = to + "px";
		const t = window.setTimeout(() => {
			el.style.height = "";
			el.style.transition = "";
			el.style.overflow = "";
		}, 280);
		return () => window.clearTimeout(t);
	}, [step]);
	const q = FIRST_RUN_QUESTIONS[step];
	const Body = STEP_BODIES[step];
	const setOnNext = (0, import_react.useCallback)((fn) => {
		onNextRef.current = fn;
	}, []);
	return /* @__PURE__ */ (0, import_jsx_runtime.jsx)(ModalPortal, {
		inline,
		children: /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", {
			className: "fr-layer",
			"data-step": step,
			children: /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
				ref: card,
				className: "fr-card",
				role: "dialog",
				"aria-modal": "true",
				"aria-labelledby": uid + "-q",
				"aria-describedby": uid + "-lead",
				tabIndex: -1,
				onKeyDown,
				children: [
					/* @__PURE__ */ (0, import_jsx_runtime.jsx)("ol", {
						className: "fr-stepper",
						"aria-label": `Step ${step} of 3`,
						children: FIRST_RUN_STEPS.map((name, i) => {
							const n = i + 1;
							return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("li", {
								className: "fr-st fr-st-" + (n === step ? "on" : n < step ? "done" : "todo"),
								"aria-current": n === step ? "step" : void 0,
								children: [/* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", {
									className: "fr-n",
									"aria-hidden": "true",
									children: n < step ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(Icon, {
										name: "check",
										size: 12
									}) : n
								}), name]
							}, name);
						})
					}),
					/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
						className: "fr-top",
						children: [
							step === 1 ? /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
								className: "fr-welcome",
								children: [/* @__PURE__ */ (0, import_jsx_runtime.jsx)("h1", {
									className: "fr-title",
									children: FIRST_RUN_WELCOME
								}), /* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
									className: "fr-line",
									children: FIRST_RUN_WELCOME_LINE
								})]
							}) : null,
							/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
								className: "fr-ask",
								children: [/* @__PURE__ */ (0, import_jsx_runtime.jsx)("h2", {
									className: "fr-q",
									id: uid + "-q",
									children: q.title
								}), /* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", {
									className: "fr-lead",
									id: uid + "-lead",
									children: q.lead
								})]
							}),
							Body ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", {
								className: "fr-body",
								ref: body,
								children: /* @__PURE__ */ (0, import_jsx_runtime.jsx)(Body, {
									step,
									setReady,
									setOnNext
								})
							}) : null
						]
					}),
					/* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", {
						className: "fr-foot",
						children: [
							step > 1 ? /* @__PURE__ */ (0, import_jsx_runtime.jsx)(Button, {
								variant: "quiet",
								icon: "chev-l",
								className: "fr-back",
								onClick: back,
								disabled: busy,
								children: "Back"
							}) : null,
							/* @__PURE__ */ (0, import_jsx_runtime.jsx)(Button, {
								variant: "quiet",
								className: "fr-skip",
								onClick: skip,
								title: "Skip setup · Esc",
								children: "Skip setup"
							}),
							/* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: "fr-grow" }),
							/* @__PURE__ */ (0, import_jsx_runtime.jsx)(Button, {
								variant: "primary",
								size: "lg",
								className: "fr-next",
								kbd: "Enter",
								"aria-keyshortcuts": "Enter",
								disabled: !ready || busy,
								onClick: () => void next(),
								children: step < 3 ? "Continue" : "Start"
							})
						]
					})
				]
			})
		})
	});
}
//#endregion
export { HEIGHT_EASE_MS, STEP_BODIES, cardKey, FirstRun as default, readyByDefault };
