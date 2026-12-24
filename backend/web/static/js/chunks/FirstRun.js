import { n as require_jsx_runtime, o as __toESM, r as require_react } from "./sprite.js";
import { Bn as FIRST_RUN_QUESTIONS, Br as Icon, Hn as FIRST_RUN_WELCOME, Mr as Button, Un as FIRST_RUN_WELCOME_LINE, Vn as FIRST_RUN_STEPS, _n as ModalPortal, bn as useModalFocus, qn as clampStep, vn as enterRunsVerb, yn as trapTab } from "../../app.js";
//#region src/components/firstrun/firstRun.css
var import_react = /* @__PURE__ */ __toESM(require_react(), 1);
//#endregion
//#region src/components/firstrun/FirstRun.tsx
var import_jsx_runtime = require_jsx_runtime();
var STEP_BODIES = {
	1: null,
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
