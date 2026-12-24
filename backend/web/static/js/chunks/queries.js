//#region \0rolldown/runtime.js
var __create = Object.create;
var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __getProtoOf = Object.getPrototypeOf;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __commonJSMin = (cb, mod) => () => (mod || (cb((mod = { exports: {} }).exports, mod), cb = null), mod.exports);
var __exportAll = (all, no_symbols) => {
	let target = {};
	for (var name in all) __defProp(target, name, {
		get: all[name],
		enumerable: true
	});
	if (!no_symbols) __defProp(target, Symbol.toStringTag, { value: "Module" });
	return target;
};
var __copyProps = (to, from, except, desc) => {
	if (from && typeof from === "object" || typeof from === "function") for (var keys = __getOwnPropNames(from), i = 0, n = keys.length, key; i < n; i++) {
		key = keys[i];
		if (!__hasOwnProp.call(to, key) && key !== except) __defProp(to, key, {
			get: ((k) => from[k]).bind(null, key),
			enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable
		});
	}
	return to;
};
var __toESM = (mod, isNodeMode, target) => (target = mod != null ? __create(__getProtoOf(mod)) : {}, __copyProps(isNodeMode || !mod || !mod.__esModule || !__hasOwnProp.call(mod, "default") ? __defProp(target, "default", {
	value: mod,
	enumerable: true
}) : target, mod));
//#endregion
//#region node_modules/react/cjs/react.production.js
/**
* @license React
* react.production.js
*
* Copyright (c) Meta Platforms, Inc. and affiliates.
*
* This source code is licensed under the MIT license found in the
* LICENSE file in the root directory of this source tree.
*/
var require_react_production = /* @__PURE__ */ __commonJSMin(((exports) => {
	var REACT_ELEMENT_TYPE = Symbol.for("react.transitional.element");
	var REACT_PORTAL_TYPE = Symbol.for("react.portal");
	var REACT_FRAGMENT_TYPE = Symbol.for("react.fragment");
	var REACT_STRICT_MODE_TYPE = Symbol.for("react.strict_mode");
	var REACT_PROFILER_TYPE = Symbol.for("react.profiler");
	var REACT_CONSUMER_TYPE = Symbol.for("react.consumer");
	var REACT_CONTEXT_TYPE = Symbol.for("react.context");
	var REACT_FORWARD_REF_TYPE = Symbol.for("react.forward_ref");
	var REACT_SUSPENSE_TYPE = Symbol.for("react.suspense");
	var REACT_MEMO_TYPE = Symbol.for("react.memo");
	var REACT_LAZY_TYPE = Symbol.for("react.lazy");
	var REACT_ACTIVITY_TYPE = Symbol.for("react.activity");
	var REACT_VIEW_TRANSITION_TYPE = Symbol.for("react.view_transition");
	var MAYBE_ITERATOR_SYMBOL = Symbol.iterator;
	function getIteratorFn(maybeIterable) {
		if (null === maybeIterable || "object" !== typeof maybeIterable) return null;
		maybeIterable = MAYBE_ITERATOR_SYMBOL && maybeIterable[MAYBE_ITERATOR_SYMBOL] || maybeIterable["@@iterator"];
		return "function" === typeof maybeIterable ? maybeIterable : null;
	}
	var ReactNoopUpdateQueue = {
		isMounted: function() {
			return !1;
		},
		enqueueForceUpdate: function() {},
		enqueueReplaceState: function() {},
		enqueueSetState: function() {}
	};
	var assign = Object.assign;
	var emptyObject = {};
	function Component(props, context, updater) {
		this.props = props;
		this.context = context;
		this.refs = emptyObject;
		this.updater = updater || ReactNoopUpdateQueue;
	}
	Component.prototype.isReactComponent = {};
	Component.prototype.setState = function(partialState, callback) {
		if ("object" !== typeof partialState && "function" !== typeof partialState && null != partialState) throw Error("takes an object of state variables to update or a function which returns an object of state variables.");
		this.updater.enqueueSetState(this, partialState, callback, "setState");
	};
	Component.prototype.forceUpdate = function(callback) {
		this.updater.enqueueForceUpdate(this, callback, "forceUpdate");
	};
	function ComponentDummy() {}
	ComponentDummy.prototype = Component.prototype;
	function PureComponent(props, context, updater) {
		this.props = props;
		this.context = context;
		this.refs = emptyObject;
		this.updater = updater || ReactNoopUpdateQueue;
	}
	var pureComponentPrototype = PureComponent.prototype = new ComponentDummy();
	pureComponentPrototype.constructor = PureComponent;
	assign(pureComponentPrototype, Component.prototype);
	pureComponentPrototype.isPureReactComponent = !0;
	var isArrayImpl = Array.isArray;
	function noop() {}
	var ReactSharedInternals = {
		H: null,
		A: null,
		T: null,
		S: null
	};
	var hasOwnProperty = Object.prototype.hasOwnProperty;
	function ReactElement(type, key, props) {
		var refProp = props.ref;
		return {
			$$typeof: REACT_ELEMENT_TYPE,
			type,
			key,
			ref: void 0 !== refProp ? refProp : null,
			props
		};
	}
	function cloneAndReplaceKey(oldElement, newKey) {
		return ReactElement(oldElement.type, newKey, oldElement.props);
	}
	function isValidElement(object) {
		return "object" === typeof object && null !== object && object.$$typeof === REACT_ELEMENT_TYPE;
	}
	function escape(key) {
		var escaperLookup = {
			"=": "=0",
			":": "=2"
		};
		return "$" + key.replace(/[=:]/g, function(match) {
			return escaperLookup[match];
		});
	}
	var userProvidedKeyEscapeRegex = /\/+/g;
	function getElementKey(element, index) {
		return "object" === typeof element && null !== element && null != element.key ? escape("" + element.key) : index.toString(36);
	}
	function resolveThenable(thenable) {
		switch (thenable.status) {
			case "fulfilled": return thenable.value;
			case "rejected": throw thenable.reason;
			default: switch ("string" === typeof thenable.status ? thenable.then(noop, noop) : (thenable.status = "pending", thenable.then(function(fulfilledValue) {
				"pending" === thenable.status && (thenable.status = "fulfilled", thenable.value = fulfilledValue);
			}, function(error) {
				"pending" === thenable.status && (thenable.status = "rejected", thenable.reason = error);
			})), thenable.status) {
				case "fulfilled": return thenable.value;
				case "rejected": throw thenable.reason;
			}
		}
		throw thenable;
	}
	function mapIntoArray(children, array, escapedPrefix, nameSoFar, callback) {
		var type = typeof children;
		if ("undefined" === type || "boolean" === type) children = null;
		var invokeCallback = !1;
		if (null === children) invokeCallback = !0;
		else switch (type) {
			case "bigint":
			case "string":
			case "number":
				invokeCallback = !0;
				break;
			case "object": switch (children.$$typeof) {
				case REACT_ELEMENT_TYPE:
				case REACT_PORTAL_TYPE:
					invokeCallback = !0;
					break;
				case REACT_LAZY_TYPE: return invokeCallback = children._init, mapIntoArray(invokeCallback(children._payload), array, escapedPrefix, nameSoFar, callback);
			}
		}
		if (invokeCallback) return callback = callback(children), invokeCallback = "" === nameSoFar ? "." + getElementKey(children, 0) : nameSoFar, isArrayImpl(callback) ? (escapedPrefix = "", null != invokeCallback && (escapedPrefix = invokeCallback.replace(userProvidedKeyEscapeRegex, "$&/") + "/"), mapIntoArray(callback, array, escapedPrefix, "", function(c) {
			return c;
		})) : null != callback && (isValidElement(callback) && (callback = cloneAndReplaceKey(callback, escapedPrefix + (null == callback.key || children && children.key === callback.key ? "" : ("" + callback.key).replace(userProvidedKeyEscapeRegex, "$&/") + "/") + invokeCallback)), array.push(callback)), 1;
		invokeCallback = 0;
		var nextNamePrefix = "" === nameSoFar ? "." : nameSoFar + ":";
		if (isArrayImpl(children)) for (var i = 0; i < children.length; i++) nameSoFar = children[i], type = nextNamePrefix + getElementKey(nameSoFar, i), invokeCallback += mapIntoArray(nameSoFar, array, escapedPrefix, type, callback);
		else if (i = getIteratorFn(children), "function" === typeof i) for (children = i.call(children), i = 0; !(nameSoFar = children.next()).done;) nameSoFar = nameSoFar.value, type = nextNamePrefix + getElementKey(nameSoFar, i++), invokeCallback += mapIntoArray(nameSoFar, array, escapedPrefix, type, callback);
		else if ("object" === type) {
			if ("function" === typeof children.then) return mapIntoArray(resolveThenable(children), array, escapedPrefix, nameSoFar, callback);
			array = String(children);
			throw Error("Objects are not valid as a React child (found: " + ("[object Object]" === array ? "object with keys {" + Object.keys(children).join(", ") + "}" : array) + "). If you meant to render a collection of children, use an array instead.");
		}
		return invokeCallback;
	}
	function mapChildren(children, func, context) {
		if (null == children) return children;
		var result = [], count = 0;
		mapIntoArray(children, result, "", "", function(child) {
			return func.call(context, child, count++);
		});
		return result;
	}
	function lazyInitializer(payload) {
		if (-1 === payload._status) {
			var ctor = payload._result, thenable = ctor();
			thenable.then(function(moduleObject) {
				if (0 === payload._status || -1 === payload._status) payload._status = 1, payload._result = moduleObject, void 0 === thenable.status && (thenable.status = "fulfilled", thenable.value = moduleObject);
			}, function(error) {
				if (0 === payload._status || -1 === payload._status) payload._status = 2, payload._result = error, void 0 === thenable.status && (thenable.status = "rejected", thenable.reason = error);
			});
			-1 === payload._status && (payload._status = 0, payload._result = thenable);
		}
		if (1 === payload._status) return payload._result.default;
		throw payload._result;
	}
	var reportGlobalError = "function" === typeof reportError ? reportError : function(error) {
		if ("object" === typeof window && "function" === typeof window.ErrorEvent) {
			var event = new window.ErrorEvent("error", {
				bubbles: !0,
				cancelable: !0,
				message: "object" === typeof error && null !== error && "string" === typeof error.message ? String(error.message) : String(error),
				error
			});
			if (!window.dispatchEvent(event)) return;
		} else if ("object" === typeof process && "function" === typeof process.emit) {
			process.emit("uncaughtException", error);
			return;
		}
		console.error(error);
	};
	function startTransition(scope) {
		var prevTransition = ReactSharedInternals.T, currentTransition = {};
		currentTransition.types = null !== prevTransition ? prevTransition.types : null;
		ReactSharedInternals.T = currentTransition;
		try {
			var returnValue = scope(), onStartTransitionFinish = ReactSharedInternals.S;
			null !== onStartTransitionFinish && onStartTransitionFinish(currentTransition, returnValue);
			"object" === typeof returnValue && null !== returnValue && "function" === typeof returnValue.then && returnValue.then(noop, reportGlobalError);
		} catch (error) {
			reportGlobalError(error);
		} finally {
			null !== prevTransition && null !== currentTransition.types && (prevTransition.types = currentTransition.types), ReactSharedInternals.T = prevTransition;
		}
	}
	function addTransitionType(type) {
		var transition = ReactSharedInternals.T;
		if (null !== transition) {
			var transitionTypes = transition.types;
			null === transitionTypes ? transition.types = [type] : -1 === transitionTypes.indexOf(type) && transitionTypes.push(type);
		} else startTransition(addTransitionType.bind(null, type));
	}
	var Children = {
		map: mapChildren,
		forEach: function(children, forEachFunc, forEachContext) {
			mapChildren(children, function() {
				forEachFunc.apply(this, arguments);
			}, forEachContext);
		},
		count: function(children) {
			var n = 0;
			mapChildren(children, function() {
				n++;
			});
			return n;
		},
		toArray: function(children) {
			return mapChildren(children, function(child) {
				return child;
			}) || [];
		},
		only: function(children) {
			if (!isValidElement(children)) throw Error("React.Children.only expected to receive a single React element child.");
			return children;
		}
	};
	exports.Activity = REACT_ACTIVITY_TYPE;
	exports.Children = Children;
	exports.Component = Component;
	exports.Fragment = REACT_FRAGMENT_TYPE;
	exports.Profiler = REACT_PROFILER_TYPE;
	exports.PureComponent = PureComponent;
	exports.StrictMode = REACT_STRICT_MODE_TYPE;
	exports.Suspense = REACT_SUSPENSE_TYPE;
	exports.ViewTransition = REACT_VIEW_TRANSITION_TYPE;
	exports.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE = ReactSharedInternals;
	exports.__COMPILER_RUNTIME = {
		__proto__: null,
		c: function(size) {
			return ReactSharedInternals.H.useMemoCache(size);
		}
	};
	exports.addTransitionType = addTransitionType;
	exports.cache = function(fn) {
		return function() {
			return fn.apply(null, arguments);
		};
	};
	exports.cacheSignal = function() {
		return null;
	};
	exports.cloneElement = function(element, config, children) {
		if (null === element || void 0 === element) throw Error("The argument must be a React element, but you passed " + element + ".");
		var props = assign({}, element.props), key = element.key;
		if (null != config) for (propName in void 0 !== config.key && (key = "" + config.key), config) !hasOwnProperty.call(config, propName) || "key" === propName || "__self" === propName || "__source" === propName || "ref" === propName && void 0 === config.ref || (props[propName] = config[propName]);
		var propName = arguments.length - 2;
		if (1 === propName) props.children = children;
		else if (1 < propName) {
			for (var childArray = Array(propName), i = 0; i < propName; i++) childArray[i] = arguments[i + 2];
			props.children = childArray;
		}
		return ReactElement(element.type, key, props);
	};
	exports.createContext = function(defaultValue) {
		defaultValue = {
			$$typeof: REACT_CONTEXT_TYPE,
			_currentValue: defaultValue,
			_currentValue2: defaultValue,
			_threadCount: 0,
			Provider: null,
			Consumer: null
		};
		defaultValue.Provider = defaultValue;
		defaultValue.Consumer = {
			$$typeof: REACT_CONSUMER_TYPE,
			_context: defaultValue
		};
		return defaultValue;
	};
	exports.createElement = function(type, config, children) {
		var propName, props = {}, key = null;
		if (null != config) for (propName in void 0 !== config.key && (key = "" + config.key), config) hasOwnProperty.call(config, propName) && "key" !== propName && "__self" !== propName && "__source" !== propName && (props[propName] = config[propName]);
		var childrenLength = arguments.length - 2;
		if (1 === childrenLength) props.children = children;
		else if (1 < childrenLength) {
			for (var childArray = Array(childrenLength), i = 0; i < childrenLength; i++) childArray[i] = arguments[i + 2];
			props.children = childArray;
		}
		if (type && type.defaultProps) for (propName in childrenLength = type.defaultProps, childrenLength) void 0 === props[propName] && (props[propName] = childrenLength[propName]);
		return ReactElement(type, key, props);
	};
	exports.createRef = function() {
		return { current: null };
	};
	exports.forwardRef = function(render) {
		return {
			$$typeof: REACT_FORWARD_REF_TYPE,
			render
		};
	};
	exports.isValidElement = isValidElement;
	exports.lazy = function(ctor) {
		return {
			$$typeof: REACT_LAZY_TYPE,
			_payload: {
				_status: -1,
				_result: ctor
			},
			_init: lazyInitializer
		};
	};
	exports.memo = function(type, compare) {
		return {
			$$typeof: REACT_MEMO_TYPE,
			type,
			compare: void 0 === compare ? null : compare
		};
	};
	exports.startTransition = startTransition;
	exports.unstable_useCacheRefresh = function() {
		return ReactSharedInternals.H.useCacheRefresh();
	};
	exports.use = function(usable) {
		return ReactSharedInternals.H.use(usable);
	};
	exports.useActionState = function(action, initialState, permalink) {
		return ReactSharedInternals.H.useActionState(action, initialState, permalink);
	};
	exports.useCallback = function(callback, deps) {
		return ReactSharedInternals.H.useCallback(callback, deps);
	};
	exports.useContext = function(Context) {
		return ReactSharedInternals.H.useContext(Context);
	};
	exports.useDebugValue = function() {};
	exports.useDeferredValue = function(value, initialValue) {
		return ReactSharedInternals.H.useDeferredValue(value, initialValue);
	};
	exports.useEffect = function(create, deps) {
		return ReactSharedInternals.H.useEffect(create, deps);
	};
	exports.useEffectEvent = function(callback) {
		return ReactSharedInternals.H.useEffectEvent(callback);
	};
	exports.useId = function() {
		return ReactSharedInternals.H.useId();
	};
	exports.useImperativeHandle = function(ref, create, deps) {
		return ReactSharedInternals.H.useImperativeHandle(ref, create, deps);
	};
	exports.useInsertionEffect = function(create, deps) {
		return ReactSharedInternals.H.useInsertionEffect(create, deps);
	};
	exports.useLayoutEffect = function(create, deps) {
		return ReactSharedInternals.H.useLayoutEffect(create, deps);
	};
	exports.useMemo = function(create, deps) {
		return ReactSharedInternals.H.useMemo(create, deps);
	};
	exports.useOptimistic = function(passthrough, reducer) {
		return ReactSharedInternals.H.useOptimistic(passthrough, reducer);
	};
	exports.useReducer = function(reducer, initialArg, init) {
		return ReactSharedInternals.H.useReducer(reducer, initialArg, init);
	};
	exports.useRef = function(initialValue) {
		return ReactSharedInternals.H.useRef(initialValue);
	};
	exports.useState = function(initialState) {
		return ReactSharedInternals.H.useState(initialState);
	};
	exports.useSyncExternalStore = function(subscribe, getSnapshot, getServerSnapshot) {
		return ReactSharedInternals.H.useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
	};
	exports.useTransition = function() {
		return ReactSharedInternals.H.useTransition();
	};
	exports.version = "19.3.1";
}));
//#endregion
//#region node_modules/react/index.js
var require_react = /* @__PURE__ */ __commonJSMin(((exports, module) => {
	module.exports = require_react_production();
}));
//#endregion
//#region node_modules/@tanstack/react-query/build/modern/IsRestoringProvider.js
var import_react = /* @__PURE__ */ __toESM(require_react(), 1);
var IsRestoringContext = import_react.createContext(false);
var useIsRestoring = () => import_react.useContext(IsRestoringContext);
IsRestoringContext.Provider;
//#endregion
//#region node_modules/react/cjs/react-jsx-runtime.production.js
/**
* @license React
* react-jsx-runtime.production.js
*
* Copyright (c) Meta Platforms, Inc. and affiliates.
*
* This source code is licensed under the MIT license found in the
* LICENSE file in the root directory of this source tree.
*/
var require_react_jsx_runtime_production = /* @__PURE__ */ __commonJSMin(((exports) => {
	var REACT_ELEMENT_TYPE = Symbol.for("react.transitional.element");
	var REACT_FRAGMENT_TYPE = Symbol.for("react.fragment");
	function jsxProd(type, config, maybeKey) {
		var key = null;
		void 0 !== maybeKey && (key = "" + maybeKey);
		void 0 !== config.key && (key = "" + config.key);
		if ("key" in config) {
			maybeKey = {};
			for (var propName in config) "key" !== propName && (maybeKey[propName] = config[propName]);
		} else maybeKey = config;
		config = maybeKey.ref;
		return {
			$$typeof: REACT_ELEMENT_TYPE,
			type,
			key,
			ref: void 0 !== config ? config : null,
			props: maybeKey
		};
	}
	exports.Fragment = REACT_FRAGMENT_TYPE;
	exports.jsx = jsxProd;
	exports.jsxs = jsxProd;
}));
//#endregion
//#region node_modules/react/jsx-runtime.js
var require_jsx_runtime = /* @__PURE__ */ __commonJSMin(((exports, module) => {
	module.exports = require_react_jsx_runtime_production();
}));
//#endregion
//#region node_modules/@tanstack/react-query/build/modern/QueryClientProvider.js
var import_jsx_runtime = require_jsx_runtime();
var QueryClientContext = import_react.createContext(void 0);
var useQueryClient = (queryClient) => {
	const client = import_react.useContext(QueryClientContext);
	if (queryClient) return queryClient;
	if (!client) throw new Error("No QueryClient set, use QueryClientProvider to set one");
	return client;
};
var QueryClientProvider = ({ client, children }) => {
	import_react.useEffect(() => {
		client.mount();
		return () => {
			client.unmount();
		};
	}, [client]);
	return /* @__PURE__ */ (0, import_jsx_runtime.jsx)(QueryClientContext.Provider, {
		value: client,
		children
	});
};
//#endregion
//#region node_modules/@tanstack/react-query/build/modern/QueryErrorResetBoundary.js
function createValue() {
	let isReset = false;
	return {
		clearReset: () => {
			isReset = false;
		},
		reset: () => {
			isReset = true;
		},
		isReset: () => {
			return isReset;
		}
	};
}
var QueryErrorResetBoundaryContext = import_react.createContext(createValue());
var useQueryErrorResetBoundary = () => import_react.useContext(QueryErrorResetBoundaryContext);
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/subscribable.js
var Subscribable = class {
	constructor() {
		this.listeners = /* @__PURE__ */ new Set();
		this.subscribe = this.subscribe.bind(this);
	}
	subscribe(listener) {
		this.listeners.add(listener);
		this.onSubscribe();
		return () => {
			this.listeners.delete(listener);
			this.onUnsubscribe();
		};
	}
	hasListeners() {
		return this.listeners.size > 0;
	}
	onSubscribe() {}
	onUnsubscribe() {}
};
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/focusManager.js
var FocusManager = class extends Subscribable {
	#focused;
	#cleanup;
	#setup;
	constructor() {
		super();
		this.#setup = (onFocus) => {
			if (typeof window !== "undefined" && window.addEventListener) {
				const listener = () => onFocus();
				window.addEventListener("visibilitychange", listener, false);
				return () => {
					window.removeEventListener("visibilitychange", listener);
				};
			}
		};
	}
	onSubscribe() {
		if (!this.#cleanup) this.setEventListener(this.#setup);
	}
	onUnsubscribe() {
		if (!this.hasListeners()) {
			this.#cleanup?.();
			this.#cleanup = void 0;
		}
	}
	setEventListener(setup) {
		this.#setup = setup;
		this.#cleanup?.();
		this.#cleanup = setup((focused) => {
			if (typeof focused === "boolean") this.setFocused(focused);
			else this.onFocus();
		});
	}
	setFocused(focused) {
		if (this.#focused !== focused) {
			this.#focused = focused;
			this.onFocus();
		}
	}
	onFocus() {
		const isFocused = this.isFocused();
		this.listeners.forEach((listener) => {
			listener(isFocused);
		});
	}
	isFocused() {
		if (typeof this.#focused === "boolean") return this.#focused;
		return globalThis.document?.visibilityState !== "hidden";
	}
};
var focusManager = new FocusManager();
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/timeoutManager.js
var defaultTimeoutProvider = {
	setTimeout: (callback, delay) => setTimeout(callback, delay),
	clearTimeout: (timeoutId) => clearTimeout(timeoutId),
	setInterval: (callback, delay) => setInterval(callback, delay),
	clearInterval: (intervalId) => clearInterval(intervalId)
};
var TimeoutManager = class {
	#provider = defaultTimeoutProvider;
	#providerCalled = false;
	setTimeoutProvider(provider) {
		this.#provider = provider;
	}
	setTimeout(callback, delay) {
		return this.#provider.setTimeout(callback, delay);
	}
	clearTimeout(timeoutId) {
		this.#provider.clearTimeout(timeoutId);
	}
	setInterval(callback, delay) {
		return this.#provider.setInterval(callback, delay);
	}
	clearInterval(intervalId) {
		this.#provider.clearInterval(intervalId);
	}
};
var timeoutManager = new TimeoutManager();
function systemSetTimeoutZero(callback) {
	setTimeout(callback, 0);
}
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/utils.js
var isServer$1 = typeof window === "undefined" || "Deno" in globalThis;
function noop() {}
function functionalUpdate(updater, input) {
	return typeof updater === "function" ? updater(input) : updater;
}
function isValidTimeout(value) {
	return typeof value === "number" && value >= 0 && value !== Infinity;
}
function timeUntilStale(updatedAt, staleTime) {
	return Math.max(updatedAt + (staleTime || 0) - Date.now(), 0);
}
function resolveQueryValue(value, query) {
	return typeof value === "function" ? value(query) : value;
}
function matchQuery(filters, query) {
	const { type = "all", exact, fetchStatus, predicate, queryKey, stale } = filters;
	if (queryKey) {
		if (exact) {
			if (query.queryHash !== hashQueryKeyByOptions(queryKey, query.options)) return false;
		} else if (!partialMatchKey(query.queryKey, queryKey)) return false;
	}
	if (type !== "all") {
		const isActive = query.isActive();
		if (type === "active" && !isActive) return false;
		if (type === "inactive" && isActive) return false;
	}
	if (typeof stale === "boolean" && query.isStale() !== stale) return false;
	if (fetchStatus && fetchStatus !== query.state.fetchStatus) return false;
	if (predicate && !predicate(query)) return false;
	return true;
}
function matchMutation(filters, mutation) {
	const { exact, status, predicate, mutationKey } = filters;
	if (mutationKey) {
		if (!mutation.options.mutationKey) return false;
		if (exact) {
			if (hashKey(mutation.options.mutationKey) !== hashKey(mutationKey)) return false;
		} else if (!partialMatchKey(mutation.options.mutationKey, mutationKey)) return false;
	}
	if (status && mutation.state.status !== status) return false;
	if (predicate && !predicate(mutation)) return false;
	return true;
}
function hashQueryKeyByOptions(queryKey, options) {
	return (options?.queryKeyHashFn || hashKey)(queryKey);
}
function hashKey(queryKey) {
	return JSON.stringify(queryKey, (_, val) => isPlainObject(val) ? Object.keys(val).sort().reduce((result, key) => {
		result[key] = val[key];
		return result;
	}, {}) : val);
}
function partialMatchKey(a, b) {
	if (a === b) return true;
	if (typeof a !== typeof b) return false;
	if (a && b && typeof a === "object" && typeof b === "object") {
		if (Array.isArray(a) !== Array.isArray(b)) return false;
		if (Array.isArray(a) && Array.isArray(b)) {
			if (b.length > a.length) return false;
			for (let i = 0; i < b.length; i++) if (!partialMatchKey(a[i], b[i])) return false;
			return true;
		}
		const bKeys = Object.keys(b);
		for (const key of bKeys) if (!partialMatchKey(a[key], b[key])) return false;
		return true;
	}
	return false;
}
var hasOwn = Object.prototype.hasOwnProperty;
function replaceEqualDeep(a, b, depth = 0) {
	if (a === b) return a;
	if (depth > 500) return b;
	const array = isPlainArray(a) && isPlainArray(b);
	if (!array && !(isPlainObject(a) && isPlainObject(b))) return b;
	const aSize = (array ? a : Object.keys(a)).length;
	const bItems = array ? b : Object.keys(b);
	const bSize = bItems.length;
	const copy = array ? new Array(bSize) : {};
	let equalItems = 0;
	for (let i = 0; i < bSize; i++) {
		const key = array ? i : bItems[i];
		const aItem = a[key];
		const bItem = b[key];
		if (aItem === bItem) {
			copy[key] = aItem;
			if (array ? i < aSize : hasOwn.call(a, key)) equalItems++;
			continue;
		}
		if (aItem === null || bItem === null || typeof aItem !== "object" || typeof bItem !== "object") {
			copy[key] = bItem;
			continue;
		}
		const v = replaceEqualDeep(aItem, bItem, depth + 1);
		copy[key] = v;
		if (v === aItem) equalItems++;
	}
	return aSize === bSize && equalItems === aSize ? a : copy;
}
function shallowEqualObjects(a, b) {
	if (!b || Object.keys(a).length !== Object.keys(b).length) return false;
	for (const key of Object.keys(a)) if (!hasOwn.call(b, key) || a[key] !== b[key]) return false;
	return true;
}
function isPlainArray(value) {
	return Array.isArray(value) && value.length === Object.keys(value).length;
}
function isPlainObject(o) {
	if (!hasObjectPrototype(o)) return false;
	const objectPrototype = Object.getPrototypeOf(o);
	const ctor = objectPrototype?.constructor;
	if (ctor === void 0) return true;
	if (typeof ctor !== "function") return false;
	const prot = ctor.prototype;
	if (!hasObjectPrototype(prot)) return false;
	if (!prot.hasOwnProperty("isPrototypeOf")) return false;
	if (objectPrototype !== Object.prototype) return false;
	return true;
}
function hasObjectPrototype(o) {
	return Object.prototype.toString.call(o) === "[object Object]";
}
function sleep(timeout) {
	return new Promise((resolve) => {
		timeoutManager.setTimeout(resolve, timeout);
	});
}
function replaceData(prevData, data, options) {
	if (typeof options.structuralSharing === "function") return options.structuralSharing(prevData, data);
	else if (options.structuralSharing !== false) return replaceEqualDeep(prevData, data);
	return data;
}
function keepPreviousData(previousData) {
	return previousData;
}
function addToArray(items, item, max, prepend) {
	const newItems = prepend ? [item, ...items] : [...items, item];
	if (max && newItems.length > max) return prepend ? newItems.slice(0, max) : newItems.slice(-max);
	return newItems;
}
var skipToken = Symbol();
function ensureQueryFn(options, fetchOptions) {
	if (!options.queryFn && fetchOptions?.initialPromise) return () => fetchOptions.initialPromise;
	if (!options.queryFn || options.queryFn === skipToken) return () => Promise.reject(/* @__PURE__ */ new Error(`Missing queryFn: '${options.queryHash}'`));
	return options.queryFn;
}
function shouldThrowError(throwOnError, params) {
	if (typeof throwOnError === "function") return throwOnError(...params);
	return !!throwOnError;
}
var fetchSignal = Symbol();
function addConsumeAwareSignal(object, getSignal, onCancelled, internalSignal) {
	let consumed = false;
	let signal;
	Object.defineProperties(object, {
		[fetchSignal]: { value: internalSignal },
		signal: {
			enumerable: true,
			get: () => {
				signal ??= getSignal();
				if (consumed) return signal;
				consumed = true;
				if (signal.aborted) onCancelled();
				else signal.addEventListener("abort", onCancelled, { once: true });
				return signal;
			}
		}
	});
	return object;
}
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/environmentManager.js
var isServerFn = () => isServer$1;
var isServer = () => isServerFn();
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/infiniteQueryBehavior.js
function infiniteQueryBehavior(pages) {
	return { onFetch: (context, query) => {
		const options = context.options;
		const direction = context.fetchOptions?.meta?.fetchMore?.direction;
		const oldPages = context.state.data?.pages || [];
		const oldPageParams = context.state.data?.pageParams || [];
		let result = {
			pages: [],
			pageParams: []
		};
		let currentPage = 0;
		const fetchFn = async () => {
			let cancelled = false;
			const signalContext = context;
			const addSignalProperty = (object) => {
				addConsumeAwareSignal(object, () => context.signal, () => cancelled = true, signalContext[fetchSignal]);
			};
			const queryFn = ensureQueryFn(context.options, context.fetchOptions);
			const fetchPage = async (data, param, previous) => {
				if (cancelled) return Promise.reject(context.signal.reason);
				if (param == null && data.pages.length) return Promise.resolve(data);
				const createQueryFnContext = () => {
					const queryFnContext = {
						client: context.client,
						queryKey: context.queryKey,
						pageParam: param,
						direction: previous ? "backward" : "forward",
						meta: context.options.meta
					};
					addSignalProperty(queryFnContext);
					return queryFnContext;
				};
				const queryFnContext = createQueryFnContext();
				const page = await queryFn(queryFnContext);
				const { maxPages } = context.options;
				return {
					pages: addToArray(data.pages, page, maxPages, previous),
					pageParams: addToArray(data.pageParams, param, maxPages, previous)
				};
			};
			if (direction && oldPages.length) {
				const previous = direction === "backward";
				const pageParamFn = previous ? getPreviousPageParam : getNextPageParam;
				const oldData = {
					pages: oldPages,
					pageParams: oldPageParams
				};
				result = await fetchPage(oldData, pageParamFn(options, oldData), previous);
			} else {
				const remainingPages = pages ?? oldPages.length;
				do {
					const param = currentPage === 0 ? oldPageParams[0] === void 0 ? options.initialPageParam : oldPageParams[0] : getNextPageParam(options, result);
					if (currentPage > 0 && param == null) break;
					result = await fetchPage(result, param);
					currentPage++;
				} while (currentPage < remainingPages);
			}
			return result;
		};
		if (context.options.persister) context.fetchFn = () => {
			return context.options.persister?.(fetchFn, {
				client: context.client,
				queryKey: context.queryKey,
				meta: context.options.meta,
				signal: context.signal
			}, query);
		};
		else context.fetchFn = fetchFn;
	} };
}
function getNextPageParam(options, { pages, pageParams }) {
	const lastIndex = pages.length - 1;
	return pages.length > 0 ? options.getNextPageParam(pages[lastIndex], pages, pageParams[lastIndex], pageParams) : void 0;
}
function getPreviousPageParam(options, { pages, pageParams }) {
	return pages.length > 0 ? options.getPreviousPageParam?.(pages[0], pages, pageParams[0], pageParams) : void 0;
}
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/notifyManager.js
var defaultScheduler = systemSetTimeoutZero;
function createNotifyManager() {
	let queue = [];
	let transactions = 0;
	let notifyFn = (callback) => {
		callback();
	};
	let batchNotifyFn = (callback) => {
		callback();
	};
	let scheduleFn = defaultScheduler;
	const schedule = (callback) => {
		if (transactions) queue.push(callback);
		else scheduleFn(() => {
			notifyFn(callback);
		});
	};
	const flush = () => {
		const originalQueue = queue;
		queue = [];
		if (originalQueue.length) scheduleFn(() => {
			batchNotifyFn(() => {
				originalQueue.forEach((callback) => {
					notifyFn(callback);
				});
			});
		});
	};
	return {
		batch: (callback) => {
			let result;
			transactions++;
			try {
				result = callback();
			} finally {
				transactions--;
				if (!transactions) flush();
			}
			return result;
		},
		batchCalls: (callback) => {
			return (...args) => {
				schedule(() => {
					callback(...args);
				});
			};
		},
		schedule,
		setNotifyFunction: (fn) => {
			notifyFn = fn;
		},
		setBatchNotifyFunction: (fn) => {
			batchNotifyFn = fn;
		},
		setScheduler: (fn) => {
			scheduleFn = fn;
		}
	};
}
var notifyManager = createNotifyManager();
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/removable.js
var Removable = class {
	#gcTimeout;
	destroy() {
		this.clearGcTimeout();
	}
	scheduleGc() {
		this.clearGcTimeout();
		if (isValidTimeout(this.gcTime)) this.#gcTimeout = timeoutManager.setTimeout(() => {
			this.optionalRemove();
		}, this.gcTime);
	}
	updateGcTime(newGcTime) {
		this.gcTime = Math.max(this.gcTime || 0, newGcTime ?? (isServer() ? Infinity : 3e5));
	}
	clearGcTimeout() {
		if (this.#gcTimeout !== void 0) {
			timeoutManager.clearTimeout(this.#gcTimeout);
			this.#gcTimeout = void 0;
		}
	}
};
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/onlineManager.js
var OnlineManager = class extends Subscribable {
	#online = true;
	#cleanup;
	#setup;
	constructor() {
		super();
		this.#setup = (onOnline) => {
			if (typeof window !== "undefined" && window.addEventListener) {
				const onlineListener = () => onOnline(true);
				const offlineListener = () => onOnline(false);
				window.addEventListener("online", onlineListener, false);
				window.addEventListener("offline", offlineListener, false);
				return () => {
					window.removeEventListener("online", onlineListener);
					window.removeEventListener("offline", offlineListener);
				};
			}
		};
	}
	onSubscribe() {
		if (!this.#cleanup) this.setEventListener(this.#setup);
	}
	onUnsubscribe() {
		if (!this.hasListeners()) {
			this.#cleanup?.();
			this.#cleanup = void 0;
		}
	}
	setEventListener(setup) {
		this.#setup = setup;
		this.#cleanup?.();
		this.#cleanup = setup(this.setOnline.bind(this));
	}
	setOnline(online) {
		if (this.#online !== online) {
			this.#online = online;
			this.listeners.forEach((listener) => {
				listener(online);
			});
		}
	}
	isOnline() {
		return this.#online;
	}
};
var onlineManager = new OnlineManager();
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/retryer.js
function defaultRetryDelay(failureCount) {
	return Math.min(1e3 * 2 ** failureCount, 3e4);
}
function canFetch(networkMode) {
	return (networkMode ?? "online") === "online" ? onlineManager.isOnline() : true;
}
var CancelledError = class extends Error {
	constructor(options) {
		super("CancelledError");
		this.revert = options?.revert;
		this.silent = options?.silent;
	}
};
function createRetryer(config) {
	let isRetryCancelled = false;
	let failureCount = 0;
	let continueFn;
	let status = "pending";
	let promiseResolve;
	let promiseReject;
	const promise = new Promise((resolve, reject) => {
		promiseResolve = resolve;
		promiseReject = reject;
	});
	promise.catch(noop);
	const isResolved = () => status !== "pending";
	const cancel = (cancelOptions) => {
		if (!isResolved()) {
			const error = new CancelledError(cancelOptions);
			reject(error);
			config.onCancel?.(error);
		}
	};
	const cancelRetry = () => {
		isRetryCancelled = true;
	};
	const continueRetry = () => {
		isRetryCancelled = false;
	};
	const canContinue = () => focusManager.isFocused() && (config.networkMode === "always" || onlineManager.isOnline()) && config.canRun();
	const canStart = () => canFetch(config.networkMode) && config.canRun();
	const resolve = (value) => {
		if (!isResolved()) {
			continueFn?.();
			status = "resolved";
			promiseResolve(value);
		}
	};
	const reject = (value) => {
		if (!isResolved()) {
			continueFn?.();
			status = "rejected";
			promiseReject(value);
		}
	};
	const pause = (canResume) => {
		return new Promise((continueResolve) => {
			continueFn = (value) => {
				if (isResolved() || canResume()) continueResolve(value);
			};
			config.onPause?.();
		}).then(() => {
			continueFn = void 0;
			if (!isResolved()) config.onContinue?.();
		});
	};
	const run = () => {
		if (isResolved()) return;
		let promiseOrValue;
		const initialPromise = failureCount === 0 ? config.initialPromise : void 0;
		try {
			promiseOrValue = initialPromise ?? config.fn();
		} catch (error) {
			promiseOrValue = Promise.reject(error);
		}
		Promise.resolve(promiseOrValue).then(resolve).catch((error) => {
			if (isResolved()) return;
			const retry = config.retry ?? (isServer() ? 0 : 3);
			const retryDelay = config.retryDelay ?? defaultRetryDelay;
			const delay = typeof retryDelay === "function" ? retryDelay(failureCount, error) : retryDelay;
			const shouldRetry = retry === true || typeof retry === "number" && failureCount < retry || typeof retry === "function" && retry(failureCount, error);
			if (isRetryCancelled || !shouldRetry) {
				reject(error);
				return;
			}
			failureCount++;
			config.onFail?.(failureCount, error);
			sleep(delay).then(() => {
				return isResolved() || canContinue() ? void 0 : pause(canContinue);
			}).then(() => {
				if (isRetryCancelled) reject(error);
				else run();
			});
		});
	};
	return {
		promise,
		status: () => status,
		cancel,
		continue: () => {
			continueFn?.();
			return promise;
		},
		cancelRetry,
		continueRetry,
		canStart,
		start: () => {
			if (canStart()) run();
			else pause(canStart).then(run);
			return promise;
		}
	};
}
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/query.js
var Query = class extends Removable {
	#queryType;
	#initialState;
	#revertState;
	#cache;
	#client;
	#retryer;
	#fetchPromise;
	#defaultOptions;
	#abortSignalConsumed;
	constructor(config) {
		super();
		this.#abortSignalConsumed = false;
		this.#defaultOptions = config.defaultOptions;
		this.setOptions(config.options);
		this.observers = [];
		this.#client = config.client;
		this.#cache = this.#client.getQueryCache();
		this.queryKey = config.queryKey;
		this.queryHash = config.queryHash;
		this.#initialState = getDefaultState$1(this.options);
		this.state = config.state ?? this.#initialState;
		this.scheduleGc();
	}
	get meta() {
		return this.options.meta;
	}
	get queryType() {
		return this.#queryType;
	}
	get promise() {
		return this.#retryer?.promise;
	}
	setOptions(options) {
		this.options = {
			...this.#defaultOptions,
			...options
		};
		if (options?._type) this.#queryType = options._type;
		this.updateGcTime(this.options.gcTime);
		if (this.state && this.state.data === void 0) {
			const defaultState = getDefaultState$1(this.options);
			if (defaultState.data !== void 0) {
				this.setState(successState(defaultState.data, defaultState.dataUpdatedAt));
				this.#initialState = defaultState;
			}
		}
	}
	optionalRemove() {
		if (!this.observers.length && this.state.fetchStatus === "idle") this.#cache.remove(this);
	}
	setData(newData, options) {
		const data = replaceData(this.state.data, newData, this.options);
		this.#dispatch({
			data,
			type: "success",
			dataUpdatedAt: options?.updatedAt,
			manual: options?.manual
		});
		return data;
	}
	setState(state) {
		this.#dispatch({
			type: "setState",
			state
		});
	}
	cancel(options) {
		const promise = this.#retryer?.promise;
		this.#retryer?.cancel(options);
		return promise ? promise.then(noop).catch(noop) : Promise.resolve();
	}
	destroy() {
		this.cancel({ silent: true });
		super.destroy();
	}
	get resetState() {
		return this.#initialState;
	}
	reset() {
		this.destroy();
		this.setState(this.resetState);
	}
	isActive() {
		return this.observers.some((observer) => resolveQueryValue(observer.options.enabled, this) !== false);
	}
	isDisabled() {
		if (this.getObserversCount() > 0) return !this.isActive();
		return this.options.queryFn === skipToken || !this.isFetched();
	}
	isFetched() {
		return this.state.dataUpdateCount + this.state.errorUpdateCount > 0;
	}
	isStatic() {
		if (this.state.data === void 0) return false;
		if (this.getObserversCount() > 0) return this.observers.some((observer) => resolveQueryValue(observer.options.staleTime, this) === "static");
		return false;
	}
	isStale() {
		if (this.getObserversCount() > 0) return this.observers.some((observer) => observer.getCurrentResult().isStale);
		return this.state.data === void 0 || this.state.isInvalidated;
	}
	isStaleByTime(staleTime = 0) {
		if (this.state.data === void 0) return true;
		if (staleTime === "static") return false;
		if (this.state.isInvalidated) return true;
		return !timeUntilStale(this.state.dataUpdatedAt, staleTime);
	}
	onFocus() {
		this.observers.find((x) => x.shouldFetchOnWindowFocus())?.refetch({ cancelRefetch: false });
		this.#retryer?.continue();
	}
	onOnline() {
		this.observers.find((x) => x.shouldFetchOnReconnect())?.refetch({ cancelRefetch: false });
		this.#retryer?.continue();
	}
	addObserver(observer) {
		if (!this.observers.includes(observer)) {
			this.observers.push(observer);
			this.clearGcTimeout();
			this.#cache.notify({
				type: "observerAdded",
				query: this,
				observer
			});
		}
	}
	removeObserver(observer) {
		const index = this.observers.indexOf(observer);
		if (index !== -1) {
			this.observers.splice(index, 1);
			if (!this.observers.length) {
				if (this.#retryer) {
					if (this.#abortSignalConsumed || this.state.fetchStatus === "paused" && this.state.status === "pending") this.#retryer.cancel({ revert: true });
					else this.#retryer.cancelRetry();
				}
				this.#scheduleGcIfCached();
			}
			this.#cache.notify({
				type: "observerRemoved",
				query: this,
				observer
			});
		}
	}
	getObserversCount() {
		return this.observers.length;
	}
	invalidate() {
		if (!this.state.isInvalidated) this.#dispatch({ type: "invalidate" });
	}
	async fetch(options, fetchOptions) {
		if (this.state.fetchStatus !== "idle" && this.#retryer?.status() !== "rejected") {
			if (this.state.data !== void 0 && fetchOptions?.cancelRefetch) this.cancel({ silent: true });
			else if (this.#retryer && this.#fetchPromise) {
				this.#retryer.continueRetry();
				return this.#fetchPromise;
			}
		}
		if (options) this.setOptions(options);
		if (!this.options.queryFn) {
			const observer = this.observers.find((x) => x.options.queryFn);
			if (observer) this.setOptions(observer.options);
		}
		const abortController = new AbortController();
		const addSignalProperty = (object) => {
			Object.defineProperties(object, {
				[fetchSignal]: {
					value: abortController.signal,
					enumerable: true
				},
				signal: {
					enumerable: true,
					get: () => {
						this.#abortSignalConsumed = true;
						return abortController.signal;
					}
				}
			});
		};
		const fetchFn = () => {
			const queryFn = ensureQueryFn(this.options, fetchOptions);
			const createQueryFnContext = () => {
				const queryFnContext = {
					client: this.#client,
					queryKey: this.queryKey,
					meta: this.meta
				};
				addSignalProperty(queryFnContext);
				return queryFnContext;
			};
			const queryFnContext = createQueryFnContext();
			this.#abortSignalConsumed = false;
			if (this.options.persister) return this.options.persister(queryFn, queryFnContext, this);
			return queryFn(queryFnContext);
		};
		const createFetchContext = () => {
			const context = {
				fetchOptions,
				options: this.options,
				queryKey: this.queryKey,
				client: this.#client,
				state: this.state,
				fetchFn
			};
			addSignalProperty(context);
			return context;
		};
		const context = createFetchContext();
		(this.#queryType === "infinite" ? infiniteQueryBehavior(this.options.pages) : this.options.behavior)?.onFetch(context, this);
		this.#revertState = this.state;
		if (this.state.fetchStatus === "idle" || this.state.fetchMeta !== context.fetchOptions?.meta) this.#dispatch({
			type: "fetch",
			meta: context.fetchOptions?.meta
		});
		const retryer = this.#retryer = createRetryer({
			initialPromise: fetchOptions?.initialPromise,
			fn: context.fetchFn,
			onCancel: (error) => {
				if (error instanceof CancelledError && error.revert) this.setState({
					...this.#revertState,
					fetchStatus: "idle"
				});
				abortController.abort();
			},
			onFail: (failureCount, error) => {
				this.#dispatch({
					type: "failed",
					failureCount,
					error
				});
			},
			onPause: () => {
				this.#dispatch({ type: "pause" });
			},
			onContinue: () => {
				this.#dispatch({ type: "continue" });
			},
			retry: context.options.retry,
			retryDelay: context.options.retryDelay,
			networkMode: context.options.networkMode,
			canRun: () => true
		});
		const fetchPromise = (async () => {
			try {
				const data = await retryer.promise;
				if (data === void 0) throw new Error(`${this.queryHash} data is undefined`);
				this.setData(data);
				this.#cache.config.onSuccess?.(data, this);
				this.#cache.config.onSettled?.(data, this.state.error, this);
				return data;
			} catch (error) {
				if (error instanceof CancelledError) {
					if (error.silent) {
						if (this.#retryer !== retryer && this.#fetchPromise) return this.#fetchPromise;
						throw error;
					} else if (error.revert) {
						if (this.state.data === void 0) throw error;
						return this.state.data;
					}
				}
				this.#dispatch({
					type: "error",
					error
				});
				this.#cache.config.onError?.(error, this);
				this.#cache.config.onSettled?.(this.state.data, error, this);
				throw error;
			} finally {
				if (this.#retryer === retryer) {
					this.#retryer = void 0;
					this.#fetchPromise = void 0;
				}
				this.#scheduleGcIfCached();
			}
		})();
		this.#fetchPromise = fetchPromise;
		retryer.start();
		return fetchPromise;
	}
	#scheduleGcIfCached() {
		if (this.#cache.get(this.queryHash) === this) this.scheduleGc();
	}
	#dispatch(action) {
		const reducer = (state) => {
			switch (action.type) {
				case "failed": return {
					...state,
					fetchFailureCount: action.failureCount,
					fetchFailureReason: action.error
				};
				case "pause": return {
					...state,
					fetchStatus: "paused"
				};
				case "continue": return {
					...state,
					fetchStatus: "fetching"
				};
				case "fetch": return {
					...state,
					...fetchState(state.data, this.options),
					fetchMeta: action.meta ?? null
				};
				case "success": {
					const newState = {
						...state,
						...successState(action.data, action.dataUpdatedAt),
						dataUpdateCount: state.dataUpdateCount + 1,
						...!action.manual && {
							fetchStatus: "idle",
							fetchFailureCount: 0,
							fetchFailureReason: null
						}
					};
					this.#revertState = action.manual ? newState : void 0;
					return newState;
				}
				case "error": {
					const error = action.error;
					return {
						...state,
						error,
						errorUpdateCount: state.errorUpdateCount + 1,
						errorUpdatedAt: Date.now(),
						fetchFailureCount: state.fetchFailureCount + 1,
						fetchFailureReason: error,
						fetchStatus: "idle",
						status: "error",
						isInvalidated: true
					};
				}
				case "invalidate": return {
					...state,
					isInvalidated: true
				};
				case "setState": return {
					...state,
					...action.state
				};
			}
		};
		this.state = reducer(this.state);
		notifyManager.batch(() => {
			this.observers.slice().forEach((observer) => {
				observer.onQueryUpdate();
			});
			this.#cache.notify({
				query: this,
				type: "updated",
				action
			});
		});
	}
};
function fetchState(data, options) {
	return {
		fetchFailureCount: 0,
		fetchFailureReason: null,
		fetchStatus: canFetch(options.networkMode) ? "fetching" : "paused",
		...data === void 0 && {
			error: null,
			status: "pending"
		}
	};
}
function successState(data, dataUpdatedAt) {
	return {
		data,
		dataUpdatedAt: dataUpdatedAt ?? Date.now(),
		error: null,
		isInvalidated: false,
		status: "success"
	};
}
function getDefaultState$1(options) {
	const data = typeof options.initialData === "function" ? options.initialData() : options.initialData;
	const hasData = data !== void 0;
	const initialDataUpdatedAt = hasData ? typeof options.initialDataUpdatedAt === "function" ? options.initialDataUpdatedAt() : options.initialDataUpdatedAt : 0;
	return {
		data,
		dataUpdateCount: 0,
		dataUpdatedAt: hasData ? initialDataUpdatedAt ?? Date.now() : 0,
		error: null,
		errorUpdateCount: 0,
		errorUpdatedAt: 0,
		fetchFailureCount: 0,
		fetchFailureReason: null,
		fetchMeta: null,
		isInvalidated: false,
		status: hasData ? "success" : "pending",
		fetchStatus: "idle"
	};
}
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/queryObserver.js
var QueryObserver = class extends Subscribable {
	#client;
	#currentQuery = void 0;
	#currentQueryInitialState = void 0;
	#currentResult = void 0;
	#currentResultOptions;
	#selectError;
	#selectFn;
	#selectInput;
	#selectResult;
	#lastQueryWithDefinedData;
	#staleTimeoutId;
	#refetchIntervalId;
	#currentRefetchInterval;
	#trackedProps = /* @__PURE__ */ new Set();
	constructor(client, options) {
		super();
		this.options = options;
		this.#client = client;
		this.#selectError = null;
		this.bindMethods();
		this.setOptions(options);
	}
	bindMethods() {
		this.refetch = this.refetch.bind(this);
	}
	onSubscribe() {
		if (this.listeners.size === 1) {
			this.#currentQuery.addObserver(this);
			if (shouldFetchOnMount(this.#currentQuery, this.options)) this.#executeFetch();
			else this.updateResult();
			this.#updateTimers();
		}
	}
	onUnsubscribe() {
		if (!this.hasListeners()) this.destroy();
	}
	shouldFetchOnReconnect() {
		return shouldFetchOn(this.#currentQuery, this.options, this.options.refetchOnReconnect);
	}
	shouldFetchOnWindowFocus() {
		return shouldFetchOn(this.#currentQuery, this.options, this.options.refetchOnWindowFocus);
	}
	destroy() {
		this.listeners = /* @__PURE__ */ new Set();
		this.#clearStaleTimeout();
		this.#clearRefetchInterval();
		this.#currentQuery.removeObserver(this);
	}
	setOptions(options) {
		const prevOptions = this.options;
		const prevQuery = this.#currentQuery;
		this.options = this.#client.defaultQueryOptions(options);
		if (this.options.enabled !== void 0 && typeof this.options.enabled !== "boolean" && typeof this.options.enabled !== "function" && typeof resolveQueryValue(this.options.enabled, this.#currentQuery) !== "boolean") throw new Error("Expected enabled to be a boolean or a callback that returns a boolean");
		this.#updateQuery();
		this.#currentQuery.setOptions(this.options);
		if (prevOptions._defaulted && !shallowEqualObjects(this.options, prevOptions)) this.#client.getQueryCache().notify({
			type: "observerOptionsUpdated",
			query: this.#currentQuery,
			observer: this
		});
		const mounted = this.hasListeners();
		if (mounted && shouldFetchOptionally(this.#currentQuery, prevQuery, this.options, prevOptions)) this.#executeFetch();
		this.updateResult();
		if (mounted && (this.#currentQuery !== prevQuery || resolveQueryValue(this.options.enabled, this.#currentQuery) !== resolveQueryValue(prevOptions.enabled, this.#currentQuery) || resolveQueryValue(this.options.staleTime, this.#currentQuery) !== resolveQueryValue(prevOptions.staleTime, this.#currentQuery))) this.#updateStaleTimeout();
		const nextRefetchInterval = this.#computeRefetchInterval();
		if (mounted && (this.#currentQuery !== prevQuery || resolveQueryValue(this.options.enabled, this.#currentQuery) !== resolveQueryValue(prevOptions.enabled, this.#currentQuery) || nextRefetchInterval !== this.#currentRefetchInterval)) this.#updateRefetchInterval(nextRefetchInterval);
	}
	getOptimisticResult(options) {
		const query = this.#client.getQueryCache().build(this.#client, options);
		const result = this.createResult(query, options);
		if (!shallowEqualObjects(this.getCurrentResult(), result)) {
			this.#currentResult = result;
			this.#currentResultOptions = options;
		}
		return result;
	}
	getCurrentResult() {
		return this.#currentResult;
	}
	trackResult(result, onPropTracked) {
		return new Proxy(result, { get: (target, key) => {
			this.trackProp(key);
			onPropTracked?.(key);
			return Reflect.get(target, key);
		} });
	}
	trackProp(key) {
		this.#trackedProps.add(key);
	}
	getCurrentQuery() {
		return this.#currentQuery;
	}
	refetch({ ...options } = {}) {
		return this.fetch({ ...options });
	}
	fetchOptimistic(options) {
		const defaultedOptions = this.#client.defaultQueryOptions(options);
		const query = this.#client.getQueryCache().build(this.#client, defaultedOptions);
		let unsubscribe = () => {};
		let resolveEarly;
		const cachePromise = new Promise((resolve) => {
			resolveEarly = resolve;
			unsubscribe = this.#client.getQueryCache().subscribe((event) => {
				if (event.type === "updated" && event.query.queryHash === query.queryHash && query.state.data !== void 0) {
					unsubscribe();
					resolve(this.createResult(query, defaultedOptions));
				}
			});
		});
		return Promise.race([query.fetch(defaultedOptions).then(() => {
			const result = this.createResult(query, defaultedOptions);
			resolveEarly?.(result);
			return result;
		}).finally(() => {
			unsubscribe();
		}), cachePromise]);
	}
	fetch(fetchOptions) {
		return this.#executeFetch({
			...fetchOptions,
			cancelRefetch: fetchOptions.cancelRefetch ?? true
		}).then(() => {
			this.updateResult();
			return this.#currentResult;
		});
	}
	#executeFetch(fetchOptions) {
		this.#updateQuery();
		let promise = this.#currentQuery.fetch(this.options, fetchOptions);
		if (!fetchOptions?.throwOnError) promise = promise.catch(noop);
		return promise;
	}
	#shouldScheduleTimer(timeout) {
		return !isServer() && resolveQueryValue(this.options.enabled, this.#currentQuery) !== false && isValidTimeout(timeout);
	}
	#updateStaleTimeout() {
		this.#clearStaleTimeout();
		const staleTime = resolveQueryValue(this.options.staleTime, this.#currentQuery);
		if (this.#currentResult.isStale || !this.#shouldScheduleTimer(staleTime)) return;
		const timeout = timeUntilStale(this.#currentResult.dataUpdatedAt, staleTime) + 1;
		this.#staleTimeoutId = timeoutManager.setTimeout(() => {
			if (!this.#currentResult.isStale) this.updateResult();
		}, timeout);
	}
	#computeRefetchInterval() {
		return resolveQueryValue(this.options.refetchInterval, this.#currentQuery) ?? false;
	}
	#updateRefetchInterval(nextInterval) {
		this.#clearRefetchInterval();
		this.#currentRefetchInterval = nextInterval;
		if (this.#currentRefetchInterval === 0 || !this.#shouldScheduleTimer(this.#currentRefetchInterval)) return;
		this.#refetchIntervalId = timeoutManager.setInterval(() => {
			if (this.options.refetchIntervalInBackground || focusManager.isFocused()) this.#executeFetch();
		}, this.#currentRefetchInterval);
	}
	#updateTimers() {
		this.#updateStaleTimeout();
		this.#updateRefetchInterval(this.#computeRefetchInterval());
	}
	#clearStaleTimeout() {
		if (this.#staleTimeoutId !== void 0) {
			timeoutManager.clearTimeout(this.#staleTimeoutId);
			this.#staleTimeoutId = void 0;
		}
	}
	#clearRefetchInterval() {
		if (this.#refetchIntervalId !== void 0) {
			timeoutManager.clearInterval(this.#refetchIntervalId);
			this.#refetchIntervalId = void 0;
		}
	}
	createResult(query, options) {
		const prevQuery = this.#currentQuery;
		const prevOptions = this.options;
		const prevResult = this.#currentResult;
		const prevResultOptions = this.#currentResultOptions;
		const queryInitialState = query !== prevQuery ? query.state : this.#currentQueryInitialState;
		const { state } = query;
		let newState = { ...state };
		let isPlaceholderData = false;
		let data;
		if (options._optimisticResults) {
			const mounted = this.hasListeners();
			const fetchOnMount = !mounted && shouldFetchOnMount(query, options);
			const fetchOptionally = mounted && shouldFetchOptionally(query, prevQuery, options, prevOptions);
			if (fetchOnMount || fetchOptionally) newState = {
				...newState,
				...fetchState(state.data, query.options)
			};
			if (options._optimisticResults === "isRestoring") newState.fetchStatus = "idle";
		}
		let { error, errorUpdatedAt, status } = newState;
		data = newState.data;
		let skipSelect = false;
		if (options.placeholderData !== void 0 && data === void 0 && status === "pending") {
			let placeholderData;
			const isMemoizedPlaceholder = prevResult?.isPlaceholderData && options.placeholderData === prevResultOptions?.placeholderData;
			if (isMemoizedPlaceholder) {
				placeholderData = prevResult.data;
				skipSelect = true;
			} else placeholderData = typeof options.placeholderData === "function" ? options.placeholderData(this.#lastQueryWithDefinedData?.state.data, this.#lastQueryWithDefinedData) : options.placeholderData;
			if (isMemoizedPlaceholder || placeholderData !== void 0) {
				status = "success";
				data = replaceData(options.select && !skipSelect ? this.#selectInput : prevResult?.data, placeholderData, options);
				isPlaceholderData = true;
			}
		}
		if (options.select && data !== void 0 && !skipSelect) {
			if (data === this.#selectInput && options.select === this.#selectFn) data = this.#selectResult;
			else try {
				this.#selectFn = options.select;
				this.#selectInput = data;
				data = options.select(data);
				data = replaceData(prevResult?.data, data, options);
				this.#selectResult = data;
				this.#selectError = null;
			} catch (selectError) {
				this.#selectError = selectError;
			}
		} else if (data === void 0) {
			this.#selectInput = void 0;
			this.#selectError = null;
		}
		if (this.#selectError) {
			error = this.#selectError;
			data = this.#selectResult;
			errorUpdatedAt = prevResult?.error === error ? prevResult.errorUpdatedAt : Date.now();
			status = "error";
			isPlaceholderData = false;
		}
		const isFetching = newState.fetchStatus === "fetching";
		const isPending = status === "pending";
		const isError = status === "error";
		const isLoading = isPending && isFetching;
		const hasData = data !== void 0;
		return {
			status,
			fetchStatus: newState.fetchStatus,
			isPending,
			isSuccess: status === "success",
			isError,
			isInitialLoading: isLoading,
			isLoading,
			data,
			dataUpdatedAt: newState.dataUpdatedAt,
			error,
			errorUpdatedAt,
			failureCount: newState.fetchFailureCount,
			failureReason: newState.fetchFailureReason,
			errorUpdateCount: newState.errorUpdateCount,
			isFetched: query.isFetched(),
			isFetchedAfterMount: newState.dataUpdateCount > queryInitialState.dataUpdateCount || newState.errorUpdateCount > queryInitialState.errorUpdateCount,
			isFetching,
			isRefetching: isFetching && !isPending,
			isLoadingError: isError && !hasData,
			isPaused: newState.fetchStatus === "paused",
			isPlaceholderData,
			isRefetchError: isError && hasData,
			isStale: isStale(query, options),
			refetch: this.refetch,
			isEnabled: resolveQueryValue(options.enabled, query) !== false
		};
	}
	updateResult() {
		const prevResult = this.#currentResult;
		const nextResult = this.createResult(this.#currentQuery, this.options);
		this.#currentResultOptions = this.options;
		if (this.#currentQuery.state.data !== void 0) this.#lastQueryWithDefinedData = this.#currentQuery;
		if (shallowEqualObjects(nextResult, prevResult)) return;
		this.#currentResult = nextResult;
		const shouldNotifyListeners = () => {
			if (!prevResult) return true;
			const { notifyOnChangeProps } = this.options;
			const notifyOnChangePropsValue = typeof notifyOnChangeProps === "function" ? notifyOnChangeProps() : notifyOnChangeProps;
			if (notifyOnChangePropsValue === "all" || !notifyOnChangePropsValue && !this.#trackedProps.size) return true;
			if (this.options.throwOnError && this.#currentResult.error !== prevResult.error) return true;
			for (const key of notifyOnChangePropsValue ?? this.#trackedProps) if (this.#currentResult[key] !== prevResult[key]) return true;
			return false;
		};
		const notifyListeners = shouldNotifyListeners();
		notifyManager.batch(() => {
			if (notifyListeners) this.listeners.forEach((listener) => {
				listener(this.#currentResult);
			});
			this.#client.getQueryCache().notify({
				query: this.#currentQuery,
				type: "observerResultsUpdated"
			});
		});
	}
	#updateQuery() {
		const query = this.#client.getQueryCache().build(this.#client, this.options);
		if (query === this.#currentQuery) return;
		const prevQuery = this.#currentQuery;
		this.#currentQuery = query;
		this.#currentQueryInitialState = query.state;
		if (this.hasListeners()) {
			prevQuery?.removeObserver(this);
			query.addObserver(this);
		}
	}
	onQueryUpdate() {
		this.updateResult();
		if (this.hasListeners()) this.#updateTimers();
	}
};
function shouldLoadOnMount(query, options) {
	return resolveQueryValue(options.enabled, query) !== false && query.state.data === void 0 && !(query.state.status === "error" && resolveQueryValue(options.retryOnMount, query) === false);
}
function shouldFetchOnMount(query, options) {
	return shouldLoadOnMount(query, options) || query.state.data !== void 0 && shouldFetchOn(query, options, options.refetchOnMount);
}
function shouldFetchOn(query, options, field) {
	if (resolveQueryValue(options.enabled, query) !== false && resolveQueryValue(options.staleTime, query) !== "static") {
		const value = resolveQueryValue(field, query);
		return value === "always" || value !== false && isStale(query, options);
	}
	return false;
}
function shouldFetchOptionally(query, prevQuery, options, prevOptions) {
	return (query !== prevQuery || resolveQueryValue(prevOptions.enabled, query) === false) && (!options.suspense || query.state.status !== "error") && isStale(query, options);
}
function isStale(query, options) {
	return resolveQueryValue(options.enabled, query) !== false && query.isStaleByTime(resolveQueryValue(options.staleTime, query));
}
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/mutation.js
var Mutation = class extends Removable {
	#client;
	#observers;
	#mutationCache;
	#retryer;
	constructor(config) {
		super();
		this.#client = config.client;
		this.mutationId = config.mutationId;
		this.#mutationCache = config.mutationCache;
		this.#observers = [];
		this.state = config.state || getDefaultState();
		this.setOptions(config.options);
		this.scheduleGc();
	}
	setOptions(options) {
		this.options = options;
		this.updateGcTime(this.options.gcTime);
	}
	get meta() {
		return this.options.meta;
	}
	addObserver(observer) {
		if (!this.#observers.includes(observer)) {
			this.#observers.push(observer);
			this.clearGcTimeout();
			this.#mutationCache.notify({
				type: "observerAdded",
				mutation: this,
				observer
			});
		}
	}
	removeObserver(observer) {
		this.#observers = this.#observers.filter((x) => x !== observer);
		if (this.#mutationCache.has(this)) this.scheduleGc();
		this.#mutationCache.notify({
			type: "observerRemoved",
			mutation: this,
			observer
		});
	}
	optionalRemove() {
		if (!this.#observers.length) {
			if (this.state.status === "pending") this.scheduleGc();
			else this.#mutationCache.remove(this);
		}
	}
	continue() {
		return this.#retryer?.continue() ?? (this.state.status === "pending" ? this.execute(this.state.variables) : Promise.resolve());
	}
	async execute(variables) {
		const onContinue = () => {
			this.#dispatch({ type: "continue" });
		};
		const mutationFnContext = {
			client: this.#client,
			meta: this.options.meta,
			mutationKey: this.options.mutationKey
		};
		const retryer = this.#retryer = createRetryer({
			fn: () => {
				if (!this.options.mutationFn) return Promise.reject(/* @__PURE__ */ new Error("No mutationFn found"));
				return this.options.mutationFn(variables, mutationFnContext);
			},
			onFail: (failureCount, error) => {
				this.#dispatch({
					type: "failed",
					failureCount,
					error
				});
			},
			onPause: () => {
				this.#dispatch({ type: "pause" });
			},
			onContinue,
			retry: this.options.retry ?? 0,
			retryDelay: this.options.retryDelay,
			networkMode: this.options.networkMode,
			canRun: () => this.#mutationCache.canRun(this)
		});
		const restored = this.state.status === "pending";
		const isPaused = !retryer.canStart();
		try {
			if (restored) onContinue();
			else {
				this.#dispatch({
					type: "pending",
					variables,
					isPaused
				});
				if (this.#mutationCache.config.onMutate) await this.#mutationCache.config.onMutate(variables, this, mutationFnContext);
				const context = await this.options.onMutate?.(variables, mutationFnContext);
				if (context !== this.state.context) this.#dispatch({
					type: "pending",
					context,
					variables,
					isPaused
				});
			}
			if (this.state.isPaused && retryer.canStart()) onContinue();
			const data = await retryer.start();
			await this.#mutationCache.config.onSuccess?.(data, variables, this.state.context, this, mutationFnContext);
			await this.options.onSuccess?.(data, variables, this.state.context, mutationFnContext);
			await this.#mutationCache.config.onSettled?.(data, null, this.state.variables, this.state.context, this, mutationFnContext);
			await this.options.onSettled?.(data, null, variables, this.state.context, mutationFnContext);
			this.#dispatch({
				type: "success",
				data
			});
			return data;
		} catch (error) {
			try {
				await this.#mutationCache.config.onError?.(error, variables, this.state.context, this, mutationFnContext);
			} catch (e) {
				Promise.reject(e);
			}
			try {
				await this.options.onError?.(error, variables, this.state.context, mutationFnContext);
			} catch (e) {
				Promise.reject(e);
			}
			try {
				await this.#mutationCache.config.onSettled?.(void 0, error, this.state.variables, this.state.context, this, mutationFnContext);
			} catch (e) {
				Promise.reject(e);
			}
			try {
				await this.options.onSettled?.(void 0, error, variables, this.state.context, mutationFnContext);
			} catch (e) {
				Promise.reject(e);
			}
			this.#dispatch({
				type: "error",
				error
			});
			throw error;
		} finally {
			if (this.#retryer === retryer) this.#retryer = void 0;
			this.#mutationCache.runNext(this);
		}
	}
	#dispatch(action) {
		const reducer = (state) => {
			switch (action.type) {
				case "failed": return {
					...state,
					failureCount: action.failureCount,
					failureReason: action.error
				};
				case "pause": return {
					...state,
					isPaused: true
				};
				case "continue": return {
					...state,
					isPaused: false
				};
				case "pending": return {
					...state,
					context: action.context,
					data: void 0,
					failureCount: 0,
					failureReason: null,
					error: null,
					isPaused: action.isPaused,
					status: "pending",
					variables: action.variables,
					submittedAt: Date.now()
				};
				case "success": return {
					...state,
					data: action.data,
					failureCount: 0,
					failureReason: null,
					error: null,
					status: "success",
					isPaused: false
				};
				case "error": return {
					...state,
					data: void 0,
					error: action.error,
					failureCount: state.failureCount + 1,
					failureReason: action.error,
					isPaused: false,
					status: "error"
				};
			}
		};
		this.state = reducer(this.state);
		notifyManager.batch(() => {
			this.#observers.forEach((observer) => {
				observer.onMutationUpdate(action);
			});
			this.#mutationCache.notify({
				mutation: this,
				type: "updated",
				action
			});
		});
	}
};
function getDefaultState() {
	return {
		context: void 0,
		data: void 0,
		error: null,
		failureCount: 0,
		failureReason: null,
		isPaused: false,
		status: "idle",
		variables: void 0,
		submittedAt: 0
	};
}
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/mutationCache.js
var MutationCache = class extends Subscribable {
	#mutations;
	#scopes;
	#mutationId;
	constructor(config = {}) {
		super();
		this.config = config;
		this.#mutations = /* @__PURE__ */ new Set();
		this.#scopes = /* @__PURE__ */ new Map();
		this.#mutationId = 0;
	}
	build(client, options, state) {
		const mutation = new Mutation({
			client,
			mutationCache: this,
			mutationId: ++this.#mutationId,
			options: client.defaultMutationOptions(options),
			state
		});
		this.add(mutation);
		return mutation;
	}
	add(mutation) {
		this.#mutations.add(mutation);
		const scope = scopeFor(mutation);
		if (typeof scope === "string") {
			const scopedMutations = this.#scopes.get(scope);
			if (scopedMutations) scopedMutations.push(mutation);
			else this.#scopes.set(scope, [mutation]);
		}
		this.notify({
			type: "added",
			mutation
		});
	}
	remove(mutation) {
		if (this.#mutations.delete(mutation)) {
			mutation.destroy();
			const scope = scopeFor(mutation);
			if (typeof scope === "string") {
				const scopedMutations = this.#scopes.get(scope);
				if (scopedMutations) {
					if (scopedMutations.length > 1) {
						const index = scopedMutations.indexOf(mutation);
						if (index !== -1) scopedMutations.splice(index, 1);
					} else if (scopedMutations[0] === mutation) this.#scopes.delete(scope);
				}
			}
		}
		this.notify({
			type: "removed",
			mutation
		});
	}
	has(mutation) {
		return this.#mutations.has(mutation);
	}
	canRun(mutation) {
		const scope = scopeFor(mutation);
		if (typeof scope === "string") {
			const firstPendingMutation = this.#scopes.get(scope)?.find((m) => m.state.status === "pending");
			return !firstPendingMutation || firstPendingMutation === mutation;
		} else return true;
	}
	runNext(mutation) {
		const scope = scopeFor(mutation);
		if (typeof scope === "string") return (this.#scopes.get(scope)?.find((m) => m !== mutation && m.state.isPaused))?.continue() ?? Promise.resolve();
		else return Promise.resolve();
	}
	clear() {
		notifyManager.batch(() => {
			const mutations = this.getAll();
			this.#mutations.clear();
			this.#scopes.clear();
			mutations.forEach((mutation) => mutation.destroy());
			mutations.forEach((mutation) => {
				this.notify({
					type: "removed",
					mutation
				});
			});
		});
	}
	getAll() {
		return Array.from(this.#mutations);
	}
	find(filters) {
		const defaultedFilters = {
			exact: true,
			...filters
		};
		return this.getAll().find((mutation) => matchMutation(defaultedFilters, mutation));
	}
	findAll(filters = {}) {
		return this.getAll().filter((mutation) => matchMutation(filters, mutation));
	}
	notify(event) {
		notifyManager.batch(() => {
			this.listeners.forEach((listener) => {
				listener(event);
			});
		});
	}
	resumePausedMutations() {
		const pausedMutations = this.getAll().filter((x) => x.state.isPaused);
		return notifyManager.batch(() => Promise.all(pausedMutations.map((mutation) => mutation.continue().catch(noop))));
	}
};
function scopeFor(mutation) {
	return mutation.options.scope?.id;
}
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/queryCache.js
var QueryCache = class extends Subscribable {
	#queries;
	constructor(config = {}) {
		super();
		this.config = config;
		this.#queries = /* @__PURE__ */ new Map();
	}
	build(client, options, state) {
		const queryKey = options.queryKey;
		const queryHash = options.queryHash ?? hashQueryKeyByOptions(queryKey, options);
		let query = this.get(queryHash);
		if (!query) {
			query = new Query({
				client,
				queryKey,
				queryHash,
				options: client.defaultQueryOptions(options),
				state,
				defaultOptions: client.getQueryDefaults(queryKey)
			});
			this.add(query);
		}
		return query;
	}
	add(query) {
		if (!this.#queries.has(query.queryHash)) {
			this.#queries.set(query.queryHash, query);
			this.notify({
				type: "added",
				query
			});
		}
	}
	remove(query) {
		if (this.#queries.get(query.queryHash) === query) {
			query.destroy();
			this.#queries.delete(query.queryHash);
			this.notify({
				type: "removed",
				query
			});
		}
	}
	clear() {
		notifyManager.batch(() => {
			this.getAll().forEach((query) => {
				this.remove(query);
			});
		});
	}
	get(queryHash) {
		return this.#queries.get(queryHash);
	}
	getAll() {
		return [...this.#queries.values()];
	}
	find(filters) {
		const defaultedFilters = {
			exact: true,
			...filters
		};
		return this.getAll().find((query) => matchQuery(defaultedFilters, query));
	}
	findAll(filters = {}) {
		const queries = this.getAll();
		return Object.keys(filters).length > 0 ? queries.filter((query) => matchQuery(filters, query)) : queries;
	}
	notify(event) {
		notifyManager.batch(() => {
			this.listeners.forEach((listener) => {
				listener(event);
			});
		});
	}
	onFocus() {
		notifyManager.batch(() => {
			this.getAll().forEach((query) => {
				query.onFocus();
			});
		});
	}
	onOnline() {
		notifyManager.batch(() => {
			this.getAll().forEach((query) => {
				query.onOnline();
			});
		});
	}
};
//#endregion
//#region node_modules/@tanstack/query-core/build/modern/queryClient.js
var QueryClient = class {
	#queryCache;
	#mutationCache;
	#defaultOptions;
	#queryDefaults;
	#mutationDefaults;
	#mountCount;
	#unsubscribeFocus;
	#unsubscribeOnline;
	constructor(config = {}) {
		this.#queryCache = config.queryCache || new QueryCache();
		this.#mutationCache = config.mutationCache || new MutationCache();
		this.#defaultOptions = config.defaultOptions || {};
		this.#queryDefaults = /* @__PURE__ */ new Map();
		this.#mutationDefaults = /* @__PURE__ */ new Map();
		this.#mountCount = 0;
	}
	mount() {
		this.#mountCount++;
		if (this.#mountCount !== 1) return;
		this.#unsubscribeFocus = focusManager.subscribe(async (focused) => {
			if (focused) {
				await this.resumePausedMutations();
				this.#queryCache.onFocus();
			}
		});
		this.#unsubscribeOnline = onlineManager.subscribe(async (online) => {
			if (online) {
				await this.resumePausedMutations();
				this.#queryCache.onOnline();
			}
		});
	}
	unmount() {
		this.#mountCount--;
		if (this.#mountCount !== 0) return;
		this.#unsubscribeFocus?.();
		this.#unsubscribeFocus = void 0;
		this.#unsubscribeOnline?.();
		this.#unsubscribeOnline = void 0;
	}
	isFetching(filters) {
		return this.#queryCache.findAll({
			...filters,
			fetchStatus: "fetching"
		}).length;
	}
	isMutating(filters) {
		return this.#mutationCache.findAll({
			...filters,
			status: "pending"
		}).length;
	}
	getQueryData(queryKey) {
		const options = this.defaultQueryOptions({ queryKey });
		return this.#queryCache.get(options.queryHash)?.state.data;
	}
	ensureQueryData(options) {
		const defaultedOptions = this.defaultQueryOptions(options);
		const query = this.#queryCache.build(this, defaultedOptions);
		const cachedData = query.state.data;
		if (cachedData === void 0) return this.fetchQuery(options);
		if (options.revalidateIfStale && query.isStaleByTime(resolveQueryValue(defaultedOptions.staleTime, query))) this.prefetchQuery(defaultedOptions);
		return Promise.resolve(cachedData);
	}
	getQueriesData(filters) {
		return this.#queryCache.findAll(filters).map(({ queryKey, state }) => {
			return [queryKey, state.data];
		});
	}
	setQueryData(queryKey, updater, options) {
		const defaultedOptions = this.defaultQueryOptions({ queryKey });
		const prevData = this.#queryCache.get(defaultedOptions.queryHash)?.state.data;
		const data = functionalUpdate(updater, prevData);
		if (data === void 0) return;
		return this.#queryCache.build(this, defaultedOptions).setData(data, {
			...options,
			manual: true
		});
	}
	setQueriesData(filters, updater, options) {
		return notifyManager.batch(() => this.#queryCache.findAll(filters).map(({ queryKey }) => [queryKey, this.setQueryData(queryKey, updater, options)]));
	}
	getQueryState(queryKey) {
		const options = this.defaultQueryOptions({ queryKey });
		return this.#queryCache.get(options.queryHash)?.state;
	}
	removeQueries(filters) {
		const queryCache = this.#queryCache;
		notifyManager.batch(() => {
			queryCache.findAll(filters).forEach((query) => {
				queryCache.remove(query);
			});
		});
	}
	resetQueries(filters, options) {
		const queryCache = this.#queryCache;
		return notifyManager.batch(() => {
			const matched = queryCache.findAll(filters);
			const queriesToRefetch = new Set(matched);
			matched.forEach((query) => {
				query.reset();
			});
			return this.refetchQueries({
				type: "active",
				predicate: (query) => queriesToRefetch.has(query)
			}, options);
		});
	}
	cancelQueries(filters, cancelOptions = {}) {
		const defaultedCancelOptions = {
			revert: true,
			...cancelOptions
		};
		const promises = notifyManager.batch(() => this.#queryCache.findAll(filters).map((query) => query.cancel(defaultedCancelOptions)));
		return Promise.all(promises).then(noop).catch(noop);
	}
	invalidateQueries(filters, options = {}) {
		return notifyManager.batch(() => {
			this.#queryCache.findAll(filters).forEach((query) => {
				query.invalidate();
			});
			if (filters?.refetchType === "none") return Promise.resolve();
			return this.refetchQueries({
				...filters,
				type: filters?.refetchType ?? filters?.type ?? "active"
			}, options);
		});
	}
	refetchQueries(filters, options = {}) {
		const fetchOptions = {
			...options,
			cancelRefetch: options.cancelRefetch ?? true
		};
		const promises = notifyManager.batch(() => this.#queryCache.findAll(filters).filter((query) => !query.isDisabled() && !query.isStatic()).map((query) => {
			let promise = query.fetch(void 0, fetchOptions);
			const isPaused = query.state.fetchStatus === "paused";
			if (!fetchOptions.throwOnError || isPaused) promise = promise.catch(noop);
			return isPaused ? Promise.resolve() : promise;
		}));
		return Promise.all(promises).then(noop);
	}
	async query(options) {
		const defaultedOptions = this.defaultQueryOptions(options);
		if (defaultedOptions.retry === void 0) defaultedOptions.retry = false;
		const query = this.#queryCache.build(this, defaultedOptions);
		const queryData = query.isStaleByTime(resolveQueryValue(defaultedOptions.staleTime, query)) ? await query.fetch(defaultedOptions) : query.state.data;
		const select = defaultedOptions.select;
		if (select) return select(queryData);
		return queryData;
	}
	fetchQuery(options) {
		const defaultedOptions = this.defaultQueryOptions(options);
		if (defaultedOptions.retry === void 0) defaultedOptions.retry = false;
		const query = this.#queryCache.build(this, defaultedOptions);
		return query.isStaleByTime(resolveQueryValue(defaultedOptions.staleTime, query)) ? query.fetch(defaultedOptions) : Promise.resolve(query.state.data);
	}
	prefetchQuery(options) {
		return this.fetchQuery(options).then(noop).catch(noop);
	}
	infiniteQuery(options) {
		options._type = "infinite";
		return this.query(options);
	}
	fetchInfiniteQuery(options) {
		options._type = "infinite";
		return this.fetchQuery(options);
	}
	prefetchInfiniteQuery(options) {
		return this.fetchInfiniteQuery(options).then(noop).catch(noop);
	}
	ensureInfiniteQueryData(options) {
		options._type = "infinite";
		return this.ensureQueryData(options);
	}
	resumePausedMutations() {
		if (onlineManager.isOnline()) return this.#mutationCache.resumePausedMutations();
		return Promise.resolve();
	}
	getQueryCache() {
		return this.#queryCache;
	}
	getMutationCache() {
		return this.#mutationCache;
	}
	getDefaultOptions() {
		return this.#defaultOptions;
	}
	setDefaultOptions(options) {
		this.#defaultOptions = options;
	}
	setQueryDefaults(queryKey, options) {
		this.#queryDefaults.set(hashKey(queryKey), {
			queryKey,
			defaultOptions: options
		});
	}
	getQueryDefaults(queryKey) {
		const defaults = [...this.#queryDefaults.values()];
		const result = {};
		defaults.forEach((queryDefault) => {
			if (partialMatchKey(queryKey, queryDefault.queryKey)) Object.assign(result, queryDefault.defaultOptions);
		});
		return result;
	}
	setMutationDefaults(mutationKey, options) {
		this.#mutationDefaults.set(hashKey(mutationKey), {
			mutationKey,
			defaultOptions: options
		});
	}
	getMutationDefaults(mutationKey) {
		const defaults = [...this.#mutationDefaults.values()];
		const result = {};
		defaults.forEach((queryDefault) => {
			if (partialMatchKey(mutationKey, queryDefault.mutationKey)) Object.assign(result, queryDefault.defaultOptions);
		});
		return result;
	}
	defaultQueryOptions(options) {
		if (options._defaulted) return options;
		const defaultedOptions = {
			...this.#defaultOptions.queries,
			...this.getQueryDefaults(options.queryKey),
			...options,
			_defaulted: true
		};
		if (!defaultedOptions.queryHash) defaultedOptions.queryHash = hashQueryKeyByOptions(defaultedOptions.queryKey, defaultedOptions);
		if (defaultedOptions.refetchOnReconnect === void 0) defaultedOptions.refetchOnReconnect = defaultedOptions.networkMode !== "always";
		if (defaultedOptions.throwOnError === void 0) defaultedOptions.throwOnError = !!defaultedOptions.suspense;
		if (!defaultedOptions.networkMode && defaultedOptions.persister) defaultedOptions.networkMode = "offlineFirst";
		if (defaultedOptions.queryFn === skipToken) defaultedOptions.enabled = false;
		return defaultedOptions;
	}
	defaultMutationOptions(options) {
		if (options?._defaulted) return options;
		return {
			...this.#defaultOptions.mutations,
			...options?.mutationKey && this.getMutationDefaults(options.mutationKey),
			...options,
			_defaulted: true
		};
	}
	clear() {
		this.#queryCache.clear();
		this.#mutationCache.clear();
	}
};
//#endregion
//#region node_modules/@tanstack/react-query/build/modern/errorBoundaryUtils.js
var ensurePreventErrorBoundaryRetry = (options, errorResetBoundary, query) => {
	const throwOnError = query?.state.status === "error" && typeof options.throwOnError === "function" ? shouldThrowError(options.throwOnError, [query.state.error, query]) : options.throwOnError;
	if (options.suspense || throwOnError) {
		if (!errorResetBoundary.isReset()) options.retryOnMount = false;
	}
};
var useClearResetErrorBoundary = (errorResetBoundary) => {
	import_react.useEffect(() => {
		errorResetBoundary.clearReset();
	}, [errorResetBoundary]);
};
var getHasError = ({ result, errorResetBoundary, throwOnError, query, suspense }) => {
	return result.isError && !errorResetBoundary.isReset() && !result.isFetching && query && (suspense && result.data === void 0 || shouldThrowError(throwOnError, [result.error, query]));
};
//#endregion
//#region node_modules/@tanstack/react-query/build/modern/suspense.js
var ensureSuspenseTimers = (defaultedOptions) => {
	if (defaultedOptions.suspense) {
		const MIN_SUSPENSE_TIME_MS = 1e3;
		const clamp = (value) => value === "static" ? value : Math.max(value ?? MIN_SUSPENSE_TIME_MS, MIN_SUSPENSE_TIME_MS);
		const originalStaleTime = defaultedOptions.staleTime;
		defaultedOptions.staleTime = typeof originalStaleTime === "function" ? (...args) => clamp(originalStaleTime(...args)) : clamp(originalStaleTime);
		if (typeof defaultedOptions.gcTime === "number") defaultedOptions.gcTime = Math.max(defaultedOptions.gcTime, MIN_SUSPENSE_TIME_MS);
	}
};
var shouldSuspend = (defaultedOptions, result) => defaultedOptions?.suspense && result.isPending;
var fetchOptimistic = (defaultedOptions, observer, errorResetBoundary) => observer.fetchOptimistic(defaultedOptions).catch(() => {
	errorResetBoundary.clearReset();
});
//#endregion
//#region node_modules/@tanstack/react-query/build/modern/useBaseQuery.js
function useBaseQuery(options, Observer, queryClient) {
	const isRestoring = useIsRestoring();
	const errorResetBoundary = useQueryErrorResetBoundary();
	const client = useQueryClient(queryClient);
	const defaultedOptions = client.defaultQueryOptions(options);
	const query = client.getQueryCache().get(defaultedOptions.queryHash);
	const subscribed = options.subscribed !== false;
	defaultedOptions._optimisticResults = isRestoring ? "isRestoring" : subscribed ? "optimistic" : void 0;
	ensureSuspenseTimers(defaultedOptions);
	ensurePreventErrorBoundaryRetry(defaultedOptions, errorResetBoundary, query);
	useClearResetErrorBoundary(errorResetBoundary);
	const [observer] = import_react.useState(() => new Observer(client, defaultedOptions));
	const result = observer.getOptimisticResult(defaultedOptions);
	import_react.useEffect(() => {
		observer.setOptions(defaultedOptions);
	}, [defaultedOptions, observer]);
	const shouldSubscribe = !isRestoring && subscribed;
	import_react.useSyncExternalStore(import_react.useCallback((onStoreChange) => {
		const unsubscribe = shouldSubscribe ? observer.subscribe(notifyManager.batchCalls(onStoreChange)) : noop;
		observer.updateResult();
		return unsubscribe;
	}, [observer, shouldSubscribe]), () => observer.getCurrentResult(), () => observer.getCurrentResult());
	if (shouldSuspend(defaultedOptions, result)) throw fetchOptimistic(defaultedOptions, observer, errorResetBoundary);
	if (getHasError({
		result,
		errorResetBoundary,
		throwOnError: defaultedOptions.throwOnError,
		query,
		suspense: defaultedOptions.suspense
	})) throw result.error;
	return !defaultedOptions.notifyOnChangeProps ? observer.trackResult(result) : result;
}
//#endregion
//#region node_modules/@tanstack/react-query/build/modern/useQuery.js
function useQuery(options, queryClient) {
	return useBaseQuery(options, QueryObserver, queryClient);
}
//#endregion
//#region node_modules/@xterm/xterm/lib/xterm.mjs
/**
* Copyright (c) 2014-2024 The xterm.js authors. All rights reserved.
* @license MIT
*
* Copyright (c) 2012-2013, Christopher Jeffrey (MIT License)
* @license MIT
*
* Originally forked from (with the author's permission):
*   Fabrice Bellard's javascript vt100 for jslinux:
*   http://bellard.org/jslinux/
*   Copyright (c) 2011 Fabrice Bellard
*/
var zs = Object.defineProperty;
var Rl = Object.getOwnPropertyDescriptor;
var Ll = (s, t) => {
	for (var e in t) zs(s, e, {
		get: t[e],
		enumerable: !0
	});
};
var M = (s, t, e, i) => {
	for (var r = i > 1 ? void 0 : i ? Rl(t, e) : t, n = s.length - 1, o; n >= 0; n--) (o = s[n]) && (r = (i ? o(t, e, r) : o(r)) || r);
	return i && r && zs(t, e, r), r;
};
var S = (s, t) => (e, i) => t(e, i, s);
var Gs = "Terminal input";
var mi = {
	get: () => Gs,
	set: (s) => Gs = s
};
var $s = "Too much output to announce, navigate to rows manually to read";
var _i = {
	get: () => $s,
	set: (s) => $s = s
};
function Al(s) {
	return s.replace(/\r?\n/g, "\r");
}
function kl(s, t) {
	return t ? "\x1B[200~" + s + "\x1B[201~" : s;
}
function Vs(s, t) {
	s.clipboardData && s.clipboardData.setData("text/plain", t.selectionText), s.preventDefault();
}
function qs(s, t, e, i) {
	if (s.stopPropagation(), s.clipboardData) Cn(s.clipboardData.getData("text/plain"), t, e, i);
}
function Cn(s, t, e, i) {
	s = Al(s), s = kl(s, e.decPrivateModes.bracketedPasteMode && i.rawOptions.ignoreBracketedPasteMode !== !0), e.triggerDataEvent(s, !0), t.value = "";
}
function Mn(s, t, e) {
	let i = e.getBoundingClientRect(), r = s.clientX - i.left - 10, n = s.clientY - i.top - 10;
	t.style.width = "20px", t.style.height = "20px", t.style.left = `${r}px`, t.style.top = `${n}px`, t.style.zIndex = "1000", t.focus();
}
function Pn(s, t, e, i, r) {
	Mn(s, t, e), r && i.rightClickSelect(s), t.value = i.selectionText, t.select();
}
function Ce(s) {
	return s > 65535 ? (s -= 65536, String.fromCharCode((s >> 10) + 55296) + String.fromCharCode(s % 1024 + 56320)) : String.fromCharCode(s);
}
function It(s, t = 0, e = s.length) {
	let i = "";
	for (let r = t; r < e; ++r) {
		let n = s[r];
		n > 65535 ? (n -= 65536, i += String.fromCharCode((n >> 10) + 55296) + String.fromCharCode(n % 1024 + 56320)) : i += String.fromCharCode(n);
	}
	return i;
}
var er = class {
	constructor() {
		this._interim = 0;
	}
	clear() {
		this._interim = 0;
	}
	decode(t, e) {
		let i = t.length;
		if (!i) return 0;
		let r = 0, n = 0;
		if (this._interim) {
			let o = t.charCodeAt(n++);
			56320 <= o && o <= 57343 ? e[r++] = (this._interim - 55296) * 1024 + o - 56320 + 65536 : (e[r++] = this._interim, e[r++] = o), this._interim = 0;
		}
		for (let o = n; o < i; ++o) {
			let l = t.charCodeAt(o);
			if (55296 <= l && l <= 56319) {
				if (++o >= i) return this._interim = l, r;
				let a = t.charCodeAt(o);
				56320 <= a && a <= 57343 ? e[r++] = (l - 55296) * 1024 + a - 56320 + 65536 : (e[r++] = l, e[r++] = a);
				continue;
			}
			l !== 65279 && (e[r++] = l);
		}
		return r;
	}
};
var tr = class {
	constructor() {
		this.interim = /* @__PURE__ */ new Uint8Array(3);
	}
	clear() {
		this.interim.fill(0);
	}
	decode(t, e) {
		let i = t.length;
		if (!i) return 0;
		let r = 0, n, o, l, a, u = 0, h = 0;
		if (this.interim[0]) {
			let _ = !1, p = this.interim[0];
			p &= (p & 224) === 192 ? 31 : (p & 240) === 224 ? 15 : 7;
			let m = 0, f;
			for (; (f = this.interim[++m] & 63) && m < 4;) p <<= 6, p |= f;
			let A = (this.interim[0] & 224) === 192 ? 2 : (this.interim[0] & 240) === 224 ? 3 : 4, R = A - m;
			for (; h < R;) {
				if (h >= i) return 0;
				if (f = t[h++], (f & 192) !== 128) {
					h--, _ = !0;
					break;
				} else this.interim[m++] = f, p <<= 6, p |= f & 63;
			}
			_ || (A === 2 ? p < 128 ? h-- : e[r++] = p : A === 3 ? p < 2048 || p >= 55296 && p <= 57343 || p === 65279 || (e[r++] = p) : p < 65536 || p > 1114111 || (e[r++] = p)), this.interim.fill(0);
		}
		let c = i - 4, d = h;
		for (; d < i;) {
			for (; d < c && !((n = t[d]) & 128) && !((o = t[d + 1]) & 128) && !((l = t[d + 2]) & 128) && !((a = t[d + 3]) & 128);) e[r++] = n, e[r++] = o, e[r++] = l, e[r++] = a, d += 4;
			if (n = t[d++], n < 128) e[r++] = n;
			else if ((n & 224) === 192) {
				if (d >= i) return this.interim[0] = n, r;
				if (o = t[d++], (o & 192) !== 128) {
					d--;
					continue;
				}
				if (u = (n & 31) << 6 | o & 63, u < 128) {
					d--;
					continue;
				}
				e[r++] = u;
			} else if ((n & 240) === 224) {
				if (d >= i) return this.interim[0] = n, r;
				if (o = t[d++], (o & 192) !== 128) {
					d--;
					continue;
				}
				if (d >= i) return this.interim[0] = n, this.interim[1] = o, r;
				if (l = t[d++], (l & 192) !== 128) {
					d--;
					continue;
				}
				if (u = (n & 15) << 12 | (o & 63) << 6 | l & 63, u < 2048 || u >= 55296 && u <= 57343 || u === 65279) continue;
				e[r++] = u;
			} else if ((n & 248) === 240) {
				if (d >= i) return this.interim[0] = n, r;
				if (o = t[d++], (o & 192) !== 128) {
					d--;
					continue;
				}
				if (d >= i) return this.interim[0] = n, this.interim[1] = o, r;
				if (l = t[d++], (l & 192) !== 128) {
					d--;
					continue;
				}
				if (d >= i) return this.interim[0] = n, this.interim[1] = o, this.interim[2] = l, r;
				if (a = t[d++], (a & 192) !== 128) {
					d--;
					continue;
				}
				if (u = (n & 7) << 18 | (o & 63) << 12 | (l & 63) << 6 | a & 63, u < 65536 || u > 1114111) continue;
				e[r++] = u;
			}
		}
		return r;
	}
};
var ir = "";
var we = " ";
var De = class s {
	constructor() {
		this.fg = 0;
		this.bg = 0;
		this.extended = new rt();
	}
	static toColorRGB(t) {
		return [
			t >>> 16 & 255,
			t >>> 8 & 255,
			t & 255
		];
	}
	static fromColorRGB(t) {
		return (t[0] & 255) << 16 | (t[1] & 255) << 8 | t[2] & 255;
	}
	clone() {
		let t = new s();
		return t.fg = this.fg, t.bg = this.bg, t.extended = this.extended.clone(), t;
	}
	isInverse() {
		return this.fg & 67108864;
	}
	isBold() {
		return this.fg & 134217728;
	}
	isUnderline() {
		return this.hasExtendedAttrs() && this.extended.underlineStyle !== 0 ? 1 : this.fg & 268435456;
	}
	isBlink() {
		return this.fg & 536870912;
	}
	isInvisible() {
		return this.fg & 1073741824;
	}
	isItalic() {
		return this.bg & 67108864;
	}
	isDim() {
		return this.bg & 134217728;
	}
	isStrikethrough() {
		return this.fg & 2147483648;
	}
	isProtected() {
		return this.bg & 536870912;
	}
	isOverline() {
		return this.bg & 1073741824;
	}
	getFgColorMode() {
		return this.fg & 50331648;
	}
	getBgColorMode() {
		return this.bg & 50331648;
	}
	isFgRGB() {
		return (this.fg & 50331648) === 50331648;
	}
	isBgRGB() {
		return (this.bg & 50331648) === 50331648;
	}
	isFgPalette() {
		return (this.fg & 50331648) === 16777216 || (this.fg & 50331648) === 33554432;
	}
	isBgPalette() {
		return (this.bg & 50331648) === 16777216 || (this.bg & 50331648) === 33554432;
	}
	isFgDefault() {
		return (this.fg & 50331648) === 0;
	}
	isBgDefault() {
		return (this.bg & 50331648) === 0;
	}
	isAttributeDefault() {
		return this.fg === 0 && this.bg === 0;
	}
	getFgColor() {
		switch (this.fg & 50331648) {
			case 16777216:
			case 33554432: return this.fg & 255;
			case 50331648: return this.fg & 16777215;
			default: return -1;
		}
	}
	getBgColor() {
		switch (this.bg & 50331648) {
			case 16777216:
			case 33554432: return this.bg & 255;
			case 50331648: return this.bg & 16777215;
			default: return -1;
		}
	}
	hasExtendedAttrs() {
		return this.bg & 268435456;
	}
	updateExtended() {
		this.extended.isEmpty() ? this.bg &= -268435457 : this.bg |= 268435456;
	}
	getUnderlineColor() {
		if (this.bg & 268435456 && ~this.extended.underlineColor) switch (this.extended.underlineColor & 50331648) {
			case 16777216:
			case 33554432: return this.extended.underlineColor & 255;
			case 50331648: return this.extended.underlineColor & 16777215;
			default: return this.getFgColor();
		}
		return this.getFgColor();
	}
	getUnderlineColorMode() {
		return this.bg & 268435456 && ~this.extended.underlineColor ? this.extended.underlineColor & 50331648 : this.getFgColorMode();
	}
	isUnderlineColorRGB() {
		return this.bg & 268435456 && ~this.extended.underlineColor ? (this.extended.underlineColor & 50331648) === 50331648 : this.isFgRGB();
	}
	isUnderlineColorPalette() {
		return this.bg & 268435456 && ~this.extended.underlineColor ? (this.extended.underlineColor & 50331648) === 16777216 || (this.extended.underlineColor & 50331648) === 33554432 : this.isFgPalette();
	}
	isUnderlineColorDefault() {
		return this.bg & 268435456 && ~this.extended.underlineColor ? (this.extended.underlineColor & 50331648) === 0 : this.isFgDefault();
	}
	getUnderlineStyle() {
		return this.fg & 268435456 ? this.bg & 268435456 ? this.extended.underlineStyle : 1 : 0;
	}
	getUnderlineVariantOffset() {
		return this.extended.underlineVariantOffset;
	}
};
var rt = class s {
	constructor(t = 0, e = 0) {
		this._ext = 0;
		this._urlId = 0;
		this._ext = t, this._urlId = e;
	}
	get ext() {
		return this._urlId ? this._ext & -469762049 | this.underlineStyle << 26 : this._ext;
	}
	set ext(t) {
		this._ext = t;
	}
	get underlineStyle() {
		return this._urlId ? 5 : (this._ext & 469762048) >> 26;
	}
	set underlineStyle(t) {
		this._ext &= -469762049, this._ext |= t << 26 & 469762048;
	}
	get underlineColor() {
		return this._ext & 67108863;
	}
	set underlineColor(t) {
		this._ext &= -67108864, this._ext |= t & 67108863;
	}
	get urlId() {
		return this._urlId;
	}
	set urlId(t) {
		this._urlId = t;
	}
	get underlineVariantOffset() {
		let t = (this._ext & 3758096384) >> 29;
		return t < 0 ? t ^ 4294967288 : t;
	}
	set underlineVariantOffset(t) {
		this._ext &= 536870911, this._ext |= t << 29 & 3758096384;
	}
	clone() {
		return new s(this._ext, this._urlId);
	}
	isEmpty() {
		return this.underlineStyle === 0 && this._urlId === 0;
	}
};
var q = class s extends De {
	constructor() {
		super(...arguments);
		this.content = 0;
		this.fg = 0;
		this.bg = 0;
		this.extended = new rt();
		this.combinedData = "";
	}
	static fromCharData(e) {
		let i = new s();
		return i.setFromCharData(e), i;
	}
	isCombined() {
		return this.content & 2097152;
	}
	getWidth() {
		return this.content >> 22;
	}
	getChars() {
		return this.content & 2097152 ? this.combinedData : this.content & 2097151 ? Ce(this.content & 2097151) : "";
	}
	getCode() {
		return this.isCombined() ? this.combinedData.charCodeAt(this.combinedData.length - 1) : this.content & 2097151;
	}
	setFromCharData(e) {
		this.fg = e[0], this.bg = 0;
		let i = !1;
		if (e[1].length > 2) i = !0;
		else if (e[1].length === 2) {
			let r = e[1].charCodeAt(0);
			if (55296 <= r && r <= 56319) {
				let n = e[1].charCodeAt(1);
				56320 <= n && n <= 57343 ? this.content = (r - 55296) * 1024 + n - 56320 + 65536 | e[2] << 22 : i = !0;
			} else i = !0;
		} else this.content = e[1].charCodeAt(0) | e[2] << 22;
		i && (this.combinedData = e[1], this.content = 2097152 | e[2] << 22);
	}
	getAsCharData() {
		return [
			this.fg,
			this.getChars(),
			this.getWidth(),
			this.getCode()
		];
	}
};
var js = "di$target";
var Hn = "di$dependencies";
var Fn = /* @__PURE__ */ new Map();
function Xs(s) {
	return s[Hn] || [];
}
function ie(s) {
	if (Fn.has(s)) return Fn.get(s);
	let t = function(e, i, r) {
		if (arguments.length !== 3) throw new Error("@IServiceName-decorator can only be used to decorate a parameter");
		Pl(t, e, r);
	};
	return t._id = s, Fn.set(s, t), t;
}
function Pl(s, t, e) {
	t[js] === t ? t[Hn].push({
		id: s,
		index: e
	}) : (t[Hn] = [{
		id: s,
		index: e
	}], t[js] = t);
}
var F = ie("BufferService");
var rr = ie("CoreMouseService");
var ge = ie("CoreService");
var Zs = ie("CharsetService");
var xt = ie("InstantiationService");
var nr = ie("LogService");
var H = ie("OptionsService");
var sr = ie("OscLinkService");
var Js = ie("UnicodeService");
var Be = ie("DecorationService");
var wt = class {
	constructor(t, e, i) {
		this._bufferService = t;
		this._optionsService = e;
		this._oscLinkService = i;
	}
	provideLinks(t, e) {
		let i = this._bufferService.buffer.lines.get(t - 1);
		if (!i) {
			e(void 0);
			return;
		}
		let r = [], n = this._optionsService.rawOptions.linkHandler, o = new q(), l = i.getTrimmedLength(), a = -1, u = -1, h = !1;
		for (let c = 0; c < l; c++) if (!(u === -1 && !i.hasContent(c))) {
			if (i.loadCell(c, o), o.hasExtendedAttrs() && o.extended.urlId) if (u === -1) {
				u = c, a = o.extended.urlId;
				continue;
			} else h = o.extended.urlId !== a;
			else u !== -1 && (h = !0);
			if (h || u !== -1 && c === l - 1) {
				let d = this._oscLinkService.getLinkData(a)?.uri;
				if (d) {
					let _ = {
						start: {
							x: u + 1,
							y: t
						},
						end: {
							x: c + (!h && c === l - 1 ? 1 : 0),
							y: t
						}
					}, p = !1;
					if (!n?.allowNonHttpProtocols) try {
						let m = new URL(d);
						["http:", "https:"].includes(m.protocol) || (p = !0);
					} catch {
						p = !0;
					}
					p || r.push({
						text: d,
						range: _,
						activate: (m, f) => n ? n.activate(m, f, _) : Ol(m, f),
						hover: (m, f) => n?.hover?.(m, f, _),
						leave: (m, f) => n?.leave?.(m, f, _)
					});
				}
				h = !1, o.hasExtendedAttrs() && o.extended.urlId ? (u = c, a = o.extended.urlId) : (u = -1, a = -1);
			}
		}
		e(r);
	}
};
wt = M([
	S(0, F),
	S(1, H),
	S(2, sr)
], wt);
function Ol(s, t) {
	if (confirm(`Do you want to navigate to ${t}?

WARNING: This link could potentially be dangerous`)) {
		let i = window.open();
		if (i) {
			try {
				i.opener = null;
			} catch {}
			i.location.href = t;
		} else console.warn("Opening link blocked as opener could not be cleared");
	}
}
var nt = ie("CharSizeService");
var ae = ie("CoreBrowserService");
var Dt = ie("MouseService");
var ce = ie("RenderService");
var Qs = ie("SelectionService");
var or = ie("CharacterJoinerService");
var Re = ie("ThemeService");
var lr = ie("LinkProviderService");
var Wn = class {
	constructor() {
		this.listeners = [], this.unexpectedErrorHandler = function(t) {
			setTimeout(() => {
				throw t.stack ? ar.isErrorNoTelemetry(t) ? new ar(t.message + `

` + t.stack) : /* @__PURE__ */ new Error(t.message + `

` + t.stack) : t;
			}, 0);
		};
	}
	addListener(t) {
		return this.listeners.push(t), () => {
			this._removeListener(t);
		};
	}
	emit(t) {
		this.listeners.forEach((e) => {
			e(t);
		});
	}
	_removeListener(t) {
		this.listeners.splice(this.listeners.indexOf(t), 1);
	}
	setUnexpectedErrorHandler(t) {
		this.unexpectedErrorHandler = t;
	}
	getUnexpectedErrorHandler() {
		return this.unexpectedErrorHandler;
	}
	onUnexpectedError(t) {
		this.unexpectedErrorHandler(t), this.emit(t);
	}
	onUnexpectedExternalError(t) {
		this.unexpectedErrorHandler(t);
	}
};
var Bl = new Wn();
function Lt(s) {
	Nl(s) || Bl.onUnexpectedError(s);
}
var Un = "Canceled";
function Nl(s) {
	return s instanceof bi ? !0 : s instanceof Error && s.name === Un && s.message === Un;
}
var bi = class extends Error {
	constructor() {
		super(Un), this.name = this.message;
	}
};
function eo(s) {
	return s ? /* @__PURE__ */ new Error(`Illegal argument: ${s}`) : /* @__PURE__ */ new Error("Illegal argument");
}
var ar = class s extends Error {
	constructor(t) {
		super(t), this.name = "CodeExpectedError";
	}
	static fromError(t) {
		if (t instanceof s) return t;
		let e = new s();
		return e.message = t.message, e.stack = t.stack, e;
	}
	static isErrorNoTelemetry(t) {
		return t.name === "CodeExpectedError";
	}
};
var Rt = class s extends Error {
	constructor(t) {
		super(t || "An unexpected bug occurred."), Object.setPrototypeOf(this, s.prototype);
	}
};
function Fl(s, t, e = 0, i = s.length) {
	let r = e, n = i;
	for (; r < n;) {
		let o = Math.floor((r + n) / 2);
		t(s[o]) ? r = o + 1 : n = o;
	}
	return r - 1;
}
var cr = class cr {
	constructor(t) {
		this._array = t;
		this._findLastMonotonousLastIdx = 0;
	}
	findLastMonotonous(t) {
		if (cr.assertInvariants) {
			if (this._prevFindLastPredicate) {
				for (let i of this._array) if (this._prevFindLastPredicate(i) && !t(i)) throw new Error("MonotonousArray: current predicate must be weaker than (or equal to) the previous predicate.");
			}
			this._prevFindLastPredicate = t;
		}
		let e = Fl(this._array, t, this._findLastMonotonousLastIdx);
		return this._findLastMonotonousLastIdx = e + 1, e === -1 ? void 0 : this._array[e];
	}
};
cr.assertInvariants = !1;
function Se(s, t = 0) {
	return s[s.length - (1 + t)];
}
var ro;
((l) => {
	function s(a) {
		return a < 0;
	}
	l.isLessThan = s;
	function t(a) {
		return a <= 0;
	}
	l.isLessThanOrEqual = t;
	function e(a) {
		return a > 0;
	}
	l.isGreaterThan = e;
	function i(a) {
		return a === 0;
	}
	l.isNeitherLessOrGreaterThan = i, l.greaterThan = 1, l.lessThan = -1, l.neitherLessOrGreaterThan = 0;
})(ro ||= {});
function no(s, t) {
	return (e, i) => t(s(e), s(i));
}
var so = (s, t) => s - t;
var At = class At {
	constructor(t) {
		this.iterate = t;
	}
	forEach(t) {
		this.iterate((e) => (t(e), !0));
	}
	toArray() {
		let t = [];
		return this.iterate((e) => (t.push(e), !0)), t;
	}
	filter(t) {
		return new At((e) => this.iterate((i) => t(i) ? e(i) : !0));
	}
	map(t) {
		return new At((e) => this.iterate((i) => e(t(i))));
	}
	some(t) {
		let e = !1;
		return this.iterate((i) => (e = t(i), !e)), e;
	}
	findFirst(t) {
		let e;
		return this.iterate((i) => t(i) ? (e = i, !1) : !0), e;
	}
	findLast(t) {
		let e;
		return this.iterate((i) => (t(i) && (e = i), !0)), e;
	}
	findLastMaxBy(t) {
		let e, i = !0;
		return this.iterate((r) => ((i || ro.isGreaterThan(t(r, e))) && (i = !1, e = r), !0)), e;
	}
};
At.empty = new At((t) => {});
function co(s, t) {
	let e = Object.create(null);
	for (let i of s) {
		let r = t(i), n = e[r];
		n || (n = e[r] = []), n.push(i);
	}
	return e;
}
var ur = class {
	constructor() {
		this.map = /* @__PURE__ */ new Map();
	}
	add(t, e) {
		let i = this.map.get(t);
		i || (i = /* @__PURE__ */ new Set(), this.map.set(t, i)), i.add(e);
	}
	delete(t, e) {
		let i = this.map.get(t);
		i && (i.delete(e), i.size === 0 && this.map.delete(t));
	}
	forEach(t, e) {
		let i = this.map.get(t);
		i && i.forEach(e);
	}
	get(t) {
		return this.map.get(t) || /* @__PURE__ */ new Set();
	}
};
function Kn(s, t) {
	let e = this, i = !1, r;
	return function() {
		if (i) return r;
		if (i = !0, t) try {
			r = s.apply(e, arguments);
		} finally {
			t();
		}
		else r = s.apply(e, arguments);
		return r;
	};
}
var zn;
((O) => {
	function s(I) {
		return I && typeof I == "object" && typeof I[Symbol.iterator] == "function";
	}
	O.is = s;
	let t = Object.freeze([]);
	function e() {
		return t;
	}
	O.empty = e;
	function* i(I) {
		yield I;
	}
	O.single = i;
	function r(I) {
		return s(I) ? I : i(I);
	}
	O.wrap = r;
	function n(I) {
		return I || t;
	}
	O.from = n;
	function* o(I) {
		for (let k = I.length - 1; k >= 0; k--) yield I[k];
	}
	O.reverse = o;
	function l(I) {
		return !I || I[Symbol.iterator]().next().done === !0;
	}
	O.isEmpty = l;
	function a(I) {
		return I[Symbol.iterator]().next().value;
	}
	O.first = a;
	function u(I, k) {
		let P = 0;
		for (let oe of I) if (k(oe, P++)) return !0;
		return !1;
	}
	O.some = u;
	function h(I, k) {
		for (let P of I) if (k(P)) return P;
	}
	O.find = h;
	function* c(I, k) {
		for (let P of I) k(P) && (yield P);
	}
	O.filter = c;
	function* d(I, k) {
		let P = 0;
		for (let oe of I) yield k(oe, P++);
	}
	O.map = d;
	function* _(I, k) {
		let P = 0;
		for (let oe of I) yield* k(oe, P++);
	}
	O.flatMap = _;
	function* p(...I) {
		for (let k of I) yield* k;
	}
	O.concat = p;
	function m(I, k, P) {
		let oe = P;
		for (let Me of I) oe = k(oe, Me);
		return oe;
	}
	O.reduce = m;
	function* f(I, k, P = I.length) {
		for (k < 0 && (k += I.length), P < 0 ? P += I.length : P > I.length && (P = I.length); k < P; k++) yield I[k];
	}
	O.slice = f;
	function A(I, k = Number.POSITIVE_INFINITY) {
		let P = [];
		if (k === 0) return [P, I];
		let oe = I[Symbol.iterator]();
		for (let Me = 0; Me < k; Me++) {
			let Pe = oe.next();
			if (Pe.done) return [P, O.empty()];
			P.push(Pe.value);
		}
		return [P, { [Symbol.iterator]() {
			return oe;
		} }];
	}
	O.consume = A;
	async function R(I) {
		let k = [];
		for await (let P of I) k.push(P);
		return Promise.resolve(k);
	}
	O.asyncToArray = R;
})(zn ||= {});
var Wl = !1;
var dt = null;
var hr = class hr {
	constructor() {
		this.livingDisposables = /* @__PURE__ */ new Map();
	}
	getDisposableData(t) {
		let e = this.livingDisposables.get(t);
		return e || (e = {
			parent: null,
			source: null,
			isSingleton: !1,
			value: t,
			idx: hr.idx++
		}, this.livingDisposables.set(t, e)), e;
	}
	trackDisposable(t) {
		let e = this.getDisposableData(t);
		e.source || (e.source = (/* @__PURE__ */ new Error()).stack);
	}
	setParent(t, e) {
		let i = this.getDisposableData(t);
		i.parent = e;
	}
	markAsDisposed(t) {
		this.livingDisposables.delete(t);
	}
	markAsSingleton(t) {
		this.getDisposableData(t).isSingleton = !0;
	}
	getRootParent(t, e) {
		let i = e.get(t);
		if (i) return i;
		let r = t.parent ? this.getRootParent(this.getDisposableData(t.parent), e) : t;
		return e.set(t, r), r;
	}
	getTrackedDisposables() {
		let t = /* @__PURE__ */ new Map();
		return [...this.livingDisposables.entries()].filter(([, i]) => i.source !== null && !this.getRootParent(i, t).isSingleton).flatMap(([i]) => i);
	}
	computeLeakingDisposables(t = 10, e) {
		let i;
		if (e) i = e;
		else {
			let a = /* @__PURE__ */ new Map(), u = [...this.livingDisposables.values()].filter((c) => c.source !== null && !this.getRootParent(c, a).isSingleton);
			if (u.length === 0) return;
			let h = new Set(u.map((c) => c.value));
			if (i = u.filter((c) => !(c.parent && h.has(c.parent))), i.length === 0) throw new Error("There are cyclic diposable chains!");
		}
		if (!i) return;
		function r(a) {
			function u(c, d) {
				for (; c.length > 0 && d.some((_) => typeof _ == "string" ? _ === c[0] : c[0].match(_));) c.shift();
			}
			let h = a.source.split(`
`).map((c) => c.trim().replace("at ", "")).filter((c) => c !== "");
			return u(h, [
				"Error",
				/^trackDisposable \(.*\)$/,
				/^DisposableTracker.trackDisposable \(.*\)$/
			]), h.reverse();
		}
		let n = new ur();
		for (let a of i) {
			let u = r(a);
			for (let h = 0; h <= u.length; h++) n.add(u.slice(0, h).join(`
`), a);
		}
		i.sort(no((a) => a.idx, so));
		let o = "", l = 0;
		for (let a of i.slice(0, t)) {
			l++;
			let u = r(a), h = [];
			for (let c = 0; c < u.length; c++) {
				let d = u[c];
				d = `(shared with ${n.get(u.slice(0, c + 1).join(`
`)).size}/${i.length} leaks) at ${d}`;
				let m = co([...n.get(u.slice(0, c).join(`
`))].map((f) => r(f)[c]), (f) => f);
				delete m[u[c]];
				for (let [f, A] of Object.entries(m)) h.unshift(`    - stacktraces of ${A.length} other leaks continue with ${f}`);
				h.unshift(d);
			}
			o += `


==================== Leaking disposable ${l}/${i.length}: ${a.value.constructor.name} ====================
${h.join(`
`)}
============================================================

`;
		}
		return i.length > t && (o += `


... and ${i.length - t} more leaking disposables

`), {
			leaks: i,
			details: o
		};
	}
};
hr.idx = 0;
function Ul(s) {
	dt = s;
}
if (Wl) {
	let s = "__is_disposable_tracked__";
	Ul(new class {
		trackDisposable(t) {
			let e = (/* @__PURE__ */ new Error("Potentially leaked disposable")).stack;
			setTimeout(() => {
				t[s] || console.log(e);
			}, 3e3);
		}
		setParent(t, e) {
			if (t && t !== D.None) try {
				t[s] = !0;
			} catch {}
		}
		markAsDisposed(t) {
			if (t && t !== D.None) try {
				t[s] = !0;
			} catch {}
		}
		markAsSingleton(t) {}
	}());
}
function fr(s) {
	return dt?.trackDisposable(s), s;
}
function pr(s) {
	dt?.markAsDisposed(s);
}
function vi(s, t) {
	dt?.setParent(s, t);
}
function Kl(s, t) {
	if (dt) for (let e of s) dt.setParent(e, t);
}
function Gn(s) {
	return dt?.markAsSingleton(s), s;
}
function Ne(s) {
	if (zn.is(s)) {
		let t = [];
		for (let e of s) if (e) try {
			e.dispose();
		} catch (i) {
			t.push(i);
		}
		if (t.length === 1) throw t[0];
		if (t.length > 1) throw new AggregateError(t, "Encountered errors while disposing of store");
		return Array.isArray(s) ? [] : s;
	} else if (s) return s.dispose(), s;
}
function ho(...s) {
	let t = C(() => Ne(s));
	return Kl(s, t), t;
}
function C(s) {
	let t = fr({ dispose: Kn(() => {
		pr(t), s();
	}) });
	return t;
}
var dr = class dr {
	constructor() {
		this._toDispose = /* @__PURE__ */ new Set();
		this._isDisposed = !1;
		fr(this);
	}
	dispose() {
		this._isDisposed || (pr(this), this._isDisposed = !0, this.clear());
	}
	get isDisposed() {
		return this._isDisposed;
	}
	clear() {
		if (this._toDispose.size !== 0) try {
			Ne(this._toDispose);
		} finally {
			this._toDispose.clear();
		}
	}
	add(t) {
		if (!t) return t;
		if (t === this) throw new Error("Cannot register a disposable on itself!");
		return vi(t, this), this._isDisposed ? dr.DISABLE_DISPOSED_WARNING || console.warn((/* @__PURE__ */ new Error("Trying to add a disposable to a DisposableStore that has already been disposed of. The added object will be leaked!")).stack) : this._toDispose.add(t), t;
	}
	delete(t) {
		if (t) {
			if (t === this) throw new Error("Cannot dispose a disposable on itself!");
			this._toDispose.delete(t), t.dispose();
		}
	}
	deleteAndLeak(t) {
		t && this._toDispose.has(t) && (this._toDispose.delete(t), vi(t, null));
	}
};
dr.DISABLE_DISPOSED_WARNING = !1;
var Ee = dr;
var D = class {
	constructor() {
		this._store = new Ee();
		fr(this), vi(this._store, this);
	}
	dispose() {
		pr(this), this._store.dispose();
	}
	_register(t) {
		if (t === this) throw new Error("Cannot register a disposable on itself!");
		return this._store.add(t);
	}
};
D.None = Object.freeze({ dispose() {} });
var ye = class {
	constructor() {
		this._isDisposed = !1;
		fr(this);
	}
	get value() {
		return this._isDisposed ? void 0 : this._value;
	}
	set value(t) {
		this._isDisposed || t === this._value || (this._value?.dispose(), t && vi(t, this), this._value = t);
	}
	clear() {
		this.value = void 0;
	}
	dispose() {
		this._isDisposed = !0, pr(this), this._value?.dispose(), this._value = void 0;
	}
	clearAndLeak() {
		let t = this._value;
		return this._value = void 0, t && vi(t, null), t;
	}
};
var fe = typeof window == "object" ? window : globalThis;
var kt = class kt {
	constructor(t) {
		this.element = t, this.next = kt.Undefined, this.prev = kt.Undefined;
	}
};
kt.Undefined = new kt(void 0);
var G = kt;
var Ct = class {
	constructor() {
		this._first = G.Undefined;
		this._last = G.Undefined;
		this._size = 0;
	}
	get size() {
		return this._size;
	}
	isEmpty() {
		return this._first === G.Undefined;
	}
	clear() {
		let t = this._first;
		for (; t !== G.Undefined;) {
			let e = t.next;
			t.prev = G.Undefined, t.next = G.Undefined, t = e;
		}
		this._first = G.Undefined, this._last = G.Undefined, this._size = 0;
	}
	unshift(t) {
		return this._insert(t, !1);
	}
	push(t) {
		return this._insert(t, !0);
	}
	_insert(t, e) {
		let i = new G(t);
		if (this._first === G.Undefined) this._first = i, this._last = i;
		else if (e) {
			let n = this._last;
			this._last = i, i.prev = n, n.next = i;
		} else {
			let n = this._first;
			this._first = i, i.next = n, n.prev = i;
		}
		this._size += 1;
		let r = !1;
		return () => {
			r || (r = !0, this._remove(i));
		};
	}
	shift() {
		if (this._first !== G.Undefined) {
			let t = this._first.element;
			return this._remove(this._first), t;
		}
	}
	pop() {
		if (this._last !== G.Undefined) {
			let t = this._last.element;
			return this._remove(this._last), t;
		}
	}
	_remove(t) {
		if (t.prev !== G.Undefined && t.next !== G.Undefined) {
			let e = t.prev;
			e.next = t.next, t.next.prev = e;
		} else t.prev === G.Undefined && t.next === G.Undefined ? (this._first = G.Undefined, this._last = G.Undefined) : t.next === G.Undefined ? (this._last = this._last.prev, this._last.next = G.Undefined) : t.prev === G.Undefined && (this._first = this._first.next, this._first.prev = G.Undefined);
		this._size -= 1;
	}
	*[Symbol.iterator]() {
		let t = this._first;
		for (; t !== G.Undefined;) yield t.element, t = t.next;
	}
};
var zl = globalThis.performance && typeof globalThis.performance.now == "function";
var mr = class s {
	static create(t) {
		return new s(t);
	}
	constructor(t) {
		this._now = zl && t === !1 ? Date.now : globalThis.performance.now.bind(globalThis.performance), this._startTime = this._now(), this._stopTime = -1;
	}
	stop() {
		this._stopTime = this._now();
	}
	reset() {
		this._startTime = this._now(), this._stopTime = -1;
	}
	elapsed() {
		return this._stopTime !== -1 ? this._stopTime - this._startTime : this._now() - this._startTime;
	}
};
var Gl = !1;
var fo = !1;
var $l = !1;
var $;
((Qe) => {
	Qe.None = () => D.None;
	function t(y) {
		if ($l) {
			let { onDidAddListener: T } = y, g = gi.create(), w = 0;
			y.onDidAddListener = () => {
				++w === 2 && (console.warn("snapshotted emitter LIKELY used public and SHOULD HAVE BEEN created with DisposableStore. snapshotted here"), g.print()), T?.();
			};
		}
	}
	function e(y, T) {
		return d(y, () => {}, 0, void 0, !0, void 0, T);
	}
	Qe.defer = e;
	function i(y) {
		return (T, g = null, w) => {
			let E = !1, x;
			return x = y((N) => {
				if (!E) return x ? x.dispose() : E = !0, T.call(g, N);
			}, null, w), E && x.dispose(), x;
		};
	}
	Qe.once = i;
	function r(y, T, g) {
		return h((w, E = null, x) => y((N) => w.call(E, T(N)), null, x), g);
	}
	Qe.map = r;
	function n(y, T, g) {
		return h((w, E = null, x) => y((N) => {
			T(N), w.call(E, N);
		}, null, x), g);
	}
	Qe.forEach = n;
	function o(y, T, g) {
		return h((w, E = null, x) => y((N) => T(N) && w.call(E, N), null, x), g);
	}
	Qe.filter = o;
	function l(y) {
		return y;
	}
	Qe.signal = l;
	function a(...y) {
		return (T, g = null, w) => {
			return c(ho(...y.map((x) => x((N) => T.call(g, N)))), w);
		};
	}
	Qe.any = a;
	function u(y, T, g, w) {
		let E = g;
		return r(y, (x) => (E = T(E, x), E), w);
	}
	Qe.reduce = u;
	function h(y, T) {
		let g, w = {
			onWillAddFirstListener() {
				g = y(E.fire, E);
			},
			onDidRemoveLastListener() {
				g?.dispose();
			}
		};
		T || t(w);
		let E = new v$1(w);
		return T?.add(E), E.event;
	}
	function c(y, T) {
		return T instanceof Array ? T.push(y) : T && T.add(y), y;
	}
	function d(y, T, g = 100, w = !1, E = !1, x, N) {
		let Z, te, Oe, ze = 0, le, et = {
			leakWarningThreshold: x,
			onWillAddFirstListener() {
				Z = y((ht) => {
					ze++, te = T(te, ht), w && !Oe && (me.fire(te), te = void 0), le = () => {
						let fi = te;
						te = void 0, Oe = void 0, (!w || ze > 1) && me.fire(fi), ze = 0;
					}, typeof g == "number" ? (clearTimeout(Oe), Oe = setTimeout(le, g)) : Oe === void 0 && (Oe = 0, queueMicrotask(le));
				});
			},
			onWillRemoveListener() {
				E && ze > 0 && le?.();
			},
			onDidRemoveLastListener() {
				le = void 0, Z.dispose();
			}
		};
		N || t(et);
		let me = new v$1(et);
		return N?.add(me), me.event;
	}
	Qe.debounce = d;
	function _(y, T = 0, g) {
		return Qe.debounce(y, (w, E) => w ? (w.push(E), w) : [E], T, void 0, !0, void 0, g);
	}
	Qe.accumulate = _;
	function p(y, T = (w, E) => w === E, g) {
		let w = !0, E;
		return o(y, (x) => {
			let N = w || !T(x, E);
			return w = !1, E = x, N;
		}, g);
	}
	Qe.latch = p;
	function m(y, T, g) {
		return [Qe.filter(y, T, g), Qe.filter(y, (w) => !T(w), g)];
	}
	Qe.split = m;
	function f(y, T = !1, g = [], w) {
		let E = g.slice(), x = y((te) => {
			E ? E.push(te) : Z.fire(te);
		});
		w && w.add(x);
		let N = () => {
			E?.forEach((te) => Z.fire(te)), E = null;
		}, Z = new v$1({
			onWillAddFirstListener() {
				x || (x = y((te) => Z.fire(te)), w && w.add(x));
			},
			onDidAddFirstListener() {
				E && (T ? setTimeout(N) : N());
			},
			onDidRemoveLastListener() {
				x && x.dispose(), x = null;
			}
		});
		return w && w.add(Z), Z.event;
	}
	Qe.buffer = f;
	function A(y, T) {
		return (w, E, x) => {
			let N = T(new O());
			return y(function(Z) {
				let te = N.evaluate(Z);
				te !== R && w.call(E, te);
			}, void 0, x);
		};
	}
	Qe.chain = A;
	let R = Symbol("HaltChainable");
	class O {
		constructor() {
			this.steps = [];
		}
		map(T) {
			return this.steps.push(T), this;
		}
		forEach(T) {
			return this.steps.push((g) => (T(g), g)), this;
		}
		filter(T) {
			return this.steps.push((g) => T(g) ? g : R), this;
		}
		reduce(T, g) {
			let w = g;
			return this.steps.push((E) => (w = T(w, E), w)), this;
		}
		latch(T = (g, w) => g === w) {
			let g = !0, w;
			return this.steps.push((E) => {
				let x = g || !T(E, w);
				return g = !1, w = E, x ? E : R;
			}), this;
		}
		evaluate(T) {
			for (let g of this.steps) if (T = g(T), T === R) break;
			return T;
		}
	}
	function I(y, T, g = (w) => w) {
		let w = (...Z) => N.fire(g(...Z)), E = () => y.on(T, w), x = () => y.removeListener(T, w), N = new v$1({
			onWillAddFirstListener: E,
			onDidRemoveLastListener: x
		});
		return N.event;
	}
	Qe.fromNodeEventEmitter = I;
	function k(y, T, g = (w) => w) {
		let w = (...Z) => N.fire(g(...Z)), E = () => y.addEventListener(T, w), x = () => y.removeEventListener(T, w), N = new v$1({
			onWillAddFirstListener: E,
			onDidRemoveLastListener: x
		});
		return N.event;
	}
	Qe.fromDOMEventEmitter = k;
	function P(y) {
		return new Promise((T) => i(y)(T));
	}
	Qe.toPromise = P;
	function oe(y) {
		let T = new v$1();
		return y.then((g) => {
			T.fire(g);
		}, () => {
			T.fire(void 0);
		}).finally(() => {
			T.dispose();
		}), T.event;
	}
	Qe.fromPromise = oe;
	function Me(y, T) {
		return y((g) => T.fire(g));
	}
	Qe.forward = Me;
	function Pe(y, T, g) {
		return T(g), y((w) => T(w));
	}
	Qe.runAndSubscribe = Pe;
	class Ke {
		constructor(T, g) {
			this._observable = T;
			this._counter = 0;
			this._hasChanged = !1;
			let w = {
				onWillAddFirstListener: () => {
					T.addObserver(this);
				},
				onDidRemoveLastListener: () => {
					T.removeObserver(this);
				}
			};
			g || t(w), this.emitter = new v$1(w), g && g.add(this.emitter);
		}
		beginUpdate(T) {
			this._counter++;
		}
		handlePossibleChange(T) {}
		handleChange(T, g) {
			this._hasChanged = !0;
		}
		endUpdate(T) {
			this._counter--, this._counter === 0 && (this._observable.reportChanges(), this._hasChanged && (this._hasChanged = !1, this.emitter.fire(this._observable.get())));
		}
	}
	function di(y, T) {
		return new Ke(y, T).emitter.event;
	}
	Qe.fromObservable = di;
	function V(y) {
		return (T, g, w) => {
			let E = 0, x = !1, N = {
				beginUpdate() {
					E++;
				},
				endUpdate() {
					E--, E === 0 && (y.reportChanges(), x && (x = !1, T.call(g)));
				},
				handlePossibleChange() {},
				handleChange() {
					x = !0;
				}
			};
			y.addObserver(N), y.reportChanges();
			let Z = { dispose() {
				y.removeObserver(N);
			} };
			return w instanceof Ee ? w.add(Z) : Array.isArray(w) && w.push(Z), Z;
		};
	}
	Qe.fromObservableLight = V;
})($ ||= {});
var Mt = class Mt {
	constructor(t) {
		this.listenerCount = 0;
		this.invocationCount = 0;
		this.elapsedOverall = 0;
		this.durations = [];
		this.name = `${t}_${Mt._idPool++}`, Mt.all.add(this);
	}
	start(t) {
		this._stopWatch = new mr(), this.listenerCount = t;
	}
	stop() {
		if (this._stopWatch) {
			let t = this._stopWatch.elapsed();
			this.durations.push(t), this.elapsedOverall += t, this.invocationCount += 1, this._stopWatch = void 0;
		}
	}
};
Mt.all = /* @__PURE__ */ new Set(), Mt._idPool = 0;
var $n = Mt;
var po = -1;
var br = class br {
	constructor(t, e, i = (br._idPool++).toString(16).padStart(3, "0")) {
		this._errorHandler = t;
		this.threshold = e;
		this.name = i;
		this._warnCountdown = 0;
	}
	dispose() {
		this._stacks?.clear();
	}
	check(t, e) {
		let i = this.threshold;
		if (i <= 0 || e < i) return;
		this._stacks || (this._stacks = /* @__PURE__ */ new Map());
		let r = this._stacks.get(t.value) || 0;
		if (this._stacks.set(t.value, r + 1), this._warnCountdown -= 1, this._warnCountdown <= 0) {
			this._warnCountdown = i * .5;
			let [n, o] = this.getMostFrequentStack(), l = `[${this.name}] potential listener LEAK detected, having ${e} listeners already. MOST frequent listener (${o}):`;
			console.warn(l), console.warn(n);
			let a = new qn(l, n);
			this._errorHandler(a);
		}
		return () => {
			let n = this._stacks.get(t.value) || 0;
			this._stacks.set(t.value, n - 1);
		};
	}
	getMostFrequentStack() {
		if (!this._stacks) return;
		let t, e = 0;
		for (let [i, r] of this._stacks) (!t || e < r) && (t = [i, r], e = r);
		return t;
	}
};
br._idPool = 1;
var Vn = br;
var gi = class s {
	constructor(t) {
		this.value = t;
	}
	static create() {
		return new s((/* @__PURE__ */ new Error()).stack ?? "");
	}
	print() {
		console.warn(this.value.split(`
`).slice(2).join(`
`));
	}
};
var qn = class extends Error {
	constructor(t, e) {
		super(t), this.name = "ListenerLeakError", this.stack = e;
	}
};
var Yn = class extends Error {
	constructor(t, e) {
		super(t), this.name = "ListenerRefusalError", this.stack = e;
	}
};
var Vl = 0;
var Pt = class {
	constructor(t) {
		this.value = t;
		this.id = Vl++;
	}
};
var ql = 2;
var Yl = (s, t) => {
	if (s instanceof Pt) t(s);
	else for (let e = 0; e < s.length; e++) {
		let i = s[e];
		i && t(i);
	}
};
var _r;
if (Gl) {
	let s = [];
	setInterval(() => {
		s.length !== 0 && (console.warn("[LEAKING LISTENERS] GC'ed these listeners that were NOT yet disposed:"), console.warn(s.join(`
`)), s.length = 0);
	}, 3e3), _r = new FinalizationRegistry((t) => {
		typeof t == "string" && s.push(t);
	});
}
var v$1 = class {
	constructor(t) {
		this._size = 0;
		this._options = t, this._leakageMon = po > 0 || this._options?.leakWarningThreshold ? new Vn(t?.onListenerError ?? Lt, this._options?.leakWarningThreshold ?? po) : void 0, this._perfMon = this._options?._profName ? new $n(this._options._profName) : void 0, this._deliveryQueue = this._options?.deliveryQueue;
	}
	dispose() {
		if (!this._disposed) {
			if (this._disposed = !0, this._deliveryQueue?.current === this && this._deliveryQueue.reset(), this._listeners) {
				if (fo) {
					let t = this._listeners;
					queueMicrotask(() => {
						Yl(t, (e) => e.stack?.print());
					});
				}
				this._listeners = void 0, this._size = 0;
			}
			this._options?.onDidRemoveLastListener?.(), this._leakageMon?.dispose();
		}
	}
	get event() {
		return this._event ??= (t, e, i) => {
			if (this._leakageMon && this._size > this._leakageMon.threshold ** 2) {
				let a = `[${this._leakageMon.name}] REFUSES to accept new listeners because it exceeded its threshold by far (${this._size} vs ${this._leakageMon.threshold})`;
				console.warn(a);
				let u = this._leakageMon.getMostFrequentStack() ?? ["UNKNOWN stack", -1], h = new Yn(`${a}. HINT: Stack shows most frequent listener (${u[1]}-times)`, u[0]);
				return (this._options?.onListenerError || Lt)(h), D.None;
			}
			if (this._disposed) return D.None;
			e && (t = t.bind(e));
			let r = new Pt(t), n;
			this._leakageMon && this._size >= Math.ceil(this._leakageMon.threshold * .2) && (r.stack = gi.create(), n = this._leakageMon.check(r.stack, this._size + 1)), this._listeners ? this._listeners instanceof Pt ? (this._deliveryQueue ??= new jn(), this._listeners = [this._listeners, r]) : this._listeners.push(r) : (this._options?.onWillAddFirstListener?.(this), this._listeners = r, this._options?.onDidAddFirstListener?.(this)), this._size++;
			let l = C(() => {
				_r?.unregister(l), n?.(), this._removeListener(r);
			});
			if (i instanceof Ee ? i.add(l) : Array.isArray(i) && i.push(l), _r) {
				let a = (/* @__PURE__ */ new Error()).stack.split(`
`).slice(2, 3).join(`
`).trim(), u = /(file:|vscode-file:\/\/vscode-app)?(\/[^:]*:\d+:\d+)/.exec(a);
				_r.register(l, u?.[2] ?? a, l);
			}
			return l;
		}, this._event;
	}
	_removeListener(t) {
		if (this._options?.onWillRemoveListener?.(this), !this._listeners) return;
		if (this._size === 1) {
			this._listeners = void 0, this._options?.onDidRemoveLastListener?.(this), this._size = 0;
			return;
		}
		let e = this._listeners, i = e.indexOf(t);
		if (i === -1) throw console.log("disposed?", this._disposed), console.log("size?", this._size), console.log("arr?", JSON.stringify(this._listeners)), /* @__PURE__ */ new Error("Attempted to dispose unknown listener");
		this._size--, e[i] = void 0;
		let r = this._deliveryQueue.current === this;
		if (this._size * ql <= e.length) {
			let n = 0;
			for (let o = 0; o < e.length; o++) e[o] ? e[n++] = e[o] : r && (this._deliveryQueue.end--, n < this._deliveryQueue.i && this._deliveryQueue.i--);
			e.length = n;
		}
	}
	_deliver(t, e) {
		if (!t) return;
		let i = this._options?.onListenerError || Lt;
		if (!i) {
			t.value(e);
			return;
		}
		try {
			t.value(e);
		} catch (r) {
			i(r);
		}
	}
	_deliverQueue(t) {
		let e = t.current._listeners;
		for (; t.i < t.end;) this._deliver(e[t.i++], t.value);
		t.reset();
	}
	fire(t) {
		if (this._deliveryQueue?.current && (this._deliverQueue(this._deliveryQueue), this._perfMon?.stop()), this._perfMon?.start(this._size), this._listeners) if (this._listeners instanceof Pt) this._deliver(this._listeners, t);
		else {
			let e = this._deliveryQueue;
			e.enqueue(this, t, this._listeners.length), this._deliverQueue(e);
		}
		this._perfMon?.stop();
	}
	hasListeners() {
		return this._size > 0;
	}
};
var jn = class {
	constructor() {
		this.i = -1;
		this.end = 0;
	}
	enqueue(t, e, i) {
		this.i = 0, this.end = i, this.current = t, this.value = e;
	}
	reset() {
		this.i = this.end, this.current = void 0, this.value = void 0;
	}
};
var gr = class gr {
	constructor() {
		this.mapWindowIdToZoomLevel = /* @__PURE__ */ new Map();
		this._onDidChangeZoomLevel = new v$1();
		this.onDidChangeZoomLevel = this._onDidChangeZoomLevel.event;
		this.mapWindowIdToZoomFactor = /* @__PURE__ */ new Map();
		this._onDidChangeFullscreen = new v$1();
		this.onDidChangeFullscreen = this._onDidChangeFullscreen.event;
		this.mapWindowIdToFullScreen = /* @__PURE__ */ new Map();
	}
	getZoomLevel(t) {
		return this.mapWindowIdToZoomLevel.get(this.getWindowId(t)) ?? 0;
	}
	setZoomLevel(t, e) {
		if (this.getZoomLevel(e) === t) return;
		let i = this.getWindowId(e);
		this.mapWindowIdToZoomLevel.set(i, t), this._onDidChangeZoomLevel.fire(i);
	}
	getZoomFactor(t) {
		return this.mapWindowIdToZoomFactor.get(this.getWindowId(t)) ?? 1;
	}
	setZoomFactor(t, e) {
		this.mapWindowIdToZoomFactor.set(this.getWindowId(e), t);
	}
	setFullscreen(t, e) {
		if (this.isFullscreen(e) === t) return;
		let i = this.getWindowId(e);
		this.mapWindowIdToFullScreen.set(i, t), this._onDidChangeFullscreen.fire(i);
	}
	isFullscreen(t) {
		return !!this.mapWindowIdToFullScreen.get(this.getWindowId(t));
	}
	getWindowId(t) {
		return t.vscodeWindowId;
	}
};
gr.INSTANCE = new gr();
var Si = gr;
function Xl(s, t, e) {
	typeof t == "string" && (t = s.matchMedia(t)), t.addEventListener("change", e);
}
Si.INSTANCE.onDidChangeZoomLevel;
function mo(s) {
	return Si.INSTANCE.getZoomFactor(s);
}
Si.INSTANCE.onDidChangeFullscreen;
var Ot = typeof navigator == "object" ? navigator.userAgent : "";
var Ei = Ot.indexOf("Firefox") >= 0;
var Bt = Ot.indexOf("AppleWebKit") >= 0;
var Ti = Ot.indexOf("Chrome") >= 0;
var Sr = !Ti && Ot.indexOf("Safari") >= 0;
Ot.indexOf("Electron/");
Ot.indexOf("Android");
var vr = !1;
if (typeof fe.matchMedia == "function") {
	let s = fe.matchMedia("(display-mode: standalone) or (display-mode: window-controls-overlay)"), t = fe.matchMedia("(display-mode: fullscreen)");
	vr = s.matches, Xl(fe, s, ({ matches: e }) => {
		vr && t.matches || (vr = e);
	});
}
function _o() {
	return vr;
}
var Nt = "en";
var yr = !1;
var xr = !1;
var Ii = !1;
var vo = !1;
var go = !1;
var Ir = Nt;
var $e;
var Ve = globalThis;
var xe;
typeof Ve.vscode < "u" && typeof Ve.vscode.process < "u" ? xe = Ve.vscode.process : typeof process < "u" && typeof process?.versions?.node == "string" && (xe = process);
var ra = typeof xe?.versions?.electron == "string" && xe?.type === "renderer";
if (typeof xe == "object") {
	yr = xe.platform === "win32", xr = xe.platform === "darwin", Ii = xe.platform === "linux", Ii && xe.env.SNAP && xe.env.SNAP_REVISION, xe.env.CI || xe.env.BUILD_ARTIFACTSTAGINGDIRECTORY, Ir = Nt;
	let s = xe.env.VSCODE_NLS_CONFIG;
	if (s) try {
		let t = JSON.parse(s);
		t.userLocale, t.osLocale, Ir = t.resolvedLanguage || Nt, t.languagePack?.translationsConfigFile;
	} catch {}
	vo = !0;
} else typeof navigator == "object" && !ra ? ($e = navigator.userAgent, yr = $e.indexOf("Windows") >= 0, xr = $e.indexOf("Macintosh") >= 0, ($e.indexOf("Macintosh") >= 0 || $e.indexOf("iPad") >= 0 || $e.indexOf("iPhone") >= 0) && navigator.maxTouchPoints && navigator.maxTouchPoints, Ii = $e.indexOf("Linux") >= 0, $e?.indexOf("Mobi"), go = !0, Ir = globalThis._VSCODE_NLS_LANGUAGE || Nt, navigator.language.toLowerCase()) : console.error("Unable to resolve platform.");
var wr = yr;
var Te = xr;
var Zn = Ii;
var Dr = vo;
go && typeof Ve.importScripts == "function" && Ve.origin;
var Fe = $e;
var st = Ir;
var sa;
((i) => {
	function s() {
		return st;
	}
	i.value = s;
	function t() {
		return st.length === 2 ? st === "en" : st.length >= 3 ? st[0] === "e" && st[1] === "n" && st[2] === "-" : !1;
	}
	i.isDefaultVariant = t;
	function e() {
		return st === "en";
	}
	i.isDefault = e;
})(sa ||= {});
var oa = typeof Ve.postMessage == "function" && !Ve.importScripts;
(() => {
	if (oa) {
		let s = [];
		Ve.addEventListener("message", (e) => {
			if (e.data && e.data.vscodeScheduleAsyncWork) for (let i = 0, r = s.length; i < r; i++) {
				let n = s[i];
				if (n.id === e.data.vscodeScheduleAsyncWork) {
					s.splice(i, 1), n.callback();
					return;
				}
			}
		});
		let t = 0;
		return (e) => {
			let i = ++t;
			s.push({
				id: i,
				callback: e
			}), Ve.postMessage({ vscodeScheduleAsyncWork: i }, "*");
		};
	}
	return (s) => setTimeout(s);
})();
var la = !!(Fe && Fe.indexOf("Chrome") >= 0);
Fe && Fe.indexOf("Firefox");
!la && Fe && Fe.indexOf("Safari");
Fe && Fe.indexOf("Edg/");
Fe && Fe.indexOf("Android");
var ot = typeof navigator == "object" ? navigator : {};
Dr || document.queryCommandSupported && document.queryCommandSupported("copy") || ot && ot.clipboard && ot.clipboard.writeText, Dr || ot && ot.clipboard && ot.clipboard.readText, Dr || _o() || ot.keyboard, "ontouchstart" in fe || ot.maxTouchPoints, fe.PointerEvent && ("ontouchstart" in fe || navigator.maxTouchPoints);
var yi = class {
	constructor() {
		this._keyCodeToStr = [], this._strToKeyCode = Object.create(null);
	}
	define(t, e) {
		this._keyCodeToStr[t] = e, this._strToKeyCode[e.toLowerCase()] = t;
	}
	keyCodeToStr(t) {
		return this._keyCodeToStr[t];
	}
	strToKeyCode(t) {
		return this._strToKeyCode[t.toLowerCase()] || 0;
	}
};
var Jn = new yi();
var To = new yi();
var Io = new yi();
var yo = new Array(230);
var Qn;
((o) => {
	function s(l) {
		return Jn.keyCodeToStr(l);
	}
	o.toString = s;
	function t(l) {
		return Jn.strToKeyCode(l);
	}
	o.fromString = t;
	function e(l) {
		return To.keyCodeToStr(l);
	}
	o.toUserSettingsUS = e;
	function i(l) {
		return Io.keyCodeToStr(l);
	}
	o.toUserSettingsGeneral = i;
	function r(l) {
		return To.strToKeyCode(l) || Io.strToKeyCode(l);
	}
	o.fromUserSettings = r;
	function n(l) {
		if (l >= 98 && l <= 113) return null;
		switch (l) {
			case 16: return "Up";
			case 18: return "Down";
			case 15: return "Left";
			case 17: return "Right";
		}
		return Jn.keyCodeToStr(l);
	}
	o.toElectronAccelerator = n;
})(Qn ||= {});
var Rr = class s {
	constructor(t, e, i, r, n) {
		this.ctrlKey = t;
		this.shiftKey = e;
		this.altKey = i;
		this.metaKey = r;
		this.keyCode = n;
	}
	equals(t) {
		return t instanceof s && this.ctrlKey === t.ctrlKey && this.shiftKey === t.shiftKey && this.altKey === t.altKey && this.metaKey === t.metaKey && this.keyCode === t.keyCode;
	}
	getHashCode() {
		return `K${this.ctrlKey ? "1" : "0"}${this.shiftKey ? "1" : "0"}${this.altKey ? "1" : "0"}${this.metaKey ? "1" : "0"}${this.keyCode}`;
	}
	isModifierKey() {
		return this.keyCode === 0 || this.keyCode === 5 || this.keyCode === 57 || this.keyCode === 6 || this.keyCode === 4;
	}
	toKeybinding() {
		return new es([this]);
	}
	isDuplicateModifierCase() {
		return this.ctrlKey && this.keyCode === 5 || this.shiftKey && this.keyCode === 4 || this.altKey && this.keyCode === 6 || this.metaKey && this.keyCode === 57;
	}
};
var es = class {
	constructor(t) {
		if (t.length === 0) throw eo("chords");
		this.chords = t;
	}
	getHashCode() {
		let t = "";
		for (let e = 0, i = this.chords.length; e < i; e++) e !== 0 && (t += ";"), t += this.chords[e].getHashCode();
		return t;
	}
	equals(t) {
		if (t === null || this.chords.length !== t.chords.length) return !1;
		for (let e = 0; e < this.chords.length; e++) if (!this.chords[e].equals(t.chords[e])) return !1;
		return !0;
	}
};
function ca(s) {
	if (s.charCode) {
		let e = String.fromCharCode(s.charCode).toUpperCase();
		return Qn.fromString(e);
	}
	let t = s.keyCode;
	if (t === 3) return 7;
	if (Ei) switch (t) {
		case 59: return 85;
		case 60:
			if (Zn) return 97;
			break;
		case 61: return 86;
		case 107: return 109;
		case 109: return 111;
		case 173: return 88;
		case 224: if (Te) return 57;
	}
	else if (Bt) {
		if (Te && t === 93) return 57;
		if (!Te && t === 92) return 57;
	}
	return yo[t] || 0;
}
var ua = Te ? 256 : 2048;
var ha = 512;
var da = 1024;
var fa = Te ? 2048 : 256;
var ft = class {
	constructor(t) {
		this._standardKeyboardEventBrand = !0;
		let e = t;
		this.browserEvent = e, this.target = e.target, this.ctrlKey = e.ctrlKey, this.shiftKey = e.shiftKey, this.altKey = e.altKey, this.metaKey = e.metaKey, this.altGraphKey = e.getModifierState?.("AltGraph"), this.keyCode = ca(e), this.code = e.code, this.ctrlKey = this.ctrlKey || this.keyCode === 5, this.altKey = this.altKey || this.keyCode === 6, this.shiftKey = this.shiftKey || this.keyCode === 4, this.metaKey = this.metaKey || this.keyCode === 57, this._asKeybinding = this._computeKeybinding(), this._asKeyCodeChord = this._computeKeyCodeChord();
	}
	preventDefault() {
		this.browserEvent && this.browserEvent.preventDefault && this.browserEvent.preventDefault();
	}
	stopPropagation() {
		this.browserEvent && this.browserEvent.stopPropagation && this.browserEvent.stopPropagation();
	}
	toKeyCodeChord() {
		return this._asKeyCodeChord;
	}
	equals(t) {
		return this._asKeybinding === t;
	}
	_computeKeybinding() {
		let t = 0;
		this.keyCode !== 5 && this.keyCode !== 4 && this.keyCode !== 6 && this.keyCode !== 57 && (t = this.keyCode);
		let e = 0;
		return this.ctrlKey && (e |= ua), this.altKey && (e |= ha), this.shiftKey && (e |= da), this.metaKey && (e |= fa), e |= t, e;
	}
	_computeKeyCodeChord() {
		let t = 0;
		return this.keyCode !== 5 && this.keyCode !== 4 && this.keyCode !== 6 && this.keyCode !== 57 && (t = this.keyCode), new Rr(this.ctrlKey, this.shiftKey, this.altKey, this.metaKey, t);
	}
};
var wo = /* @__PURE__ */ new WeakMap();
function pa(s) {
	if (!s.parent || s.parent === s) return null;
	try {
		let t = s.location, e = s.parent.location;
		if (t.origin !== "null" && e.origin !== "null" && t.origin !== e.origin) return null;
	} catch {
		return null;
	}
	return s.parent;
}
var Lr = class {
	static getSameOriginWindowChain(t) {
		let e = wo.get(t);
		if (!e) {
			e = [], wo.set(t, e);
			let i = t, r;
			do
				r = pa(i), r ? e.push({
					window: new WeakRef(i),
					iframeElement: i.frameElement || null
				}) : e.push({
					window: new WeakRef(i),
					iframeElement: null
				}), i = r;
			while (i);
		}
		return e.slice(0);
	}
	static getPositionOfChildWindowRelativeToAncestorWindow(t, e) {
		if (!e || t === e) return {
			top: 0,
			left: 0
		};
		let i = 0, r = 0, n = this.getSameOriginWindowChain(t);
		for (let o of n) {
			let l = o.window.deref();
			if (i += l?.scrollY ?? 0, r += l?.scrollX ?? 0, l === e || !o.iframeElement) break;
			let a = o.iframeElement.getBoundingClientRect();
			i += a.top, r += a.left;
		}
		return {
			top: i,
			left: r
		};
	}
};
var qe = class {
	constructor(t, e) {
		this.timestamp = Date.now(), this.browserEvent = e, this.leftButton = e.button === 0, this.middleButton = e.button === 1, this.rightButton = e.button === 2, this.buttons = e.buttons, this.target = e.target, this.detail = e.detail || 1, e.type === "dblclick" && (this.detail = 2), this.ctrlKey = e.ctrlKey, this.shiftKey = e.shiftKey, this.altKey = e.altKey, this.metaKey = e.metaKey, typeof e.pageX == "number" ? (this.posx = e.pageX, this.posy = e.pageY) : (this.posx = e.clientX + this.target.ownerDocument.body.scrollLeft + this.target.ownerDocument.documentElement.scrollLeft, this.posy = e.clientY + this.target.ownerDocument.body.scrollTop + this.target.ownerDocument.documentElement.scrollTop);
		let i = Lr.getPositionOfChildWindowRelativeToAncestorWindow(t, e.view);
		this.posx -= i.left, this.posy -= i.top;
	}
	preventDefault() {
		this.browserEvent.preventDefault();
	}
	stopPropagation() {
		this.browserEvent.stopPropagation();
	}
};
var xi = class {
	constructor(t, e = 0, i = 0) {
		this.browserEvent = t || null, this.target = t ? t.target || t.targetNode || t.srcElement : null, this.deltaY = i, this.deltaX = e;
		let r = !1;
		if (Ti) {
			let n = navigator.userAgent.match(/Chrome\/(\d+)/);
			r = (n ? parseInt(n[1]) : 123) <= 122;
		}
		if (t) {
			let n = t, o = t, l = t.view?.devicePixelRatio || 1;
			if (typeof n.wheelDeltaY < "u") r ? this.deltaY = n.wheelDeltaY / (120 * l) : this.deltaY = n.wheelDeltaY / 120;
			else if (typeof o.VERTICAL_AXIS < "u" && o.axis === o.VERTICAL_AXIS) this.deltaY = -o.detail / 3;
			else if (t.type === "wheel") {
				let a = t;
				a.deltaMode === a.DOM_DELTA_LINE ? Ei && !Te ? this.deltaY = -t.deltaY / 3 : this.deltaY = -t.deltaY : this.deltaY = -t.deltaY / 40;
			}
			if (typeof n.wheelDeltaX < "u") Sr && wr ? this.deltaX = -(n.wheelDeltaX / 120) : r ? this.deltaX = n.wheelDeltaX / (120 * l) : this.deltaX = n.wheelDeltaX / 120;
			else if (typeof o.HORIZONTAL_AXIS < "u" && o.axis === o.HORIZONTAL_AXIS) this.deltaX = -t.detail / 3;
			else if (t.type === "wheel") {
				let a = t;
				a.deltaMode === a.DOM_DELTA_LINE ? Ei && !Te ? this.deltaX = -t.deltaX / 3 : this.deltaX = -t.deltaX : this.deltaX = -t.deltaX / 40;
			}
			this.deltaY === 0 && this.deltaX === 0 && t.wheelDelta && (r ? this.deltaY = t.wheelDelta / (120 * l) : this.deltaY = t.wheelDelta / 120);
		}
	}
	preventDefault() {
		this.browserEvent?.preventDefault();
	}
	stopPropagation() {
		this.browserEvent?.stopPropagation();
	}
};
var Do = Object.freeze(function(s, t) {
	let e = setTimeout(s.bind(t), 0);
	return { dispose() {
		clearTimeout(e);
	} };
});
var ma;
((i) => {
	function s(r) {
		return r === i.None || r === i.Cancelled || r instanceof ts ? !0 : !r || typeof r != "object" ? !1 : typeof r.isCancellationRequested == "boolean" && typeof r.onCancellationRequested == "function";
	}
	i.isCancellationToken = s, i.None = Object.freeze({
		isCancellationRequested: !1,
		onCancellationRequested: $.None
	}), i.Cancelled = Object.freeze({
		isCancellationRequested: !0,
		onCancellationRequested: Do
	});
})(ma ||= {});
var ts = class {
	constructor() {
		this._isCancelled = !1;
		this._emitter = null;
	}
	cancel() {
		this._isCancelled || (this._isCancelled = !0, this._emitter && (this._emitter.fire(void 0), this.dispose()));
	}
	get isCancellationRequested() {
		return this._isCancelled;
	}
	get onCancellationRequested() {
		return this._isCancelled ? Do : (this._emitter || (this._emitter = new v$1()), this._emitter.event);
	}
	dispose() {
		this._emitter && (this._emitter.dispose(), this._emitter = null);
	}
};
var Ye = class {
	constructor(t, e) {
		this._isDisposed = !1;
		this._token = -1, typeof t == "function" && typeof e == "number" && this.setIfNotSet(t, e);
	}
	dispose() {
		this.cancel(), this._isDisposed = !0;
	}
	cancel() {
		this._token !== -1 && (clearTimeout(this._token), this._token = -1);
	}
	cancelAndSet(t, e) {
		if (this._isDisposed) throw new Rt("Calling 'cancelAndSet' on a disposed TimeoutTimer");
		this.cancel(), this._token = setTimeout(() => {
			this._token = -1, t();
		}, e);
	}
	setIfNotSet(t, e) {
		if (this._isDisposed) throw new Rt("Calling 'setIfNotSet' on a disposed TimeoutTimer");
		this._token === -1 && (this._token = setTimeout(() => {
			this._token = -1, t();
		}, e));
	}
};
var kr = class {
	constructor() {
		this.disposable = void 0;
		this.isDisposed = !1;
	}
	cancel() {
		this.disposable?.dispose(), this.disposable = void 0;
	}
	cancelAndSet(t, e, i = globalThis) {
		if (this.isDisposed) throw new Rt("Calling 'cancelAndSet' on a disposed IntervalTimer");
		this.cancel();
		let r = i.setInterval(() => {
			t();
		}, e);
		this.disposable = C(() => {
			i.clearInterval(r), this.disposable = void 0;
		});
	}
	dispose() {
		this.cancel(), this.isDisposed = !0;
	}
};
(function() {
	typeof globalThis.requestIdleCallback != "function" || globalThis.cancelIdleCallback;
})();
var va;
((e) => {
	async function s(i) {
		let r, n = await Promise.all(i.map((o) => o.then((l) => l, (l) => {
			r || (r = l);
		})));
		if (typeof r < "u") throw r;
		return n;
	}
	e.settled = s;
	function t(i) {
		return new Promise(async (r, n) => {
			try {
				await i(r, n);
			} catch (o) {
				n(o);
			}
		});
	}
	e.withAsyncBody = t;
})(va ||= {});
var _e = class _e {
	static fromArray(t) {
		return new _e((e) => {
			e.emitMany(t);
		});
	}
	static fromPromise(t) {
		return new _e(async (e) => {
			e.emitMany(await t);
		});
	}
	static fromPromises(t) {
		return new _e(async (e) => {
			await Promise.all(t.map(async (i) => e.emitOne(await i)));
		});
	}
	static merge(t) {
		return new _e(async (e) => {
			await Promise.all(t.map(async (i) => {
				for await (let r of i) e.emitOne(r);
			}));
		});
	}
	constructor(t, e) {
		this._state = 0, this._results = [], this._error = null, this._onReturn = e, this._onStateChanged = new v$1(), queueMicrotask(async () => {
			let i = {
				emitOne: (r) => this.emitOne(r),
				emitMany: (r) => this.emitMany(r),
				reject: (r) => this.reject(r)
			};
			try {
				await Promise.resolve(t(i)), this.resolve();
			} catch (r) {
				this.reject(r);
			} finally {
				i.emitOne = void 0, i.emitMany = void 0, i.reject = void 0;
			}
		});
	}
	[Symbol.asyncIterator]() {
		let t = 0;
		return {
			next: async () => {
				do {
					if (this._state === 2) throw this._error;
					if (t < this._results.length) return {
						done: !1,
						value: this._results[t++]
					};
					if (this._state === 1) return {
						done: !0,
						value: void 0
					};
					await $.toPromise(this._onStateChanged.event);
				} while (!0);
			},
			return: async () => (this._onReturn?.(), {
				done: !0,
				value: void 0
			})
		};
	}
	static map(t, e) {
		return new _e(async (i) => {
			for await (let r of t) i.emitOne(e(r));
		});
	}
	map(t) {
		return _e.map(this, t);
	}
	static filter(t, e) {
		return new _e(async (i) => {
			for await (let r of t) e(r) && i.emitOne(r);
		});
	}
	filter(t) {
		return _e.filter(this, t);
	}
	static coalesce(t) {
		return _e.filter(t, (e) => !!e);
	}
	coalesce() {
		return _e.coalesce(this);
	}
	static async toPromise(t) {
		let e = [];
		for await (let i of t) e.push(i);
		return e;
	}
	toPromise() {
		return _e.toPromise(this);
	}
	emitOne(t) {
		this._state === 0 && (this._results.push(t), this._onStateChanged.fire());
	}
	emitMany(t) {
		this._state === 0 && (this._results = this._results.concat(t), this._onStateChanged.fire());
	}
	resolve() {
		this._state === 0 && (this._state = 1, this._onStateChanged.fire());
	}
	reject(t) {
		this._state === 0 && (this._state = 2, this._error = t, this._onStateChanged.fire());
	}
};
_e.EMPTY = _e.fromArray([]);
function Lo(s) {
	return 55296 <= s && s <= 56319;
}
function is(s) {
	return 56320 <= s && s <= 57343;
}
function Ao(s, t) {
	return (s - 55296 << 10) + (t - 56320) + 65536;
}
function Mo(s) {
	return ns(s, 0);
}
function ns(s, t) {
	switch (typeof s) {
		case "object": return s === null ? je(349, t) : Array.isArray(s) ? Ea(s, t) : Ta(s, t);
		case "string": return Po(s, t);
		case "boolean": return Sa(s, t);
		case "number": return je(s, t);
		case "undefined": return je(937, t);
		default: return je(617, t);
	}
}
function je(s, t) {
	return (t << 5) - t + s | 0;
}
function Sa(s, t) {
	return je(s ? 433 : 863, t);
}
function Po(s, t) {
	t = je(149417, t);
	for (let e = 0, i = s.length; e < i; e++) t = je(s.charCodeAt(e), t);
	return t;
}
function Ea(s, t) {
	return t = je(104579, t), s.reduce((e, i) => ns(i, e), t);
}
function Ta(s, t) {
	return t = je(181387, t), Object.keys(s).sort().reduce((e, i) => (e = Po(i, e), ns(s[i], e)), t);
}
function rs(s, t, e = 32) {
	let i = e - t, r = ~((1 << i) - 1);
	return (s << t | (r & s) >>> i) >>> 0;
}
function ko(s, t = 0, e = s.byteLength, i = 0) {
	for (let r = 0; r < e; r++) s[t + r] = i;
}
function Ia(s, t, e = "0") {
	for (; s.length < t;) s = e + s;
	return s;
}
function wi(s, t = 32) {
	return s instanceof ArrayBuffer ? Array.from(new Uint8Array(s)).map((e) => e.toString(16).padStart(2, "0")).join("") : Ia((s >>> 0).toString(16), t / 4);
}
var Cr = class Cr {
	constructor() {
		this._h0 = 1732584193;
		this._h1 = 4023233417;
		this._h2 = 2562383102;
		this._h3 = 271733878;
		this._h4 = 3285377520;
		this._buff = /* @__PURE__ */ new Uint8Array(67), this._buffDV = new DataView(this._buff.buffer), this._buffLen = 0, this._totalLen = 0, this._leftoverHighSurrogate = 0, this._finished = !1;
	}
	update(t) {
		let e = t.length;
		if (e === 0) return;
		let i = this._buff, r = this._buffLen, n = this._leftoverHighSurrogate, o, l;
		for (n !== 0 ? (o = n, l = -1, n = 0) : (o = t.charCodeAt(0), l = 0);;) {
			let a = o;
			if (Lo(o)) if (l + 1 < e) {
				let u = t.charCodeAt(l + 1);
				is(u) ? (l++, a = Ao(o, u)) : a = 65533;
			} else {
				n = o;
				break;
			}
			else is(o) && (a = 65533);
			if (r = this._push(i, r, a), l++, l < e) o = t.charCodeAt(l);
			else break;
		}
		this._buffLen = r, this._leftoverHighSurrogate = n;
	}
	_push(t, e, i) {
		return i < 128 ? t[e++] = i : i < 2048 ? (t[e++] = 192 | (i & 1984) >>> 6, t[e++] = 128 | (i & 63) >>> 0) : i < 65536 ? (t[e++] = 224 | (i & 61440) >>> 12, t[e++] = 128 | (i & 4032) >>> 6, t[e++] = 128 | (i & 63) >>> 0) : (t[e++] = 240 | (i & 1835008) >>> 18, t[e++] = 128 | (i & 258048) >>> 12, t[e++] = 128 | (i & 4032) >>> 6, t[e++] = 128 | (i & 63) >>> 0), e >= 64 && (this._step(), e -= 64, this._totalLen += 64, t[0] = t[64], t[1] = t[65], t[2] = t[66]), e;
	}
	digest() {
		return this._finished || (this._finished = !0, this._leftoverHighSurrogate && (this._leftoverHighSurrogate = 0, this._buffLen = this._push(this._buff, this._buffLen, 65533)), this._totalLen += this._buffLen, this._wrapUp()), wi(this._h0) + wi(this._h1) + wi(this._h2) + wi(this._h3) + wi(this._h4);
	}
	_wrapUp() {
		this._buff[this._buffLen++] = 128, ko(this._buff, this._buffLen), this._buffLen > 56 && (this._step(), ko(this._buff));
		let t = 8 * this._totalLen;
		this._buffDV.setUint32(56, Math.floor(t / 4294967296), !1), this._buffDV.setUint32(60, t % 4294967296, !1), this._step();
	}
	_step() {
		let t = Cr._bigBlock32, e = this._buffDV;
		for (let c = 0; c < 64; c += 4) t.setUint32(c, e.getUint32(c, !1), !1);
		for (let c = 64; c < 320; c += 4) t.setUint32(c, rs(t.getUint32(c - 12, !1) ^ t.getUint32(c - 32, !1) ^ t.getUint32(c - 56, !1) ^ t.getUint32(c - 64, !1), 1), !1);
		let i = this._h0, r = this._h1, n = this._h2, o = this._h3, l = this._h4, a, u, h;
		for (let c = 0; c < 80; c++) c < 20 ? (a = r & n | ~r & o, u = 1518500249) : c < 40 ? (a = r ^ n ^ o, u = 1859775393) : c < 60 ? (a = r & n | r & o | n & o, u = 2400959708) : (a = r ^ n ^ o, u = 3395469782), h = rs(i, 5) + a + l + u + t.getUint32(c * 4, !1) & 4294967295, l = o, o = n, n = rs(r, 30), r = i, i = h;
		this._h0 = this._h0 + i & 4294967295, this._h1 = this._h1 + r & 4294967295, this._h2 = this._h2 + n & 4294967295, this._h3 = this._h3 + o & 4294967295, this._h4 = this._h4 + l & 4294967295;
	}
};
Cr._bigBlock32 = /* @__PURE__ */ new DataView(/* @__PURE__ */ new ArrayBuffer(320));
var { registerWindow: Bh, getWindow: be, getDocument: Nh, getWindows: Fh, getWindowsCount: Hh, getWindowId: Oo, getWindowById: Wh, hasWindow: Uh, onDidRegisterWindow: No, onWillUnregisterWindow: Kh, onDidUnregisterWindow: zh } = function() {
	let s = /* @__PURE__ */ new Map();
	let t = {
		window: fe,
		disposables: new Ee()
	};
	s.set(fe.vscodeWindowId, t);
	let e = new v$1(), i = new v$1(), r = new v$1();
	function n(o, l) {
		return (typeof o == "number" ? s.get(o) : void 0) ?? (l ? t : void 0);
	}
	return {
		onDidRegisterWindow: e.event,
		onWillUnregisterWindow: r.event,
		onDidUnregisterWindow: i.event,
		registerWindow(o) {
			if (s.has(o.vscodeWindowId)) return D.None;
			let l = new Ee(), a = {
				window: o,
				disposables: l.add(new Ee())
			};
			return s.set(o.vscodeWindowId, a), l.add(C(() => {
				s.delete(o.vscodeWindowId), i.fire(o);
			})), l.add(L$1(o, Y.BEFORE_UNLOAD, () => {
				r.fire(o);
			})), e.fire(a), l;
		},
		getWindows() {
			return s.values();
		},
		getWindowsCount() {
			return s.size;
		},
		getWindowId(o) {
			return o.vscodeWindowId;
		},
		hasWindow(o) {
			return s.has(o);
		},
		getWindowById: n,
		getWindow(o) {
			let l = o;
			if (l?.ownerDocument?.defaultView) return l.ownerDocument.defaultView.window;
			let a = o;
			return a?.view ? a.view.window : fe;
		},
		getDocument(o) {
			return be(o).document;
		}
	};
}();
var ss = class {
	constructor(t, e, i, r) {
		this._node = t, this._type = e, this._handler = i, this._options = r || !1, this._node.addEventListener(this._type, this._handler, this._options);
	}
	dispose() {
		this._handler && (this._node.removeEventListener(this._type, this._handler, this._options), this._node = null, this._handler = null);
	}
};
function L$1(s, t, e, i) {
	return new ss(s, t, e, i);
}
function ya(s, t) {
	return function(e) {
		return t(new qe(s, e));
	};
}
function xa(s) {
	return function(t) {
		return s(new ft(t));
	};
}
var os = function(t, e, i, r) {
	let n = i;
	return e === "click" || e === "mousedown" || e === "contextmenu" ? n = ya(be(t), i) : (e === "keydown" || e === "keypress" || e === "keyup") && (n = xa(i)), L$1(t, e, n, r);
};
var mt;
var Mr = class extends kr {
	constructor(t) {
		super(), this.defaultTarget = t && be(t);
	}
	cancelAndSet(t, e, i) {
		return super.cancelAndSet(t, e, i ?? this.defaultTarget);
	}
};
var Di = class {
	constructor(t, e = 0) {
		this._runner = t, this.priority = e, this._canceled = !1;
	}
	dispose() {
		this._canceled = !0;
	}
	execute() {
		if (!this._canceled) try {
			this._runner();
		} catch (t) {
			Lt(t);
		}
	}
	static sort(t, e) {
		return e.priority - t.priority;
	}
};
(function() {
	let s = /* @__PURE__ */ new Map(), t = /* @__PURE__ */ new Map(), e = /* @__PURE__ */ new Map(), i = /* @__PURE__ */ new Map(), r = (n) => {
		e.set(n, !1);
		let o = s.get(n) ?? [];
		for (t.set(n, o), s.set(n, []), i.set(n, !0); o.length > 0;) o.sort(Di.sort), o.shift().execute();
		i.set(n, !1);
	};
	mt = (n, o, l = 0) => {
		let a = Oo(n), u = new Di(o, l), h = s.get(a);
		return h || (h = [], s.set(a, h)), h.push(u), e.get(a) || (e.set(a, !0), n.requestAnimationFrame(() => r(a))), u;
	};
})();
var pt = class pt {
	constructor(t, e) {
		this.width = t;
		this.height = e;
	}
	with(t = this.width, e = this.height) {
		return t !== this.width || e !== this.height ? new pt(t, e) : this;
	}
	static is(t) {
		return typeof t == "object" && typeof t.height == "number" && typeof t.width == "number";
	}
	static lift(t) {
		return t instanceof pt ? t : new pt(t.width, t.height);
	}
	static equals(t, e) {
		return t === e ? !0 : !t || !e ? !1 : t.width === e.width && t.height === e.height;
	}
};
pt.None = new pt(0, 0);
function Fo(s) {
	let t = s.getBoundingClientRect(), e = be(s);
	return {
		left: t.left + e.scrollX,
		top: t.top + e.scrollY,
		width: t.width,
		height: t.height
	};
}
new class {
	constructor() {
		this.mutationObservers = /* @__PURE__ */ new Map();
	}
	observe(s, t, e) {
		let i = this.mutationObservers.get(s);
		i || (i = /* @__PURE__ */ new Map(), this.mutationObservers.set(s, i));
		let r = Mo(e), n = i.get(r);
		if (n) n.users += 1;
		else {
			let o = new v$1(), l = new MutationObserver((u) => o.fire(u));
			l.observe(s, e);
			let a = n = {
				users: 1,
				observer: l,
				onDidMutate: o.event
			};
			t.add(C(() => {
				a.users -= 1, a.users === 0 && (o.dispose(), l.disconnect(), i?.delete(r), i?.size === 0 && this.mutationObservers.delete(s));
			})), i.set(r, n);
		}
		return n.onDidMutate;
	}
}();
var Y = {
	CLICK: "click",
	AUXCLICK: "auxclick",
	DBLCLICK: "dblclick",
	MOUSE_UP: "mouseup",
	MOUSE_DOWN: "mousedown",
	MOUSE_OVER: "mouseover",
	MOUSE_MOVE: "mousemove",
	MOUSE_OUT: "mouseout",
	MOUSE_ENTER: "mouseenter",
	MOUSE_LEAVE: "mouseleave",
	MOUSE_WHEEL: "wheel",
	POINTER_UP: "pointerup",
	POINTER_DOWN: "pointerdown",
	POINTER_MOVE: "pointermove",
	POINTER_LEAVE: "pointerleave",
	CONTEXT_MENU: "contextmenu",
	WHEEL: "wheel",
	KEY_DOWN: "keydown",
	KEY_PRESS: "keypress",
	KEY_UP: "keyup",
	LOAD: "load",
	BEFORE_UNLOAD: "beforeunload",
	UNLOAD: "unload",
	PAGE_SHOW: "pageshow",
	PAGE_HIDE: "pagehide",
	PASTE: "paste",
	ABORT: "abort",
	ERROR: "error",
	RESIZE: "resize",
	SCROLL: "scroll",
	FULLSCREEN_CHANGE: "fullscreenchange",
	WK_FULLSCREEN_CHANGE: "webkitfullscreenchange",
	SELECT: "select",
	CHANGE: "change",
	SUBMIT: "submit",
	RESET: "reset",
	FOCUS: "focus",
	FOCUS_IN: "focusin",
	FOCUS_OUT: "focusout",
	BLUR: "blur",
	INPUT: "input",
	STORAGE: "storage",
	DRAG_START: "dragstart",
	DRAG: "drag",
	DRAG_ENTER: "dragenter",
	DRAG_LEAVE: "dragleave",
	DRAG_OVER: "dragover",
	DROP: "drop",
	DRAG_END: "dragend",
	ANIMATION_START: Bt ? "webkitAnimationStart" : "animationstart",
	ANIMATION_END: Bt ? "webkitAnimationEnd" : "animationend",
	ANIMATION_ITERATION: Bt ? "webkitAnimationIteration" : "animationiteration"
};
var Da = /([\w\-]+)?(#([\w\-]+))?((\.([\w\-]+))*)/;
function Ho(s, t, e, ...i) {
	let r = Da.exec(t);
	if (!r) throw new Error("Bad use of emmet");
	let n = r[1] || "div", o;
	return s !== "http://www.w3.org/1999/xhtml" ? o = document.createElementNS(s, n) : o = document.createElement(n), r[3] && (o.id = r[3]), r[4] && (o.className = r[4].replace(/\./g, " ").trim()), e && Object.entries(e).forEach(([l, a]) => {
		typeof a > "u" || (/^on\w+$/.test(l) ? o[l] = a : l === "selected" ? a && o.setAttribute(l, "true") : o.setAttribute(l, a));
	}), o.append(...i), o;
}
function Ra(s, t, ...e) {
	return Ho("http://www.w3.org/1999/xhtml", s, t, ...e);
}
Ra.SVG = function(s, t, ...e) {
	return Ho("http://www.w3.org/2000/svg", s, t, ...e);
};
var ls = class {
	constructor(t) {
		this.domNode = t;
		this._maxWidth = "";
		this._width = "";
		this._height = "";
		this._top = "";
		this._left = "";
		this._bottom = "";
		this._right = "";
		this._paddingTop = "";
		this._paddingLeft = "";
		this._paddingBottom = "";
		this._paddingRight = "";
		this._fontFamily = "";
		this._fontWeight = "";
		this._fontSize = "";
		this._fontStyle = "";
		this._fontFeatureSettings = "";
		this._fontVariationSettings = "";
		this._textDecoration = "";
		this._lineHeight = "";
		this._letterSpacing = "";
		this._className = "";
		this._display = "";
		this._position = "";
		this._visibility = "";
		this._color = "";
		this._backgroundColor = "";
		this._layerHint = !1;
		this._contain = "none";
		this._boxShadow = "";
	}
	setMaxWidth(t) {
		let e = Ie(t);
		this._maxWidth !== e && (this._maxWidth = e, this.domNode.style.maxWidth = this._maxWidth);
	}
	setWidth(t) {
		let e = Ie(t);
		this._width !== e && (this._width = e, this.domNode.style.width = this._width);
	}
	setHeight(t) {
		let e = Ie(t);
		this._height !== e && (this._height = e, this.domNode.style.height = this._height);
	}
	setTop(t) {
		let e = Ie(t);
		this._top !== e && (this._top = e, this.domNode.style.top = this._top);
	}
	setLeft(t) {
		let e = Ie(t);
		this._left !== e && (this._left = e, this.domNode.style.left = this._left);
	}
	setBottom(t) {
		let e = Ie(t);
		this._bottom !== e && (this._bottom = e, this.domNode.style.bottom = this._bottom);
	}
	setRight(t) {
		let e = Ie(t);
		this._right !== e && (this._right = e, this.domNode.style.right = this._right);
	}
	setPaddingTop(t) {
		let e = Ie(t);
		this._paddingTop !== e && (this._paddingTop = e, this.domNode.style.paddingTop = this._paddingTop);
	}
	setPaddingLeft(t) {
		let e = Ie(t);
		this._paddingLeft !== e && (this._paddingLeft = e, this.domNode.style.paddingLeft = this._paddingLeft);
	}
	setPaddingBottom(t) {
		let e = Ie(t);
		this._paddingBottom !== e && (this._paddingBottom = e, this.domNode.style.paddingBottom = this._paddingBottom);
	}
	setPaddingRight(t) {
		let e = Ie(t);
		this._paddingRight !== e && (this._paddingRight = e, this.domNode.style.paddingRight = this._paddingRight);
	}
	setFontFamily(t) {
		this._fontFamily !== t && (this._fontFamily = t, this.domNode.style.fontFamily = this._fontFamily);
	}
	setFontWeight(t) {
		this._fontWeight !== t && (this._fontWeight = t, this.domNode.style.fontWeight = this._fontWeight);
	}
	setFontSize(t) {
		let e = Ie(t);
		this._fontSize !== e && (this._fontSize = e, this.domNode.style.fontSize = this._fontSize);
	}
	setFontStyle(t) {
		this._fontStyle !== t && (this._fontStyle = t, this.domNode.style.fontStyle = this._fontStyle);
	}
	setFontFeatureSettings(t) {
		this._fontFeatureSettings !== t && (this._fontFeatureSettings = t, this.domNode.style.fontFeatureSettings = this._fontFeatureSettings);
	}
	setFontVariationSettings(t) {
		this._fontVariationSettings !== t && (this._fontVariationSettings = t, this.domNode.style.fontVariationSettings = this._fontVariationSettings);
	}
	setTextDecoration(t) {
		this._textDecoration !== t && (this._textDecoration = t, this.domNode.style.textDecoration = this._textDecoration);
	}
	setLineHeight(t) {
		let e = Ie(t);
		this._lineHeight !== e && (this._lineHeight = e, this.domNode.style.lineHeight = this._lineHeight);
	}
	setLetterSpacing(t) {
		let e = Ie(t);
		this._letterSpacing !== e && (this._letterSpacing = e, this.domNode.style.letterSpacing = this._letterSpacing);
	}
	setClassName(t) {
		this._className !== t && (this._className = t, this.domNode.className = this._className);
	}
	toggleClassName(t, e) {
		this.domNode.classList.toggle(t, e), this._className = this.domNode.className;
	}
	setDisplay(t) {
		this._display !== t && (this._display = t, this.domNode.style.display = this._display);
	}
	setPosition(t) {
		this._position !== t && (this._position = t, this.domNode.style.position = this._position);
	}
	setVisibility(t) {
		this._visibility !== t && (this._visibility = t, this.domNode.style.visibility = this._visibility);
	}
	setColor(t) {
		this._color !== t && (this._color = t, this.domNode.style.color = this._color);
	}
	setBackgroundColor(t) {
		this._backgroundColor !== t && (this._backgroundColor = t, this.domNode.style.backgroundColor = this._backgroundColor);
	}
	setLayerHinting(t) {
		this._layerHint !== t && (this._layerHint = t, this.domNode.style.transform = this._layerHint ? "translate3d(0px, 0px, 0px)" : "");
	}
	setBoxShadow(t) {
		this._boxShadow !== t && (this._boxShadow = t, this.domNode.style.boxShadow = t);
	}
	setContain(t) {
		this._contain !== t && (this._contain = t, this.domNode.style.contain = this._contain);
	}
	setAttribute(t, e) {
		this.domNode.setAttribute(t, e);
	}
	removeAttribute(t) {
		this.domNode.removeAttribute(t);
	}
	appendChild(t) {
		this.domNode.appendChild(t.domNode);
	}
	removeChild(t) {
		this.domNode.removeChild(t.domNode);
	}
};
function Ie(s) {
	return typeof s == "number" ? `${s}px` : s;
}
function _t(s) {
	return new ls(s);
}
var Wt = class {
	constructor() {
		this._hooks = new Ee();
		this._pointerMoveCallback = null;
		this._onStopCallback = null;
	}
	dispose() {
		this.stopMonitoring(!1), this._hooks.dispose();
	}
	stopMonitoring(t, e) {
		if (!this.isMonitoring()) return;
		this._hooks.clear(), this._pointerMoveCallback = null;
		let i = this._onStopCallback;
		this._onStopCallback = null, t && i && i(e);
	}
	isMonitoring() {
		return !!this._pointerMoveCallback;
	}
	startMonitoring(t, e, i, r, n) {
		this.isMonitoring() && this.stopMonitoring(!1), this._pointerMoveCallback = r, this._onStopCallback = n;
		let o = t;
		try {
			t.setPointerCapture(e), this._hooks.add(C(() => {
				try {
					t.releasePointerCapture(e);
				} catch {}
			}));
		} catch {
			o = be(t);
		}
		this._hooks.add(L$1(o, Y.POINTER_MOVE, (l) => {
			if (l.buttons !== i) {
				this.stopMonitoring(!0);
				return;
			}
			l.preventDefault(), this._pointerMoveCallback(l);
		})), this._hooks.add(L$1(o, Y.POINTER_UP, (l) => this.stopMonitoring(!0)));
	}
};
function Wo(s, t, e) {
	let i = null, r = null;
	if (typeof e.value == "function" ? (i = "value", r = e.value, r.length !== 0 && console.warn("Memoize should only be used in functions with zero parameters")) : typeof e.get == "function" && (i = "get", r = e.get), !r) throw new Error("not supported");
	let n = `$memoize$${t}`;
	e[i] = function(...o) {
		return this.hasOwnProperty(n) || Object.defineProperty(this, n, {
			configurable: !1,
			enumerable: !1,
			writable: !1,
			value: r.apply(this, o)
		}), this[n];
	};
}
var He;
((n) => (n.Tap = "-xterm-gesturetap", n.Change = "-xterm-gesturechange", n.Start = "-xterm-gesturestart", n.End = "-xterm-gesturesend", n.Contextmenu = "-xterm-gesturecontextmenu"))(He ||= {});
var Q = class Q extends D {
	constructor() {
		super();
		this.dispatched = !1;
		this.targets = new Ct();
		this.ignoreTargets = new Ct();
		this.activeTouches = {}, this.handle = null, this._lastSetTapCountTime = 0, this._register($.runAndSubscribe(No, ({ window: e, disposables: i }) => {
			i.add(L$1(e.document, "touchstart", (r) => this.onTouchStart(r), { passive: !1 })), i.add(L$1(e.document, "touchend", (r) => this.onTouchEnd(e, r))), i.add(L$1(e.document, "touchmove", (r) => this.onTouchMove(r), { passive: !1 }));
		}, {
			window: fe,
			disposables: this._store
		}));
	}
	static addTarget(e) {
		if (!Q.isTouchDevice()) return D.None;
		Q.INSTANCE || (Q.INSTANCE = Gn(new Q()));
		return C(Q.INSTANCE.targets.push(e));
	}
	static ignoreTarget(e) {
		if (!Q.isTouchDevice()) return D.None;
		Q.INSTANCE || (Q.INSTANCE = Gn(new Q()));
		return C(Q.INSTANCE.ignoreTargets.push(e));
	}
	static isTouchDevice() {
		return "ontouchstart" in fe || navigator.maxTouchPoints > 0;
	}
	dispose() {
		this.handle && (this.handle.dispose(), this.handle = null), super.dispose();
	}
	onTouchStart(e) {
		let i = Date.now();
		this.handle && (this.handle.dispose(), this.handle = null);
		for (let r = 0, n = e.targetTouches.length; r < n; r++) {
			let o = e.targetTouches.item(r);
			this.activeTouches[o.identifier] = {
				id: o.identifier,
				initialTarget: o.target,
				initialTimeStamp: i,
				initialPageX: o.pageX,
				initialPageY: o.pageY,
				rollingTimestamps: [i],
				rollingPageX: [o.pageX],
				rollingPageY: [o.pageY]
			};
			let l = this.newGestureEvent(He.Start, o.target);
			l.pageX = o.pageX, l.pageY = o.pageY, this.dispatchEvent(l);
		}
		this.dispatched && (e.preventDefault(), e.stopPropagation(), this.dispatched = !1);
	}
	onTouchEnd(e, i) {
		let r = Date.now(), n = Object.keys(this.activeTouches).length;
		for (let o = 0, l = i.changedTouches.length; o < l; o++) {
			let a = i.changedTouches.item(o);
			if (!this.activeTouches.hasOwnProperty(String(a.identifier))) {
				console.warn("move of an UNKNOWN touch", a);
				continue;
			}
			let u = this.activeTouches[a.identifier], h = Date.now() - u.initialTimeStamp;
			if (h < Q.HOLD_DELAY && Math.abs(u.initialPageX - Se(u.rollingPageX)) < 30 && Math.abs(u.initialPageY - Se(u.rollingPageY)) < 30) {
				let c = this.newGestureEvent(He.Tap, u.initialTarget);
				c.pageX = Se(u.rollingPageX), c.pageY = Se(u.rollingPageY), this.dispatchEvent(c);
			} else if (h >= Q.HOLD_DELAY && Math.abs(u.initialPageX - Se(u.rollingPageX)) < 30 && Math.abs(u.initialPageY - Se(u.rollingPageY)) < 30) {
				let c = this.newGestureEvent(He.Contextmenu, u.initialTarget);
				c.pageX = Se(u.rollingPageX), c.pageY = Se(u.rollingPageY), this.dispatchEvent(c);
			} else if (n === 1) {
				let c = Se(u.rollingPageX), d = Se(u.rollingPageY), _ = Se(u.rollingTimestamps) - u.rollingTimestamps[0], p = c - u.rollingPageX[0], m = d - u.rollingPageY[0], f = [...this.targets].filter((A) => u.initialTarget instanceof Node && A.contains(u.initialTarget));
				this.inertia(e, f, r, Math.abs(p) / _, p > 0 ? 1 : -1, c, Math.abs(m) / _, m > 0 ? 1 : -1, d);
			}
			this.dispatchEvent(this.newGestureEvent(He.End, u.initialTarget)), delete this.activeTouches[a.identifier];
		}
		this.dispatched && (i.preventDefault(), i.stopPropagation(), this.dispatched = !1);
	}
	newGestureEvent(e, i) {
		let r = document.createEvent("CustomEvent");
		return r.initEvent(e, !1, !0), r.initialTarget = i, r.tapCount = 0, r;
	}
	dispatchEvent(e) {
		if (e.type === He.Tap) {
			let i = (/* @__PURE__ */ new Date()).getTime(), r = 0;
			i - this._lastSetTapCountTime > Q.CLEAR_TAP_COUNT_TIME ? r = 1 : r = 2, this._lastSetTapCountTime = i, e.tapCount = r;
		} else (e.type === He.Change || e.type === He.Contextmenu) && (this._lastSetTapCountTime = 0);
		if (e.initialTarget instanceof Node) {
			for (let r of this.ignoreTargets) if (r.contains(e.initialTarget)) return;
			let i = [];
			for (let r of this.targets) if (r.contains(e.initialTarget)) {
				let n = 0, o = e.initialTarget;
				for (; o && o !== r;) n++, o = o.parentElement;
				i.push([n, r]);
			}
			i.sort((r, n) => r[0] - n[0]);
			for (let [r, n] of i) n.dispatchEvent(e), this.dispatched = !0;
		}
	}
	inertia(e, i, r, n, o, l, a, u, h) {
		this.handle = mt(e, () => {
			let c = Date.now(), d = c - r, _ = 0, p = 0, m = !0;
			n += Q.SCROLL_FRICTION * d, a += Q.SCROLL_FRICTION * d, n > 0 && (m = !1, _ = o * n * d), a > 0 && (m = !1, p = u * a * d);
			let f = this.newGestureEvent(He.Change);
			f.translationX = _, f.translationY = p, i.forEach((A) => A.dispatchEvent(f)), m || this.inertia(e, i, c, n, o, l + _, a, u, h + p);
		});
	}
	onTouchMove(e) {
		let i = Date.now();
		for (let r = 0, n = e.changedTouches.length; r < n; r++) {
			let o = e.changedTouches.item(r);
			if (!this.activeTouches.hasOwnProperty(String(o.identifier))) {
				console.warn("end of an UNKNOWN touch", o);
				continue;
			}
			let l = this.activeTouches[o.identifier], a = this.newGestureEvent(He.Change, l.initialTarget);
			a.translationX = o.pageX - Se(l.rollingPageX), a.translationY = o.pageY - Se(l.rollingPageY), a.pageX = o.pageX, a.pageY = o.pageY, this.dispatchEvent(a), l.rollingPageX.length > 3 && (l.rollingPageX.shift(), l.rollingPageY.shift(), l.rollingTimestamps.shift()), l.rollingPageX.push(o.pageX), l.rollingPageY.push(o.pageY), l.rollingTimestamps.push(i);
		}
		this.dispatched && (e.preventDefault(), e.stopPropagation(), this.dispatched = !1);
	}
};
Q.SCROLL_FRICTION = -.005, Q.HOLD_DELAY = 700, Q.CLEAR_TAP_COUNT_TIME = 400, M([Wo], Q, "isTouchDevice", 1);
var Pr = Q;
var lt = class extends D {
	onclick(t, e) {
		this._register(L$1(t, Y.CLICK, (i) => e(new qe(be(t), i))));
	}
	onmousedown(t, e) {
		this._register(L$1(t, Y.MOUSE_DOWN, (i) => e(new qe(be(t), i))));
	}
	onmouseover(t, e) {
		this._register(L$1(t, Y.MOUSE_OVER, (i) => e(new qe(be(t), i))));
	}
	onmouseleave(t, e) {
		this._register(L$1(t, Y.MOUSE_LEAVE, (i) => e(new qe(be(t), i))));
	}
	onkeydown(t, e) {
		this._register(L$1(t, Y.KEY_DOWN, (i) => e(new ft(i))));
	}
	onkeyup(t, e) {
		this._register(L$1(t, Y.KEY_UP, (i) => e(new ft(i))));
	}
	oninput(t, e) {
		this._register(L$1(t, Y.INPUT, e));
	}
	onblur(t, e) {
		this._register(L$1(t, Y.BLUR, e));
	}
	onfocus(t, e) {
		this._register(L$1(t, Y.FOCUS, e));
	}
	onchange(t, e) {
		this._register(L$1(t, Y.CHANGE, e));
	}
	ignoreGesture(t) {
		return Pr.ignoreTarget(t);
	}
};
var Uo = 11;
var Or = class extends lt {
	constructor(t) {
		super(), this._onActivate = t.onActivate, this.bgDomNode = document.createElement("div"), this.bgDomNode.className = "arrow-background", this.bgDomNode.style.position = "absolute", this.bgDomNode.style.width = t.bgWidth + "px", this.bgDomNode.style.height = t.bgHeight + "px", typeof t.top < "u" && (this.bgDomNode.style.top = "0px"), typeof t.left < "u" && (this.bgDomNode.style.left = "0px"), typeof t.bottom < "u" && (this.bgDomNode.style.bottom = "0px"), typeof t.right < "u" && (this.bgDomNode.style.right = "0px"), this.domNode = document.createElement("div"), this.domNode.className = t.className, this.domNode.style.position = "absolute", this.domNode.style.width = Uo + "px", this.domNode.style.height = Uo + "px", typeof t.top < "u" && (this.domNode.style.top = t.top + "px"), typeof t.left < "u" && (this.domNode.style.left = t.left + "px"), typeof t.bottom < "u" && (this.domNode.style.bottom = t.bottom + "px"), typeof t.right < "u" && (this.domNode.style.right = t.right + "px"), this._pointerMoveMonitor = this._register(new Wt()), this._register(os(this.bgDomNode, Y.POINTER_DOWN, (e) => this._arrowPointerDown(e))), this._register(os(this.domNode, Y.POINTER_DOWN, (e) => this._arrowPointerDown(e))), this._pointerdownRepeatTimer = this._register(new Mr()), this._pointerdownScheduleRepeatTimer = this._register(new Ye());
	}
	_arrowPointerDown(t) {
		if (!t.target || !(t.target instanceof Element)) return;
		let e = () => {
			this._pointerdownRepeatTimer.cancelAndSet(() => this._onActivate(), 1e3 / 24, be(t));
		};
		this._onActivate(), this._pointerdownRepeatTimer.cancel(), this._pointerdownScheduleRepeatTimer.cancelAndSet(e, 200), this._pointerMoveMonitor.startMonitoring(t.target, t.pointerId, t.buttons, (i) => {}, () => {
			this._pointerdownRepeatTimer.cancel(), this._pointerdownScheduleRepeatTimer.cancel();
		}), t.preventDefault();
	}
};
var cs = class s {
	constructor(t, e, i, r, n, o, l) {
		this._forceIntegerValues = t;
		this._scrollStateBrand = void 0;
		this._forceIntegerValues && (e = e | 0, i = i | 0, r = r | 0, n = n | 0, o = o | 0, l = l | 0), this.rawScrollLeft = r, this.rawScrollTop = l, e < 0 && (e = 0), r + e > i && (r = i - e), r < 0 && (r = 0), n < 0 && (n = 0), l + n > o && (l = o - n), l < 0 && (l = 0), this.width = e, this.scrollWidth = i, this.scrollLeft = r, this.height = n, this.scrollHeight = o, this.scrollTop = l;
	}
	equals(t) {
		return this.rawScrollLeft === t.rawScrollLeft && this.rawScrollTop === t.rawScrollTop && this.width === t.width && this.scrollWidth === t.scrollWidth && this.scrollLeft === t.scrollLeft && this.height === t.height && this.scrollHeight === t.scrollHeight && this.scrollTop === t.scrollTop;
	}
	withScrollDimensions(t, e) {
		return new s(this._forceIntegerValues, typeof t.width < "u" ? t.width : this.width, typeof t.scrollWidth < "u" ? t.scrollWidth : this.scrollWidth, e ? this.rawScrollLeft : this.scrollLeft, typeof t.height < "u" ? t.height : this.height, typeof t.scrollHeight < "u" ? t.scrollHeight : this.scrollHeight, e ? this.rawScrollTop : this.scrollTop);
	}
	withScrollPosition(t) {
		return new s(this._forceIntegerValues, this.width, this.scrollWidth, typeof t.scrollLeft < "u" ? t.scrollLeft : this.rawScrollLeft, this.height, this.scrollHeight, typeof t.scrollTop < "u" ? t.scrollTop : this.rawScrollTop);
	}
	createScrollEvent(t, e) {
		let i = this.width !== t.width, r = this.scrollWidth !== t.scrollWidth, n = this.scrollLeft !== t.scrollLeft, o = this.height !== t.height, l = this.scrollHeight !== t.scrollHeight, a = this.scrollTop !== t.scrollTop;
		return {
			inSmoothScrolling: e,
			oldWidth: t.width,
			oldScrollWidth: t.scrollWidth,
			oldScrollLeft: t.scrollLeft,
			width: this.width,
			scrollWidth: this.scrollWidth,
			scrollLeft: this.scrollLeft,
			oldHeight: t.height,
			oldScrollHeight: t.scrollHeight,
			oldScrollTop: t.scrollTop,
			height: this.height,
			scrollHeight: this.scrollHeight,
			scrollTop: this.scrollTop,
			widthChanged: i,
			scrollWidthChanged: r,
			scrollLeftChanged: n,
			heightChanged: o,
			scrollHeightChanged: l,
			scrollTopChanged: a
		};
	}
};
var Ri = class extends D {
	constructor(e) {
		super();
		this._scrollableBrand = void 0;
		this._onScroll = this._register(new v$1());
		this.onScroll = this._onScroll.event;
		this._smoothScrollDuration = e.smoothScrollDuration, this._scheduleAtNextAnimationFrame = e.scheduleAtNextAnimationFrame, this._state = new cs(e.forceIntegerValues, 0, 0, 0, 0, 0, 0), this._smoothScrolling = null;
	}
	dispose() {
		this._smoothScrolling && (this._smoothScrolling.dispose(), this._smoothScrolling = null), super.dispose();
	}
	setSmoothScrollDuration(e) {
		this._smoothScrollDuration = e;
	}
	validateScrollPosition(e) {
		return this._state.withScrollPosition(e);
	}
	getScrollDimensions() {
		return this._state;
	}
	setScrollDimensions(e, i) {
		let r = this._state.withScrollDimensions(e, i);
		this._setState(r, !!this._smoothScrolling), this._smoothScrolling?.acceptScrollDimensions(this._state);
	}
	getFutureScrollPosition() {
		return this._smoothScrolling ? this._smoothScrolling.to : this._state;
	}
	getCurrentScrollPosition() {
		return this._state;
	}
	setScrollPositionNow(e) {
		let i = this._state.withScrollPosition(e);
		this._smoothScrolling && (this._smoothScrolling.dispose(), this._smoothScrolling = null), this._setState(i, !1);
	}
	setScrollPositionSmooth(e, i) {
		if (this._smoothScrollDuration === 0) return this.setScrollPositionNow(e);
		if (this._smoothScrolling) {
			e = {
				scrollLeft: typeof e.scrollLeft > "u" ? this._smoothScrolling.to.scrollLeft : e.scrollLeft,
				scrollTop: typeof e.scrollTop > "u" ? this._smoothScrolling.to.scrollTop : e.scrollTop
			};
			let r = this._state.withScrollPosition(e);
			if (this._smoothScrolling.to.scrollLeft === r.scrollLeft && this._smoothScrolling.to.scrollTop === r.scrollTop) return;
			let n;
			i ? n = new Nr(this._smoothScrolling.from, r, this._smoothScrolling.startTime, this._smoothScrolling.duration) : n = this._smoothScrolling.combine(this._state, r, this._smoothScrollDuration), this._smoothScrolling.dispose(), this._smoothScrolling = n;
		} else {
			let r = this._state.withScrollPosition(e);
			this._smoothScrolling = Nr.start(this._state, r, this._smoothScrollDuration);
		}
		this._smoothScrolling.animationFrameDisposable = this._scheduleAtNextAnimationFrame(() => {
			this._smoothScrolling && (this._smoothScrolling.animationFrameDisposable = null, this._performSmoothScrolling());
		});
	}
	hasPendingScrollAnimation() {
		return !!this._smoothScrolling;
	}
	_performSmoothScrolling() {
		if (!this._smoothScrolling) return;
		let e = this._smoothScrolling.tick(), i = this._state.withScrollPosition(e);
		if (this._setState(i, !0), !!this._smoothScrolling) {
			if (e.isDone) {
				this._smoothScrolling.dispose(), this._smoothScrolling = null;
				return;
			}
			this._smoothScrolling.animationFrameDisposable = this._scheduleAtNextAnimationFrame(() => {
				this._smoothScrolling && (this._smoothScrolling.animationFrameDisposable = null, this._performSmoothScrolling());
			});
		}
	}
	_setState(e, i) {
		let r = this._state;
		r.equals(e) || (this._state = e, this._onScroll.fire(this._state.createScrollEvent(r, i)));
	}
};
var Br = class {
	constructor(t, e, i) {
		this.scrollLeft = t, this.scrollTop = e, this.isDone = i;
	}
};
function as(s, t) {
	let e = t - s;
	return function(i) {
		return s + e * ka(i);
	};
}
function La(s, t, e) {
	return function(i) {
		return i < e ? s(i / e) : t((i - e) / (1 - e));
	};
}
var Nr = class s {
	constructor(t, e, i, r) {
		this.from = t, this.to = e, this.duration = r, this.startTime = i, this.animationFrameDisposable = null, this._initAnimations();
	}
	_initAnimations() {
		this.scrollLeft = this._initAnimation(this.from.scrollLeft, this.to.scrollLeft, this.to.width), this.scrollTop = this._initAnimation(this.from.scrollTop, this.to.scrollTop, this.to.height);
	}
	_initAnimation(t, e, i) {
		if (Math.abs(t - e) > 2.5 * i) {
			let n, o;
			return t < e ? (n = t + .75 * i, o = e - .75 * i) : (n = t - .75 * i, o = e + .75 * i), La(as(t, n), as(o, e), .33);
		}
		return as(t, e);
	}
	dispose() {
		this.animationFrameDisposable !== null && (this.animationFrameDisposable.dispose(), this.animationFrameDisposable = null);
	}
	acceptScrollDimensions(t) {
		this.to = t.withScrollPosition(this.to), this._initAnimations();
	}
	tick() {
		return this._tick(Date.now());
	}
	_tick(t) {
		let e = (t - this.startTime) / this.duration;
		if (e < 1) return new Br(this.scrollLeft(e), this.scrollTop(e), !1);
		return new Br(this.to.scrollLeft, this.to.scrollTop, !0);
	}
	combine(t, e, i) {
		return s.start(t, e, i);
	}
	static start(t, e, i) {
		i = i + 10;
		let r = Date.now() - 10;
		return new s(t, e, r, i);
	}
};
function Aa(s) {
	return Math.pow(s, 3);
}
function ka(s) {
	return 1 - Aa(1 - s);
}
var Fr = class extends D {
	constructor(t, e, i) {
		super(), this._visibility = t, this._visibleClassName = e, this._invisibleClassName = i, this._domNode = null, this._isVisible = !1, this._isNeeded = !1, this._rawShouldBeVisible = !1, this._shouldBeVisible = !1, this._revealTimer = this._register(new Ye());
	}
	setVisibility(t) {
		this._visibility !== t && (this._visibility = t, this._updateShouldBeVisible());
	}
	setShouldBeVisible(t) {
		this._rawShouldBeVisible = t, this._updateShouldBeVisible();
	}
	_applyVisibilitySetting() {
		return this._visibility === 2 ? !1 : this._visibility === 3 ? !0 : this._rawShouldBeVisible;
	}
	_updateShouldBeVisible() {
		let t = this._applyVisibilitySetting();
		this._shouldBeVisible !== t && (this._shouldBeVisible = t, this.ensureVisibility());
	}
	setIsNeeded(t) {
		this._isNeeded !== t && (this._isNeeded = t, this.ensureVisibility());
	}
	setDomNode(t) {
		this._domNode = t, this._domNode.setClassName(this._invisibleClassName), this.setShouldBeVisible(!1);
	}
	ensureVisibility() {
		if (!this._isNeeded) {
			this._hide(!1);
			return;
		}
		this._shouldBeVisible ? this._reveal() : this._hide(!0);
	}
	_reveal() {
		this._isVisible || (this._isVisible = !0, this._revealTimer.setIfNotSet(() => {
			this._domNode?.setClassName(this._visibleClassName);
		}, 0));
	}
	_hide(t) {
		this._revealTimer.cancel(), this._isVisible && (this._isVisible = !1, this._domNode?.setClassName(this._invisibleClassName + (t ? " fade" : "")));
	}
};
var Ca = 140;
var Ut = class extends lt {
	constructor(t) {
		super(), this._lazyRender = t.lazyRender, this._host = t.host, this._scrollable = t.scrollable, this._scrollByPage = t.scrollByPage, this._scrollbarState = t.scrollbarState, this._visibilityController = this._register(new Fr(t.visibility, "visible scrollbar " + t.extraScrollbarClassName, "invisible scrollbar " + t.extraScrollbarClassName)), this._visibilityController.setIsNeeded(this._scrollbarState.isNeeded()), this._pointerMoveMonitor = this._register(new Wt()), this._shouldRender = !0, this.domNode = _t(document.createElement("div")), this.domNode.setAttribute("role", "presentation"), this.domNode.setAttribute("aria-hidden", "true"), this._visibilityController.setDomNode(this.domNode), this.domNode.setPosition("absolute"), this._register(L$1(this.domNode.domNode, Y.POINTER_DOWN, (e) => this._domNodePointerDown(e)));
	}
	_createArrow(t) {
		let e = this._register(new Or(t));
		this.domNode.domNode.appendChild(e.bgDomNode), this.domNode.domNode.appendChild(e.domNode);
	}
	_createSlider(t, e, i, r) {
		this.slider = _t(document.createElement("div")), this.slider.setClassName("slider"), this.slider.setPosition("absolute"), this.slider.setTop(t), this.slider.setLeft(e), typeof i == "number" && this.slider.setWidth(i), typeof r == "number" && this.slider.setHeight(r), this.slider.setLayerHinting(!0), this.slider.setContain("strict"), this.domNode.domNode.appendChild(this.slider.domNode), this._register(L$1(this.slider.domNode, Y.POINTER_DOWN, (n) => {
			n.button === 0 && (n.preventDefault(), this._sliderPointerDown(n));
		})), this.onclick(this.slider.domNode, (n) => {
			n.leftButton && n.stopPropagation();
		});
	}
	_onElementSize(t) {
		return this._scrollbarState.setVisibleSize(t) && (this._visibilityController.setIsNeeded(this._scrollbarState.isNeeded()), this._shouldRender = !0, this._lazyRender || this.render()), this._shouldRender;
	}
	_onElementScrollSize(t) {
		return this._scrollbarState.setScrollSize(t) && (this._visibilityController.setIsNeeded(this._scrollbarState.isNeeded()), this._shouldRender = !0, this._lazyRender || this.render()), this._shouldRender;
	}
	_onElementScrollPosition(t) {
		return this._scrollbarState.setScrollPosition(t) && (this._visibilityController.setIsNeeded(this._scrollbarState.isNeeded()), this._shouldRender = !0, this._lazyRender || this.render()), this._shouldRender;
	}
	beginReveal() {
		this._visibilityController.setShouldBeVisible(!0);
	}
	beginHide() {
		this._visibilityController.setShouldBeVisible(!1);
	}
	render() {
		this._shouldRender && (this._shouldRender = !1, this._renderDomNode(this._scrollbarState.getRectangleLargeSize(), this._scrollbarState.getRectangleSmallSize()), this._updateSlider(this._scrollbarState.getSliderSize(), this._scrollbarState.getArrowSize() + this._scrollbarState.getSliderPosition()));
	}
	_domNodePointerDown(t) {
		t.target === this.domNode.domNode && this._onPointerDown(t);
	}
	delegatePointerDown(t) {
		let e = this.domNode.domNode.getClientRects()[0].top, i = e + this._scrollbarState.getSliderPosition(), r = e + this._scrollbarState.getSliderPosition() + this._scrollbarState.getSliderSize(), n = this._sliderPointerPosition(t);
		i <= n && n <= r ? t.button === 0 && (t.preventDefault(), this._sliderPointerDown(t)) : this._onPointerDown(t);
	}
	_onPointerDown(t) {
		let e, i;
		if (t.target === this.domNode.domNode && typeof t.offsetX == "number" && typeof t.offsetY == "number") e = t.offsetX, i = t.offsetY;
		else {
			let n = Fo(this.domNode.domNode);
			e = t.pageX - n.left, i = t.pageY - n.top;
		}
		let r = this._pointerDownRelativePosition(e, i);
		this._setDesiredScrollPositionNow(this._scrollByPage ? this._scrollbarState.getDesiredScrollPositionFromOffsetPaged(r) : this._scrollbarState.getDesiredScrollPositionFromOffset(r)), t.button === 0 && (t.preventDefault(), this._sliderPointerDown(t));
	}
	_sliderPointerDown(t) {
		if (!t.target || !(t.target instanceof Element)) return;
		let e = this._sliderPointerPosition(t), i = this._sliderOrthogonalPointerPosition(t), r = this._scrollbarState.clone();
		this.slider.toggleClassName("active", !0), this._pointerMoveMonitor.startMonitoring(t.target, t.pointerId, t.buttons, (n) => {
			let o = this._sliderOrthogonalPointerPosition(n), l = Math.abs(o - i);
			if (wr && l > Ca) {
				this._setDesiredScrollPositionNow(r.getScrollPosition());
				return;
			}
			let u = this._sliderPointerPosition(n) - e;
			this._setDesiredScrollPositionNow(r.getDesiredScrollPositionFromDelta(u));
		}, () => {
			this.slider.toggleClassName("active", !1), this._host.onDragEnd();
		}), this._host.onDragStart();
	}
	_setDesiredScrollPositionNow(t) {
		let e = {};
		this.writeScrollPosition(e, t), this._scrollable.setScrollPositionNow(e);
	}
	updateScrollbarSize(t) {
		this._updateScrollbarSize(t), this._scrollbarState.setScrollbarSize(t), this._shouldRender = !0, this._lazyRender || this.render();
	}
	isNeeded() {
		return this._scrollbarState.isNeeded();
	}
};
var Kt = class s {
	constructor(t, e, i, r, n, o) {
		this._scrollbarSize = Math.round(e), this._oppositeScrollbarSize = Math.round(i), this._arrowSize = Math.round(t), this._visibleSize = r, this._scrollSize = n, this._scrollPosition = o, this._computedAvailableSize = 0, this._computedIsNeeded = !1, this._computedSliderSize = 0, this._computedSliderRatio = 0, this._computedSliderPosition = 0, this._refreshComputedValues();
	}
	clone() {
		return new s(this._arrowSize, this._scrollbarSize, this._oppositeScrollbarSize, this._visibleSize, this._scrollSize, this._scrollPosition);
	}
	setVisibleSize(t) {
		let e = Math.round(t);
		return this._visibleSize !== e ? (this._visibleSize = e, this._refreshComputedValues(), !0) : !1;
	}
	setScrollSize(t) {
		let e = Math.round(t);
		return this._scrollSize !== e ? (this._scrollSize = e, this._refreshComputedValues(), !0) : !1;
	}
	setScrollPosition(t) {
		let e = Math.round(t);
		return this._scrollPosition !== e ? (this._scrollPosition = e, this._refreshComputedValues(), !0) : !1;
	}
	setScrollbarSize(t) {
		this._scrollbarSize = Math.round(t);
	}
	setOppositeScrollbarSize(t) {
		this._oppositeScrollbarSize = Math.round(t);
	}
	static _computeValues(t, e, i, r, n) {
		let o = Math.max(0, i - t), l = Math.max(0, o - 2 * e), a = r > 0 && r > i;
		if (!a) return {
			computedAvailableSize: Math.round(o),
			computedIsNeeded: a,
			computedSliderSize: Math.round(l),
			computedSliderRatio: 0,
			computedSliderPosition: 0
		};
		let u = Math.round(Math.max(20, Math.floor(i * l / r))), h = (l - u) / (r - i), c = n * h;
		return {
			computedAvailableSize: Math.round(o),
			computedIsNeeded: a,
			computedSliderSize: Math.round(u),
			computedSliderRatio: h,
			computedSliderPosition: Math.round(c)
		};
	}
	_refreshComputedValues() {
		let t = s._computeValues(this._oppositeScrollbarSize, this._arrowSize, this._visibleSize, this._scrollSize, this._scrollPosition);
		this._computedAvailableSize = t.computedAvailableSize, this._computedIsNeeded = t.computedIsNeeded, this._computedSliderSize = t.computedSliderSize, this._computedSliderRatio = t.computedSliderRatio, this._computedSliderPosition = t.computedSliderPosition;
	}
	getArrowSize() {
		return this._arrowSize;
	}
	getScrollPosition() {
		return this._scrollPosition;
	}
	getRectangleLargeSize() {
		return this._computedAvailableSize;
	}
	getRectangleSmallSize() {
		return this._scrollbarSize;
	}
	isNeeded() {
		return this._computedIsNeeded;
	}
	getSliderSize() {
		return this._computedSliderSize;
	}
	getSliderPosition() {
		return this._computedSliderPosition;
	}
	getDesiredScrollPositionFromOffset(t) {
		if (!this._computedIsNeeded) return 0;
		let e = t - this._arrowSize - this._computedSliderSize / 2;
		return Math.round(e / this._computedSliderRatio);
	}
	getDesiredScrollPositionFromOffsetPaged(t) {
		if (!this._computedIsNeeded) return 0;
		let e = t - this._arrowSize, i = this._scrollPosition;
		return e < this._computedSliderPosition ? i -= this._visibleSize : i += this._visibleSize, i;
	}
	getDesiredScrollPositionFromDelta(t) {
		if (!this._computedIsNeeded) return 0;
		let e = this._computedSliderPosition + t;
		return Math.round(e / this._computedSliderRatio);
	}
};
var Wr = class extends Ut {
	constructor(t, e, i) {
		let r = t.getScrollDimensions(), n = t.getCurrentScrollPosition();
		if (super({
			lazyRender: e.lazyRender,
			host: i,
			scrollbarState: new Kt(e.horizontalHasArrows ? e.arrowSize : 0, e.horizontal === 2 ? 0 : e.horizontalScrollbarSize, e.vertical === 2 ? 0 : e.verticalScrollbarSize, r.width, r.scrollWidth, n.scrollLeft),
			visibility: e.horizontal,
			extraScrollbarClassName: "horizontal",
			scrollable: t,
			scrollByPage: e.scrollByPage
		}), e.horizontalHasArrows) throw new Error("horizontalHasArrows is not supported in xterm.js");
		this._createSlider(Math.floor((e.horizontalScrollbarSize - e.horizontalSliderSize) / 2), 0, void 0, e.horizontalSliderSize);
	}
	_updateSlider(t, e) {
		this.slider.setWidth(t), this.slider.setLeft(e);
	}
	_renderDomNode(t, e) {
		this.domNode.setWidth(t), this.domNode.setHeight(e), this.domNode.setLeft(0), this.domNode.setBottom(0);
	}
	onDidScroll(t) {
		return this._shouldRender = this._onElementScrollSize(t.scrollWidth) || this._shouldRender, this._shouldRender = this._onElementScrollPosition(t.scrollLeft) || this._shouldRender, this._shouldRender = this._onElementSize(t.width) || this._shouldRender, this._shouldRender;
	}
	_pointerDownRelativePosition(t, e) {
		return t;
	}
	_sliderPointerPosition(t) {
		return t.pageX;
	}
	_sliderOrthogonalPointerPosition(t) {
		return t.pageY;
	}
	_updateScrollbarSize(t) {
		this.slider.setHeight(t);
	}
	writeScrollPosition(t, e) {
		t.scrollLeft = e;
	}
	updateOptions(t) {
		this.updateScrollbarSize(t.horizontal === 2 ? 0 : t.horizontalScrollbarSize), this._scrollbarState.setOppositeScrollbarSize(t.vertical === 2 ? 0 : t.verticalScrollbarSize), this._visibilityController.setVisibility(t.horizontal), this._scrollByPage = t.scrollByPage;
	}
};
var Ur = class extends Ut {
	constructor(t, e, i) {
		let r = t.getScrollDimensions(), n = t.getCurrentScrollPosition();
		if (super({
			lazyRender: e.lazyRender,
			host: i,
			scrollbarState: new Kt(e.verticalHasArrows ? e.arrowSize : 0, e.vertical === 2 ? 0 : e.verticalScrollbarSize, 0, r.height, r.scrollHeight, n.scrollTop),
			visibility: e.vertical,
			extraScrollbarClassName: "vertical",
			scrollable: t,
			scrollByPage: e.scrollByPage
		}), e.verticalHasArrows) throw new Error("horizontalHasArrows is not supported in xterm.js");
		this._createSlider(0, Math.floor((e.verticalScrollbarSize - e.verticalSliderSize) / 2), e.verticalSliderSize, void 0);
	}
	_updateSlider(t, e) {
		this.slider.setHeight(t), this.slider.setTop(e);
	}
	_renderDomNode(t, e) {
		this.domNode.setWidth(e), this.domNode.setHeight(t), this.domNode.setRight(0), this.domNode.setTop(0);
	}
	onDidScroll(t) {
		return this._shouldRender = this._onElementScrollSize(t.scrollHeight) || this._shouldRender, this._shouldRender = this._onElementScrollPosition(t.scrollTop) || this._shouldRender, this._shouldRender = this._onElementSize(t.height) || this._shouldRender, this._shouldRender;
	}
	_pointerDownRelativePosition(t, e) {
		return e;
	}
	_sliderPointerPosition(t) {
		return t.pageY;
	}
	_sliderOrthogonalPointerPosition(t) {
		return t.pageX;
	}
	_updateScrollbarSize(t) {
		this.slider.setWidth(t);
	}
	writeScrollPosition(t, e) {
		t.scrollTop = e;
	}
	updateOptions(t) {
		this.updateScrollbarSize(t.vertical === 2 ? 0 : t.verticalScrollbarSize), this._scrollbarState.setOppositeScrollbarSize(0), this._visibilityController.setVisibility(t.vertical), this._scrollByPage = t.scrollByPage;
	}
};
var Ma = 500;
var Ko = 50;
var zo = !0;
var us = class {
	constructor(t, e, i) {
		this.timestamp = t, this.deltaX = e, this.deltaY = i, this.score = 0;
	}
};
var zr = class zr {
	constructor() {
		this._capacity = 5, this._memory = [], this._front = -1, this._rear = -1;
	}
	isPhysicalMouseWheel() {
		if (this._front === -1 && this._rear === -1) return !1;
		let t = 1, e = 0, i = 1, r = this._rear;
		do {
			let n = r === this._front ? t : Math.pow(2, -i);
			if (t -= n, e += this._memory[r].score * n, r === this._front) break;
			r = (this._capacity + r - 1) % this._capacity, i++;
		} while (!0);
		return e <= .5;
	}
	acceptStandardWheelEvent(t) {
		if (Ti) {
			let i = mo(be(t.browserEvent));
			this.accept(Date.now(), t.deltaX * i, t.deltaY * i);
		} else this.accept(Date.now(), t.deltaX, t.deltaY);
	}
	accept(t, e, i) {
		let r = null, n = new us(t, e, i);
		this._front === -1 && this._rear === -1 ? (this._memory[0] = n, this._front = 0, this._rear = 0) : (r = this._memory[this._rear], this._rear = (this._rear + 1) % this._capacity, this._rear === this._front && (this._front = (this._front + 1) % this._capacity), this._memory[this._rear] = n), n.score = this._computeScore(n, r);
	}
	_computeScore(t, e) {
		if (Math.abs(t.deltaX) > 0 && Math.abs(t.deltaY) > 0) return 1;
		let i = .5;
		if ((!this._isAlmostInt(t.deltaX) || !this._isAlmostInt(t.deltaY)) && (i += .25), e) {
			let r = Math.abs(t.deltaX), n = Math.abs(t.deltaY), o = Math.abs(e.deltaX), l = Math.abs(e.deltaY), a = Math.max(Math.min(r, o), 1), u = Math.max(Math.min(n, l), 1), h = Math.max(r, o), c = Math.max(n, l);
			h % a === 0 && c % u === 0 && (i -= .5);
		}
		return Math.min(Math.max(i, 0), 1);
	}
	_isAlmostInt(t) {
		return Math.abs(Math.round(t) - t) < .01;
	}
};
zr.INSTANCE = new zr();
var hs = zr;
var ds = class extends lt {
	constructor(e, i, r) {
		super();
		this._onScroll = this._register(new v$1());
		this.onScroll = this._onScroll.event;
		this._onWillScroll = this._register(new v$1());
		this.onWillScroll = this._onWillScroll.event;
		this._options = Pa(i), this._scrollable = r, this._register(this._scrollable.onScroll((o) => {
			this._onWillScroll.fire(o), this._onDidScroll(o), this._onScroll.fire(o);
		}));
		let n = {
			onMouseWheel: (o) => this._onMouseWheel(o),
			onDragStart: () => this._onDragStart(),
			onDragEnd: () => this._onDragEnd()
		};
		this._verticalScrollbar = this._register(new Ur(this._scrollable, this._options, n)), this._horizontalScrollbar = this._register(new Wr(this._scrollable, this._options, n)), this._domNode = document.createElement("div"), this._domNode.className = "xterm-scrollable-element " + this._options.className, this._domNode.setAttribute("role", "presentation"), this._domNode.style.position = "relative", this._domNode.appendChild(e), this._domNode.appendChild(this._horizontalScrollbar.domNode.domNode), this._domNode.appendChild(this._verticalScrollbar.domNode.domNode), this._options.useShadows ? (this._leftShadowDomNode = _t(document.createElement("div")), this._leftShadowDomNode.setClassName("shadow"), this._domNode.appendChild(this._leftShadowDomNode.domNode), this._topShadowDomNode = _t(document.createElement("div")), this._topShadowDomNode.setClassName("shadow"), this._domNode.appendChild(this._topShadowDomNode.domNode), this._topLeftShadowDomNode = _t(document.createElement("div")), this._topLeftShadowDomNode.setClassName("shadow"), this._domNode.appendChild(this._topLeftShadowDomNode.domNode)) : (this._leftShadowDomNode = null, this._topShadowDomNode = null, this._topLeftShadowDomNode = null), this._listenOnDomNode = this._options.listenOnDomNode || this._domNode, this._mouseWheelToDispose = [], this._setListeningToMouseWheel(this._options.handleMouseWheel), this.onmouseover(this._listenOnDomNode, (o) => this._onMouseOver(o)), this.onmouseleave(this._listenOnDomNode, (o) => this._onMouseLeave(o)), this._hideTimeout = this._register(new Ye()), this._isDragging = !1, this._mouseIsOver = !1, this._shouldRender = !0, this._revealOnScroll = !0;
	}
	get options() {
		return this._options;
	}
	dispose() {
		this._mouseWheelToDispose = Ne(this._mouseWheelToDispose), super.dispose();
	}
	getDomNode() {
		return this._domNode;
	}
	getOverviewRulerLayoutInfo() {
		return {
			parent: this._domNode,
			insertBefore: this._verticalScrollbar.domNode.domNode
		};
	}
	delegateVerticalScrollbarPointerDown(e) {
		this._verticalScrollbar.delegatePointerDown(e);
	}
	getScrollDimensions() {
		return this._scrollable.getScrollDimensions();
	}
	setScrollDimensions(e) {
		this._scrollable.setScrollDimensions(e, !1);
	}
	updateClassName(e) {
		this._options.className = e, Te && (this._options.className += " mac"), this._domNode.className = "xterm-scrollable-element " + this._options.className;
	}
	updateOptions(e) {
		typeof e.handleMouseWheel < "u" && (this._options.handleMouseWheel = e.handleMouseWheel, this._setListeningToMouseWheel(this._options.handleMouseWheel)), typeof e.mouseWheelScrollSensitivity < "u" && (this._options.mouseWheelScrollSensitivity = e.mouseWheelScrollSensitivity), typeof e.fastScrollSensitivity < "u" && (this._options.fastScrollSensitivity = e.fastScrollSensitivity), typeof e.scrollPredominantAxis < "u" && (this._options.scrollPredominantAxis = e.scrollPredominantAxis), typeof e.horizontal < "u" && (this._options.horizontal = e.horizontal), typeof e.vertical < "u" && (this._options.vertical = e.vertical), typeof e.horizontalScrollbarSize < "u" && (this._options.horizontalScrollbarSize = e.horizontalScrollbarSize), typeof e.verticalScrollbarSize < "u" && (this._options.verticalScrollbarSize = e.verticalScrollbarSize), typeof e.scrollByPage < "u" && (this._options.scrollByPage = e.scrollByPage), this._horizontalScrollbar.updateOptions(this._options), this._verticalScrollbar.updateOptions(this._options), this._options.lazyRender || this._render();
	}
	setRevealOnScroll(e) {
		this._revealOnScroll = e;
	}
	delegateScrollFromMouseWheelEvent(e) {
		this._onMouseWheel(new xi(e));
	}
	_setListeningToMouseWheel(e) {
		if (this._mouseWheelToDispose.length > 0 !== e && (this._mouseWheelToDispose = Ne(this._mouseWheelToDispose), e)) {
			let r = (n) => {
				this._onMouseWheel(new xi(n));
			};
			this._mouseWheelToDispose.push(L$1(this._listenOnDomNode, Y.MOUSE_WHEEL, r, { passive: !1 }));
		}
	}
	_onMouseWheel(e) {
		if (e.browserEvent?.defaultPrevented) return;
		let i = hs.INSTANCE;
		zo && i.acceptStandardWheelEvent(e);
		let r = !1;
		if (e.deltaY || e.deltaX) {
			let o = e.deltaY * this._options.mouseWheelScrollSensitivity, l = e.deltaX * this._options.mouseWheelScrollSensitivity;
			this._options.scrollPredominantAxis && (this._options.scrollYToX && l + o === 0 ? l = o = 0 : Math.abs(o) >= Math.abs(l) ? l = 0 : o = 0), this._options.flipAxes && ([o, l] = [l, o]);
			let a = !Te && e.browserEvent && e.browserEvent.shiftKey;
			(this._options.scrollYToX || a) && !l && (l = o, o = 0), e.browserEvent && e.browserEvent.altKey && (l = l * this._options.fastScrollSensitivity, o = o * this._options.fastScrollSensitivity);
			let u = this._scrollable.getFutureScrollPosition(), h = {};
			if (o) {
				let c = Ko * o, d = u.scrollTop - (c < 0 ? Math.floor(c) : Math.ceil(c));
				this._verticalScrollbar.writeScrollPosition(h, d);
			}
			if (l) {
				let c = Ko * l, d = u.scrollLeft - (c < 0 ? Math.floor(c) : Math.ceil(c));
				this._horizontalScrollbar.writeScrollPosition(h, d);
			}
			h = this._scrollable.validateScrollPosition(h), (u.scrollLeft !== h.scrollLeft || u.scrollTop !== h.scrollTop) && (zo && this._options.mouseWheelSmoothScroll && i.isPhysicalMouseWheel() ? this._scrollable.setScrollPositionSmooth(h) : this._scrollable.setScrollPositionNow(h), r = !0);
		}
		let n = r;
		!n && this._options.alwaysConsumeMouseWheel && (n = !0), !n && this._options.consumeMouseWheelIfScrollbarIsNeeded && (this._verticalScrollbar.isNeeded() || this._horizontalScrollbar.isNeeded()) && (n = !0), n && (e.preventDefault(), e.stopPropagation());
	}
	_onDidScroll(e) {
		this._shouldRender = this._horizontalScrollbar.onDidScroll(e) || this._shouldRender, this._shouldRender = this._verticalScrollbar.onDidScroll(e) || this._shouldRender, this._options.useShadows && (this._shouldRender = !0), this._revealOnScroll && this._reveal(), this._options.lazyRender || this._render();
	}
	renderNow() {
		if (!this._options.lazyRender) throw new Error("Please use `lazyRender` together with `renderNow`!");
		this._render();
	}
	_render() {
		if (this._shouldRender && (this._shouldRender = !1, this._horizontalScrollbar.render(), this._verticalScrollbar.render(), this._options.useShadows)) {
			let e = this._scrollable.getCurrentScrollPosition(), i = e.scrollTop > 0, r = e.scrollLeft > 0, n = r ? " left" : "", o = i ? " top" : "", l = r || i ? " top-left-corner" : "";
			this._leftShadowDomNode.setClassName(`shadow${n}`), this._topShadowDomNode.setClassName(`shadow${o}`), this._topLeftShadowDomNode.setClassName(`shadow${l}${o}${n}`);
		}
	}
	_onDragStart() {
		this._isDragging = !0, this._reveal();
	}
	_onDragEnd() {
		this._isDragging = !1, this._hide();
	}
	_onMouseLeave(e) {
		this._mouseIsOver = !1, this._hide();
	}
	_onMouseOver(e) {
		this._mouseIsOver = !0, this._reveal();
	}
	_reveal() {
		this._verticalScrollbar.beginReveal(), this._horizontalScrollbar.beginReveal(), this._scheduleHide();
	}
	_hide() {
		!this._mouseIsOver && !this._isDragging && (this._verticalScrollbar.beginHide(), this._horizontalScrollbar.beginHide());
	}
	_scheduleHide() {
		!this._mouseIsOver && !this._isDragging && this._hideTimeout.cancelAndSet(() => this._hide(), Ma);
	}
};
var Kr = class extends ds {
	constructor(t, e, i) {
		super(t, e, i);
	}
	setScrollPosition(t) {
		t.reuseAnimation ? this._scrollable.setScrollPositionSmooth(t, t.reuseAnimation) : this._scrollable.setScrollPositionNow(t);
	}
	getScrollPosition() {
		return this._scrollable.getCurrentScrollPosition();
	}
};
function Pa(s) {
	let t = {
		lazyRender: typeof s.lazyRender < "u" ? s.lazyRender : !1,
		className: typeof s.className < "u" ? s.className : "",
		useShadows: typeof s.useShadows < "u" ? s.useShadows : !0,
		handleMouseWheel: typeof s.handleMouseWheel < "u" ? s.handleMouseWheel : !0,
		flipAxes: typeof s.flipAxes < "u" ? s.flipAxes : !1,
		consumeMouseWheelIfScrollbarIsNeeded: typeof s.consumeMouseWheelIfScrollbarIsNeeded < "u" ? s.consumeMouseWheelIfScrollbarIsNeeded : !1,
		alwaysConsumeMouseWheel: typeof s.alwaysConsumeMouseWheel < "u" ? s.alwaysConsumeMouseWheel : !1,
		scrollYToX: typeof s.scrollYToX < "u" ? s.scrollYToX : !1,
		mouseWheelScrollSensitivity: typeof s.mouseWheelScrollSensitivity < "u" ? s.mouseWheelScrollSensitivity : 1,
		fastScrollSensitivity: typeof s.fastScrollSensitivity < "u" ? s.fastScrollSensitivity : 5,
		scrollPredominantAxis: typeof s.scrollPredominantAxis < "u" ? s.scrollPredominantAxis : !0,
		mouseWheelSmoothScroll: typeof s.mouseWheelSmoothScroll < "u" ? s.mouseWheelSmoothScroll : !0,
		arrowSize: typeof s.arrowSize < "u" ? s.arrowSize : 11,
		listenOnDomNode: typeof s.listenOnDomNode < "u" ? s.listenOnDomNode : null,
		horizontal: typeof s.horizontal < "u" ? s.horizontal : 1,
		horizontalScrollbarSize: typeof s.horizontalScrollbarSize < "u" ? s.horizontalScrollbarSize : 10,
		horizontalSliderSize: typeof s.horizontalSliderSize < "u" ? s.horizontalSliderSize : 0,
		horizontalHasArrows: typeof s.horizontalHasArrows < "u" ? s.horizontalHasArrows : !1,
		vertical: typeof s.vertical < "u" ? s.vertical : 1,
		verticalScrollbarSize: typeof s.verticalScrollbarSize < "u" ? s.verticalScrollbarSize : 10,
		verticalHasArrows: typeof s.verticalHasArrows < "u" ? s.verticalHasArrows : !1,
		verticalSliderSize: typeof s.verticalSliderSize < "u" ? s.verticalSliderSize : 0,
		scrollByPage: typeof s.scrollByPage < "u" ? s.scrollByPage : !1
	};
	return t.horizontalSliderSize = typeof s.horizontalSliderSize < "u" ? s.horizontalSliderSize : t.horizontalScrollbarSize, t.verticalSliderSize = typeof s.verticalSliderSize < "u" ? s.verticalSliderSize : t.verticalScrollbarSize, Te && (t.className += " mac"), t;
}
var zt = class extends D {
	constructor(e, i, r, n, o, l, a, u) {
		super();
		this._bufferService = r;
		this._optionsService = a;
		this._renderService = u;
		this._onRequestScrollLines = this._register(new v$1());
		this.onRequestScrollLines = this._onRequestScrollLines.event;
		this._isSyncing = !1;
		this._isHandlingScroll = !1;
		this._suppressOnScrollHandler = !1;
		let h = this._register(new Ri({
			forceIntegerValues: !1,
			smoothScrollDuration: this._optionsService.rawOptions.smoothScrollDuration,
			scheduleAtNextAnimationFrame: (c) => mt(n.window, c)
		}));
		this._register(this._optionsService.onSpecificOptionChange("smoothScrollDuration", () => {
			h.setSmoothScrollDuration(this._optionsService.rawOptions.smoothScrollDuration);
		})), this._scrollableElement = this._register(new Kr(i, {
			vertical: 1,
			horizontal: 2,
			useShadows: !1,
			mouseWheelSmoothScroll: !0,
			...this._getChangeOptions()
		}, h)), this._register(this._optionsService.onMultipleOptionChange([
			"scrollSensitivity",
			"fastScrollSensitivity",
			"overviewRuler"
		], () => this._scrollableElement.updateOptions(this._getChangeOptions()))), this._register(o.onProtocolChange((c) => {
			this._scrollableElement.updateOptions({ handleMouseWheel: !(c & 16) });
		})), this._scrollableElement.setScrollDimensions({
			height: 0,
			scrollHeight: 0
		}), this._register($.runAndSubscribe(l.onChangeColors, () => {
			this._scrollableElement.getDomNode().style.backgroundColor = l.colors.background.css;
		})), e.appendChild(this._scrollableElement.getDomNode()), this._register(C(() => this._scrollableElement.getDomNode().remove())), this._styleElement = n.mainDocument.createElement("style"), i.appendChild(this._styleElement), this._register(C(() => this._styleElement.remove())), this._register($.runAndSubscribe(l.onChangeColors, () => {
			this._styleElement.textContent = [
				".xterm .xterm-scrollable-element > .scrollbar > .slider {",
				`  background: ${l.colors.scrollbarSliderBackground.css};`,
				"}",
				".xterm .xterm-scrollable-element > .scrollbar > .slider:hover {",
				`  background: ${l.colors.scrollbarSliderHoverBackground.css};`,
				"}",
				".xterm .xterm-scrollable-element > .scrollbar > .slider.active {",
				`  background: ${l.colors.scrollbarSliderActiveBackground.css};`,
				"}"
			].join(`
`);
		})), this._register(this._bufferService.onResize(() => this.queueSync())), this._register(this._bufferService.buffers.onBufferActivate(() => {
			this._latestYDisp = void 0, this.queueSync();
		})), this._register(this._bufferService.onScroll(() => this._sync())), this._register(this._scrollableElement.onScroll((c) => this._handleScroll(c)));
	}
	scrollLines(e) {
		let i = this._scrollableElement.getScrollPosition();
		this._scrollableElement.setScrollPosition({
			reuseAnimation: !0,
			scrollTop: i.scrollTop + e * this._renderService.dimensions.css.cell.height
		});
	}
	scrollToLine(e, i) {
		i && (this._latestYDisp = e), this._scrollableElement.setScrollPosition({
			reuseAnimation: !i,
			scrollTop: e * this._renderService.dimensions.css.cell.height
		});
	}
	_getChangeOptions() {
		return {
			mouseWheelScrollSensitivity: this._optionsService.rawOptions.scrollSensitivity,
			fastScrollSensitivity: this._optionsService.rawOptions.fastScrollSensitivity,
			verticalScrollbarSize: this._optionsService.rawOptions.overviewRuler?.width || 14
		};
	}
	queueSync(e) {
		e !== void 0 && (this._latestYDisp = e), this._queuedAnimationFrame === void 0 && (this._queuedAnimationFrame = this._renderService.addRefreshCallback(() => {
			this._queuedAnimationFrame = void 0, this._sync(this._latestYDisp);
		}));
	}
	_sync(e = this._bufferService.buffer.ydisp) {
		!this._renderService || this._isSyncing || (this._isSyncing = !0, this._suppressOnScrollHandler = !0, this._scrollableElement.setScrollDimensions({
			height: this._renderService.dimensions.css.canvas.height,
			scrollHeight: this._renderService.dimensions.css.cell.height * this._bufferService.buffer.lines.length
		}), this._suppressOnScrollHandler = !1, e !== this._latestYDisp && this._scrollableElement.setScrollPosition({ scrollTop: e * this._renderService.dimensions.css.cell.height }), this._isSyncing = !1);
	}
	_handleScroll(e) {
		if (!this._renderService || this._isHandlingScroll || this._suppressOnScrollHandler) return;
		this._isHandlingScroll = !0;
		let i = Math.round(e.scrollTop / this._renderService.dimensions.css.cell.height), r = i - this._bufferService.buffer.ydisp;
		r !== 0 && (this._latestYDisp = i, this._onRequestScrollLines.fire(r)), this._isHandlingScroll = !1;
	}
};
zt = M([
	S(2, F),
	S(3, ae),
	S(4, rr),
	S(5, Re),
	S(6, H),
	S(7, ce)
], zt);
var Gt = class extends D {
	constructor(e, i, r, n, o) {
		super();
		this._screenElement = e;
		this._bufferService = i;
		this._coreBrowserService = r;
		this._decorationService = n;
		this._renderService = o;
		this._decorationElements = /* @__PURE__ */ new Map();
		this._altBufferIsActive = !1;
		this._dimensionsChanged = !1;
		this._container = document.createElement("div"), this._container.classList.add("xterm-decoration-container"), this._screenElement.appendChild(this._container), this._register(this._renderService.onRenderedViewportChange(() => this._doRefreshDecorations())), this._register(this._renderService.onDimensionsChange(() => {
			this._dimensionsChanged = !0, this._queueRefresh();
		})), this._register(this._coreBrowserService.onDprChange(() => this._queueRefresh())), this._register(this._bufferService.buffers.onBufferActivate(() => {
			this._altBufferIsActive = this._bufferService.buffer === this._bufferService.buffers.alt;
		})), this._register(this._decorationService.onDecorationRegistered(() => this._queueRefresh())), this._register(this._decorationService.onDecorationRemoved((l) => this._removeDecoration(l))), this._register(C(() => {
			this._container.remove(), this._decorationElements.clear();
		}));
	}
	_queueRefresh() {
		this._animationFrame === void 0 && (this._animationFrame = this._renderService.addRefreshCallback(() => {
			this._doRefreshDecorations(), this._animationFrame = void 0;
		}));
	}
	_doRefreshDecorations() {
		for (let e of this._decorationService.decorations) this._renderDecoration(e);
		this._dimensionsChanged = !1;
	}
	_renderDecoration(e) {
		this._refreshStyle(e), this._dimensionsChanged && this._refreshXPosition(e);
	}
	_createElement(e) {
		let i = this._coreBrowserService.mainDocument.createElement("div");
		i.classList.add("xterm-decoration"), i.classList.toggle("xterm-decoration-top-layer", e?.options?.layer === "top"), i.style.width = `${Math.round((e.options.width || 1) * this._renderService.dimensions.css.cell.width)}px`, i.style.height = `${(e.options.height || 1) * this._renderService.dimensions.css.cell.height}px`, i.style.top = `${(e.marker.line - this._bufferService.buffers.active.ydisp) * this._renderService.dimensions.css.cell.height}px`, i.style.lineHeight = `${this._renderService.dimensions.css.cell.height}px`;
		let r = e.options.x ?? 0;
		return r && r > this._bufferService.cols && (i.style.display = "none"), this._refreshXPosition(e, i), i;
	}
	_refreshStyle(e) {
		let i = e.marker.line - this._bufferService.buffers.active.ydisp;
		if (i < 0 || i >= this._bufferService.rows) e.element && (e.element.style.display = "none", e.onRenderEmitter.fire(e.element));
		else {
			let r = this._decorationElements.get(e);
			r || (r = this._createElement(e), e.element = r, this._decorationElements.set(e, r), this._container.appendChild(r), e.onDispose(() => {
				this._decorationElements.delete(e), r.remove();
			})), r.style.display = this._altBufferIsActive ? "none" : "block", this._altBufferIsActive || (r.style.width = `${Math.round((e.options.width || 1) * this._renderService.dimensions.css.cell.width)}px`, r.style.height = `${(e.options.height || 1) * this._renderService.dimensions.css.cell.height}px`, r.style.top = `${i * this._renderService.dimensions.css.cell.height}px`, r.style.lineHeight = `${this._renderService.dimensions.css.cell.height}px`), e.onRenderEmitter.fire(r);
		}
	}
	_refreshXPosition(e, i = e.element) {
		if (!i) return;
		let r = e.options.x ?? 0;
		(e.options.anchor || "left") === "right" ? i.style.right = r ? `${r * this._renderService.dimensions.css.cell.width}px` : "" : i.style.left = r ? `${r * this._renderService.dimensions.css.cell.width}px` : "";
	}
	_removeDecoration(e) {
		this._decorationElements.get(e)?.remove(), this._decorationElements.delete(e), e.dispose();
	}
};
Gt = M([
	S(1, F),
	S(2, ae),
	S(3, Be),
	S(4, ce)
], Gt);
var Gr = class {
	constructor() {
		this._zones = [];
		this._zonePool = [];
		this._zonePoolIndex = 0;
		this._linePadding = {
			full: 0,
			left: 0,
			center: 0,
			right: 0
		};
	}
	get zones() {
		return this._zonePool.length = Math.min(this._zonePool.length, this._zones.length), this._zones;
	}
	clear() {
		this._zones.length = 0, this._zonePoolIndex = 0;
	}
	addDecoration(t) {
		if (t.options.overviewRulerOptions) {
			for (let e of this._zones) if (e.color === t.options.overviewRulerOptions.color && e.position === t.options.overviewRulerOptions.position) {
				if (this._lineIntersectsZone(e, t.marker.line)) return;
				if (this._lineAdjacentToZone(e, t.marker.line, t.options.overviewRulerOptions.position)) {
					this._addLineToZone(e, t.marker.line);
					return;
				}
			}
			if (this._zonePoolIndex < this._zonePool.length) {
				this._zonePool[this._zonePoolIndex].color = t.options.overviewRulerOptions.color, this._zonePool[this._zonePoolIndex].position = t.options.overviewRulerOptions.position, this._zonePool[this._zonePoolIndex].startBufferLine = t.marker.line, this._zonePool[this._zonePoolIndex].endBufferLine = t.marker.line, this._zones.push(this._zonePool[this._zonePoolIndex++]);
				return;
			}
			this._zones.push({
				color: t.options.overviewRulerOptions.color,
				position: t.options.overviewRulerOptions.position,
				startBufferLine: t.marker.line,
				endBufferLine: t.marker.line
			}), this._zonePool.push(this._zones[this._zones.length - 1]), this._zonePoolIndex++;
		}
	}
	setPadding(t) {
		this._linePadding = t;
	}
	_lineIntersectsZone(t, e) {
		return e >= t.startBufferLine && e <= t.endBufferLine;
	}
	_lineAdjacentToZone(t, e, i) {
		return e >= t.startBufferLine - this._linePadding[i || "full"] && e <= t.endBufferLine + this._linePadding[i || "full"];
	}
	_addLineToZone(t, e) {
		t.startBufferLine = Math.min(t.startBufferLine, e), t.endBufferLine = Math.max(t.endBufferLine, e);
	}
};
var We = {
	full: 0,
	left: 0,
	center: 0,
	right: 0
};
var at = {
	full: 0,
	left: 0,
	center: 0,
	right: 0
};
var Li = {
	full: 0,
	left: 0,
	center: 0,
	right: 0
};
var bt = class extends D {
	constructor(e, i, r, n, o, l, a, u) {
		super();
		this._viewportElement = e;
		this._screenElement = i;
		this._bufferService = r;
		this._decorationService = n;
		this._renderService = o;
		this._optionsService = l;
		this._themeService = a;
		this._coreBrowserService = u;
		this._colorZoneStore = new Gr();
		this._shouldUpdateDimensions = !0;
		this._shouldUpdateAnchor = !0;
		this._lastKnownBufferLength = 0;
		this._canvas = this._coreBrowserService.mainDocument.createElement("canvas"), this._canvas.classList.add("xterm-decoration-overview-ruler"), this._refreshCanvasDimensions(), this._viewportElement.parentElement?.insertBefore(this._canvas, this._viewportElement), this._register(C(() => this._canvas?.remove()));
		let h = this._canvas.getContext("2d");
		if (h) this._ctx = h;
		else throw new Error("Ctx cannot be null");
		this._register(this._decorationService.onDecorationRegistered(() => this._queueRefresh(void 0, !0))), this._register(this._decorationService.onDecorationRemoved(() => this._queueRefresh(void 0, !0))), this._register(this._renderService.onRenderedViewportChange(() => this._queueRefresh())), this._register(this._bufferService.buffers.onBufferActivate(() => {
			this._canvas.style.display = this._bufferService.buffer === this._bufferService.buffers.alt ? "none" : "block";
		})), this._register(this._bufferService.onScroll(() => {
			this._lastKnownBufferLength !== this._bufferService.buffers.normal.lines.length && (this._refreshDrawHeightConstants(), this._refreshColorZonePadding());
		})), this._register(this._renderService.onRender(() => {
			(!this._containerHeight || this._containerHeight !== this._screenElement.clientHeight) && (this._queueRefresh(!0), this._containerHeight = this._screenElement.clientHeight);
		})), this._register(this._coreBrowserService.onDprChange(() => this._queueRefresh(!0))), this._register(this._optionsService.onSpecificOptionChange("overviewRuler", () => this._queueRefresh(!0))), this._register(this._themeService.onChangeColors(() => this._queueRefresh())), this._queueRefresh(!0);
	}
	get _width() {
		return this._optionsService.options.overviewRuler?.width || 0;
	}
	_refreshDrawConstants() {
		let e = Math.floor((this._canvas.width - 1) / 3), i = Math.ceil((this._canvas.width - 1) / 3);
		at.full = this._canvas.width, at.left = e, at.center = i, at.right = e, this._refreshDrawHeightConstants(), Li.full = 1, Li.left = 1, Li.center = 1 + at.left, Li.right = 1 + at.left + at.center;
	}
	_refreshDrawHeightConstants() {
		We.full = Math.round(2 * this._coreBrowserService.dpr);
		let e = this._canvas.height / this._bufferService.buffer.lines.length, i = Math.round(Math.max(Math.min(e, 12), 6) * this._coreBrowserService.dpr);
		We.left = i, We.center = i, We.right = i;
	}
	_refreshColorZonePadding() {
		this._colorZoneStore.setPadding({
			full: Math.floor(this._bufferService.buffers.active.lines.length / (this._canvas.height - 1) * We.full),
			left: Math.floor(this._bufferService.buffers.active.lines.length / (this._canvas.height - 1) * We.left),
			center: Math.floor(this._bufferService.buffers.active.lines.length / (this._canvas.height - 1) * We.center),
			right: Math.floor(this._bufferService.buffers.active.lines.length / (this._canvas.height - 1) * We.right)
		}), this._lastKnownBufferLength = this._bufferService.buffers.normal.lines.length;
	}
	_refreshCanvasDimensions() {
		this._canvas.style.width = `${this._width}px`, this._canvas.width = Math.round(this._width * this._coreBrowserService.dpr), this._canvas.style.height = `${this._screenElement.clientHeight}px`, this._canvas.height = Math.round(this._screenElement.clientHeight * this._coreBrowserService.dpr), this._refreshDrawConstants(), this._refreshColorZonePadding();
	}
	_refreshDecorations() {
		this._shouldUpdateDimensions && this._refreshCanvasDimensions(), this._ctx.clearRect(0, 0, this._canvas.width, this._canvas.height), this._colorZoneStore.clear();
		for (let i of this._decorationService.decorations) this._colorZoneStore.addDecoration(i);
		this._ctx.lineWidth = 1, this._renderRulerOutline();
		let e = this._colorZoneStore.zones;
		for (let i of e) i.position !== "full" && this._renderColorZone(i);
		for (let i of e) i.position === "full" && this._renderColorZone(i);
		this._shouldUpdateDimensions = !1, this._shouldUpdateAnchor = !1;
	}
	_renderRulerOutline() {
		this._ctx.fillStyle = this._themeService.colors.overviewRulerBorder.css, this._ctx.fillRect(0, 0, 1, this._canvas.height), this._optionsService.rawOptions.overviewRuler.showTopBorder && this._ctx.fillRect(1, 0, this._canvas.width - 1, 1), this._optionsService.rawOptions.overviewRuler.showBottomBorder && this._ctx.fillRect(1, this._canvas.height - 1, this._canvas.width - 1, this._canvas.height);
	}
	_renderColorZone(e) {
		this._ctx.fillStyle = e.color, this._ctx.fillRect(Li[e.position || "full"], Math.round((this._canvas.height - 1) * (e.startBufferLine / this._bufferService.buffers.active.lines.length) - We[e.position || "full"] / 2), at[e.position || "full"], Math.round((this._canvas.height - 1) * ((e.endBufferLine - e.startBufferLine) / this._bufferService.buffers.active.lines.length) + We[e.position || "full"]));
	}
	_queueRefresh(e, i) {
		this._shouldUpdateDimensions = e || this._shouldUpdateDimensions, this._shouldUpdateAnchor = i || this._shouldUpdateAnchor, this._animationFrame === void 0 && (this._animationFrame = this._coreBrowserService.window.requestAnimationFrame(() => {
			this._refreshDecorations(), this._animationFrame = void 0;
		}));
	}
};
bt = M([
	S(2, F),
	S(3, Be),
	S(4, ce),
	S(5, H),
	S(6, Re),
	S(7, ae)
], bt);
var b;
((E) => (E.NUL = "\0", E.SOH = "", E.STX = "", E.ETX = "", E.EOT = "", E.ENQ = "", E.ACK = "", E.BEL = "\x07", E.BS = "\b", E.HT = "	", E.LF = `
`, E.VT = "\v", E.FF = "\f", E.CR = "\r", E.SO = "", E.SI = "", E.DLE = "", E.DC1 = "", E.DC2 = "", E.DC3 = "", E.DC4 = "", E.NAK = "", E.SYN = "", E.ETB = "", E.CAN = "", E.EM = "", E.SUB = "", E.ESC = "\x1B", E.FS = "", E.GS = "", E.RS = "", E.US = "", E.SP = " ", E.DEL = ""))(b ||= {});
var Ai;
((g) => (g.PAD = "", g.HOP = "", g.BPH = "", g.NBH = "", g.IND = "", g.NEL = "", g.SSA = "", g.ESA = "", g.HTS = "", g.HTJ = "", g.VTS = "", g.PLD = "", g.PLU = "", g.RI = "", g.SS2 = "", g.SS3 = "", g.DCS = "", g.PU1 = "", g.PU2 = "", g.STS = "", g.CCH = "", g.MW = "", g.SPA = "", g.EPA = "", g.SOS = "", g.SGCI = "", g.SCI = "", g.CSI = "", g.ST = "", g.OSC = "", g.PM = "", g.APC = ""))(Ai ||= {});
var fs;
((t) => t.ST = `${b.ESC}\\`)(fs ||= {});
var $t = class {
	constructor(t, e, i, r, n, o) {
		this._textarea = t;
		this._compositionView = e;
		this._bufferService = i;
		this._optionsService = r;
		this._coreService = n;
		this._renderService = o;
		this._isComposing = !1, this._isSendingComposition = !1, this._compositionPosition = {
			start: 0,
			end: 0
		}, this._dataAlreadySent = "";
	}
	get isComposing() {
		return this._isComposing;
	}
	compositionstart() {
		this._isComposing = !0, this._compositionPosition.start = this._textarea.value.length, this._compositionView.textContent = "", this._dataAlreadySent = "", this._compositionView.classList.add("active");
	}
	compositionupdate(t) {
		this._compositionView.textContent = t.data, this.updateCompositionElements(), setTimeout(() => {
			this._compositionPosition.end = this._textarea.value.length;
		}, 0);
	}
	compositionend() {
		this._finalizeComposition(!0);
	}
	keydown(t) {
		if (this._isComposing || this._isSendingComposition) {
			if (t.keyCode === 20 || t.keyCode === 229 || t.keyCode === 16 || t.keyCode === 17 || t.keyCode === 18) return !1;
			this._finalizeComposition(!1);
		}
		return t.keyCode === 229 ? (this._handleAnyTextareaChanges(), !1) : !0;
	}
	_finalizeComposition(t) {
		if (this._compositionView.classList.remove("active"), this._isComposing = !1, t) {
			let e = {
				start: this._compositionPosition.start,
				end: this._compositionPosition.end
			};
			this._isSendingComposition = !0, setTimeout(() => {
				if (this._isSendingComposition) {
					this._isSendingComposition = !1;
					let i;
					e.start += this._dataAlreadySent.length, this._isComposing ? i = this._textarea.value.substring(e.start, this._compositionPosition.start) : i = this._textarea.value.substring(e.start), i.length > 0 && this._coreService.triggerDataEvent(i, !0);
				}
			}, 0);
		} else {
			this._isSendingComposition = !1;
			let e = this._textarea.value.substring(this._compositionPosition.start, this._compositionPosition.end);
			this._coreService.triggerDataEvent(e, !0);
		}
	}
	_handleAnyTextareaChanges() {
		let t = this._textarea.value;
		setTimeout(() => {
			if (!this._isComposing) {
				let e = this._textarea.value, i = e.replace(t, "");
				this._dataAlreadySent = i, e.length > t.length ? this._coreService.triggerDataEvent(i, !0) : e.length < t.length ? this._coreService.triggerDataEvent(`${b.DEL}`, !0) : e.length === t.length && e !== t && this._coreService.triggerDataEvent(e, !0);
			}
		}, 0);
	}
	updateCompositionElements(t) {
		if (this._isComposing) {
			if (this._bufferService.buffer.isCursorInViewport) {
				let e = Math.min(this._bufferService.buffer.x, this._bufferService.cols - 1), i = this._renderService.dimensions.css.cell.height, r = this._bufferService.buffer.y * this._renderService.dimensions.css.cell.height, n = e * this._renderService.dimensions.css.cell.width;
				this._compositionView.style.left = n + "px", this._compositionView.style.top = r + "px", this._compositionView.style.height = i + "px", this._compositionView.style.lineHeight = i + "px", this._compositionView.style.fontFamily = this._optionsService.rawOptions.fontFamily, this._compositionView.style.fontSize = this._optionsService.rawOptions.fontSize + "px";
				let o = this._compositionView.getBoundingClientRect();
				this._textarea.style.left = n + "px", this._textarea.style.top = r + "px", this._textarea.style.width = Math.max(o.width, 1) + "px", this._textarea.style.height = Math.max(o.height, 1) + "px", this._textarea.style.lineHeight = o.height + "px";
			}
			t || setTimeout(() => this.updateCompositionElements(!0), 0);
		}
	}
};
$t = M([
	S(2, F),
	S(3, H),
	S(4, ge),
	S(5, ce)
], $t);
var ue = 0;
var he = 0;
var de = 0;
var J = 0;
var ps = {
	css: "#00000000",
	rgba: 0
};
var j;
((i) => {
	function s(r, n, o, l) {
		return l !== void 0 ? `#${vt(r)}${vt(n)}${vt(o)}${vt(l)}` : `#${vt(r)}${vt(n)}${vt(o)}`;
	}
	i.toCss = s;
	function t(r, n, o, l = 255) {
		return (r << 24 | n << 16 | o << 8 | l) >>> 0;
	}
	i.toRgba = t;
	function e(r, n, o, l) {
		return {
			css: i.toCss(r, n, o, l),
			rgba: i.toRgba(r, n, o, l)
		};
	}
	i.toColor = e;
})(j ||= {});
var U;
((l) => {
	function s(a, u) {
		if (J = (u.rgba & 255) / 255, J === 1) return {
			css: u.css,
			rgba: u.rgba
		};
		let h = u.rgba >> 24 & 255, c = u.rgba >> 16 & 255, d = u.rgba >> 8 & 255, _ = a.rgba >> 24 & 255, p = a.rgba >> 16 & 255, m = a.rgba >> 8 & 255;
		ue = _ + Math.round((h - _) * J), he = p + Math.round((c - p) * J), de = m + Math.round((d - m) * J);
		return {
			css: j.toCss(ue, he, de),
			rgba: j.toRgba(ue, he, de)
		};
	}
	l.blend = s;
	function t(a) {
		return (a.rgba & 255) === 255;
	}
	l.isOpaque = t;
	function e(a, u, h) {
		let c = $r.ensureContrastRatio(a.rgba, u.rgba, h);
		if (c) return j.toColor(c >> 24 & 255, c >> 16 & 255, c >> 8 & 255);
	}
	l.ensureContrastRatio = e;
	function i(a) {
		let u = (a.rgba | 255) >>> 0;
		return [ue, he, de] = $r.toChannels(u), {
			css: j.toCss(ue, he, de),
			rgba: u
		};
	}
	l.opaque = i;
	function r(a, u) {
		return J = Math.round(u * 255), [ue, he, de] = $r.toChannels(a.rgba), {
			css: j.toCss(ue, he, de, J),
			rgba: j.toRgba(ue, he, de, J)
		};
	}
	l.opacity = r;
	function n(a, u) {
		return J = a.rgba & 255, r(a, J * u / 255);
	}
	l.multiplyOpacity = n;
	function o(a) {
		return [
			a.rgba >> 24 & 255,
			a.rgba >> 16 & 255,
			a.rgba >> 8 & 255
		];
	}
	l.toColorRGB = o;
})(U ||= {});
var z;
((i) => {
	let s, t;
	try {
		let r = document.createElement("canvas");
		r.width = 1, r.height = 1;
		let n = r.getContext("2d", { willReadFrequently: !0 });
		n && (s = n, s.globalCompositeOperation = "copy", t = s.createLinearGradient(0, 0, 1, 1));
	} catch {}
	function e(r) {
		if (r.match(/#[\da-f]{3,8}/i)) switch (r.length) {
			case 4: return ue = parseInt(r.slice(1, 2).repeat(2), 16), he = parseInt(r.slice(2, 3).repeat(2), 16), de = parseInt(r.slice(3, 4).repeat(2), 16), j.toColor(ue, he, de);
			case 5: return ue = parseInt(r.slice(1, 2).repeat(2), 16), he = parseInt(r.slice(2, 3).repeat(2), 16), de = parseInt(r.slice(3, 4).repeat(2), 16), J = parseInt(r.slice(4, 5).repeat(2), 16), j.toColor(ue, he, de, J);
			case 7: return {
				css: r,
				rgba: (parseInt(r.slice(1), 16) << 8 | 255) >>> 0
			};
			case 9: return {
				css: r,
				rgba: parseInt(r.slice(1), 16) >>> 0
			};
		}
		let n = r.match(/rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*(,\s*(0|1|\d?\.(\d+))\s*)?\)/);
		if (n) return ue = parseInt(n[1]), he = parseInt(n[2]), de = parseInt(n[3]), J = Math.round((n[5] === void 0 ? 1 : parseFloat(n[5])) * 255), j.toColor(ue, he, de, J);
		if (!s || !t) throw new Error("css.toColor: Unsupported css format");
		if (s.fillStyle = t, s.fillStyle = r, typeof s.fillStyle != "string") throw new Error("css.toColor: Unsupported css format");
		if (s.fillRect(0, 0, 1, 1), [ue, he, de, J] = s.getImageData(0, 0, 1, 1).data, J !== 255) throw new Error("css.toColor: Unsupported css format");
		return {
			rgba: j.toRgba(ue, he, de, J),
			css: r
		};
	}
	i.toColor = e;
})(z ||= {});
var ve;
((e) => {
	function s(i) {
		return t(i >> 16 & 255, i >> 8 & 255, i & 255);
	}
	e.relativeLuminance = s;
	function t(i, r, n) {
		let o = i / 255, l = r / 255, a = n / 255, u = o <= .03928 ? o / 12.92 : Math.pow((o + .055) / 1.055, 2.4), h = l <= .03928 ? l / 12.92 : Math.pow((l + .055) / 1.055, 2.4), c = a <= .03928 ? a / 12.92 : Math.pow((a + .055) / 1.055, 2.4);
		return u * .2126 + h * .7152 + c * .0722;
	}
	e.relativeLuminance2 = t;
})(ve ||= {});
var $r;
((n) => {
	function s(o, l) {
		if (J = (l & 255) / 255, J === 1) return l;
		let a = l >> 24 & 255, u = l >> 16 & 255, h = l >> 8 & 255, c = o >> 24 & 255, d = o >> 16 & 255, _ = o >> 8 & 255;
		return ue = c + Math.round((a - c) * J), he = d + Math.round((u - d) * J), de = _ + Math.round((h - _) * J), j.toRgba(ue, he, de);
	}
	n.blend = s;
	function t(o, l, a) {
		let u = ve.relativeLuminance(o >> 8), h = ve.relativeLuminance(l >> 8);
		if (Xe(u, h) < a) {
			if (h < u) {
				let p = e(o, l, a), m = Xe(u, ve.relativeLuminance(p >> 8));
				if (m < a) {
					let f = i(o, l, a);
					return m > Xe(u, ve.relativeLuminance(f >> 8)) ? p : f;
				}
				return p;
			}
			let d = i(o, l, a), _ = Xe(u, ve.relativeLuminance(d >> 8));
			if (_ < a) {
				let p = e(o, l, a);
				return _ > Xe(u, ve.relativeLuminance(p >> 8)) ? d : p;
			}
			return d;
		}
	}
	n.ensureContrastRatio = t;
	function e(o, l, a) {
		let u = o >> 24 & 255, h = o >> 16 & 255, c = o >> 8 & 255, d = l >> 24 & 255, _ = l >> 16 & 255, p = l >> 8 & 255, m = Xe(ve.relativeLuminance2(d, _, p), ve.relativeLuminance2(u, h, c));
		for (; m < a && (d > 0 || _ > 0 || p > 0);) d -= Math.max(0, Math.ceil(d * .1)), _ -= Math.max(0, Math.ceil(_ * .1)), p -= Math.max(0, Math.ceil(p * .1)), m = Xe(ve.relativeLuminance2(d, _, p), ve.relativeLuminance2(u, h, c));
		return (d << 24 | _ << 16 | p << 8 | 255) >>> 0;
	}
	n.reduceLuminance = e;
	function i(o, l, a) {
		let u = o >> 24 & 255, h = o >> 16 & 255, c = o >> 8 & 255, d = l >> 24 & 255, _ = l >> 16 & 255, p = l >> 8 & 255, m = Xe(ve.relativeLuminance2(d, _, p), ve.relativeLuminance2(u, h, c));
		for (; m < a && (d < 255 || _ < 255 || p < 255);) d = Math.min(255, d + Math.ceil((255 - d) * .1)), _ = Math.min(255, _ + Math.ceil((255 - _) * .1)), p = Math.min(255, p + Math.ceil((255 - p) * .1)), m = Xe(ve.relativeLuminance2(d, _, p), ve.relativeLuminance2(u, h, c));
		return (d << 24 | _ << 16 | p << 8 | 255) >>> 0;
	}
	n.increaseLuminance = i;
	function r(o) {
		return [
			o >> 24 & 255,
			o >> 16 & 255,
			o >> 8 & 255,
			o & 255
		];
	}
	n.toChannels = r;
})($r ||= {});
function vt(s) {
	let t = s.toString(16);
	return t.length < 2 ? "0" + t : t;
}
function Xe(s, t) {
	return s < t ? (t + .05) / (s + .05) : (s + .05) / (t + .05);
}
var Vr = class extends De {
	constructor(e, i, r) {
		super();
		this.content = 0;
		this.combinedData = "";
		this.fg = e.fg, this.bg = e.bg, this.combinedData = i, this._width = r;
	}
	isCombined() {
		return 2097152;
	}
	getWidth() {
		return this._width;
	}
	getChars() {
		return this.combinedData;
	}
	getCode() {
		return 2097151;
	}
	setFromCharData(e) {
		throw new Error("not implemented");
	}
	getAsCharData() {
		return [
			this.fg,
			this.getChars(),
			this.getWidth(),
			this.getCode()
		];
	}
};
var ct = class {
	constructor(t) {
		this._bufferService = t;
		this._characterJoiners = [];
		this._nextCharacterJoinerId = 0;
		this._workCell = new q();
	}
	register(t) {
		let e = {
			id: this._nextCharacterJoinerId++,
			handler: t
		};
		return this._characterJoiners.push(e), e.id;
	}
	deregister(t) {
		for (let e = 0; e < this._characterJoiners.length; e++) if (this._characterJoiners[e].id === t) return this._characterJoiners.splice(e, 1), !0;
		return !1;
	}
	getJoinedCharacters(t) {
		if (this._characterJoiners.length === 0) return [];
		let e = this._bufferService.buffer.lines.get(t);
		if (!e || e.length === 0) return [];
		let i = [], r = e.translateToString(!0), n = 0, o = 0, l = 0, a = e.getFg(0), u = e.getBg(0);
		for (let h = 0; h < e.getTrimmedLength(); h++) if (e.loadCell(h, this._workCell), this._workCell.getWidth() !== 0) {
			if (this._workCell.fg !== a || this._workCell.bg !== u) {
				if (h - n > 1) {
					let c = this._getJoinedRanges(r, l, o, e, n);
					for (let d = 0; d < c.length; d++) i.push(c[d]);
				}
				n = h, l = o, a = this._workCell.fg, u = this._workCell.bg;
			}
			o += this._workCell.getChars().length || we.length;
		}
		if (this._bufferService.cols - n > 1) {
			let h = this._getJoinedRanges(r, l, o, e, n);
			for (let c = 0; c < h.length; c++) i.push(h[c]);
		}
		return i;
	}
	_getJoinedRanges(t, e, i, r, n) {
		let o = t.substring(e, i), l = [];
		try {
			l = this._characterJoiners[0].handler(o);
		} catch (a) {
			console.error(a);
		}
		for (let a = 1; a < this._characterJoiners.length; a++) try {
			let u = this._characterJoiners[a].handler(o);
			for (let h = 0; h < u.length; h++) ct._mergeRanges(l, u[h]);
		} catch (u) {
			console.error(u);
		}
		return this._stringRangesToCellRanges(l, r, n), l;
	}
	_stringRangesToCellRanges(t, e, i) {
		let r = 0, n = !1, o = 0, l = t[r];
		if (l) {
			for (let a = i; a < this._bufferService.cols; a++) {
				let u = e.getWidth(a), h = e.getString(a).length || we.length;
				if (u !== 0) {
					if (!n && l[0] <= o && (l[0] = a, n = !0), l[1] <= o) {
						if (l[1] = a, l = t[++r], !l) break;
						l[0] <= o ? (l[0] = a, n = !0) : n = !1;
					}
					o += h;
				}
			}
			l && (l[1] = this._bufferService.cols);
		}
	}
	static _mergeRanges(t, e) {
		let i = !1;
		for (let r = 0; r < t.length; r++) {
			let n = t[r];
			if (i) {
				if (e[1] <= n[0]) return t[r - 1][1] = e[1], t;
				if (e[1] <= n[1]) return t[r - 1][1] = Math.max(e[1], n[1]), t.splice(r, 1), t;
				t.splice(r, 1), r--;
			} else {
				if (e[1] <= n[0]) return t.splice(r, 0, e), t;
				if (e[1] <= n[1]) return n[0] = Math.min(e[0], n[0]), t;
				e[0] < n[1] && (n[0] = Math.min(e[0], n[0]), i = !0);
				continue;
			}
		}
		return i ? t[t.length - 1][1] = e[1] : t.push(e), t;
	}
};
ct = M([S(0, F)], ct);
function Oa(s) {
	return 57508 <= s && s <= 57558;
}
function Ba(s) {
	return 9472 <= s && s <= 9631;
}
function $o(s) {
	return Oa(s) || Ba(s);
}
function Vo() {
	return {
		css: {
			canvas: qr(),
			cell: qr()
		},
		device: {
			canvas: qr(),
			cell: qr(),
			char: {
				width: 0,
				height: 0,
				left: 0,
				top: 0
			}
		}
	};
}
function qr() {
	return {
		width: 0,
		height: 0
	};
}
var Vt = class {
	constructor(t, e, i, r, n, o, l) {
		this._document = t;
		this._characterJoinerService = e;
		this._optionsService = i;
		this._coreBrowserService = r;
		this._coreService = n;
		this._decorationService = o;
		this._themeService = l;
		this._workCell = new q();
		this._columnSelectMode = !1;
		this.defaultSpacing = 0;
	}
	handleSelectionChanged(t, e, i) {
		this._selectionStart = t, this._selectionEnd = e, this._columnSelectMode = i;
	}
	createRow(t, e, i, r, n, o, l, a, u, h, c) {
		let d = [], _ = this._characterJoinerService.getJoinedCharacters(e), p = this._themeService.colors, m = t.getNoBgTrimmedLength();
		i && m < o + 1 && (m = o + 1);
		let f, A = 0, R = "", O = 0, I = 0, k = 0, P = 0, oe = !1, Me = 0, Pe = !1, Ke = 0, di = 0, V = [], Qe = h !== -1 && c !== -1;
		for (let y = 0; y < m; y++) {
			t.loadCell(y, this._workCell);
			let T = this._workCell.getWidth();
			if (T === 0) continue;
			let g = !1, w = y >= di, E = y, x = this._workCell;
			if (_.length > 0 && y === _[0][0] && w) {
				let W = _.shift(), An = this._isCellInSelection(W[0], e);
				for (O = W[0] + 1; O < W[1]; O++) w &&= An === this._isCellInSelection(O, e);
				w &&= !i || o < W[0] || o >= W[1], w ? (g = !0, x = new Vr(this._workCell, t.translateToString(!0, W[0], W[1]), W[1] - W[0]), E = W[1] - 1, T = x.getWidth()) : di = W[1];
			}
			let N = this._isCellInSelection(y, e), Z = i && y === o, te = Qe && y >= h && y <= c, Oe = !1;
			this._decorationService.forEachDecorationAtCell(y, e, void 0, (W) => {
				Oe = !0;
			});
			let ze = x.getChars() || we;
			if (ze === " " && (x.isUnderline() || x.isOverline()) && (ze = "\xA0"), Ke = T * a - u.get(ze, x.isBold(), x.isItalic()), !f) f = this._document.createElement("span");
			else if (A && (N && Pe || !N && !Pe && x.bg === I) && (N && Pe && p.selectionForeground || x.fg === k) && x.extended.ext === P && te === oe && Ke === Me && !Z && !g && !Oe && w) {
				x.isInvisible() ? R += we : R += ze, A++;
				continue;
			} else A && (f.textContent = R), f = this._document.createElement("span"), A = 0, R = "";
			if (I = x.bg, k = x.fg, P = x.extended.ext, oe = te, Me = Ke, Pe = N, g && o >= y && o <= E && (o = y), !this._coreService.isCursorHidden && Z && this._coreService.isCursorInitialized) {
				if (V.push("xterm-cursor"), this._coreBrowserService.isFocused) l && V.push("xterm-cursor-blink"), V.push(r === "bar" ? "xterm-cursor-bar" : r === "underline" ? "xterm-cursor-underline" : "xterm-cursor-block");
				else if (n) switch (n) {
					case "outline":
						V.push("xterm-cursor-outline");
						break;
					case "block":
						V.push("xterm-cursor-block");
						break;
					case "bar":
						V.push("xterm-cursor-bar");
						break;
					case "underline": V.push("xterm-cursor-underline");
				}
			}
			if (x.isBold() && V.push("xterm-bold"), x.isItalic() && V.push("xterm-italic"), x.isDim() && V.push("xterm-dim"), x.isInvisible() ? R = we : R = x.getChars() || we, x.isUnderline() && (V.push(`xterm-underline-${x.extended.underlineStyle}`), R === " " && (R = "\xA0"), !x.isUnderlineColorDefault())) if (x.isUnderlineColorRGB()) f.style.textDecorationColor = `rgb(${De.toColorRGB(x.getUnderlineColor()).join(",")})`;
			else {
				let W = x.getUnderlineColor();
				this._optionsService.rawOptions.drawBoldTextInBrightColors && x.isBold() && W < 8 && (W += 8), f.style.textDecorationColor = p.ansi[W].css;
			}
			x.isOverline() && (V.push("xterm-overline"), R === " " && (R = "\xA0")), x.isStrikethrough() && V.push("xterm-strikethrough"), te && (f.style.textDecoration = "underline");
			let le = x.getFgColor(), et = x.getFgColorMode(), me = x.getBgColor(), ht = x.getBgColorMode(), fi = !!x.isInverse();
			if (fi) {
				let W = le;
				le = me, me = W;
				let An = et;
				et = ht, ht = An;
			}
			let tt, Qi, pi = !1;
			this._decorationService.forEachDecorationAtCell(y, e, void 0, (W) => {
				W.options.layer !== "top" && pi || (W.backgroundColorRGB && (ht = 50331648, me = W.backgroundColorRGB.rgba >> 8 & 16777215, tt = W.backgroundColorRGB), W.foregroundColorRGB && (et = 50331648, le = W.foregroundColorRGB.rgba >> 8 & 16777215, Qi = W.foregroundColorRGB), pi = W.options.layer === "top");
			}), !pi && N && (tt = this._coreBrowserService.isFocused ? p.selectionBackgroundOpaque : p.selectionInactiveBackgroundOpaque, me = tt.rgba >> 8 & 16777215, ht = 50331648, pi = !0, p.selectionForeground && (et = 50331648, le = p.selectionForeground.rgba >> 8 & 16777215, Qi = p.selectionForeground)), pi && V.push("xterm-decoration-top");
			let it;
			switch (ht) {
				case 16777216:
				case 33554432:
					it = p.ansi[me], V.push(`xterm-bg-${me}`);
					break;
				case 50331648:
					it = j.toColor(me >> 16, me >> 8 & 255, me & 255), this._addStyle(f, `background-color:#${qo((me >>> 0).toString(16), "0", 6)}`);
					break;
				default: fi ? (it = p.foreground, V.push(`xterm-bg-257`)) : it = p.background;
			}
			switch (tt || x.isDim() && (tt = U.multiplyOpacity(it, .5)), et) {
				case 16777216:
				case 33554432:
					x.isBold() && le < 8 && this._optionsService.rawOptions.drawBoldTextInBrightColors && (le += 8), this._applyMinimumContrast(f, it, p.ansi[le], x, tt, void 0) || V.push(`xterm-fg-${le}`);
					break;
				case 50331648:
					let W = j.toColor(le >> 16 & 255, le >> 8 & 255, le & 255);
					this._applyMinimumContrast(f, it, W, x, tt, Qi) || this._addStyle(f, `color:#${qo(le.toString(16), "0", 6)}`);
					break;
				default: this._applyMinimumContrast(f, it, p.foreground, x, tt, Qi) || fi && V.push(`xterm-fg-257`);
			}
			V.length && (f.className = V.join(" "), V.length = 0), !Z && !g && !Oe && w ? A++ : f.textContent = R, Ke !== this.defaultSpacing && (f.style.letterSpacing = `${Ke}px`), d.push(f), y = E;
		}
		return f && A && (f.textContent = R), d;
	}
	_applyMinimumContrast(t, e, i, r, n, o) {
		if (this._optionsService.rawOptions.minimumContrastRatio === 1 || $o(r.getCode())) return !1;
		let l = this._getContrastCache(r), a;
		if (!n && !o && (a = l.getColor(e.rgba, i.rgba)), a === void 0) {
			let u = this._optionsService.rawOptions.minimumContrastRatio / (r.isDim() ? 2 : 1);
			a = U.ensureContrastRatio(n || e, o || i, u), l.setColor((n || e).rgba, (o || i).rgba, a ?? null);
		}
		return a ? (this._addStyle(t, `color:${a.css}`), !0) : !1;
	}
	_getContrastCache(t) {
		return t.isDim() ? this._themeService.colors.halfContrastCache : this._themeService.colors.contrastCache;
	}
	_addStyle(t, e) {
		t.setAttribute("style", `${t.getAttribute("style") || ""}${e};`);
	}
	_isCellInSelection(t, e) {
		let i = this._selectionStart, r = this._selectionEnd;
		return !i || !r ? !1 : this._columnSelectMode ? i[0] <= r[0] ? t >= i[0] && e >= i[1] && t < r[0] && e <= r[1] : t < i[0] && e >= i[1] && t >= r[0] && e <= r[1] : e > i[1] && e < r[1] || i[1] === r[1] && e === i[1] && t >= i[0] && t < r[0] || i[1] < r[1] && e === r[1] && t < r[0] || i[1] < r[1] && e === i[1] && t >= i[0];
	}
};
Vt = M([
	S(1, or),
	S(2, H),
	S(3, ae),
	S(4, ge),
	S(5, Be),
	S(6, Re)
], Vt);
function qo(s, t, e) {
	for (; s.length < e;) s = t + s;
	return s;
}
var Yr = class {
	constructor(t, e) {
		this._flat = /* @__PURE__ */ new Float32Array(256);
		this._font = "";
		this._fontSize = 0;
		this._weight = "normal";
		this._weightBold = "bold";
		this._measureElements = [];
		this._container = t.createElement("div"), this._container.classList.add("xterm-width-cache-measure-container"), this._container.setAttribute("aria-hidden", "true"), this._container.style.whiteSpace = "pre", this._container.style.fontKerning = "none";
		let i = t.createElement("span");
		i.classList.add("xterm-char-measure-element");
		let r = t.createElement("span");
		r.classList.add("xterm-char-measure-element"), r.style.fontWeight = "bold";
		let n = t.createElement("span");
		n.classList.add("xterm-char-measure-element"), n.style.fontStyle = "italic";
		let o = t.createElement("span");
		o.classList.add("xterm-char-measure-element"), o.style.fontWeight = "bold", o.style.fontStyle = "italic", this._measureElements = [
			i,
			r,
			n,
			o
		], this._container.appendChild(i), this._container.appendChild(r), this._container.appendChild(n), this._container.appendChild(o), e.appendChild(this._container), this.clear();
	}
	dispose() {
		this._container.remove(), this._measureElements.length = 0, this._holey = void 0;
	}
	clear() {
		this._flat.fill(-9999), this._holey = /* @__PURE__ */ new Map();
	}
	setFont(t, e, i, r) {
		t === this._font && e === this._fontSize && i === this._weight && r === this._weightBold || (this._font = t, this._fontSize = e, this._weight = i, this._weightBold = r, this._container.style.fontFamily = this._font, this._container.style.fontSize = `${this._fontSize}px`, this._measureElements[0].style.fontWeight = `${i}`, this._measureElements[1].style.fontWeight = `${r}`, this._measureElements[2].style.fontWeight = `${i}`, this._measureElements[3].style.fontWeight = `${r}`, this.clear());
	}
	get(t, e, i) {
		let r = 0;
		if (!e && !i && t.length === 1 && (r = t.charCodeAt(0)) < 256) {
			if (this._flat[r] !== -9999) return this._flat[r];
			let l = this._measure(t, 0);
			return l > 0 && (this._flat[r] = l), l;
		}
		let n = t;
		e && (n += "B"), i && (n += "I");
		let o = this._holey.get(n);
		if (o === void 0) {
			let l = 0;
			e && (l |= 1), i && (l |= 2), o = this._measure(t, l), o > 0 && this._holey.set(n, o);
		}
		return o;
	}
	_measure(t, e) {
		let i = this._measureElements[e];
		return i.textContent = t.repeat(32), i.offsetWidth / 32;
	}
};
var ms = class {
	constructor() {
		this.clear();
	}
	clear() {
		this.hasSelection = !1, this.columnSelectMode = !1, this.viewportStartRow = 0, this.viewportEndRow = 0, this.viewportCappedStartRow = 0, this.viewportCappedEndRow = 0, this.startCol = 0, this.endCol = 0, this.selectionStart = void 0, this.selectionEnd = void 0;
	}
	update(t, e, i, r = !1) {
		if (this.selectionStart = e, this.selectionEnd = i, !e || !i || e[0] === i[0] && e[1] === i[1]) {
			this.clear();
			return;
		}
		let n = t.buffers.active.ydisp, o = e[1] - n, l = i[1] - n, a = Math.max(o, 0), u = Math.min(l, t.rows - 1);
		if (a >= t.rows || u < 0) {
			this.clear();
			return;
		}
		this.hasSelection = !0, this.columnSelectMode = r, this.viewportStartRow = o, this.viewportEndRow = l, this.viewportCappedStartRow = a, this.viewportCappedEndRow = u, this.startCol = e[0], this.endCol = i[0];
	}
	isCellSelected(t, e, i) {
		return this.hasSelection ? (i -= t.buffer.active.viewportY, this.columnSelectMode ? this.startCol <= this.endCol ? e >= this.startCol && i >= this.viewportCappedStartRow && e < this.endCol && i <= this.viewportCappedEndRow : e < this.startCol && i >= this.viewportCappedStartRow && e >= this.endCol && i <= this.viewportCappedEndRow : i > this.viewportStartRow && i < this.viewportEndRow || this.viewportStartRow === this.viewportEndRow && i === this.viewportStartRow && e >= this.startCol && e < this.endCol || this.viewportStartRow < this.viewportEndRow && i === this.viewportEndRow && e < this.endCol || this.viewportStartRow < this.viewportEndRow && i === this.viewportStartRow && e >= this.startCol) : !1;
	}
};
function Yo() {
	return new ms();
}
var _s = "xterm-dom-renderer-owner-";
var Le = "xterm-rows";
var jr = "xterm-fg-";
var jo = "xterm-bg-";
var ki = "xterm-focus";
var Xr = "xterm-selection";
var Na = 1;
var Yt = class extends D {
	constructor(e, i, r, n, o, l, a, u, h, c, d, _, p, m) {
		super();
		this._terminal = e;
		this._document = i;
		this._element = r;
		this._screenElement = n;
		this._viewportElement = o;
		this._helperContainer = l;
		this._linkifier2 = a;
		this._charSizeService = h;
		this._optionsService = c;
		this._bufferService = d;
		this._coreService = _;
		this._coreBrowserService = p;
		this._themeService = m;
		this._terminalClass = Na++;
		this._rowElements = [];
		this._selectionRenderModel = Yo();
		this.onRequestRedraw = this._register(new v$1()).event;
		this._rowContainer = this._document.createElement("div"), this._rowContainer.classList.add(Le), this._rowContainer.style.lineHeight = "normal", this._rowContainer.setAttribute("aria-hidden", "true"), this._refreshRowElements(this._bufferService.cols, this._bufferService.rows), this._selectionContainer = this._document.createElement("div"), this._selectionContainer.classList.add(Xr), this._selectionContainer.setAttribute("aria-hidden", "true"), this.dimensions = Vo(), this._updateDimensions(), this._register(this._optionsService.onOptionChange(() => this._handleOptionsChanged())), this._register(this._themeService.onChangeColors((f) => this._injectCss(f))), this._injectCss(this._themeService.colors), this._rowFactory = u.createInstance(Vt, document), this._element.classList.add(_s + this._terminalClass), this._screenElement.appendChild(this._rowContainer), this._screenElement.appendChild(this._selectionContainer), this._register(this._linkifier2.onShowLinkUnderline((f) => this._handleLinkHover(f))), this._register(this._linkifier2.onHideLinkUnderline((f) => this._handleLinkLeave(f))), this._register(C(() => {
			this._element.classList.remove(_s + this._terminalClass), this._rowContainer.remove(), this._selectionContainer.remove(), this._widthCache.dispose(), this._themeStyleElement.remove(), this._dimensionsStyleElement.remove();
		})), this._widthCache = new Yr(this._document, this._helperContainer), this._widthCache.setFont(this._optionsService.rawOptions.fontFamily, this._optionsService.rawOptions.fontSize, this._optionsService.rawOptions.fontWeight, this._optionsService.rawOptions.fontWeightBold), this._setDefaultSpacing();
	}
	_updateDimensions() {
		let e = this._coreBrowserService.dpr;
		this.dimensions.device.char.width = this._charSizeService.width * e, this.dimensions.device.char.height = Math.ceil(this._charSizeService.height * e), this.dimensions.device.cell.width = this.dimensions.device.char.width + Math.round(this._optionsService.rawOptions.letterSpacing), this.dimensions.device.cell.height = Math.floor(this.dimensions.device.char.height * this._optionsService.rawOptions.lineHeight), this.dimensions.device.char.left = 0, this.dimensions.device.char.top = 0, this.dimensions.device.canvas.width = this.dimensions.device.cell.width * this._bufferService.cols, this.dimensions.device.canvas.height = this.dimensions.device.cell.height * this._bufferService.rows, this.dimensions.css.canvas.width = Math.round(this.dimensions.device.canvas.width / e), this.dimensions.css.canvas.height = Math.round(this.dimensions.device.canvas.height / e), this.dimensions.css.cell.width = this.dimensions.css.canvas.width / this._bufferService.cols, this.dimensions.css.cell.height = this.dimensions.css.canvas.height / this._bufferService.rows;
		for (let r of this._rowElements) r.style.width = `${this.dimensions.css.canvas.width}px`, r.style.height = `${this.dimensions.css.cell.height}px`, r.style.lineHeight = `${this.dimensions.css.cell.height}px`, r.style.overflow = "hidden";
		this._dimensionsStyleElement || (this._dimensionsStyleElement = this._document.createElement("style"), this._screenElement.appendChild(this._dimensionsStyleElement));
		let i = `${this._terminalSelector} .${Le} span { display: inline-block; height: 100%; vertical-align: top;}`;
		this._dimensionsStyleElement.textContent = i, this._selectionContainer.style.height = this._viewportElement.style.height, this._screenElement.style.width = `${this.dimensions.css.canvas.width}px`, this._screenElement.style.height = `${this.dimensions.css.canvas.height}px`;
	}
	_injectCss(e) {
		this._themeStyleElement || (this._themeStyleElement = this._document.createElement("style"), this._screenElement.appendChild(this._themeStyleElement));
		let i = `${this._terminalSelector} .${Le} { pointer-events: none; color: ${e.foreground.css}; font-family: ${this._optionsService.rawOptions.fontFamily}; font-size: ${this._optionsService.rawOptions.fontSize}px; font-kerning: none; white-space: pre}`;
		i += `${this._terminalSelector} .${Le} .xterm-dim { color: ${U.multiplyOpacity(e.foreground, .5).css};}`, i += `${this._terminalSelector} span:not(.xterm-bold) { font-weight: ${this._optionsService.rawOptions.fontWeight};}${this._terminalSelector} span.xterm-bold { font-weight: ${this._optionsService.rawOptions.fontWeightBold};}${this._terminalSelector} span.xterm-italic { font-style: italic;}`;
		let r = `blink_underline_${this._terminalClass}`, n = `blink_bar_${this._terminalClass}`, o = `blink_block_${this._terminalClass}`;
		i += `@keyframes ${r} { 50% {  border-bottom-style: hidden; }}`, i += `@keyframes ${n} { 50% {  box-shadow: none; }}`, i += `@keyframes ${o} { 0% {  background-color: ${e.cursor.css};  color: ${e.cursorAccent.css}; } 50% {  background-color: inherit;  color: ${e.cursor.css}; }}`, i += `${this._terminalSelector} .${Le}.${ki} .xterm-cursor.xterm-cursor-blink.xterm-cursor-underline { animation: ${r} 1s step-end infinite;}${this._terminalSelector} .${Le}.${ki} .xterm-cursor.xterm-cursor-blink.xterm-cursor-bar { animation: ${n} 1s step-end infinite;}${this._terminalSelector} .${Le}.${ki} .xterm-cursor.xterm-cursor-blink.xterm-cursor-block { animation: ${o} 1s step-end infinite;}${this._terminalSelector} .${Le} .xterm-cursor.xterm-cursor-block { background-color: ${e.cursor.css}; color: ${e.cursorAccent.css};}${this._terminalSelector} .${Le} .xterm-cursor.xterm-cursor-block:not(.xterm-cursor-blink) { background-color: ${e.cursor.css} !important; color: ${e.cursorAccent.css} !important;}${this._terminalSelector} .${Le} .xterm-cursor.xterm-cursor-outline { outline: 1px solid ${e.cursor.css}; outline-offset: -1px;}${this._terminalSelector} .${Le} .xterm-cursor.xterm-cursor-bar { box-shadow: ${this._optionsService.rawOptions.cursorWidth}px 0 0 ${e.cursor.css} inset;}${this._terminalSelector} .${Le} .xterm-cursor.xterm-cursor-underline { border-bottom: 1px ${e.cursor.css}; border-bottom-style: solid; height: calc(100% - 1px);}`, i += `${this._terminalSelector} .${Xr} { position: absolute; top: 0; left: 0; z-index: 1; pointer-events: none;}${this._terminalSelector}.focus .${Xr} div { position: absolute; background-color: ${e.selectionBackgroundOpaque.css};}${this._terminalSelector} .${Xr} div { position: absolute; background-color: ${e.selectionInactiveBackgroundOpaque.css};}`;
		for (let [l, a] of e.ansi.entries()) i += `${this._terminalSelector} .${jr}${l} { color: ${a.css}; }${this._terminalSelector} .${jr}${l}.xterm-dim { color: ${U.multiplyOpacity(a, .5).css}; }${this._terminalSelector} .${jo}${l} { background-color: ${a.css}; }`;
		i += `${this._terminalSelector} .${jr}257 { color: ${U.opaque(e.background).css}; }${this._terminalSelector} .${jr}257.xterm-dim { color: ${U.multiplyOpacity(U.opaque(e.background), .5).css}; }${this._terminalSelector} .${jo}257 { background-color: ${e.foreground.css}; }`, this._themeStyleElement.textContent = i;
	}
	_setDefaultSpacing() {
		let e = this.dimensions.css.cell.width - this._widthCache.get("W", !1, !1);
		this._rowContainer.style.letterSpacing = `${e}px`, this._rowFactory.defaultSpacing = e;
	}
	handleDevicePixelRatioChange() {
		this._updateDimensions(), this._widthCache.clear(), this._setDefaultSpacing();
	}
	_refreshRowElements(e, i) {
		for (let r = this._rowElements.length; r <= i; r++) {
			let n = this._document.createElement("div");
			this._rowContainer.appendChild(n), this._rowElements.push(n);
		}
		for (; this._rowElements.length > i;) this._rowContainer.removeChild(this._rowElements.pop());
	}
	handleResize(e, i) {
		this._refreshRowElements(e, i), this._updateDimensions(), this.handleSelectionChanged(this._selectionRenderModel.selectionStart, this._selectionRenderModel.selectionEnd, this._selectionRenderModel.columnSelectMode);
	}
	handleCharSizeChanged() {
		this._updateDimensions(), this._widthCache.clear(), this._setDefaultSpacing();
	}
	handleBlur() {
		this._rowContainer.classList.remove(ki), this.renderRows(0, this._bufferService.rows - 1);
	}
	handleFocus() {
		this._rowContainer.classList.add(ki), this.renderRows(this._bufferService.buffer.y, this._bufferService.buffer.y);
	}
	handleSelectionChanged(e, i, r) {
		if (this._selectionContainer.replaceChildren(), this._rowFactory.handleSelectionChanged(e, i, r), this.renderRows(0, this._bufferService.rows - 1), !e || !i || (this._selectionRenderModel.update(this._terminal, e, i, r), !this._selectionRenderModel.hasSelection)) return;
		let n = this._selectionRenderModel.viewportStartRow, o = this._selectionRenderModel.viewportEndRow, l = this._selectionRenderModel.viewportCappedStartRow, a = this._selectionRenderModel.viewportCappedEndRow, u = this._document.createDocumentFragment();
		if (r) {
			let h = e[0] > i[0];
			u.appendChild(this._createSelectionElement(l, h ? i[0] : e[0], h ? e[0] : i[0], a - l + 1));
		} else {
			let h = n === l ? e[0] : 0, c = l === o ? i[0] : this._bufferService.cols;
			u.appendChild(this._createSelectionElement(l, h, c));
			let d = a - l - 1;
			if (u.appendChild(this._createSelectionElement(l + 1, 0, this._bufferService.cols, d)), l !== a) {
				let _ = o === a ? i[0] : this._bufferService.cols;
				u.appendChild(this._createSelectionElement(a, 0, _));
			}
		}
		this._selectionContainer.appendChild(u);
	}
	_createSelectionElement(e, i, r, n = 1) {
		let o = this._document.createElement("div"), l = i * this.dimensions.css.cell.width, a = this.dimensions.css.cell.width * (r - i);
		return l + a > this.dimensions.css.canvas.width && (a = this.dimensions.css.canvas.width - l), o.style.height = `${n * this.dimensions.css.cell.height}px`, o.style.top = `${e * this.dimensions.css.cell.height}px`, o.style.left = `${l}px`, o.style.width = `${a}px`, o;
	}
	handleCursorMove() {}
	_handleOptionsChanged() {
		this._updateDimensions(), this._injectCss(this._themeService.colors), this._widthCache.setFont(this._optionsService.rawOptions.fontFamily, this._optionsService.rawOptions.fontSize, this._optionsService.rawOptions.fontWeight, this._optionsService.rawOptions.fontWeightBold), this._setDefaultSpacing();
	}
	clear() {
		for (let e of this._rowElements) e.replaceChildren();
	}
	renderRows(e, i) {
		let r = this._bufferService.buffer, n = r.ybase + r.y, o = Math.min(r.x, this._bufferService.cols - 1), l = this._coreService.decPrivateModes.cursorBlink ?? this._optionsService.rawOptions.cursorBlink, a = this._coreService.decPrivateModes.cursorStyle ?? this._optionsService.rawOptions.cursorStyle, u = this._optionsService.rawOptions.cursorInactiveStyle;
		for (let h = e; h <= i; h++) {
			let c = h + r.ydisp, d = this._rowElements[h], _ = r.lines.get(c);
			if (!d || !_) break;
			d.replaceChildren(...this._rowFactory.createRow(_, c, c === n, a, u, o, l, this.dimensions.css.cell.width, this._widthCache, -1, -1));
		}
	}
	get _terminalSelector() {
		return `.${_s}${this._terminalClass}`;
	}
	_handleLinkHover(e) {
		this._setCellUnderline(e.x1, e.x2, e.y1, e.y2, e.cols, !0);
	}
	_handleLinkLeave(e) {
		this._setCellUnderline(e.x1, e.x2, e.y1, e.y2, e.cols, !1);
	}
	_setCellUnderline(e, i, r, n, o, l) {
		r < 0 && (e = 0), n < 0 && (i = 0);
		let a = this._bufferService.rows - 1;
		r = Math.max(Math.min(r, a), 0), n = Math.max(Math.min(n, a), 0), o = Math.min(o, this._bufferService.cols);
		let u = this._bufferService.buffer, h = u.ybase + u.y, c = Math.min(u.x, o - 1), d = this._optionsService.rawOptions.cursorBlink, _ = this._optionsService.rawOptions.cursorStyle, p = this._optionsService.rawOptions.cursorInactiveStyle;
		for (let m = r; m <= n; ++m) {
			let f = m + u.ydisp, A = this._rowElements[m], R = u.lines.get(f);
			if (!A || !R) break;
			A.replaceChildren(...this._rowFactory.createRow(R, f, f === h, _, p, c, d, this.dimensions.css.cell.width, this._widthCache, l ? m === r ? e : 0 : -1, l ? (m === n ? i : o) - 1 : -1));
		}
	}
};
Yt = M([
	S(7, xt),
	S(8, nt),
	S(9, H),
	S(10, F),
	S(11, ge),
	S(12, ae),
	S(13, Re)
], Yt);
var jt = class extends D {
	constructor(e, i, r) {
		super();
		this._optionsService = r;
		this.width = 0;
		this.height = 0;
		this._onCharSizeChange = this._register(new v$1());
		this.onCharSizeChange = this._onCharSizeChange.event;
		try {
			this._measureStrategy = this._register(new vs(this._optionsService));
		} catch {
			this._measureStrategy = this._register(new bs(e, i, this._optionsService));
		}
		this._register(this._optionsService.onMultipleOptionChange(["fontFamily", "fontSize"], () => this.measure()));
	}
	get hasValidSize() {
		return this.width > 0 && this.height > 0;
	}
	measure() {
		let e = this._measureStrategy.measure();
		(e.width !== this.width || e.height !== this.height) && (this.width = e.width, this.height = e.height, this._onCharSizeChange.fire());
	}
};
jt = M([S(2, H)], jt);
var Zr = class extends D {
	constructor() {
		super(...arguments);
		this._result = {
			width: 0,
			height: 0
		};
	}
	_validateAndSet(e, i) {
		e !== void 0 && e > 0 && i !== void 0 && i > 0 && (this._result.width = e, this._result.height = i);
	}
};
var bs = class extends Zr {
	constructor(e, i, r) {
		super();
		this._document = e;
		this._parentElement = i;
		this._optionsService = r;
		this._measureElement = this._document.createElement("span"), this._measureElement.classList.add("xterm-char-measure-element"), this._measureElement.textContent = "W".repeat(32), this._measureElement.setAttribute("aria-hidden", "true"), this._measureElement.style.whiteSpace = "pre", this._measureElement.style.fontKerning = "none", this._parentElement.appendChild(this._measureElement);
	}
	measure() {
		return this._measureElement.style.fontFamily = this._optionsService.rawOptions.fontFamily, this._measureElement.style.fontSize = `${this._optionsService.rawOptions.fontSize}px`, this._validateAndSet(Number(this._measureElement.offsetWidth) / 32, Number(this._measureElement.offsetHeight)), this._result;
	}
};
var vs = class extends Zr {
	constructor(e) {
		super();
		this._optionsService = e;
		this._canvas = new OffscreenCanvas(100, 100), this._ctx = this._canvas.getContext("2d");
		let i = this._ctx.measureText("W");
		if (!("width" in i && "fontBoundingBoxAscent" in i && "fontBoundingBoxDescent" in i)) throw new Error("Required font metrics not supported");
	}
	measure() {
		this._ctx.font = `${this._optionsService.rawOptions.fontSize}px ${this._optionsService.rawOptions.fontFamily}`;
		let e = this._ctx.measureText("W");
		return this._validateAndSet(e.width, e.fontBoundingBoxAscent + e.fontBoundingBoxDescent), this._result;
	}
};
var Jr = class extends D {
	constructor(e, i, r) {
		super();
		this._textarea = e;
		this._window = i;
		this.mainDocument = r;
		this._isFocused = !1;
		this._cachedIsFocused = void 0;
		this._screenDprMonitor = this._register(new gs(this._window));
		this._onDprChange = this._register(new v$1());
		this.onDprChange = this._onDprChange.event;
		this._onWindowChange = this._register(new v$1());
		this.onWindowChange = this._onWindowChange.event;
		this._register(this.onWindowChange((n) => this._screenDprMonitor.setWindow(n))), this._register($.forward(this._screenDprMonitor.onDprChange, this._onDprChange)), this._register(L$1(this._textarea, "focus", () => this._isFocused = !0)), this._register(L$1(this._textarea, "blur", () => this._isFocused = !1));
	}
	get window() {
		return this._window;
	}
	set window(e) {
		this._window !== e && (this._window = e, this._onWindowChange.fire(this._window));
	}
	get dpr() {
		return this.window.devicePixelRatio;
	}
	get isFocused() {
		return this._cachedIsFocused === void 0 && (this._cachedIsFocused = this._isFocused && this._textarea.ownerDocument.hasFocus(), queueMicrotask(() => this._cachedIsFocused = void 0)), this._cachedIsFocused;
	}
};
var gs = class extends D {
	constructor(e) {
		super();
		this._parentWindow = e;
		this._windowResizeListener = this._register(new ye());
		this._onDprChange = this._register(new v$1());
		this.onDprChange = this._onDprChange.event;
		this._outerListener = () => this._setDprAndFireIfDiffers(), this._currentDevicePixelRatio = this._parentWindow.devicePixelRatio, this._updateDpr(), this._setWindowResizeListener(), this._register(C(() => this.clearListener()));
	}
	setWindow(e) {
		this._parentWindow = e, this._setWindowResizeListener(), this._setDprAndFireIfDiffers();
	}
	_setWindowResizeListener() {
		this._windowResizeListener.value = L$1(this._parentWindow, "resize", () => this._setDprAndFireIfDiffers());
	}
	_setDprAndFireIfDiffers() {
		this._parentWindow.devicePixelRatio !== this._currentDevicePixelRatio && this._onDprChange.fire(this._parentWindow.devicePixelRatio), this._updateDpr();
	}
	_updateDpr() {
		this._outerListener && (this._resolutionMediaMatchList?.removeListener(this._outerListener), this._currentDevicePixelRatio = this._parentWindow.devicePixelRatio, this._resolutionMediaMatchList = this._parentWindow.matchMedia(`screen and (resolution: ${this._parentWindow.devicePixelRatio}dppx)`), this._resolutionMediaMatchList.addListener(this._outerListener));
	}
	clearListener() {
		!this._resolutionMediaMatchList || !this._outerListener || (this._resolutionMediaMatchList.removeListener(this._outerListener), this._resolutionMediaMatchList = void 0, this._outerListener = void 0);
	}
};
var Qr = class extends D {
	constructor() {
		super();
		this.linkProviders = [];
		this._register(C(() => this.linkProviders.length = 0));
	}
	registerLinkProvider(e) {
		return this.linkProviders.push(e), { dispose: () => {
			let i = this.linkProviders.indexOf(e);
			i !== -1 && this.linkProviders.splice(i, 1);
		} };
	}
};
function Ci(s, t, e) {
	let i = e.getBoundingClientRect(), r = s.getComputedStyle(e), n = parseInt(r.getPropertyValue("padding-left")), o = parseInt(r.getPropertyValue("padding-top"));
	return [t.clientX - i.left - n, t.clientY - i.top - o];
}
function Xo(s, t, e, i, r, n, o, l, a) {
	if (!n) return;
	let u = Ci(s, t, e);
	if (u) return u[0] = Math.ceil((u[0] + (a ? o / 2 : 0)) / o), u[1] = Math.ceil(u[1] / l), u[0] = Math.min(Math.max(u[0], 1), i + (a ? 1 : 0)), u[1] = Math.min(Math.max(u[1], 1), r), u;
}
var Xt = class {
	constructor(t, e) {
		this._renderService = t;
		this._charSizeService = e;
	}
	getCoords(t, e, i, r, n) {
		return Xo(window, t, e, i, r, this._charSizeService.hasValidSize, this._renderService.dimensions.css.cell.width, this._renderService.dimensions.css.cell.height, n);
	}
	getMouseReportCoords(t, e) {
		let i = Ci(window, t, e);
		if (this._charSizeService.hasValidSize) return i[0] = Math.min(Math.max(i[0], 0), this._renderService.dimensions.css.canvas.width - 1), i[1] = Math.min(Math.max(i[1], 0), this._renderService.dimensions.css.canvas.height - 1), {
			col: Math.floor(i[0] / this._renderService.dimensions.css.cell.width),
			row: Math.floor(i[1] / this._renderService.dimensions.css.cell.height),
			x: Math.floor(i[0]),
			y: Math.floor(i[1])
		};
	}
};
Xt = M([S(0, ce), S(1, nt)], Xt);
var en = class {
	constructor(t, e) {
		this._renderCallback = t;
		this._coreBrowserService = e;
		this._refreshCallbacks = [];
	}
	dispose() {
		this._animationFrame && (this._coreBrowserService.window.cancelAnimationFrame(this._animationFrame), this._animationFrame = void 0);
	}
	addRefreshCallback(t) {
		return this._refreshCallbacks.push(t), this._animationFrame || (this._animationFrame = this._coreBrowserService.window.requestAnimationFrame(() => this._innerRefresh())), this._animationFrame;
	}
	refresh(t, e, i) {
		this._rowCount = i, t = t !== void 0 ? t : 0, e = e !== void 0 ? e : this._rowCount - 1, this._rowStart = this._rowStart !== void 0 ? Math.min(this._rowStart, t) : t, this._rowEnd = this._rowEnd !== void 0 ? Math.max(this._rowEnd, e) : e, !this._animationFrame && (this._animationFrame = this._coreBrowserService.window.requestAnimationFrame(() => this._innerRefresh()));
	}
	_innerRefresh() {
		if (this._animationFrame = void 0, this._rowStart === void 0 || this._rowEnd === void 0 || this._rowCount === void 0) {
			this._runRefreshCallbacks();
			return;
		}
		let t = Math.max(this._rowStart, 0), e = Math.min(this._rowEnd, this._rowCount - 1);
		this._rowStart = void 0, this._rowEnd = void 0, this._renderCallback(t, e), this._runRefreshCallbacks();
	}
	_runRefreshCallbacks() {
		for (let t of this._refreshCallbacks) t(0);
		this._refreshCallbacks = [];
	}
};
var tn = {};
Ll(tn, {
	getSafariVersion: () => Ha,
	isChromeOS: () => Ts,
	isFirefox: () => Ss,
	isIpad: () => Wa,
	isIphone: () => Ua,
	isLegacyEdge: () => Fa,
	isLinux: () => Bi,
	isMac: () => Zt,
	isNode: () => Mi,
	isSafari: () => Zo,
	isWindows: () => Es
});
var Mi = typeof process < "u" && "title" in process;
var Pi = Mi ? "node" : navigator.userAgent;
var Oi = Mi ? "node" : navigator.platform;
var Ss = Pi.includes("Firefox");
var Fa = Pi.includes("Edge");
var Zo = /^((?!chrome|android).)*safari/i.test(Pi);
function Ha() {
	if (!Zo) return 0;
	let s = Pi.match(/Version\/(\d+)/);
	return s === null || s.length < 2 ? 0 : parseInt(s[1]);
}
var Zt = [
	"Macintosh",
	"MacIntel",
	"MacPPC",
	"Mac68K"
].includes(Oi);
var Wa = Oi === "iPad";
var Ua = Oi === "iPhone";
var Es = [
	"Windows",
	"Win16",
	"Win32",
	"WinCE"
].includes(Oi);
var Bi = Oi.indexOf("Linux") >= 0;
var Ts = /\bCrOS\b/.test(Pi);
var rn = class {
	constructor() {
		this._tasks = [];
		this._i = 0;
	}
	enqueue(t) {
		this._tasks.push(t), this._start();
	}
	flush() {
		for (; this._i < this._tasks.length;) this._tasks[this._i]() || this._i++;
		this.clear();
	}
	clear() {
		this._idleCallback && (this._cancelCallback(this._idleCallback), this._idleCallback = void 0), this._i = 0, this._tasks.length = 0;
	}
	_start() {
		this._idleCallback || (this._idleCallback = this._requestCallback(this._process.bind(this)));
	}
	_process(t) {
		this._idleCallback = void 0;
		let e = 0, i = 0, r = t.timeRemaining(), n = 0;
		for (; this._i < this._tasks.length;) {
			if (e = performance.now(), this._tasks[this._i]() || this._i++, e = Math.max(1, performance.now() - e), i = Math.max(e, i), n = t.timeRemaining(), i * 1.5 > n) {
				r - e < -20 && console.warn(`task queue exceeded allotted deadline by ${Math.abs(Math.round(r - e))}ms`), this._start();
				return;
			}
			r = n;
		}
		this.clear();
	}
};
var Is = class extends rn {
	_requestCallback(t) {
		return setTimeout(() => t(this._createDeadline(16)));
	}
	_cancelCallback(t) {
		clearTimeout(t);
	}
	_createDeadline(t) {
		let e = performance.now() + t;
		return { timeRemaining: () => Math.max(0, e - performance.now()) };
	}
};
var ys = class extends rn {
	_requestCallback(t) {
		return requestIdleCallback(t);
	}
	_cancelCallback(t) {
		cancelIdleCallback(t);
	}
};
var Jt = !Mi && "requestIdleCallback" in window ? ys : Is;
var nn = class {
	constructor() {
		this._queue = new Jt();
	}
	set(t) {
		this._queue.clear(), this._queue.enqueue(t);
	}
	flush() {
		this._queue.flush();
	}
};
var Qt = class extends D {
	constructor(e, i, r, n, o, l, a, u, h) {
		super();
		this._rowCount = e;
		this._optionsService = r;
		this._charSizeService = n;
		this._coreService = o;
		this._coreBrowserService = u;
		this._renderer = this._register(new ye());
		this._pausedResizeTask = new nn();
		this._observerDisposable = this._register(new ye());
		this._isPaused = !1;
		this._needsFullRefresh = !1;
		this._isNextRenderRedrawOnly = !0;
		this._needsSelectionRefresh = !1;
		this._canvasWidth = 0;
		this._canvasHeight = 0;
		this._selectionState = {
			start: void 0,
			end: void 0,
			columnSelectMode: !1
		};
		this._onDimensionsChange = this._register(new v$1());
		this.onDimensionsChange = this._onDimensionsChange.event;
		this._onRenderedViewportChange = this._register(new v$1());
		this.onRenderedViewportChange = this._onRenderedViewportChange.event;
		this._onRender = this._register(new v$1());
		this.onRender = this._onRender.event;
		this._onRefreshRequest = this._register(new v$1());
		this.onRefreshRequest = this._onRefreshRequest.event;
		this._renderDebouncer = new en((c, d) => this._renderRows(c, d), this._coreBrowserService), this._register(this._renderDebouncer), this._syncOutputHandler = new xs(this._coreBrowserService, this._coreService, () => this._fullRefresh()), this._register(C(() => this._syncOutputHandler.dispose())), this._register(this._coreBrowserService.onDprChange(() => this.handleDevicePixelRatioChange())), this._register(a.onResize(() => this._fullRefresh())), this._register(a.buffers.onBufferActivate(() => this._renderer.value?.clear())), this._register(this._optionsService.onOptionChange(() => this._handleOptionsChanged())), this._register(this._charSizeService.onCharSizeChange(() => this.handleCharSizeChanged())), this._register(l.onDecorationRegistered(() => this._fullRefresh())), this._register(l.onDecorationRemoved(() => this._fullRefresh())), this._register(this._optionsService.onMultipleOptionChange([
			"customGlyphs",
			"drawBoldTextInBrightColors",
			"letterSpacing",
			"lineHeight",
			"fontFamily",
			"fontSize",
			"fontWeight",
			"fontWeightBold",
			"minimumContrastRatio",
			"rescaleOverlappingGlyphs"
		], () => {
			this.clear(), this.handleResize(a.cols, a.rows), this._fullRefresh();
		})), this._register(this._optionsService.onMultipleOptionChange(["cursorBlink", "cursorStyle"], () => this.refreshRows(a.buffer.y, a.buffer.y, !0))), this._register(h.onChangeColors(() => this._fullRefresh())), this._registerIntersectionObserver(this._coreBrowserService.window, i), this._register(this._coreBrowserService.onWindowChange((c) => this._registerIntersectionObserver(c, i)));
	}
	get dimensions() {
		return this._renderer.value.dimensions;
	}
	_registerIntersectionObserver(e, i) {
		if ("IntersectionObserver" in e) {
			let r = new e.IntersectionObserver((n) => this._handleIntersectionChange(n[n.length - 1]), { threshold: 0 });
			r.observe(i), this._observerDisposable.value = C(() => r.disconnect());
		}
	}
	_handleIntersectionChange(e) {
		this._isPaused = e.isIntersecting === void 0 ? e.intersectionRatio === 0 : !e.isIntersecting, !this._isPaused && !this._charSizeService.hasValidSize && this._charSizeService.measure(), !this._isPaused && this._needsFullRefresh && (this._pausedResizeTask.flush(), this.refreshRows(0, this._rowCount - 1), this._needsFullRefresh = !1);
	}
	refreshRows(e, i, r = !1) {
		if (this._isPaused) {
			this._needsFullRefresh = !0;
			return;
		}
		if (this._coreService.decPrivateModes.synchronizedOutput) {
			this._syncOutputHandler.bufferRows(e, i);
			return;
		}
		let n = this._syncOutputHandler.flush();
		n && (e = Math.min(e, n.start), i = Math.max(i, n.end)), r || (this._isNextRenderRedrawOnly = !1), this._renderDebouncer.refresh(e, i, this._rowCount);
	}
	_renderRows(e, i) {
		if (this._renderer.value) {
			if (this._coreService.decPrivateModes.synchronizedOutput) {
				this._syncOutputHandler.bufferRows(e, i);
				return;
			}
			e = Math.min(e, this._rowCount - 1), i = Math.min(i, this._rowCount - 1), this._renderer.value.renderRows(e, i), this._needsSelectionRefresh && (this._renderer.value.handleSelectionChanged(this._selectionState.start, this._selectionState.end, this._selectionState.columnSelectMode), this._needsSelectionRefresh = !1), this._isNextRenderRedrawOnly || this._onRenderedViewportChange.fire({
				start: e,
				end: i
			}), this._onRender.fire({
				start: e,
				end: i
			}), this._isNextRenderRedrawOnly = !0;
		}
	}
	resize(e, i) {
		this._rowCount = i, this._fireOnCanvasResize();
	}
	_handleOptionsChanged() {
		this._renderer.value && (this.refreshRows(0, this._rowCount - 1), this._fireOnCanvasResize());
	}
	_fireOnCanvasResize() {
		this._renderer.value && (this._renderer.value.dimensions.css.canvas.width === this._canvasWidth && this._renderer.value.dimensions.css.canvas.height === this._canvasHeight || this._onDimensionsChange.fire(this._renderer.value.dimensions));
	}
	hasRenderer() {
		return !!this._renderer.value;
	}
	setRenderer(e) {
		this._renderer.value = e, this._renderer.value && (this._renderer.value.onRequestRedraw((i) => this.refreshRows(i.start, i.end, !0)), this._needsSelectionRefresh = !0, this._fullRefresh());
	}
	addRefreshCallback(e) {
		return this._renderDebouncer.addRefreshCallback(e);
	}
	_fullRefresh() {
		this._isPaused ? this._needsFullRefresh = !0 : this.refreshRows(0, this._rowCount - 1);
	}
	clearTextureAtlas() {
		this._renderer.value && (this._renderer.value.clearTextureAtlas?.(), this._fullRefresh());
	}
	handleDevicePixelRatioChange() {
		this._charSizeService.measure(), this._renderer.value && (this._renderer.value.handleDevicePixelRatioChange(), this.refreshRows(0, this._rowCount - 1));
	}
	handleResize(e, i) {
		this._renderer.value && (this._isPaused ? this._pausedResizeTask.set(() => this._renderer.value?.handleResize(e, i)) : this._renderer.value.handleResize(e, i), this._fullRefresh());
	}
	handleCharSizeChanged() {
		this._renderer.value?.handleCharSizeChanged();
	}
	handleBlur() {
		this._renderer.value?.handleBlur();
	}
	handleFocus() {
		this._renderer.value?.handleFocus();
	}
	handleSelectionChanged(e, i, r) {
		this._selectionState.start = e, this._selectionState.end = i, this._selectionState.columnSelectMode = r, this._renderer.value?.handleSelectionChanged(e, i, r);
	}
	handleCursorMove() {
		this._renderer.value?.handleCursorMove();
	}
	clear() {
		this._renderer.value?.clear();
	}
};
Qt = M([
	S(2, H),
	S(3, nt),
	S(4, ge),
	S(5, Be),
	S(6, F),
	S(7, ae),
	S(8, Re)
], Qt);
var xs = class {
	constructor(t, e, i) {
		this._coreBrowserService = t;
		this._coreService = e;
		this._onTimeout = i;
		this._start = 0;
		this._end = 0;
		this._isBuffering = !1;
	}
	bufferRows(t, e) {
		this._isBuffering ? (this._start = Math.min(this._start, t), this._end = Math.max(this._end, e)) : (this._start = t, this._end = e, this._isBuffering = !0), this._timeout === void 0 && (this._timeout = this._coreBrowserService.window.setTimeout(() => {
			this._timeout = void 0, this._coreService.decPrivateModes.synchronizedOutput = !1, this._onTimeout();
		}, 1e3));
	}
	flush() {
		if (this._timeout !== void 0 && (this._coreBrowserService.window.clearTimeout(this._timeout), this._timeout = void 0), !this._isBuffering) return;
		let t = {
			start: this._start,
			end: this._end
		};
		return this._isBuffering = !1, t;
	}
	dispose() {
		this._timeout !== void 0 && (this._coreBrowserService.window.clearTimeout(this._timeout), this._timeout = void 0);
	}
};
function Jo(s, t, e, i) {
	let r = e.buffer.x, n = e.buffer.y;
	if (!e.buffer.hasScrollback) return Ga(r, n, s, t, e, i) + sn(n, t, e, i) + $a(r, n, s, t, e, i);
	let o;
	if (n === t) return o = r > s ? "D" : "C", Fi(Math.abs(r - s), Ni(o, i));
	o = n > t ? "D" : "C";
	let l = Math.abs(n - t);
	return Fi(za(n > t ? s : r, e) + (l - 1) * e.cols + 1 + Ka(n > t ? r : s, e), Ni(o, i));
}
function Ka(s, t) {
	return s - 1;
}
function za(s, t) {
	return t.cols - s;
}
function Ga(s, t, e, i, r, n) {
	return sn(t, i, r, n).length === 0 ? "" : Fi(el(s, t, s, t - gt(t, r), !1, r).length, Ni("D", n));
}
function sn(s, t, e, i) {
	let r = s - gt(s, e), n = t - gt(t, e);
	return Fi(Math.abs(r - n) - Va(s, t, e), Ni(Qo(s, t), i));
}
function $a(s, t, e, i, r, n) {
	let o;
	sn(t, i, r, n).length > 0 ? o = i - gt(i, r) : o = t;
	let l = i, a = qa(s, t, e, i, r, n);
	return Fi(el(s, o, e, l, a === "C", r).length, Ni(a, n));
}
function Va(s, t, e) {
	let i = 0, r = s - gt(s, e), n = t - gt(t, e);
	for (let o = 0; o < Math.abs(r - n); o++) {
		let l = Qo(s, t) === "A" ? -1 : 1;
		e.buffer.lines.get(r + l * o)?.isWrapped && i++;
	}
	return i;
}
function gt(s, t) {
	let e = 0, i = t.buffer.lines.get(s), r = i?.isWrapped;
	for (; r && s >= 0 && s < t.rows;) e++, i = t.buffer.lines.get(--s), r = i?.isWrapped;
	return e;
}
function qa(s, t, e, i, r, n) {
	let o;
	return sn(e, i, r, n).length > 0 ? o = i - gt(i, r) : o = t, s < e && o <= i || s >= e && o < i ? "C" : "D";
}
function Qo(s, t) {
	return s > t ? "A" : "B";
}
function el(s, t, e, i, r, n) {
	let o = s, l = t, a = "";
	for (; (o !== e || l !== i) && l >= 0 && l < n.buffer.lines.length;) o += r ? 1 : -1, r && o > n.cols - 1 ? (a += n.buffer.translateBufferLineToString(l, !1, s, o), o = 0, s = 0, l++) : !r && o < 0 && (a += n.buffer.translateBufferLineToString(l, !1, 0, s + 1), o = n.cols - 1, s = o, l--);
	return a + n.buffer.translateBufferLineToString(l, !1, s, o);
}
function Ni(s, t) {
	let e = t ? "O" : "[";
	return b.ESC + e + s;
}
function Fi(s, t) {
	s = Math.floor(s);
	let e = "";
	for (let i = 0; i < s; i++) e += t;
	return e;
}
var on = class {
	constructor(t) {
		this._bufferService = t;
		this.isSelectAllActive = !1;
		this.selectionStartLength = 0;
	}
	clearSelection() {
		this.selectionStart = void 0, this.selectionEnd = void 0, this.isSelectAllActive = !1, this.selectionStartLength = 0;
	}
	get finalSelectionStart() {
		return this.isSelectAllActive ? [0, 0] : !this.selectionEnd || !this.selectionStart ? this.selectionStart : this.areSelectionValuesReversed() ? this.selectionEnd : this.selectionStart;
	}
	get finalSelectionEnd() {
		if (this.isSelectAllActive) return [this._bufferService.cols, this._bufferService.buffer.ybase + this._bufferService.rows - 1];
		if (this.selectionStart) {
			if (!this.selectionEnd || this.areSelectionValuesReversed()) {
				let t = this.selectionStart[0] + this.selectionStartLength;
				return t > this._bufferService.cols ? t % this._bufferService.cols === 0 ? [this._bufferService.cols, this.selectionStart[1] + Math.floor(t / this._bufferService.cols) - 1] : [t % this._bufferService.cols, this.selectionStart[1] + Math.floor(t / this._bufferService.cols)] : [t, this.selectionStart[1]];
			}
			if (this.selectionStartLength && this.selectionEnd[1] === this.selectionStart[1]) {
				let t = this.selectionStart[0] + this.selectionStartLength;
				return t > this._bufferService.cols ? [t % this._bufferService.cols, this.selectionStart[1] + Math.floor(t / this._bufferService.cols)] : [Math.max(t, this.selectionEnd[0]), this.selectionEnd[1]];
			}
			return this.selectionEnd;
		}
	}
	areSelectionValuesReversed() {
		let t = this.selectionStart, e = this.selectionEnd;
		return !t || !e ? !1 : t[1] > e[1] || t[1] === e[1] && t[0] > e[0];
	}
	handleTrim(t) {
		return this.selectionStart && (this.selectionStart[1] -= t), this.selectionEnd && (this.selectionEnd[1] -= t), this.selectionEnd && this.selectionEnd[1] < 0 ? (this.clearSelection(), !0) : (this.selectionStart && this.selectionStart[1] < 0 && (this.selectionStart[1] = 0), !1);
	}
};
function ws(s, t) {
	if (s.start.y > s.end.y) throw new Error(`Buffer range end (${s.end.x}, ${s.end.y}) cannot be before start (${s.start.x}, ${s.start.y})`);
	return t * (s.end.y - s.start.y) + (s.end.x - s.start.x + 1);
}
var Ds = 50;
var Ya = 15;
var ja = 50;
var Xa = 500;
var Ja = /* @__PURE__ */ new RegExp("\xA0", "g");
var ei = class extends D {
	constructor(e, i, r, n, o, l, a, u, h) {
		super();
		this._element = e;
		this._screenElement = i;
		this._linkifier = r;
		this._bufferService = n;
		this._coreService = o;
		this._mouseService = l;
		this._optionsService = a;
		this._renderService = u;
		this._coreBrowserService = h;
		this._dragScrollAmount = 0;
		this._enabled = !0;
		this._workCell = new q();
		this._mouseDownTimeStamp = 0;
		this._oldHasSelection = !1;
		this._oldSelectionStart = void 0;
		this._oldSelectionEnd = void 0;
		this._onLinuxMouseSelection = this._register(new v$1());
		this.onLinuxMouseSelection = this._onLinuxMouseSelection.event;
		this._onRedrawRequest = this._register(new v$1());
		this.onRequestRedraw = this._onRedrawRequest.event;
		this._onSelectionChange = this._register(new v$1());
		this.onSelectionChange = this._onSelectionChange.event;
		this._onRequestScrollLines = this._register(new v$1());
		this.onRequestScrollLines = this._onRequestScrollLines.event;
		this._mouseMoveListener = (c) => this._handleMouseMove(c), this._mouseUpListener = (c) => this._handleMouseUp(c), this._coreService.onUserInput(() => {
			this.hasSelection && this.clearSelection();
		}), this._trimListener = this._bufferService.buffer.lines.onTrim((c) => this._handleTrim(c)), this._register(this._bufferService.buffers.onBufferActivate((c) => this._handleBufferActivate(c))), this.enable(), this._model = new on(this._bufferService), this._activeSelectionMode = 0, this._register(C(() => {
			this._removeMouseDownListeners();
		})), this._register(this._bufferService.onResize((c) => {
			c.rowsChanged && this.clearSelection();
		}));
	}
	reset() {
		this.clearSelection();
	}
	disable() {
		this.clearSelection(), this._enabled = !1;
	}
	enable() {
		this._enabled = !0;
	}
	get selectionStart() {
		return this._model.finalSelectionStart;
	}
	get selectionEnd() {
		return this._model.finalSelectionEnd;
	}
	get hasSelection() {
		let e = this._model.finalSelectionStart, i = this._model.finalSelectionEnd;
		return !e || !i ? !1 : e[0] !== i[0] || e[1] !== i[1];
	}
	get selectionText() {
		let e = this._model.finalSelectionStart, i = this._model.finalSelectionEnd;
		if (!e || !i) return "";
		let r = this._bufferService.buffer, n = [];
		if (this._activeSelectionMode === 3) {
			if (e[0] === i[0]) return "";
			let l = e[0] < i[0] ? e[0] : i[0], a = e[0] < i[0] ? i[0] : e[0];
			for (let u = e[1]; u <= i[1]; u++) {
				let h = r.translateBufferLineToString(u, !0, l, a);
				n.push(h);
			}
		} else {
			let l = e[1] === i[1] ? i[0] : void 0;
			n.push(r.translateBufferLineToString(e[1], !0, e[0], l));
			for (let a = e[1] + 1; a <= i[1] - 1; a++) {
				let u = r.lines.get(a), h = r.translateBufferLineToString(a, !0);
				u?.isWrapped ? n[n.length - 1] += h : n.push(h);
			}
			if (e[1] !== i[1]) {
				let a = r.lines.get(i[1]), u = r.translateBufferLineToString(i[1], !0, 0, i[0]);
				a && a.isWrapped ? n[n.length - 1] += u : n.push(u);
			}
		}
		return n.map((l) => l.replace(Ja, " ")).join(Es ? `\r
` : `
`);
	}
	clearSelection() {
		this._model.clearSelection(), this._removeMouseDownListeners(), this.refresh(), this._onSelectionChange.fire();
	}
	refresh(e) {
		this._refreshAnimationFrame || (this._refreshAnimationFrame = this._coreBrowserService.window.requestAnimationFrame(() => this._refresh())), Bi && e && this.selectionText.length && this._onLinuxMouseSelection.fire(this.selectionText);
	}
	_refresh() {
		this._refreshAnimationFrame = void 0, this._onRedrawRequest.fire({
			start: this._model.finalSelectionStart,
			end: this._model.finalSelectionEnd,
			columnSelectMode: this._activeSelectionMode === 3
		});
	}
	_isClickInSelection(e) {
		let i = this._getMouseBufferCoords(e), r = this._model.finalSelectionStart, n = this._model.finalSelectionEnd;
		return !r || !n || !i ? !1 : this._areCoordsInSelection(i, r, n);
	}
	isCellInSelection(e, i) {
		let r = this._model.finalSelectionStart, n = this._model.finalSelectionEnd;
		return !r || !n ? !1 : this._areCoordsInSelection([e, i], r, n);
	}
	_areCoordsInSelection(e, i, r) {
		return e[1] > i[1] && e[1] < r[1] || i[1] === r[1] && e[1] === i[1] && e[0] >= i[0] && e[0] < r[0] || i[1] < r[1] && e[1] === r[1] && e[0] < r[0] || i[1] < r[1] && e[1] === i[1] && e[0] >= i[0];
	}
	_selectWordAtCursor(e, i) {
		let r = this._linkifier.currentLink?.link?.range;
		if (r) return this._model.selectionStart = [r.start.x - 1, r.start.y - 1], this._model.selectionStartLength = ws(r, this._bufferService.cols), this._model.selectionEnd = void 0, !0;
		let n = this._getMouseBufferCoords(e);
		return n ? (this._selectWordAt(n, i), this._model.selectionEnd = void 0, !0) : !1;
	}
	selectAll() {
		this._model.isSelectAllActive = !0, this.refresh(), this._onSelectionChange.fire();
	}
	selectLines(e, i) {
		this._model.clearSelection(), e = Math.max(e, 0), i = Math.min(i, this._bufferService.buffer.lines.length - 1), this._model.selectionStart = [0, e], this._model.selectionEnd = [this._bufferService.cols, i], this.refresh(), this._onSelectionChange.fire();
	}
	_handleTrim(e) {
		this._model.handleTrim(e) && this.refresh();
	}
	_getMouseBufferCoords(e) {
		let i = this._mouseService.getCoords(e, this._screenElement, this._bufferService.cols, this._bufferService.rows, !0);
		if (i) return i[0]--, i[1]--, i[1] += this._bufferService.buffer.ydisp, i;
	}
	_getMouseEventScrollAmount(e) {
		let i = Ci(this._coreBrowserService.window, e, this._screenElement)[1], r = this._renderService.dimensions.css.canvas.height;
		return i >= 0 && i <= r ? 0 : (i > r && (i -= r), i = Math.min(Math.max(i, -Ds), Ds), i /= Ds, i / Math.abs(i) + Math.round(i * (Ya - 1)));
	}
	shouldForceSelection(e) {
		return Zt ? e.altKey && this._optionsService.rawOptions.macOptionClickForcesSelection : e.shiftKey;
	}
	handleMouseDown(e) {
		if (this._mouseDownTimeStamp = e.timeStamp, !(e.button === 2 && this.hasSelection) && e.button === 0) {
			if (!this._enabled) {
				if (!this.shouldForceSelection(e)) return;
				e.stopPropagation();
			}
			e.preventDefault(), this._dragScrollAmount = 0, this._enabled && e.shiftKey ? this._handleIncrementalClick(e) : e.detail === 1 ? this._handleSingleClick(e) : e.detail === 2 ? this._handleDoubleClick(e) : e.detail === 3 && this._handleTripleClick(e), this._addMouseDownListeners(), this.refresh(!0);
		}
	}
	_addMouseDownListeners() {
		this._screenElement.ownerDocument && (this._screenElement.ownerDocument.addEventListener("mousemove", this._mouseMoveListener), this._screenElement.ownerDocument.addEventListener("mouseup", this._mouseUpListener)), this._dragScrollIntervalTimer = this._coreBrowserService.window.setInterval(() => this._dragScroll(), ja);
	}
	_removeMouseDownListeners() {
		this._screenElement.ownerDocument && (this._screenElement.ownerDocument.removeEventListener("mousemove", this._mouseMoveListener), this._screenElement.ownerDocument.removeEventListener("mouseup", this._mouseUpListener)), this._coreBrowserService.window.clearInterval(this._dragScrollIntervalTimer), this._dragScrollIntervalTimer = void 0;
	}
	_handleIncrementalClick(e) {
		this._model.selectionStart && (this._model.selectionEnd = this._getMouseBufferCoords(e));
	}
	_handleSingleClick(e) {
		if (this._model.selectionStartLength = 0, this._model.isSelectAllActive = !1, this._activeSelectionMode = this.shouldColumnSelect(e) ? 3 : 0, this._model.selectionStart = this._getMouseBufferCoords(e), !this._model.selectionStart) return;
		this._model.selectionEnd = void 0;
		let i = this._bufferService.buffer.lines.get(this._model.selectionStart[1]);
		i && i.length !== this._model.selectionStart[0] && i.hasWidth(this._model.selectionStart[0]) === 0 && this._model.selectionStart[0]++;
	}
	_handleDoubleClick(e) {
		this._selectWordAtCursor(e, !0) && (this._activeSelectionMode = 1);
	}
	_handleTripleClick(e) {
		let i = this._getMouseBufferCoords(e);
		i && (this._activeSelectionMode = 2, this._selectLineAt(i[1]));
	}
	shouldColumnSelect(e) {
		return e.altKey && !(Zt && this._optionsService.rawOptions.macOptionClickForcesSelection);
	}
	_handleMouseMove(e) {
		if (e.stopImmediatePropagation(), !this._model.selectionStart) return;
		let i = this._model.selectionEnd ? [this._model.selectionEnd[0], this._model.selectionEnd[1]] : null;
		if (this._model.selectionEnd = this._getMouseBufferCoords(e), !this._model.selectionEnd) {
			this.refresh(!0);
			return;
		}
		this._activeSelectionMode === 2 ? this._model.selectionEnd[1] < this._model.selectionStart[1] ? this._model.selectionEnd[0] = 0 : this._model.selectionEnd[0] = this._bufferService.cols : this._activeSelectionMode === 1 && this._selectToWordAt(this._model.selectionEnd), this._dragScrollAmount = this._getMouseEventScrollAmount(e), this._activeSelectionMode !== 3 && (this._dragScrollAmount > 0 ? this._model.selectionEnd[0] = this._bufferService.cols : this._dragScrollAmount < 0 && (this._model.selectionEnd[0] = 0));
		let r = this._bufferService.buffer;
		if (this._model.selectionEnd[1] < r.lines.length) {
			let n = r.lines.get(this._model.selectionEnd[1]);
			n && n.hasWidth(this._model.selectionEnd[0]) === 0 && this._model.selectionEnd[0] < this._bufferService.cols && this._model.selectionEnd[0]++;
		}
		(!i || i[0] !== this._model.selectionEnd[0] || i[1] !== this._model.selectionEnd[1]) && this.refresh(!0);
	}
	_dragScroll() {
		if (!(!this._model.selectionEnd || !this._model.selectionStart) && this._dragScrollAmount) {
			this._onRequestScrollLines.fire({
				amount: this._dragScrollAmount,
				suppressScrollEvent: !1
			});
			let e = this._bufferService.buffer;
			this._dragScrollAmount > 0 ? (this._activeSelectionMode !== 3 && (this._model.selectionEnd[0] = this._bufferService.cols), this._model.selectionEnd[1] = Math.min(e.ydisp + this._bufferService.rows, e.lines.length - 1)) : (this._activeSelectionMode !== 3 && (this._model.selectionEnd[0] = 0), this._model.selectionEnd[1] = e.ydisp), this.refresh();
		}
	}
	_handleMouseUp(e) {
		let i = e.timeStamp - this._mouseDownTimeStamp;
		if (this._removeMouseDownListeners(), this.selectionText.length <= 1 && i < Xa && e.altKey && this._optionsService.rawOptions.altClickMovesCursor) {
			if (this._bufferService.buffer.ybase === this._bufferService.buffer.ydisp) {
				let r = this._mouseService.getCoords(e, this._element, this._bufferService.cols, this._bufferService.rows, !1);
				if (r && r[0] !== void 0 && r[1] !== void 0) {
					let n = Jo(r[0] - 1, r[1] - 1, this._bufferService, this._coreService.decPrivateModes.applicationCursorKeys);
					this._coreService.triggerDataEvent(n, !0);
				}
			}
		} else this._fireEventIfSelectionChanged();
	}
	_fireEventIfSelectionChanged() {
		let e = this._model.finalSelectionStart, i = this._model.finalSelectionEnd, r = !!e && !!i && (e[0] !== i[0] || e[1] !== i[1]);
		if (!r) {
			this._oldHasSelection && this._fireOnSelectionChange(e, i, r);
			return;
		}
		!e || !i || (!this._oldSelectionStart || !this._oldSelectionEnd || e[0] !== this._oldSelectionStart[0] || e[1] !== this._oldSelectionStart[1] || i[0] !== this._oldSelectionEnd[0] || i[1] !== this._oldSelectionEnd[1]) && this._fireOnSelectionChange(e, i, r);
	}
	_fireOnSelectionChange(e, i, r) {
		this._oldSelectionStart = e, this._oldSelectionEnd = i, this._oldHasSelection = r, this._onSelectionChange.fire();
	}
	_handleBufferActivate(e) {
		this.clearSelection(), this._trimListener.dispose(), this._trimListener = e.activeBuffer.lines.onTrim((i) => this._handleTrim(i));
	}
	_convertViewportColToCharacterIndex(e, i) {
		let r = i;
		for (let n = 0; i >= n; n++) {
			let o = e.loadCell(n, this._workCell).getChars().length;
			this._workCell.getWidth() === 0 ? r-- : o > 1 && i !== n && (r += o - 1);
		}
		return r;
	}
	setSelection(e, i, r) {
		this._model.clearSelection(), this._removeMouseDownListeners(), this._model.selectionStart = [e, i], this._model.selectionStartLength = r, this.refresh(), this._fireEventIfSelectionChanged();
	}
	rightClickSelect(e) {
		this._isClickInSelection(e) || (this._selectWordAtCursor(e, !1) && this.refresh(!0), this._fireEventIfSelectionChanged());
	}
	_getWordAt(e, i, r = !0, n = !0) {
		if (e[0] >= this._bufferService.cols) return;
		let o = this._bufferService.buffer, l = o.lines.get(e[1]);
		if (!l) return;
		let a = o.translateBufferLineToString(e[1], !1), u = this._convertViewportColToCharacterIndex(l, e[0]), h = u, c = e[0] - u, d = 0, _ = 0, p = 0, m = 0;
		if (a.charAt(u) === " ") {
			for (; u > 0 && a.charAt(u - 1) === " ";) u--;
			for (; h < a.length && a.charAt(h + 1) === " ";) h++;
		} else {
			let R = e[0], O = e[0];
			l.getWidth(R) === 0 && (d++, R--), l.getWidth(O) === 2 && (_++, O++);
			let I = l.getString(O).length;
			for (I > 1 && (m += I - 1, h += I - 1); R > 0 && u > 0 && !this._isCharWordSeparator(l.loadCell(R - 1, this._workCell));) {
				l.loadCell(R - 1, this._workCell);
				let k = this._workCell.getChars().length;
				this._workCell.getWidth() === 0 ? (d++, R--) : k > 1 && (p += k - 1, u -= k - 1), u--, R--;
			}
			for (; O < l.length && h + 1 < a.length && !this._isCharWordSeparator(l.loadCell(O + 1, this._workCell));) {
				l.loadCell(O + 1, this._workCell);
				let k = this._workCell.getChars().length;
				this._workCell.getWidth() === 2 ? (_++, O++) : k > 1 && (m += k - 1, h += k - 1), h++, O++;
			}
		}
		h++;
		let f = u + c - d + p, A = Math.min(this._bufferService.cols, h - u + d + _ - p - m);
		if (!(!i && a.slice(u, h).trim() === "")) {
			if (r && f === 0 && l.getCodePoint(0) !== 32) {
				let R = o.lines.get(e[1] - 1);
				if (R && l.isWrapped && R.getCodePoint(this._bufferService.cols - 1) !== 32) {
					let O = this._getWordAt([this._bufferService.cols - 1, e[1] - 1], !1, !0, !1);
					if (O) {
						let I = this._bufferService.cols - O.start;
						f -= I, A += I;
					}
				}
			}
			if (n && f + A === this._bufferService.cols && l.getCodePoint(this._bufferService.cols - 1) !== 32) {
				let R = o.lines.get(e[1] + 1);
				if (R?.isWrapped && R.getCodePoint(0) !== 32) {
					let O = this._getWordAt([0, e[1] + 1], !1, !1, !0);
					O && (A += O.length);
				}
			}
			return {
				start: f,
				length: A
			};
		}
	}
	_selectWordAt(e, i) {
		let r = this._getWordAt(e, i);
		if (r) {
			for (; r.start < 0;) r.start += this._bufferService.cols, e[1]--;
			this._model.selectionStart = [r.start, e[1]], this._model.selectionStartLength = r.length;
		}
	}
	_selectToWordAt(e) {
		let i = this._getWordAt(e, !0);
		if (i) {
			let r = e[1];
			for (; i.start < 0;) i.start += this._bufferService.cols, r--;
			if (!this._model.areSelectionValuesReversed()) for (; i.start + i.length > this._bufferService.cols;) i.length -= this._bufferService.cols, r++;
			this._model.selectionEnd = [this._model.areSelectionValuesReversed() ? i.start : i.start + i.length, r];
		}
	}
	_isCharWordSeparator(e) {
		return e.getWidth() === 0 ? !1 : this._optionsService.rawOptions.wordSeparator.indexOf(e.getChars()) >= 0;
	}
	_selectLineAt(e) {
		let i = this._bufferService.buffer.getWrappedRangeForLine(e), r = {
			start: {
				x: 0,
				y: i.first
			},
			end: {
				x: this._bufferService.cols - 1,
				y: i.last
			}
		};
		this._model.selectionStart = [0, i.first], this._model.selectionEnd = void 0, this._model.selectionStartLength = ws(r, this._bufferService.cols);
	}
};
ei = M([
	S(3, F),
	S(4, ge),
	S(5, Dt),
	S(6, H),
	S(7, ce),
	S(8, ae)
], ei);
var Hi = class {
	constructor() {
		this._data = {};
	}
	set(t, e, i) {
		this._data[t] || (this._data[t] = {}), this._data[t][e] = i;
	}
	get(t, e) {
		return this._data[t] ? this._data[t][e] : void 0;
	}
	clear() {
		this._data = {};
	}
};
var Wi = class {
	constructor() {
		this._color = new Hi();
		this._css = new Hi();
	}
	setCss(t, e, i) {
		this._css.set(t, e, i);
	}
	getCss(t, e) {
		return this._css.get(t, e);
	}
	setColor(t, e, i) {
		this._color.set(t, e, i);
	}
	getColor(t, e) {
		return this._color.get(t, e);
	}
	clear() {
		this._color.clear(), this._css.clear();
	}
};
var re = Object.freeze((() => {
	let s = [
		z.toColor("#2e3436"),
		z.toColor("#cc0000"),
		z.toColor("#4e9a06"),
		z.toColor("#c4a000"),
		z.toColor("#3465a4"),
		z.toColor("#75507b"),
		z.toColor("#06989a"),
		z.toColor("#d3d7cf"),
		z.toColor("#555753"),
		z.toColor("#ef2929"),
		z.toColor("#8ae234"),
		z.toColor("#fce94f"),
		z.toColor("#729fcf"),
		z.toColor("#ad7fa8"),
		z.toColor("#34e2e2"),
		z.toColor("#eeeeec")
	], t = [
		0,
		95,
		135,
		175,
		215,
		255
	];
	for (let e = 0; e < 216; e++) {
		let i = t[e / 36 % 6 | 0], r = t[e / 6 % 6 | 0], n = t[e % 6];
		s.push({
			css: j.toCss(i, r, n),
			rgba: j.toRgba(i, r, n)
		});
	}
	for (let e = 0; e < 24; e++) {
		let i = 8 + e * 10;
		s.push({
			css: j.toCss(i, i, i),
			rgba: j.toRgba(i, i, i)
		});
	}
	return s;
})());
var St = z.toColor("#ffffff");
var Ki = z.toColor("#000000");
var tl = z.toColor("#ffffff");
var il = Ki;
var Ui = {
	css: "rgba(255, 255, 255, 0.3)",
	rgba: 4294967117
};
var Qa = St;
var ti = class extends D {
	constructor(e) {
		super();
		this._optionsService = e;
		this._contrastCache = new Wi();
		this._halfContrastCache = new Wi();
		this._onChangeColors = this._register(new v$1());
		this.onChangeColors = this._onChangeColors.event;
		this._colors = {
			foreground: St,
			background: Ki,
			cursor: tl,
			cursorAccent: il,
			selectionForeground: void 0,
			selectionBackgroundTransparent: Ui,
			selectionBackgroundOpaque: U.blend(Ki, Ui),
			selectionInactiveBackgroundTransparent: Ui,
			selectionInactiveBackgroundOpaque: U.blend(Ki, Ui),
			scrollbarSliderBackground: U.opacity(St, .2),
			scrollbarSliderHoverBackground: U.opacity(St, .4),
			scrollbarSliderActiveBackground: U.opacity(St, .5),
			overviewRulerBorder: St,
			ansi: re.slice(),
			contrastCache: this._contrastCache,
			halfContrastCache: this._halfContrastCache
		}, this._updateRestoreColors(), this._setTheme(this._optionsService.rawOptions.theme), this._register(this._optionsService.onSpecificOptionChange("minimumContrastRatio", () => this._contrastCache.clear())), this._register(this._optionsService.onSpecificOptionChange("theme", () => this._setTheme(this._optionsService.rawOptions.theme)));
	}
	get colors() {
		return this._colors;
	}
	_setTheme(e = {}) {
		let i = this._colors;
		if (i.foreground = K(e.foreground, St), i.background = K(e.background, Ki), i.cursor = U.blend(i.background, K(e.cursor, tl)), i.cursorAccent = U.blend(i.background, K(e.cursorAccent, il)), i.selectionBackgroundTransparent = K(e.selectionBackground, Ui), i.selectionBackgroundOpaque = U.blend(i.background, i.selectionBackgroundTransparent), i.selectionInactiveBackgroundTransparent = K(e.selectionInactiveBackground, i.selectionBackgroundTransparent), i.selectionInactiveBackgroundOpaque = U.blend(i.background, i.selectionInactiveBackgroundTransparent), i.selectionForeground = e.selectionForeground ? K(e.selectionForeground, ps) : void 0, i.selectionForeground === ps && (i.selectionForeground = void 0), U.isOpaque(i.selectionBackgroundTransparent) && (i.selectionBackgroundTransparent = U.opacity(i.selectionBackgroundTransparent, .3)), U.isOpaque(i.selectionInactiveBackgroundTransparent) && (i.selectionInactiveBackgroundTransparent = U.opacity(i.selectionInactiveBackgroundTransparent, .3)), i.scrollbarSliderBackground = K(e.scrollbarSliderBackground, U.opacity(i.foreground, .2)), i.scrollbarSliderHoverBackground = K(e.scrollbarSliderHoverBackground, U.opacity(i.foreground, .4)), i.scrollbarSliderActiveBackground = K(e.scrollbarSliderActiveBackground, U.opacity(i.foreground, .5)), i.overviewRulerBorder = K(e.overviewRulerBorder, Qa), i.ansi = re.slice(), i.ansi[0] = K(e.black, re[0]), i.ansi[1] = K(e.red, re[1]), i.ansi[2] = K(e.green, re[2]), i.ansi[3] = K(e.yellow, re[3]), i.ansi[4] = K(e.blue, re[4]), i.ansi[5] = K(e.magenta, re[5]), i.ansi[6] = K(e.cyan, re[6]), i.ansi[7] = K(e.white, re[7]), i.ansi[8] = K(e.brightBlack, re[8]), i.ansi[9] = K(e.brightRed, re[9]), i.ansi[10] = K(e.brightGreen, re[10]), i.ansi[11] = K(e.brightYellow, re[11]), i.ansi[12] = K(e.brightBlue, re[12]), i.ansi[13] = K(e.brightMagenta, re[13]), i.ansi[14] = K(e.brightCyan, re[14]), i.ansi[15] = K(e.brightWhite, re[15]), e.extendedAnsi) {
			let r = Math.min(i.ansi.length - 16, e.extendedAnsi.length);
			for (let n = 0; n < r; n++) i.ansi[n + 16] = K(e.extendedAnsi[n], re[n + 16]);
		}
		this._contrastCache.clear(), this._halfContrastCache.clear(), this._updateRestoreColors(), this._onChangeColors.fire(this.colors);
	}
	restoreColor(e) {
		this._restoreColor(e), this._onChangeColors.fire(this.colors);
	}
	_restoreColor(e) {
		if (e === void 0) {
			for (let i = 0; i < this._restoreColors.ansi.length; ++i) this._colors.ansi[i] = this._restoreColors.ansi[i];
			return;
		}
		switch (e) {
			case 256:
				this._colors.foreground = this._restoreColors.foreground;
				break;
			case 257:
				this._colors.background = this._restoreColors.background;
				break;
			case 258:
				this._colors.cursor = this._restoreColors.cursor;
				break;
			default: this._colors.ansi[e] = this._restoreColors.ansi[e];
		}
	}
	modifyColors(e) {
		e(this._colors), this._onChangeColors.fire(this.colors);
	}
	_updateRestoreColors() {
		this._restoreColors = {
			foreground: this._colors.foreground,
			background: this._colors.background,
			cursor: this._colors.cursor,
			ansi: this._colors.ansi.slice()
		};
	}
};
ti = M([S(0, H)], ti);
function K(s, t) {
	if (s !== void 0) try {
		return z.toColor(s);
	} catch {}
	return t;
}
var Rs = class {
	constructor(...t) {
		this._entries = /* @__PURE__ */ new Map();
		for (let [e, i] of t) this.set(e, i);
	}
	set(t, e) {
		let i = this._entries.get(t);
		return this._entries.set(t, e), i;
	}
	forEach(t) {
		for (let [e, i] of this._entries.entries()) t(e, i);
	}
	has(t) {
		return this._entries.has(t);
	}
	get(t) {
		return this._entries.get(t);
	}
};
var ln = class {
	constructor() {
		this._services = new Rs();
		this._services.set(xt, this);
	}
	setService(t, e) {
		this._services.set(t, e);
	}
	getService(t) {
		return this._services.get(t);
	}
	createInstance(t, ...e) {
		let i = Xs(t).sort((o, l) => o.index - l.index), r = [];
		for (let o of i) {
			let l = this._services.get(o.id);
			if (!l) throw new Error(`[createInstance] ${t.name} depends on UNKNOWN service ${o.id._id}.`);
			r.push(l);
		}
		let n = i.length > 0 ? i[0].index : e.length;
		if (e.length !== n) throw new Error(`[createInstance] First service dependency of ${t.name} at position ${n + 1} conflicts with ${e.length} static arguments`);
		return new t(...e, ...r);
	}
};
var ec = {
	trace: 0,
	debug: 1,
	info: 2,
	warn: 3,
	error: 4,
	off: 5
};
var tc = "xterm.js: ";
var ii = class extends D {
	constructor(e) {
		super();
		this._optionsService = e;
		this._logLevel = 5;
		this._updateLogLevel(), this._register(this._optionsService.onSpecificOptionChange("logLevel", () => this._updateLogLevel())), ic = this;
	}
	get logLevel() {
		return this._logLevel;
	}
	_updateLogLevel() {
		this._logLevel = ec[this._optionsService.rawOptions.logLevel];
	}
	_evalLazyOptionalParams(e) {
		for (let i = 0; i < e.length; i++) typeof e[i] == "function" && (e[i] = e[i]());
	}
	_log(e, i, r) {
		this._evalLazyOptionalParams(r), e.call(console, (this._optionsService.options.logger ? "" : tc) + i, ...r);
	}
	trace(e, ...i) {
		this._logLevel <= 0 && this._log(this._optionsService.options.logger?.trace.bind(this._optionsService.options.logger) ?? console.log, e, i);
	}
	debug(e, ...i) {
		this._logLevel <= 1 && this._log(this._optionsService.options.logger?.debug.bind(this._optionsService.options.logger) ?? console.log, e, i);
	}
	info(e, ...i) {
		this._logLevel <= 2 && this._log(this._optionsService.options.logger?.info.bind(this._optionsService.options.logger) ?? console.info, e, i);
	}
	warn(e, ...i) {
		this._logLevel <= 3 && this._log(this._optionsService.options.logger?.warn.bind(this._optionsService.options.logger) ?? console.warn, e, i);
	}
	error(e, ...i) {
		this._logLevel <= 4 && this._log(this._optionsService.options.logger?.error.bind(this._optionsService.options.logger) ?? console.error, e, i);
	}
};
ii = M([S(0, H)], ii);
var ic;
var zi = class extends D {
	constructor(e) {
		super();
		this._maxLength = e;
		this.onDeleteEmitter = this._register(new v$1());
		this.onDelete = this.onDeleteEmitter.event;
		this.onInsertEmitter = this._register(new v$1());
		this.onInsert = this.onInsertEmitter.event;
		this.onTrimEmitter = this._register(new v$1());
		this.onTrim = this.onTrimEmitter.event;
		this._array = new Array(this._maxLength), this._startIndex = 0, this._length = 0;
	}
	get maxLength() {
		return this._maxLength;
	}
	set maxLength(e) {
		if (this._maxLength === e) return;
		let i = new Array(e);
		for (let r = 0; r < Math.min(e, this.length); r++) i[r] = this._array[this._getCyclicIndex(r)];
		this._array = i, this._maxLength = e, this._startIndex = 0;
	}
	get length() {
		return this._length;
	}
	set length(e) {
		if (e > this._length) for (let i = this._length; i < e; i++) this._array[i] = void 0;
		this._length = e;
	}
	get(e) {
		return this._array[this._getCyclicIndex(e)];
	}
	set(e, i) {
		this._array[this._getCyclicIndex(e)] = i;
	}
	push(e) {
		this._array[this._getCyclicIndex(this._length)] = e, this._length === this._maxLength ? (this._startIndex = ++this._startIndex % this._maxLength, this.onTrimEmitter.fire(1)) : this._length++;
	}
	recycle() {
		if (this._length !== this._maxLength) throw new Error("Can only recycle when the buffer is full");
		return this._startIndex = ++this._startIndex % this._maxLength, this.onTrimEmitter.fire(1), this._array[this._getCyclicIndex(this._length - 1)];
	}
	get isFull() {
		return this._length === this._maxLength;
	}
	pop() {
		return this._array[this._getCyclicIndex(this._length-- - 1)];
	}
	splice(e, i, ...r) {
		if (i) {
			for (let n = e; n < this._length - i; n++) this._array[this._getCyclicIndex(n)] = this._array[this._getCyclicIndex(n + i)];
			this._length -= i, this.onDeleteEmitter.fire({
				index: e,
				amount: i
			});
		}
		for (let n = this._length - 1; n >= e; n--) this._array[this._getCyclicIndex(n + r.length)] = this._array[this._getCyclicIndex(n)];
		for (let n = 0; n < r.length; n++) this._array[this._getCyclicIndex(e + n)] = r[n];
		if (r.length && this.onInsertEmitter.fire({
			index: e,
			amount: r.length
		}), this._length + r.length > this._maxLength) {
			let n = this._length + r.length - this._maxLength;
			this._startIndex += n, this._length = this._maxLength, this.onTrimEmitter.fire(n);
		} else this._length += r.length;
	}
	trimStart(e) {
		e > this._length && (e = this._length), this._startIndex += e, this._length -= e, this.onTrimEmitter.fire(e);
	}
	shiftElements(e, i, r) {
		if (!(i <= 0)) {
			if (e < 0 || e >= this._length) throw new Error("start argument out of range");
			if (e + r < 0) throw new Error("Cannot shift elements in list beyond index 0");
			if (r > 0) {
				for (let o = i - 1; o >= 0; o--) this.set(e + o + r, this.get(e + o));
				let n = e + i + r - this._length;
				if (n > 0) for (this._length += n; this._length > this._maxLength;) this._length--, this._startIndex++, this.onTrimEmitter.fire(1);
			} else for (let n = 0; n < i; n++) this.set(e + n + r, this.get(e + n));
		}
	}
	_getCyclicIndex(e) {
		return (this._startIndex + e) % this._maxLength;
	}
};
var B = 3;
var X = Object.freeze(new De());
var an = 0;
var Ls = 2;
var Ze = class s {
	constructor(t, e, i = !1) {
		this.isWrapped = i;
		this._combined = {};
		this._extendedAttrs = {};
		this._data = new Uint32Array(t * B);
		let r = e || q.fromCharData([
			0,
			ir,
			1,
			0
		]);
		for (let n = 0; n < t; ++n) this.setCell(n, r);
		this.length = t;
	}
	get(t) {
		let e = this._data[t * B + 0], i = e & 2097151;
		return [
			this._data[t * B + 1],
			e & 2097152 ? this._combined[t] : i ? Ce(i) : "",
			e >> 22,
			e & 2097152 ? this._combined[t].charCodeAt(this._combined[t].length - 1) : i
		];
	}
	set(t, e) {
		this._data[t * B + 1] = e[0], e[1].length > 1 ? (this._combined[t] = e[1], this._data[t * B + 0] = t | 2097152 | e[2] << 22) : this._data[t * B + 0] = e[1].charCodeAt(0) | e[2] << 22;
	}
	getWidth(t) {
		return this._data[t * B + 0] >> 22;
	}
	hasWidth(t) {
		return this._data[t * B + 0] & 12582912;
	}
	getFg(t) {
		return this._data[t * B + 1];
	}
	getBg(t) {
		return this._data[t * B + 2];
	}
	hasContent(t) {
		return this._data[t * B + 0] & 4194303;
	}
	getCodePoint(t) {
		let e = this._data[t * B + 0];
		return e & 2097152 ? this._combined[t].charCodeAt(this._combined[t].length - 1) : e & 2097151;
	}
	isCombined(t) {
		return this._data[t * B + 0] & 2097152;
	}
	getString(t) {
		let e = this._data[t * B + 0];
		return e & 2097152 ? this._combined[t] : e & 2097151 ? Ce(e & 2097151) : "";
	}
	isProtected(t) {
		return this._data[t * B + 2] & 536870912;
	}
	loadCell(t, e) {
		return an = t * B, e.content = this._data[an + 0], e.fg = this._data[an + 1], e.bg = this._data[an + 2], e.content & 2097152 && (e.combinedData = this._combined[t]), e.bg & 268435456 && (e.extended = this._extendedAttrs[t]), e;
	}
	setCell(t, e) {
		e.content & 2097152 && (this._combined[t] = e.combinedData), e.bg & 268435456 && (this._extendedAttrs[t] = e.extended), this._data[t * B + 0] = e.content, this._data[t * B + 1] = e.fg, this._data[t * B + 2] = e.bg;
	}
	setCellFromCodepoint(t, e, i, r) {
		r.bg & 268435456 && (this._extendedAttrs[t] = r.extended), this._data[t * B + 0] = e | i << 22, this._data[t * B + 1] = r.fg, this._data[t * B + 2] = r.bg;
	}
	addCodepointToCell(t, e, i) {
		let r = this._data[t * B + 0];
		r & 2097152 ? this._combined[t] += Ce(e) : r & 2097151 ? (this._combined[t] = Ce(r & 2097151) + Ce(e), r &= -2097152, r |= 2097152) : r = e | 1 << 22, i && (r &= -12582913, r |= i << 22), this._data[t * B + 0] = r;
	}
	insertCells(t, e, i) {
		if (t %= this.length, t && this.getWidth(t - 1) === 2 && this.setCellFromCodepoint(t - 1, 0, 1, i), e < this.length - t) {
			let r = new q();
			for (let n = this.length - t - e - 1; n >= 0; --n) this.setCell(t + e + n, this.loadCell(t + n, r));
			for (let n = 0; n < e; ++n) this.setCell(t + n, i);
		} else for (let r = t; r < this.length; ++r) this.setCell(r, i);
		this.getWidth(this.length - 1) === 2 && this.setCellFromCodepoint(this.length - 1, 0, 1, i);
	}
	deleteCells(t, e, i) {
		if (t %= this.length, e < this.length - t) {
			let r = new q();
			for (let n = 0; n < this.length - t - e; ++n) this.setCell(t + n, this.loadCell(t + e + n, r));
			for (let n = this.length - e; n < this.length; ++n) this.setCell(n, i);
		} else for (let r = t; r < this.length; ++r) this.setCell(r, i);
		t && this.getWidth(t - 1) === 2 && this.setCellFromCodepoint(t - 1, 0, 1, i), this.getWidth(t) === 0 && !this.hasContent(t) && this.setCellFromCodepoint(t, 0, 1, i);
	}
	replaceCells(t, e, i, r = !1) {
		if (r) {
			for (t && this.getWidth(t - 1) === 2 && !this.isProtected(t - 1) && this.setCellFromCodepoint(t - 1, 0, 1, i), e < this.length && this.getWidth(e - 1) === 2 && !this.isProtected(e) && this.setCellFromCodepoint(e, 0, 1, i); t < e && t < this.length;) this.isProtected(t) || this.setCell(t, i), t++;
			return;
		}
		for (t && this.getWidth(t - 1) === 2 && this.setCellFromCodepoint(t - 1, 0, 1, i), e < this.length && this.getWidth(e - 1) === 2 && this.setCellFromCodepoint(e, 0, 1, i); t < e && t < this.length;) this.setCell(t++, i);
	}
	resize(t, e) {
		if (t === this.length) return this._data.length * 4 * Ls < this._data.buffer.byteLength;
		let i = t * B;
		if (t > this.length) {
			if (this._data.buffer.byteLength >= i * 4) this._data = new Uint32Array(this._data.buffer, 0, i);
			else {
				let r = new Uint32Array(i);
				r.set(this._data), this._data = r;
			}
			for (let r = this.length; r < t; ++r) this.setCell(r, e);
		} else {
			this._data = this._data.subarray(0, i);
			let r = Object.keys(this._combined);
			for (let o = 0; o < r.length; o++) {
				let l = parseInt(r[o], 10);
				l >= t && delete this._combined[l];
			}
			let n = Object.keys(this._extendedAttrs);
			for (let o = 0; o < n.length; o++) {
				let l = parseInt(n[o], 10);
				l >= t && delete this._extendedAttrs[l];
			}
		}
		return this.length = t, i * 4 * Ls < this._data.buffer.byteLength;
	}
	cleanupMemory() {
		if (this._data.length * 4 * Ls < this._data.buffer.byteLength) {
			let t = new Uint32Array(this._data.length);
			return t.set(this._data), this._data = t, 1;
		}
		return 0;
	}
	fill(t, e = !1) {
		if (e) {
			for (let i = 0; i < this.length; ++i) this.isProtected(i) || this.setCell(i, t);
			return;
		}
		this._combined = {}, this._extendedAttrs = {};
		for (let i = 0; i < this.length; ++i) this.setCell(i, t);
	}
	copyFrom(t) {
		this.length !== t.length ? this._data = new Uint32Array(t._data) : this._data.set(t._data), this.length = t.length, this._combined = {};
		for (let e in t._combined) this._combined[e] = t._combined[e];
		this._extendedAttrs = {};
		for (let e in t._extendedAttrs) this._extendedAttrs[e] = t._extendedAttrs[e];
		this.isWrapped = t.isWrapped;
	}
	clone() {
		let t = new s(0);
		t._data = new Uint32Array(this._data), t.length = this.length;
		for (let e in this._combined) t._combined[e] = this._combined[e];
		for (let e in this._extendedAttrs) t._extendedAttrs[e] = this._extendedAttrs[e];
		return t.isWrapped = this.isWrapped, t;
	}
	getTrimmedLength() {
		for (let t = this.length - 1; t >= 0; --t) if (this._data[t * B + 0] & 4194303) return t + (this._data[t * B + 0] >> 22);
		return 0;
	}
	getNoBgTrimmedLength() {
		for (let t = this.length - 1; t >= 0; --t) if (this._data[t * B + 0] & 4194303 || this._data[t * B + 2] & 50331648) return t + (this._data[t * B + 0] >> 22);
		return 0;
	}
	copyCellsFrom(t, e, i, r, n) {
		let o = t._data;
		if (n) for (let a = r - 1; a >= 0; a--) {
			for (let u = 0; u < B; u++) this._data[(i + a) * B + u] = o[(e + a) * B + u];
			o[(e + a) * B + 2] & 268435456 && (this._extendedAttrs[i + a] = t._extendedAttrs[e + a]);
		}
		else for (let a = 0; a < r; a++) {
			for (let u = 0; u < B; u++) this._data[(i + a) * B + u] = o[(e + a) * B + u];
			o[(e + a) * B + 2] & 268435456 && (this._extendedAttrs[i + a] = t._extendedAttrs[e + a]);
		}
		let l = Object.keys(t._combined);
		for (let a = 0; a < l.length; a++) {
			let u = parseInt(l[a], 10);
			u >= e && (this._combined[u - e + i] = t._combined[u]);
		}
	}
	translateToString(t, e, i, r) {
		e = e ?? 0, i = i ?? this.length, t && (i = Math.min(i, this.getTrimmedLength())), r && (r.length = 0);
		let n = "";
		for (; e < i;) {
			let o = this._data[e * B + 0], l = o & 2097151, a = o & 2097152 ? this._combined[e] : l ? Ce(l) : we;
			if (n += a, r) for (let u = 0; u < a.length; ++u) r.push(e);
			e += o >> 22 || 1;
		}
		return r && r.push(e), n;
	}
};
function sl(s, t, e, i, r, n) {
	let o = [];
	for (let l = 0; l < s.length - 1; l++) {
		let a = l, u = s.get(++a);
		if (!u.isWrapped) continue;
		let h = [s.get(l)];
		for (; a < s.length && u.isWrapped;) h.push(u), u = s.get(++a);
		if (!n && i >= l && i < a) {
			l += h.length - 1;
			continue;
		}
		let c = 0, d = ri(h, c, t), _ = 1, p = 0;
		for (; _ < h.length;) {
			let f = ri(h, _, t), A = f - p, R = e - d, O = Math.min(A, R);
			h[c].copyCellsFrom(h[_], p, d, O, !1), d += O, d === e && (c++, d = 0), p += O, p === f && (_++, p = 0), d === 0 && c !== 0 && h[c - 1].getWidth(e - 1) === 2 && (h[c].copyCellsFrom(h[c - 1], e - 1, d++, 1, !1), h[c - 1].setCell(e - 1, r));
		}
		h[c].replaceCells(d, e, r);
		let m = 0;
		for (let f = h.length - 1; f > 0 && (f > c || h[f].getTrimmedLength() === 0); f--) m++;
		m > 0 && (o.push(l + h.length - m), o.push(m)), l += h.length - 1;
	}
	return o;
}
function ol(s, t) {
	let e = [], i = 0, r = t[i], n = 0;
	for (let o = 0; o < s.length; o++) if (r === o) {
		let l = t[++i];
		s.onDeleteEmitter.fire({
			index: o - n,
			amount: l
		}), o += l - 1, n += l, r = t[++i];
	} else e.push(o);
	return {
		layout: e,
		countRemoved: n
	};
}
function ll(s, t) {
	let e = [];
	for (let i = 0; i < t.length; i++) e.push(s.get(t[i]));
	for (let i = 0; i < e.length; i++) s.set(i, e[i]);
	s.length = t.length;
}
function al(s, t, e) {
	let i = [], r = s.map((a, u) => ri(s, u, t)).reduce((a, u) => a + u), n = 0, o = 0, l = 0;
	for (; l < r;) {
		if (r - l < e) {
			i.push(r - l);
			break;
		}
		n += e;
		let a = ri(s, o, t);
		n > a && (n -= a, o++);
		let u = s[o].getWidth(n - 1) === 2;
		u && n--;
		let h = u ? e - 1 : e;
		i.push(h), l += h;
	}
	return i;
}
function ri(s, t, e) {
	if (t === s.length - 1) return s[t].getTrimmedLength();
	let i = !s[t].hasContent(e - 1) && s[t].getWidth(e - 1) === 1, r = s[t + 1].getWidth(0) === 2;
	return i && r ? e - 1 : e;
}
var un = class un {
	constructor(t) {
		this.line = t;
		this.isDisposed = !1;
		this._disposables = [];
		this._id = un._nextId++;
		this._onDispose = this.register(new v$1());
		this.onDispose = this._onDispose.event;
	}
	get id() {
		return this._id;
	}
	dispose() {
		this.isDisposed || (this.isDisposed = !0, this.line = -1, this._onDispose.fire(), Ne(this._disposables), this._disposables.length = 0);
	}
	register(t) {
		return this._disposables.push(t), t;
	}
};
un._nextId = 1;
var cn = un;
var ne = {};
var Je = ne.B;
ne[0] = {
	"`": "◆",
	a: "▒",
	b: "␉",
	c: "␌",
	d: "␍",
	e: "␊",
	f: "°",
	g: "±",
	h: "␤",
	i: "␋",
	j: "┘",
	k: "┐",
	l: "┌",
	m: "└",
	n: "┼",
	o: "⎺",
	p: "⎻",
	q: "─",
	r: "⎼",
	s: "⎽",
	t: "├",
	u: "┤",
	v: "┴",
	w: "┬",
	x: "│",
	y: "≤",
	z: "≥",
	"{": "π",
	"|": "≠",
	"}": "£",
	"~": "·"
};
ne.A = { "#": "£" };
ne.B = void 0;
ne[4] = {
	"#": "£",
	"@": "¾",
	"[": "ij",
	"\\": "½",
	"]": "|",
	"{": "¨",
	"|": "f",
	"}": "¼",
	"~": "´"
};
ne.C = ne[5] = {
	"[": "Ä",
	"\\": "Ö",
	"]": "Å",
	"^": "Ü",
	"`": "é",
	"{": "ä",
	"|": "ö",
	"}": "å",
	"~": "ü"
};
ne.R = {
	"#": "£",
	"@": "à",
	"[": "°",
	"\\": "ç",
	"]": "§",
	"{": "é",
	"|": "ù",
	"}": "è",
	"~": "¨"
};
ne.Q = {
	"@": "à",
	"[": "â",
	"\\": "ç",
	"]": "ê",
	"^": "î",
	"`": "ô",
	"{": "é",
	"|": "ù",
	"}": "è",
	"~": "û"
};
ne.K = {
	"@": "§",
	"[": "Ä",
	"\\": "Ö",
	"]": "Ü",
	"{": "ä",
	"|": "ö",
	"}": "ü",
	"~": "ß"
};
ne.Y = {
	"#": "£",
	"@": "§",
	"[": "°",
	"\\": "ç",
	"]": "é",
	"`": "ù",
	"{": "à",
	"|": "ò",
	"}": "è",
	"~": "ì"
};
ne.E = ne[6] = {
	"@": "Ä",
	"[": "Æ",
	"\\": "Ø",
	"]": "Å",
	"^": "Ü",
	"`": "ä",
	"{": "æ",
	"|": "ø",
	"}": "å",
	"~": "ü"
};
ne.Z = {
	"#": "£",
	"@": "§",
	"[": "¡",
	"\\": "Ñ",
	"]": "¿",
	"{": "°",
	"|": "ñ",
	"}": "ç"
};
ne.H = ne[7] = {
	"@": "É",
	"[": "Ä",
	"\\": "Ö",
	"]": "Å",
	"^": "Ü",
	"`": "é",
	"{": "ä",
	"|": "ö",
	"}": "å",
	"~": "ü"
};
ne["="] = {
	"#": "ù",
	"@": "à",
	"[": "é",
	"\\": "ç",
	"]": "ê",
	"^": "î",
	_: "è",
	"`": "ô",
	"{": "ä",
	"|": "ö",
	"}": "ü",
	"~": "û"
};
var cl = 4294967295;
var $i = class {
	constructor(t, e, i) {
		this._hasScrollback = t;
		this._optionsService = e;
		this._bufferService = i;
		this.ydisp = 0;
		this.ybase = 0;
		this.y = 0;
		this.x = 0;
		this.tabs = {};
		this.savedY = 0;
		this.savedX = 0;
		this.savedCurAttrData = X.clone();
		this.savedCharset = Je;
		this.markers = [];
		this._nullCell = q.fromCharData([
			0,
			ir,
			1,
			0
		]);
		this._whitespaceCell = q.fromCharData([
			0,
			we,
			1,
			32
		]);
		this._isClearing = !1;
		this._memoryCleanupQueue = new Jt();
		this._memoryCleanupPosition = 0;
		this._cols = this._bufferService.cols, this._rows = this._bufferService.rows, this.lines = new zi(this._getCorrectBufferLength(this._rows)), this.scrollTop = 0, this.scrollBottom = this._rows - 1, this.setupTabStops();
	}
	getNullCell(t) {
		return t ? (this._nullCell.fg = t.fg, this._nullCell.bg = t.bg, this._nullCell.extended = t.extended) : (this._nullCell.fg = 0, this._nullCell.bg = 0, this._nullCell.extended = new rt()), this._nullCell;
	}
	getWhitespaceCell(t) {
		return t ? (this._whitespaceCell.fg = t.fg, this._whitespaceCell.bg = t.bg, this._whitespaceCell.extended = t.extended) : (this._whitespaceCell.fg = 0, this._whitespaceCell.bg = 0, this._whitespaceCell.extended = new rt()), this._whitespaceCell;
	}
	getBlankLine(t, e) {
		return new Ze(this._bufferService.cols, this.getNullCell(t), e);
	}
	get hasScrollback() {
		return this._hasScrollback && this.lines.maxLength > this._rows;
	}
	get isCursorInViewport() {
		let e = this.ybase + this.y - this.ydisp;
		return e >= 0 && e < this._rows;
	}
	_getCorrectBufferLength(t) {
		if (!this._hasScrollback) return t;
		let e = t + this._optionsService.rawOptions.scrollback;
		return e > cl ? cl : e;
	}
	fillViewportRows(t) {
		if (this.lines.length === 0) {
			t === void 0 && (t = X);
			let e = this._rows;
			for (; e--;) this.lines.push(this.getBlankLine(t));
		}
	}
	clear() {
		this.ydisp = 0, this.ybase = 0, this.y = 0, this.x = 0, this.lines = new zi(this._getCorrectBufferLength(this._rows)), this.scrollTop = 0, this.scrollBottom = this._rows - 1, this.setupTabStops();
	}
	resize(t, e) {
		let i = this.getNullCell(X), r = 0, n = this._getCorrectBufferLength(e);
		if (n > this.lines.maxLength && (this.lines.maxLength = n), this.lines.length > 0) {
			if (this._cols < t) for (let l = 0; l < this.lines.length; l++) r += +this.lines.get(l).resize(t, i);
			let o = 0;
			if (this._rows < e) for (let l = this._rows; l < e; l++) this.lines.length < e + this.ybase && (this._optionsService.rawOptions.windowsMode || this._optionsService.rawOptions.windowsPty.backend !== void 0 || this._optionsService.rawOptions.windowsPty.buildNumber !== void 0 ? this.lines.push(new Ze(t, i)) : this.ybase > 0 && this.lines.length <= this.ybase + this.y + o + 1 ? (this.ybase--, o++, this.ydisp > 0 && this.ydisp--) : this.lines.push(new Ze(t, i)));
			else for (let l = this._rows; l > e; l--) this.lines.length > e + this.ybase && (this.lines.length > this.ybase + this.y + 1 ? this.lines.pop() : (this.ybase++, this.ydisp++));
			if (n < this.lines.maxLength) {
				let l = this.lines.length - n;
				l > 0 && (this.lines.trimStart(l), this.ybase = Math.max(this.ybase - l, 0), this.ydisp = Math.max(this.ydisp - l, 0), this.savedY = Math.max(this.savedY - l, 0)), this.lines.maxLength = n;
			}
			this.x = Math.min(this.x, t - 1), this.y = Math.min(this.y, e - 1), o && (this.y += o), this.savedX = Math.min(this.savedX, t - 1), this.scrollTop = 0;
		}
		if (this.scrollBottom = e - 1, this._isReflowEnabled && (this._reflow(t, e), this._cols > t)) for (let o = 0; o < this.lines.length; o++) r += +this.lines.get(o).resize(t, i);
		this._cols = t, this._rows = e, this._memoryCleanupQueue.clear(), r > .1 * this.lines.length && (this._memoryCleanupPosition = 0, this._memoryCleanupQueue.enqueue(() => this._batchedMemoryCleanup()));
	}
	_batchedMemoryCleanup() {
		let t = !0;
		this._memoryCleanupPosition >= this.lines.length && (this._memoryCleanupPosition = 0, t = !1);
		let e = 0;
		for (; this._memoryCleanupPosition < this.lines.length;) if (e += this.lines.get(this._memoryCleanupPosition++).cleanupMemory(), e > 100) return !0;
		return t;
	}
	get _isReflowEnabled() {
		let t = this._optionsService.rawOptions.windowsPty;
		return t && t.buildNumber ? this._hasScrollback && t.backend === "conpty" && t.buildNumber >= 21376 : this._hasScrollback && !this._optionsService.rawOptions.windowsMode;
	}
	_reflow(t, e) {
		this._cols !== t && (t > this._cols ? this._reflowLarger(t, e) : this._reflowSmaller(t, e));
	}
	_reflowLarger(t, e) {
		let i = this._optionsService.rawOptions.reflowCursorLine, r = sl(this.lines, this._cols, t, this.ybase + this.y, this.getNullCell(X), i);
		if (r.length > 0) {
			let n = ol(this.lines, r);
			ll(this.lines, n.layout), this._reflowLargerAdjustViewport(t, e, n.countRemoved);
		}
	}
	_reflowLargerAdjustViewport(t, e, i) {
		let r = this.getNullCell(X), n = i;
		for (; n-- > 0;) this.ybase === 0 ? (this.y > 0 && this.y--, this.lines.length < e && this.lines.push(new Ze(t, r))) : (this.ydisp === this.ybase && this.ydisp--, this.ybase--);
		this.savedY = Math.max(this.savedY - i, 0);
	}
	_reflowSmaller(t, e) {
		let i = this._optionsService.rawOptions.reflowCursorLine, r = this.getNullCell(X), n = [], o = 0;
		for (let l = this.lines.length - 1; l >= 0; l--) {
			let a = this.lines.get(l);
			if (!a || !a.isWrapped && a.getTrimmedLength() <= t) continue;
			let u = [a];
			for (; a.isWrapped && l > 0;) a = this.lines.get(--l), u.unshift(a);
			if (!i) {
				let I = this.ybase + this.y;
				if (I >= l && I < l + u.length) continue;
			}
			let h = u[u.length - 1].getTrimmedLength(), c = al(u, this._cols, t), d = c.length - u.length, _;
			this.ybase === 0 && this.y !== this.lines.length - 1 ? _ = Math.max(0, this.y - this.lines.maxLength + d) : _ = Math.max(0, this.lines.length - this.lines.maxLength + d);
			let p = [];
			for (let I = 0; I < d; I++) {
				let k = this.getBlankLine(X, !0);
				p.push(k);
			}
			p.length > 0 && (n.push({
				start: l + u.length + o,
				newLines: p
			}), o += p.length), u.push(...p);
			let m = c.length - 1, f = c[m];
			f === 0 && (m--, f = c[m]);
			let A = u.length - d - 1, R = h;
			for (; A >= 0;) {
				let I = Math.min(R, f);
				if (u[m] === void 0) break;
				if (u[m].copyCellsFrom(u[A], R - I, f - I, I, !0), f -= I, f === 0 && (m--, f = c[m]), R -= I, R === 0) {
					A--;
					R = ri(u, Math.max(A, 0), this._cols);
				}
			}
			for (let I = 0; I < u.length; I++) c[I] < t && u[I].setCell(c[I], r);
			let O = d - _;
			for (; O-- > 0;) this.ybase === 0 ? this.y < e - 1 ? (this.y++, this.lines.pop()) : (this.ybase++, this.ydisp++) : this.ybase < Math.min(this.lines.maxLength, this.lines.length + o) - e && (this.ybase === this.ydisp && this.ydisp++, this.ybase++);
			this.savedY = Math.min(this.savedY + d, this.ybase + e - 1);
		}
		if (n.length > 0) {
			let l = [], a = [];
			for (let f = 0; f < this.lines.length; f++) a.push(this.lines.get(f));
			let u = this.lines.length, h = u - 1, c = 0, d = n[c];
			this.lines.length = Math.min(this.lines.maxLength, this.lines.length + o);
			let _ = 0;
			for (let f = Math.min(this.lines.maxLength - 1, u + o - 1); f >= 0; f--) if (d && d.start > h + _) {
				for (let A = d.newLines.length - 1; A >= 0; A--) this.lines.set(f--, d.newLines[A]);
				f++, l.push({
					index: h + 1,
					amount: d.newLines.length
				}), _ += d.newLines.length, d = n[++c];
			} else this.lines.set(f, a[h--]);
			let p = 0;
			for (let f = l.length - 1; f >= 0; f--) l[f].index += p, this.lines.onInsertEmitter.fire(l[f]), p += l[f].amount;
			let m = Math.max(0, u + o - this.lines.maxLength);
			m > 0 && this.lines.onTrimEmitter.fire(m);
		}
	}
	translateBufferLineToString(t, e, i = 0, r) {
		let n = this.lines.get(t);
		return n ? n.translateToString(e, i, r) : "";
	}
	getWrappedRangeForLine(t) {
		let e = t, i = t;
		for (; e > 0 && this.lines.get(e).isWrapped;) e--;
		for (; i + 1 < this.lines.length && this.lines.get(i + 1).isWrapped;) i++;
		return {
			first: e,
			last: i
		};
	}
	setupTabStops(t) {
		for (t != null ? this.tabs[t] || (t = this.prevStop(t)) : (this.tabs = {}, t = 0); t < this._cols; t += this._optionsService.rawOptions.tabStopWidth) this.tabs[t] = !0;
	}
	prevStop(t) {
		for (t ??= this.x; !this.tabs[--t] && t > 0;);
		return t >= this._cols ? this._cols - 1 : t < 0 ? 0 : t;
	}
	nextStop(t) {
		for (t ??= this.x; !this.tabs[++t] && t < this._cols;);
		return t >= this._cols ? this._cols - 1 : t < 0 ? 0 : t;
	}
	clearMarkers(t) {
		this._isClearing = !0;
		for (let e = 0; e < this.markers.length; e++) this.markers[e].line === t && (this.markers[e].dispose(), this.markers.splice(e--, 1));
		this._isClearing = !1;
	}
	clearAllMarkers() {
		this._isClearing = !0;
		for (let t = 0; t < this.markers.length; t++) this.markers[t].dispose();
		this.markers.length = 0, this._isClearing = !1;
	}
	addMarker(t) {
		let e = new cn(t);
		return this.markers.push(e), e.register(this.lines.onTrim((i) => {
			e.line -= i, e.line < 0 && e.dispose();
		})), e.register(this.lines.onInsert((i) => {
			e.line >= i.index && (e.line += i.amount);
		})), e.register(this.lines.onDelete((i) => {
			e.line >= i.index && e.line < i.index + i.amount && e.dispose(), e.line > i.index && (e.line -= i.amount);
		})), e.register(e.onDispose(() => this._removeMarker(e))), e;
	}
	_removeMarker(t) {
		this._isClearing || this.markers.splice(this.markers.indexOf(t), 1);
	}
};
var hn = class extends D {
	constructor(e, i) {
		super();
		this._optionsService = e;
		this._bufferService = i;
		this._onBufferActivate = this._register(new v$1());
		this.onBufferActivate = this._onBufferActivate.event;
		this.reset(), this._register(this._optionsService.onSpecificOptionChange("scrollback", () => this.resize(this._bufferService.cols, this._bufferService.rows))), this._register(this._optionsService.onSpecificOptionChange("tabStopWidth", () => this.setupTabStops()));
	}
	reset() {
		this._normal = new $i(!0, this._optionsService, this._bufferService), this._normal.fillViewportRows(), this._alt = new $i(!1, this._optionsService, this._bufferService), this._activeBuffer = this._normal, this._onBufferActivate.fire({
			activeBuffer: this._normal,
			inactiveBuffer: this._alt
		}), this.setupTabStops();
	}
	get alt() {
		return this._alt;
	}
	get active() {
		return this._activeBuffer;
	}
	get normal() {
		return this._normal;
	}
	activateNormalBuffer() {
		this._activeBuffer !== this._normal && (this._normal.x = this._alt.x, this._normal.y = this._alt.y, this._alt.clearAllMarkers(), this._alt.clear(), this._activeBuffer = this._normal, this._onBufferActivate.fire({
			activeBuffer: this._normal,
			inactiveBuffer: this._alt
		}));
	}
	activateAltBuffer(e) {
		this._activeBuffer !== this._alt && (this._alt.fillViewportRows(e), this._alt.x = this._normal.x, this._alt.y = this._normal.y, this._activeBuffer = this._alt, this._onBufferActivate.fire({
			activeBuffer: this._alt,
			inactiveBuffer: this._normal
		}));
	}
	resize(e, i) {
		this._normal.resize(e, i), this._alt.resize(e, i), this.setupTabStops(e);
	}
	setupTabStops(e) {
		this._normal.setupTabStops(e), this._alt.setupTabStops(e);
	}
};
var ks = 2;
var Cs = 1;
var ni = class extends D {
	constructor(e) {
		super();
		this.isUserScrolling = !1;
		this._onResize = this._register(new v$1());
		this.onResize = this._onResize.event;
		this._onScroll = this._register(new v$1());
		this.onScroll = this._onScroll.event;
		this.cols = Math.max(e.rawOptions.cols || 0, ks), this.rows = Math.max(e.rawOptions.rows || 0, Cs), this.buffers = this._register(new hn(e, this)), this._register(this.buffers.onBufferActivate((i) => {
			this._onScroll.fire(i.activeBuffer.ydisp);
		}));
	}
	get buffer() {
		return this.buffers.active;
	}
	resize(e, i) {
		let r = this.cols !== e, n = this.rows !== i;
		this.cols = e, this.rows = i, this.buffers.resize(e, i), this._onResize.fire({
			cols: e,
			rows: i,
			colsChanged: r,
			rowsChanged: n
		});
	}
	reset() {
		this.buffers.reset(), this.isUserScrolling = !1;
	}
	scroll(e, i = !1) {
		let r = this.buffer, n;
		n = this._cachedBlankLine, (!n || n.length !== this.cols || n.getFg(0) !== e.fg || n.getBg(0) !== e.bg) && (n = r.getBlankLine(e, i), this._cachedBlankLine = n), n.isWrapped = i;
		let o = r.ybase + r.scrollTop, l = r.ybase + r.scrollBottom;
		if (r.scrollTop === 0) {
			let a = r.lines.isFull;
			l === r.lines.length - 1 ? a ? r.lines.recycle().copyFrom(n) : r.lines.push(n.clone()) : r.lines.splice(l + 1, 0, n.clone()), a ? this.isUserScrolling && (r.ydisp = Math.max(r.ydisp - 1, 0)) : (r.ybase++, this.isUserScrolling || r.ydisp++);
		} else {
			let a = l - o + 1;
			r.lines.shiftElements(o + 1, a - 1, -1), r.lines.set(l, n.clone());
		}
		this.isUserScrolling || (r.ydisp = r.ybase), this._onScroll.fire(r.ydisp);
	}
	scrollLines(e, i) {
		let r = this.buffer;
		if (e < 0) {
			if (r.ydisp === 0) return;
			this.isUserScrolling = !0;
		} else e + r.ydisp >= r.ybase && (this.isUserScrolling = !1);
		let n = r.ydisp;
		r.ydisp = Math.max(Math.min(r.ydisp + e, r.ybase), 0), n !== r.ydisp && (i || this._onScroll.fire(r.ydisp));
	}
};
ni = M([S(0, H)], ni);
var si = {
	cols: 80,
	rows: 24,
	cursorBlink: !1,
	cursorStyle: "block",
	cursorWidth: 1,
	cursorInactiveStyle: "outline",
	customGlyphs: !0,
	drawBoldTextInBrightColors: !0,
	documentOverride: null,
	fastScrollModifier: "alt",
	fastScrollSensitivity: 5,
	fontFamily: "monospace",
	fontSize: 15,
	fontWeight: "normal",
	fontWeightBold: "bold",
	ignoreBracketedPasteMode: !1,
	lineHeight: 1,
	letterSpacing: 0,
	linkHandler: null,
	logLevel: "info",
	logger: null,
	scrollback: 1e3,
	scrollOnEraseInDisplay: !1,
	scrollOnUserInput: !0,
	scrollSensitivity: 1,
	screenReaderMode: !1,
	smoothScrollDuration: 0,
	macOptionIsMeta: !1,
	macOptionClickForcesSelection: !1,
	minimumContrastRatio: 1,
	disableStdin: !1,
	allowProposedApi: !1,
	allowTransparency: !1,
	tabStopWidth: 8,
	theme: {},
	reflowCursorLine: !1,
	rescaleOverlappingGlyphs: !1,
	rightClickSelectsWord: Zt,
	windowOptions: {},
	windowsMode: !1,
	windowsPty: {},
	wordSeparator: " ()[]{}',\"`",
	altClickMovesCursor: !0,
	convertEol: !1,
	termName: "xterm",
	cancelEvents: !1,
	overviewRuler: {}
};
var nc = [
	"normal",
	"bold",
	"100",
	"200",
	"300",
	"400",
	"500",
	"600",
	"700",
	"800",
	"900"
];
var dn = class extends D {
	constructor(e) {
		super();
		this._onOptionChange = this._register(new v$1());
		this.onOptionChange = this._onOptionChange.event;
		let i = { ...si };
		for (let r in e) if (r in i) try {
			let n = e[r];
			i[r] = this._sanitizeAndValidateOption(r, n);
		} catch (n) {
			console.error(n);
		}
		this.rawOptions = i, this.options = { ...i }, this._setupOptions(), this._register(C(() => {
			this.rawOptions.linkHandler = null, this.rawOptions.documentOverride = null;
		}));
	}
	onSpecificOptionChange(e, i) {
		return this.onOptionChange((r) => {
			r === e && i(this.rawOptions[e]);
		});
	}
	onMultipleOptionChange(e, i) {
		return this.onOptionChange((r) => {
			e.indexOf(r) !== -1 && i();
		});
	}
	_setupOptions() {
		let e = (r) => {
			if (!(r in si)) throw new Error(`No option with key "${r}"`);
			return this.rawOptions[r];
		}, i = (r, n) => {
			if (!(r in si)) throw new Error(`No option with key "${r}"`);
			n = this._sanitizeAndValidateOption(r, n), this.rawOptions[r] !== n && (this.rawOptions[r] = n, this._onOptionChange.fire(r));
		};
		for (let r in this.rawOptions) {
			let n = {
				get: e.bind(this, r),
				set: i.bind(this, r)
			};
			Object.defineProperty(this.options, r, n);
		}
	}
	_sanitizeAndValidateOption(e, i) {
		switch (e) {
			case "cursorStyle":
				if (i || (i = si[e]), !sc(i)) throw new Error(`"${i}" is not a valid value for ${e}`);
				break;
			case "wordSeparator":
				i || (i = si[e]);
				break;
			case "fontWeight":
			case "fontWeightBold":
				if (typeof i == "number" && 1 <= i && i <= 1e3) break;
				i = nc.includes(i) ? i : si[e];
				break;
			case "cursorWidth": i = Math.floor(i);
			case "lineHeight":
			case "tabStopWidth":
				if (i < 1) throw new Error(`${e} cannot be less than 1, value: ${i}`);
				break;
			case "minimumContrastRatio":
				i = Math.max(1, Math.min(21, Math.round(i * 10) / 10));
				break;
			case "scrollback":
				if (i = Math.min(i, 4294967295), i < 0) throw new Error(`${e} cannot be less than 0, value: ${i}`);
				break;
			case "fastScrollSensitivity":
			case "scrollSensitivity":
				if (i <= 0) throw new Error(`${e} cannot be less than or equal to 0, value: ${i}`);
				break;
			case "rows":
			case "cols":
				if (!i && i !== 0) throw new Error(`${e} must be numeric, value: ${i}`);
				break;
			case "windowsPty": i = i ?? {};
		}
		return i;
	}
};
function sc(s) {
	return s === "block" || s === "underline" || s === "bar";
}
function oi(s, t = 5) {
	if (typeof s != "object") return s;
	let e = Array.isArray(s) ? [] : {};
	for (let i in s) e[i] = t <= 1 ? s[i] : s[i] && oi(s[i], t - 1);
	return e;
}
var ul = Object.freeze({ insertMode: !1 });
var hl = Object.freeze({
	applicationCursorKeys: !1,
	applicationKeypad: !1,
	bracketedPasteMode: !1,
	cursorBlink: void 0,
	cursorStyle: void 0,
	origin: !1,
	reverseWraparound: !1,
	sendFocus: !1,
	synchronizedOutput: !1,
	wraparound: !0
});
var li = class extends D {
	constructor(e, i, r) {
		super();
		this._bufferService = e;
		this._logService = i;
		this._optionsService = r;
		this.isCursorInitialized = !1;
		this.isCursorHidden = !1;
		this._onData = this._register(new v$1());
		this.onData = this._onData.event;
		this._onUserInput = this._register(new v$1());
		this.onUserInput = this._onUserInput.event;
		this._onBinary = this._register(new v$1());
		this.onBinary = this._onBinary.event;
		this._onRequestScrollToBottom = this._register(new v$1());
		this.onRequestScrollToBottom = this._onRequestScrollToBottom.event;
		this.modes = oi(ul), this.decPrivateModes = oi(hl);
	}
	reset() {
		this.modes = oi(ul), this.decPrivateModes = oi(hl);
	}
	triggerDataEvent(e, i = !1) {
		if (this._optionsService.rawOptions.disableStdin) return;
		let r = this._bufferService.buffer;
		i && this._optionsService.rawOptions.scrollOnUserInput && r.ybase !== r.ydisp && this._onRequestScrollToBottom.fire(), i && this._onUserInput.fire(), this._logService.debug(`sending data "${e}"`), this._logService.trace("sending data (codes)", () => e.split("").map((n) => n.charCodeAt(0))), this._onData.fire(e);
	}
	triggerBinaryEvent(e) {
		this._optionsService.rawOptions.disableStdin || (this._logService.debug(`sending binary "${e}"`), this._logService.trace("sending binary (codes)", () => e.split("").map((i) => i.charCodeAt(0))), this._onBinary.fire(e));
	}
};
li = M([
	S(0, F),
	S(1, nr),
	S(2, H)
], li);
var dl = {
	NONE: {
		events: 0,
		restrict: () => !1
	},
	X10: {
		events: 1,
		restrict: (s) => s.button === 4 || s.action !== 1 ? !1 : (s.ctrl = !1, s.alt = !1, s.shift = !1, !0)
	},
	VT200: {
		events: 19,
		restrict: (s) => s.action !== 32
	},
	DRAG: {
		events: 23,
		restrict: (s) => !(s.action === 32 && s.button === 3)
	},
	ANY: {
		events: 31,
		restrict: (s) => !0
	}
};
function Ms(s, t) {
	let e = (s.ctrl ? 16 : 0) | (s.shift ? 4 : 0) | (s.alt ? 8 : 0);
	return s.button === 4 ? (e |= 64, e |= s.action) : (e |= s.button & 3, s.button & 4 && (e |= 64), s.button & 8 && (e |= 128), s.action === 32 ? e |= 32 : s.action === 0 && !t && (e |= 3)), e;
}
var Ps = String.fromCharCode;
var fl = {
	DEFAULT: (s) => {
		let t = [
			Ms(s, !1) + 32,
			s.col + 32,
			s.row + 32
		];
		return t[0] > 255 || t[1] > 255 || t[2] > 255 ? "" : `\x1B[M${Ps(t[0])}${Ps(t[1])}${Ps(t[2])}`;
	},
	SGR: (s) => {
		let t = s.action === 0 && s.button !== 4 ? "m" : "M";
		return `\x1B[<${Ms(s, !0)};${s.col};${s.row}${t}`;
	},
	SGR_PIXELS: (s) => {
		let t = s.action === 0 && s.button !== 4 ? "m" : "M";
		return `\x1B[<${Ms(s, !0)};${s.x};${s.y}${t}`;
	}
};
var ai = class extends D {
	constructor(e, i, r) {
		super();
		this._bufferService = e;
		this._coreService = i;
		this._optionsService = r;
		this._protocols = {};
		this._encodings = {};
		this._activeProtocol = "";
		this._activeEncoding = "";
		this._lastEvent = null;
		this._wheelPartialScroll = 0;
		this._onProtocolChange = this._register(new v$1());
		this.onProtocolChange = this._onProtocolChange.event;
		for (let n of Object.keys(dl)) this.addProtocol(n, dl[n]);
		for (let n of Object.keys(fl)) this.addEncoding(n, fl[n]);
		this.reset();
	}
	addProtocol(e, i) {
		this._protocols[e] = i;
	}
	addEncoding(e, i) {
		this._encodings[e] = i;
	}
	get activeProtocol() {
		return this._activeProtocol;
	}
	get areMouseEventsActive() {
		return this._protocols[this._activeProtocol].events !== 0;
	}
	set activeProtocol(e) {
		if (!this._protocols[e]) throw new Error(`unknown protocol "${e}"`);
		this._activeProtocol = e, this._onProtocolChange.fire(this._protocols[e].events);
	}
	get activeEncoding() {
		return this._activeEncoding;
	}
	set activeEncoding(e) {
		if (!this._encodings[e]) throw new Error(`unknown encoding "${e}"`);
		this._activeEncoding = e;
	}
	reset() {
		this.activeProtocol = "NONE", this.activeEncoding = "DEFAULT", this._lastEvent = null, this._wheelPartialScroll = 0;
	}
	consumeWheelEvent(e, i, r) {
		if (e.deltaY === 0 || e.shiftKey || i === void 0 || r === void 0) return 0;
		let n = i / r, o = this._applyScrollModifier(e.deltaY, e);
		return e.deltaMode === WheelEvent.DOM_DELTA_PIXEL ? (o /= n + 0, Math.abs(e.deltaY) < 50 && (o *= .3), this._wheelPartialScroll += o, o = Math.floor(Math.abs(this._wheelPartialScroll)) * (this._wheelPartialScroll > 0 ? 1 : -1), this._wheelPartialScroll %= 1) : e.deltaMode === WheelEvent.DOM_DELTA_PAGE && (o *= this._bufferService.rows), o;
	}
	_applyScrollModifier(e, i) {
		return i.altKey || i.ctrlKey || i.shiftKey ? e * this._optionsService.rawOptions.fastScrollSensitivity * this._optionsService.rawOptions.scrollSensitivity : e * this._optionsService.rawOptions.scrollSensitivity;
	}
	triggerMouseEvent(e) {
		if (e.col < 0 || e.col >= this._bufferService.cols || e.row < 0 || e.row >= this._bufferService.rows || e.button === 4 && e.action === 32 || e.button === 3 && e.action !== 32 || e.button !== 4 && (e.action === 2 || e.action === 3) || (e.col++, e.row++, e.action === 32 && this._lastEvent && this._equalEvents(this._lastEvent, e, this._activeEncoding === "SGR_PIXELS")) || !this._protocols[this._activeProtocol].restrict(e)) return !1;
		let i = this._encodings[this._activeEncoding](e);
		return i && (this._activeEncoding === "DEFAULT" ? this._coreService.triggerBinaryEvent(i) : this._coreService.triggerDataEvent(i, !0)), this._lastEvent = e, !0;
	}
	explainEvents(e) {
		return {
			down: !!(e & 1),
			up: !!(e & 2),
			drag: !!(e & 4),
			move: !!(e & 8),
			wheel: !!(e & 16)
		};
	}
	_equalEvents(e, i, r) {
		if (r) {
			if (e.x !== i.x || e.y !== i.y) return !1;
		} else if (e.col !== i.col || e.row !== i.row) return !1;
		return !(e.button !== i.button || e.action !== i.action || e.ctrl !== i.ctrl || e.alt !== i.alt || e.shift !== i.shift);
	}
};
ai = M([
	S(0, F),
	S(1, ge),
	S(2, H)
], ai);
var Os = [
	[768, 879],
	[1155, 1158],
	[1160, 1161],
	[1425, 1469],
	[1471, 1471],
	[1473, 1474],
	[1476, 1477],
	[1479, 1479],
	[1536, 1539],
	[1552, 1557],
	[1611, 1630],
	[1648, 1648],
	[1750, 1764],
	[1767, 1768],
	[1770, 1773],
	[1807, 1807],
	[1809, 1809],
	[1840, 1866],
	[1958, 1968],
	[2027, 2035],
	[2305, 2306],
	[2364, 2364],
	[2369, 2376],
	[2381, 2381],
	[2385, 2388],
	[2402, 2403],
	[2433, 2433],
	[2492, 2492],
	[2497, 2500],
	[2509, 2509],
	[2530, 2531],
	[2561, 2562],
	[2620, 2620],
	[2625, 2626],
	[2631, 2632],
	[2635, 2637],
	[2672, 2673],
	[2689, 2690],
	[2748, 2748],
	[2753, 2757],
	[2759, 2760],
	[2765, 2765],
	[2786, 2787],
	[2817, 2817],
	[2876, 2876],
	[2879, 2879],
	[2881, 2883],
	[2893, 2893],
	[2902, 2902],
	[2946, 2946],
	[3008, 3008],
	[3021, 3021],
	[3134, 3136],
	[3142, 3144],
	[3146, 3149],
	[3157, 3158],
	[3260, 3260],
	[3263, 3263],
	[3270, 3270],
	[3276, 3277],
	[3298, 3299],
	[3393, 3395],
	[3405, 3405],
	[3530, 3530],
	[3538, 3540],
	[3542, 3542],
	[3633, 3633],
	[3636, 3642],
	[3655, 3662],
	[3761, 3761],
	[3764, 3769],
	[3771, 3772],
	[3784, 3789],
	[3864, 3865],
	[3893, 3893],
	[3895, 3895],
	[3897, 3897],
	[3953, 3966],
	[3968, 3972],
	[3974, 3975],
	[3984, 3991],
	[3993, 4028],
	[4038, 4038],
	[4141, 4144],
	[4146, 4146],
	[4150, 4151],
	[4153, 4153],
	[4184, 4185],
	[4448, 4607],
	[4959, 4959],
	[5906, 5908],
	[5938, 5940],
	[5970, 5971],
	[6002, 6003],
	[6068, 6069],
	[6071, 6077],
	[6086, 6086],
	[6089, 6099],
	[6109, 6109],
	[6155, 6157],
	[6313, 6313],
	[6432, 6434],
	[6439, 6440],
	[6450, 6450],
	[6457, 6459],
	[6679, 6680],
	[6912, 6915],
	[6964, 6964],
	[6966, 6970],
	[6972, 6972],
	[6978, 6978],
	[7019, 7027],
	[7616, 7626],
	[7678, 7679],
	[8203, 8207],
	[8234, 8238],
	[8288, 8291],
	[8298, 8303],
	[8400, 8431],
	[12330, 12335],
	[12441, 12442],
	[43014, 43014],
	[43019, 43019],
	[43045, 43046],
	[64286, 64286],
	[65024, 65039],
	[65056, 65059],
	[65279, 65279],
	[65529, 65531]
];
var ac = [
	[68097, 68099],
	[68101, 68102],
	[68108, 68111],
	[68152, 68154],
	[68159, 68159],
	[119143, 119145],
	[119155, 119170],
	[119173, 119179],
	[119210, 119213],
	[119362, 119364],
	[917505, 917505],
	[917536, 917631],
	[917760, 917999]
];
var se;
function cc(s, t) {
	let e = 0, i = t.length - 1, r;
	if (s < t[0][0] || s > t[i][1]) return !1;
	for (; i >= e;) if (r = e + i >> 1, s > t[r][1]) e = r + 1;
	else if (s < t[r][0]) i = r - 1;
	else return !0;
	return !1;
}
var fn = class {
	constructor() {
		this.version = "6";
		if (!se) {
			se = /* @__PURE__ */ new Uint8Array(65536), se.fill(1), se[0] = 0, se.fill(0, 1, 32), se.fill(0, 127, 160), se.fill(2, 4352, 4448), se[9001] = 2, se[9002] = 2, se.fill(2, 11904, 42192), se[12351] = 1, se.fill(2, 44032, 55204), se.fill(2, 63744, 64256), se.fill(2, 65040, 65050), se.fill(2, 65072, 65136), se.fill(2, 65280, 65377), se.fill(2, 65504, 65511);
			for (let t = 0; t < Os.length; ++t) se.fill(0, Os[t][0], Os[t][1] + 1);
		}
	}
	wcwidth(t) {
		return t < 32 ? 0 : t < 127 ? 1 : t < 65536 ? se[t] : cc(t, ac) ? 0 : t >= 131072 && t <= 196605 || t >= 196608 && t <= 262141 ? 2 : 1;
	}
	charProperties(t, e) {
		let i = this.wcwidth(t), r = i === 0 && e !== 0;
		if (r) {
			let n = Ae.extractWidth(e);
			n === 0 ? r = !1 : n > i && (i = n);
		}
		return Ae.createPropertyValue(0, i, r);
	}
};
var Ae = class s {
	constructor() {
		this._providers = Object.create(null);
		this._active = "";
		this._onChange = new v$1();
		this.onChange = this._onChange.event;
		let t = new fn();
		this.register(t), this._active = t.version, this._activeProvider = t;
	}
	static extractShouldJoin(t) {
		return (t & 1) !== 0;
	}
	static extractWidth(t) {
		return t >> 1 & 3;
	}
	static extractCharKind(t) {
		return t >> 3;
	}
	static createPropertyValue(t, e, i = !1) {
		return (t & 16777215) << 3 | (e & 3) << 1 | (i ? 1 : 0);
	}
	dispose() {
		this._onChange.dispose();
	}
	get versions() {
		return Object.keys(this._providers);
	}
	get activeVersion() {
		return this._active;
	}
	set activeVersion(t) {
		if (!this._providers[t]) throw new Error(`unknown Unicode version "${t}"`);
		this._active = t, this._activeProvider = this._providers[t], this._onChange.fire(t);
	}
	register(t) {
		this._providers[t.version] = t;
	}
	wcwidth(t) {
		return this._activeProvider.wcwidth(t);
	}
	getStringCellWidth(t) {
		let e = 0, i = 0, r = t.length;
		for (let n = 0; n < r; ++n) {
			let o = t.charCodeAt(n);
			if (55296 <= o && o <= 56319) {
				if (++n >= r) return e + this.wcwidth(o);
				let u = t.charCodeAt(n);
				56320 <= u && u <= 57343 ? o = (o - 55296) * 1024 + u - 56320 + 65536 : e += this.wcwidth(u);
			}
			let l = this.charProperties(o, i), a = s.extractWidth(l);
			s.extractShouldJoin(l) && (a -= s.extractWidth(i)), e += a, i = l;
		}
		return e;
	}
	charProperties(t, e) {
		return this._activeProvider.charProperties(t, e);
	}
};
var pn = class {
	constructor() {
		this.glevel = 0;
		this._charsets = [];
	}
	reset() {
		this.charset = void 0, this._charsets = [], this.glevel = 0;
	}
	setgLevel(t) {
		this.glevel = t, this.charset = this._charsets[t];
	}
	setgCharset(t, e) {
		this._charsets[t] = e, this.glevel === t && (this.charset = e);
	}
};
function Bs(s) {
	let e = s.buffer.lines.get(s.buffer.ybase + s.buffer.y - 1)?.get(s.cols - 1), i = s.buffer.lines.get(s.buffer.ybase + s.buffer.y);
	i && e && (i.isWrapped = e[3] !== 0 && e[3] !== 32);
}
var Vi = 2147483647;
var uc = 256;
var ci = class s {
	constructor(t = 32, e = 32) {
		this.maxLength = t;
		this.maxSubParamsLength = e;
		if (e > uc) throw new Error("maxSubParamsLength must not be greater than 256");
		this.params = new Int32Array(t), this.length = 0, this._subParams = new Int32Array(e), this._subParamsLength = 0, this._subParamsIdx = new Uint16Array(t), this._rejectDigits = !1, this._rejectSubDigits = !1, this._digitIsSub = !1;
	}
	static fromArray(t) {
		let e = new s();
		if (!t.length) return e;
		for (let i = Array.isArray(t[0]) ? 1 : 0; i < t.length; ++i) {
			let r = t[i];
			if (Array.isArray(r)) for (let n = 0; n < r.length; ++n) e.addSubParam(r[n]);
			else e.addParam(r);
		}
		return e;
	}
	clone() {
		let t = new s(this.maxLength, this.maxSubParamsLength);
		return t.params.set(this.params), t.length = this.length, t._subParams.set(this._subParams), t._subParamsLength = this._subParamsLength, t._subParamsIdx.set(this._subParamsIdx), t._rejectDigits = this._rejectDigits, t._rejectSubDigits = this._rejectSubDigits, t._digitIsSub = this._digitIsSub, t;
	}
	toArray() {
		let t = [];
		for (let e = 0; e < this.length; ++e) {
			t.push(this.params[e]);
			let i = this._subParamsIdx[e] >> 8, r = this._subParamsIdx[e] & 255;
			r - i > 0 && t.push(Array.prototype.slice.call(this._subParams, i, r));
		}
		return t;
	}
	reset() {
		this.length = 0, this._subParamsLength = 0, this._rejectDigits = !1, this._rejectSubDigits = !1, this._digitIsSub = !1;
	}
	addParam(t) {
		if (this._digitIsSub = !1, this.length >= this.maxLength) {
			this._rejectDigits = !0;
			return;
		}
		if (t < -1) throw new Error("values lesser than -1 are not allowed");
		this._subParamsIdx[this.length] = this._subParamsLength << 8 | this._subParamsLength, this.params[this.length++] = t > Vi ? Vi : t;
	}
	addSubParam(t) {
		if (this._digitIsSub = !0, !!this.length) {
			if (this._rejectDigits || this._subParamsLength >= this.maxSubParamsLength) {
				this._rejectSubDigits = !0;
				return;
			}
			if (t < -1) throw new Error("values lesser than -1 are not allowed");
			this._subParams[this._subParamsLength++] = t > Vi ? Vi : t, this._subParamsIdx[this.length - 1]++;
		}
	}
	hasSubParams(t) {
		return (this._subParamsIdx[t] & 255) - (this._subParamsIdx[t] >> 8) > 0;
	}
	getSubParams(t) {
		let e = this._subParamsIdx[t] >> 8, i = this._subParamsIdx[t] & 255;
		return i - e > 0 ? this._subParams.subarray(e, i) : null;
	}
	getSubParamsAll() {
		let t = {};
		for (let e = 0; e < this.length; ++e) {
			let i = this._subParamsIdx[e] >> 8, r = this._subParamsIdx[e] & 255;
			r - i > 0 && (t[e] = this._subParams.slice(i, r));
		}
		return t;
	}
	addDigit(t) {
		let e;
		if (this._rejectDigits || !(e = this._digitIsSub ? this._subParamsLength : this.length) || this._digitIsSub && this._rejectSubDigits) return;
		let i = this._digitIsSub ? this._subParams : this.params, r = i[e - 1];
		i[e - 1] = ~r ? Math.min(r * 10 + t, Vi) : t;
	}
};
var qi = [];
var mn = class {
	constructor() {
		this._state = 0;
		this._active = qi;
		this._id = -1;
		this._handlers = Object.create(null);
		this._handlerFb = () => {};
		this._stack = {
			paused: !1,
			loopPosition: 0,
			fallThrough: !1
		};
	}
	registerHandler(t, e) {
		this._handlers[t] === void 0 && (this._handlers[t] = []);
		let i = this._handlers[t];
		return i.push(e), { dispose: () => {
			let r = i.indexOf(e);
			r !== -1 && i.splice(r, 1);
		} };
	}
	clearHandler(t) {
		this._handlers[t] && delete this._handlers[t];
	}
	setHandlerFallback(t) {
		this._handlerFb = t;
	}
	dispose() {
		this._handlers = Object.create(null), this._handlerFb = () => {}, this._active = qi;
	}
	reset() {
		if (this._state === 2) for (let t = this._stack.paused ? this._stack.loopPosition - 1 : this._active.length - 1; t >= 0; --t) this._active[t].end(!1);
		this._stack.paused = !1, this._active = qi, this._id = -1, this._state = 0;
	}
	_start() {
		if (this._active = this._handlers[this._id] || qi, !this._active.length) this._handlerFb(this._id, "START");
		else for (let t = this._active.length - 1; t >= 0; t--) this._active[t].start();
	}
	_put(t, e, i) {
		if (!this._active.length) this._handlerFb(this._id, "PUT", It(t, e, i));
		else for (let r = this._active.length - 1; r >= 0; r--) this._active[r].put(t, e, i);
	}
	start() {
		this.reset(), this._state = 1;
	}
	put(t, e, i) {
		if (this._state !== 3) {
			if (this._state === 1) for (; e < i;) {
				let r = t[e++];
				if (r === 59) {
					this._state = 2, this._start();
					break;
				}
				if (r < 48 || 57 < r) {
					this._state = 3;
					return;
				}
				this._id === -1 && (this._id = 0), this._id = this._id * 10 + r - 48;
			}
			this._state === 2 && i - e > 0 && this._put(t, e, i);
		}
	}
	end(t, e = !0) {
		if (this._state !== 0) {
			if (this._state !== 3) if (this._state === 1 && this._start(), !this._active.length) this._handlerFb(this._id, "END", t);
			else {
				let i = !1, r = this._active.length - 1, n = !1;
				if (this._stack.paused && (r = this._stack.loopPosition - 1, i = e, n = this._stack.fallThrough, this._stack.paused = !1), !n && i === !1) {
					for (; r >= 0 && (i = this._active[r].end(t), i !== !0); r--) if (i instanceof Promise) return this._stack.paused = !0, this._stack.loopPosition = r, this._stack.fallThrough = !1, i;
					r--;
				}
				for (; r >= 0; r--) if (i = this._active[r].end(!1), i instanceof Promise) return this._stack.paused = !0, this._stack.loopPosition = r, this._stack.fallThrough = !0, i;
			}
			this._active = qi, this._id = -1, this._state = 0;
		}
	}
};
var pe = class {
	constructor(t) {
		this._handler = t;
		this._data = "";
		this._hitLimit = !1;
	}
	start() {
		this._data = "", this._hitLimit = !1;
	}
	put(t, e, i) {
		this._hitLimit || (this._data += It(t, e, i), this._data.length > 1e7 && (this._data = "", this._hitLimit = !0));
	}
	end(t) {
		let e = !1;
		if (this._hitLimit) e = !1;
		else if (t && (e = this._handler(this._data), e instanceof Promise)) return e.then((i) => (this._data = "", this._hitLimit = !1, i));
		return this._data = "", this._hitLimit = !1, e;
	}
};
var Yi = [];
var _n$2 = class {
	constructor() {
		this._handlers = Object.create(null);
		this._active = Yi;
		this._ident = 0;
		this._handlerFb = () => {};
		this._stack = {
			paused: !1,
			loopPosition: 0,
			fallThrough: !1
		};
	}
	dispose() {
		this._handlers = Object.create(null), this._handlerFb = () => {}, this._active = Yi;
	}
	registerHandler(t, e) {
		this._handlers[t] === void 0 && (this._handlers[t] = []);
		let i = this._handlers[t];
		return i.push(e), { dispose: () => {
			let r = i.indexOf(e);
			r !== -1 && i.splice(r, 1);
		} };
	}
	clearHandler(t) {
		this._handlers[t] && delete this._handlers[t];
	}
	setHandlerFallback(t) {
		this._handlerFb = t;
	}
	reset() {
		if (this._active.length) for (let t = this._stack.paused ? this._stack.loopPosition - 1 : this._active.length - 1; t >= 0; --t) this._active[t].unhook(!1);
		this._stack.paused = !1, this._active = Yi, this._ident = 0;
	}
	hook(t, e) {
		if (this.reset(), this._ident = t, this._active = this._handlers[t] || Yi, !this._active.length) this._handlerFb(this._ident, "HOOK", e);
		else for (let i = this._active.length - 1; i >= 0; i--) this._active[i].hook(e);
	}
	put(t, e, i) {
		if (!this._active.length) this._handlerFb(this._ident, "PUT", It(t, e, i));
		else for (let r = this._active.length - 1; r >= 0; r--) this._active[r].put(t, e, i);
	}
	unhook(t, e = !0) {
		if (!this._active.length) this._handlerFb(this._ident, "UNHOOK", t);
		else {
			let i = !1, r = this._active.length - 1, n = !1;
			if (this._stack.paused && (r = this._stack.loopPosition - 1, i = e, n = this._stack.fallThrough, this._stack.paused = !1), !n && i === !1) {
				for (; r >= 0 && (i = this._active[r].unhook(t), i !== !0); r--) if (i instanceof Promise) return this._stack.paused = !0, this._stack.loopPosition = r, this._stack.fallThrough = !1, i;
				r--;
			}
			for (; r >= 0; r--) if (i = this._active[r].unhook(!1), i instanceof Promise) return this._stack.paused = !0, this._stack.loopPosition = r, this._stack.fallThrough = !0, i;
		}
		this._active = Yi, this._ident = 0;
	}
};
var ji = new ci();
ji.addParam(0);
var Xi = class {
	constructor(t) {
		this._handler = t;
		this._data = "";
		this._params = ji;
		this._hitLimit = !1;
	}
	hook(t) {
		this._params = t.length > 1 || t.params[0] ? t.clone() : ji, this._data = "", this._hitLimit = !1;
	}
	put(t, e, i) {
		this._hitLimit || (this._data += It(t, e, i), this._data.length > 1e7 && (this._data = "", this._hitLimit = !0));
	}
	unhook(t) {
		let e = !1;
		if (this._hitLimit) e = !1;
		else if (t && (e = this._handler(this._data, this._params), e instanceof Promise)) return e.then((i) => (this._params = ji, this._data = "", this._hitLimit = !1, i));
		return this._params = ji, this._data = "", this._hitLimit = !1, e;
	}
};
var Fs = class {
	constructor(t) {
		this.table = new Uint8Array(t);
	}
	setDefault(t, e) {
		this.table.fill(t << 4 | e);
	}
	add(t, e, i, r) {
		this.table[e << 8 | t] = i << 4 | r;
	}
	addMany(t, e, i, r) {
		for (let n = 0; n < t.length; n++) this.table[e << 8 | t[n]] = i << 4 | r;
	}
};
var ke = 160;
var hc = function() {
	let s = new Fs(4095), e = Array.apply(null, Array(256)).map((a, u) => u), i = (a, u) => e.slice(a, u), r = i(32, 127), n = i(0, 24);
	n.push(25), n.push.apply(n, i(28, 32));
	let o = i(0, 14), l;
	s.setDefault(1, 0), s.addMany(r, 0, 2, 0);
	for (l in o) s.addMany([
		24,
		26,
		153,
		154
	], l, 3, 0), s.addMany(i(128, 144), l, 3, 0), s.addMany(i(144, 152), l, 3, 0), s.add(156, l, 0, 0), s.add(27, l, 11, 1), s.add(157, l, 4, 8), s.addMany([
		152,
		158,
		159
	], l, 0, 7), s.add(155, l, 11, 3), s.add(144, l, 11, 9);
	return s.addMany(n, 0, 3, 0), s.addMany(n, 1, 3, 1), s.add(127, 1, 0, 1), s.addMany(n, 8, 0, 8), s.addMany(n, 3, 3, 3), s.add(127, 3, 0, 3), s.addMany(n, 4, 3, 4), s.add(127, 4, 0, 4), s.addMany(n, 6, 3, 6), s.addMany(n, 5, 3, 5), s.add(127, 5, 0, 5), s.addMany(n, 2, 3, 2), s.add(127, 2, 0, 2), s.add(93, 1, 4, 8), s.addMany(r, 8, 5, 8), s.add(127, 8, 5, 8), s.addMany([
		156,
		27,
		24,
		26,
		7
	], 8, 6, 0), s.addMany(i(28, 32), 8, 0, 8), s.addMany([
		88,
		94,
		95
	], 1, 0, 7), s.addMany(r, 7, 0, 7), s.addMany(n, 7, 0, 7), s.add(156, 7, 0, 0), s.add(127, 7, 0, 7), s.add(91, 1, 11, 3), s.addMany(i(64, 127), 3, 7, 0), s.addMany(i(48, 60), 3, 8, 4), s.addMany([
		60,
		61,
		62,
		63
	], 3, 9, 4), s.addMany(i(48, 60), 4, 8, 4), s.addMany(i(64, 127), 4, 7, 0), s.addMany([
		60,
		61,
		62,
		63
	], 4, 0, 6), s.addMany(i(32, 64), 6, 0, 6), s.add(127, 6, 0, 6), s.addMany(i(64, 127), 6, 0, 0), s.addMany(i(32, 48), 3, 9, 5), s.addMany(i(32, 48), 5, 9, 5), s.addMany(i(48, 64), 5, 0, 6), s.addMany(i(64, 127), 5, 7, 0), s.addMany(i(32, 48), 4, 9, 5), s.addMany(i(32, 48), 1, 9, 2), s.addMany(i(32, 48), 2, 9, 2), s.addMany(i(48, 127), 2, 10, 0), s.addMany(i(48, 80), 1, 10, 0), s.addMany(i(81, 88), 1, 10, 0), s.addMany([
		89,
		90,
		92
	], 1, 10, 0), s.addMany(i(96, 127), 1, 10, 0), s.add(80, 1, 11, 9), s.addMany(n, 9, 0, 9), s.add(127, 9, 0, 9), s.addMany(i(28, 32), 9, 0, 9), s.addMany(i(32, 48), 9, 9, 12), s.addMany(i(48, 60), 9, 8, 10), s.addMany([
		60,
		61,
		62,
		63
	], 9, 9, 10), s.addMany(n, 11, 0, 11), s.addMany(i(32, 128), 11, 0, 11), s.addMany(i(28, 32), 11, 0, 11), s.addMany(n, 10, 0, 10), s.add(127, 10, 0, 10), s.addMany(i(28, 32), 10, 0, 10), s.addMany(i(48, 60), 10, 8, 10), s.addMany([
		60,
		61,
		62,
		63
	], 10, 0, 11), s.addMany(i(32, 48), 10, 9, 12), s.addMany(n, 12, 0, 12), s.add(127, 12, 0, 12), s.addMany(i(28, 32), 12, 0, 12), s.addMany(i(32, 48), 12, 9, 12), s.addMany(i(48, 64), 12, 0, 11), s.addMany(i(64, 127), 12, 12, 13), s.addMany(i(64, 127), 10, 12, 13), s.addMany(i(64, 127), 9, 12, 13), s.addMany(n, 13, 13, 13), s.addMany(r, 13, 13, 13), s.add(127, 13, 0, 13), s.addMany([
		27,
		156,
		24,
		26
	], 13, 14, 0), s.add(ke, 0, 2, 0), s.add(ke, 8, 5, 8), s.add(ke, 6, 0, 6), s.add(ke, 11, 0, 11), s.add(ke, 13, 13, 13), s;
}();
var bn = class extends D {
	constructor(e = hc) {
		super();
		this._transitions = e;
		this._parseStack = {
			state: 0,
			handlers: [],
			handlerPos: 0,
			transition: 0,
			chunkPos: 0
		};
		this.initialState = 0, this.currentState = this.initialState, this._params = new ci(), this._params.addParam(0), this._collect = 0, this.precedingJoinState = 0, this._printHandlerFb = (i, r, n) => {}, this._executeHandlerFb = (i) => {}, this._csiHandlerFb = (i, r) => {}, this._escHandlerFb = (i) => {}, this._errorHandlerFb = (i) => i, this._printHandler = this._printHandlerFb, this._executeHandlers = Object.create(null), this._csiHandlers = Object.create(null), this._escHandlers = Object.create(null), this._register(C(() => {
			this._csiHandlers = Object.create(null), this._executeHandlers = Object.create(null), this._escHandlers = Object.create(null);
		})), this._oscParser = this._register(new mn()), this._dcsParser = this._register(new _n$2()), this._errorHandler = this._errorHandlerFb, this.registerEscHandler({ final: "\\" }, () => !0);
	}
	_identifier(e, i = [64, 126]) {
		let r = 0;
		if (e.prefix) {
			if (e.prefix.length > 1) throw new Error("only one byte as prefix supported");
			if (r = e.prefix.charCodeAt(0), r && 60 > r || r > 63) throw new Error("prefix must be in range 0x3c .. 0x3f");
		}
		if (e.intermediates) {
			if (e.intermediates.length > 2) throw new Error("only two bytes as intermediates are supported");
			for (let o = 0; o < e.intermediates.length; ++o) {
				let l = e.intermediates.charCodeAt(o);
				if (32 > l || l > 47) throw new Error("intermediate must be in range 0x20 .. 0x2f");
				r <<= 8, r |= l;
			}
		}
		if (e.final.length !== 1) throw new Error("final must be a single byte");
		let n = e.final.charCodeAt(0);
		if (i[0] > n || n > i[1]) throw new Error(`final must be in range ${i[0]} .. ${i[1]}`);
		return r <<= 8, r |= n, r;
	}
	identToString(e) {
		let i = [];
		for (; e;) i.push(String.fromCharCode(e & 255)), e >>= 8;
		return i.reverse().join("");
	}
	setPrintHandler(e) {
		this._printHandler = e;
	}
	clearPrintHandler() {
		this._printHandler = this._printHandlerFb;
	}
	registerEscHandler(e, i) {
		let r = this._identifier(e, [48, 126]);
		this._escHandlers[r] === void 0 && (this._escHandlers[r] = []);
		let n = this._escHandlers[r];
		return n.push(i), { dispose: () => {
			let o = n.indexOf(i);
			o !== -1 && n.splice(o, 1);
		} };
	}
	clearEscHandler(e) {
		this._escHandlers[this._identifier(e, [48, 126])] && delete this._escHandlers[this._identifier(e, [48, 126])];
	}
	setEscHandlerFallback(e) {
		this._escHandlerFb = e;
	}
	setExecuteHandler(e, i) {
		this._executeHandlers[e.charCodeAt(0)] = i;
	}
	clearExecuteHandler(e) {
		this._executeHandlers[e.charCodeAt(0)] && delete this._executeHandlers[e.charCodeAt(0)];
	}
	setExecuteHandlerFallback(e) {
		this._executeHandlerFb = e;
	}
	registerCsiHandler(e, i) {
		let r = this._identifier(e);
		this._csiHandlers[r] === void 0 && (this._csiHandlers[r] = []);
		let n = this._csiHandlers[r];
		return n.push(i), { dispose: () => {
			let o = n.indexOf(i);
			o !== -1 && n.splice(o, 1);
		} };
	}
	clearCsiHandler(e) {
		this._csiHandlers[this._identifier(e)] && delete this._csiHandlers[this._identifier(e)];
	}
	setCsiHandlerFallback(e) {
		this._csiHandlerFb = e;
	}
	registerDcsHandler(e, i) {
		return this._dcsParser.registerHandler(this._identifier(e), i);
	}
	clearDcsHandler(e) {
		this._dcsParser.clearHandler(this._identifier(e));
	}
	setDcsHandlerFallback(e) {
		this._dcsParser.setHandlerFallback(e);
	}
	registerOscHandler(e, i) {
		return this._oscParser.registerHandler(e, i);
	}
	clearOscHandler(e) {
		this._oscParser.clearHandler(e);
	}
	setOscHandlerFallback(e) {
		this._oscParser.setHandlerFallback(e);
	}
	setErrorHandler(e) {
		this._errorHandler = e;
	}
	clearErrorHandler() {
		this._errorHandler = this._errorHandlerFb;
	}
	reset() {
		this.currentState = this.initialState, this._oscParser.reset(), this._dcsParser.reset(), this._params.reset(), this._params.addParam(0), this._collect = 0, this.precedingJoinState = 0, this._parseStack.state !== 0 && (this._parseStack.state = 2, this._parseStack.handlers = []);
	}
	_preserveStack(e, i, r, n, o) {
		this._parseStack.state = e, this._parseStack.handlers = i, this._parseStack.handlerPos = r, this._parseStack.transition = n, this._parseStack.chunkPos = o;
	}
	parse(e, i, r) {
		let n = 0, o = 0, l = 0, a;
		if (this._parseStack.state) if (this._parseStack.state === 2) this._parseStack.state = 0, l = this._parseStack.chunkPos + 1;
		else {
			if (r === void 0 || this._parseStack.state === 1) throw this._parseStack.state = 1, /* @__PURE__ */ new Error("improper continuation due to previous async handler, giving up parsing");
			let u = this._parseStack.handlers, h = this._parseStack.handlerPos - 1;
			switch (this._parseStack.state) {
				case 3:
					if (r === !1 && h > -1) {
						for (; h >= 0 && (a = u[h](this._params), a !== !0); h--) if (a instanceof Promise) return this._parseStack.handlerPos = h, a;
					}
					this._parseStack.handlers = [];
					break;
				case 4:
					if (r === !1 && h > -1) {
						for (; h >= 0 && (a = u[h](), a !== !0); h--) if (a instanceof Promise) return this._parseStack.handlerPos = h, a;
					}
					this._parseStack.handlers = [];
					break;
				case 6:
					if (n = e[this._parseStack.chunkPos], a = this._dcsParser.unhook(n !== 24 && n !== 26, r), a) return a;
					n === 27 && (this._parseStack.transition |= 1), this._params.reset(), this._params.addParam(0), this._collect = 0;
					break;
				case 5:
					if (n = e[this._parseStack.chunkPos], a = this._oscParser.end(n !== 24 && n !== 26, r), a) return a;
					n === 27 && (this._parseStack.transition |= 1), this._params.reset(), this._params.addParam(0), this._collect = 0;
			}
			this._parseStack.state = 0, l = this._parseStack.chunkPos + 1, this.precedingJoinState = 0, this.currentState = this._parseStack.transition & 15;
		}
		for (let u = l; u < i; ++u) {
			switch (n = e[u], o = this._transitions.table[this.currentState << 8 | (n < 160 ? n : ke)], o >> 4) {
				case 2:
					for (let m = u + 1;; ++m) {
						if (m >= i || (n = e[m]) < 32 || n > 126 && n < ke) {
							this._printHandler(e, u, m), u = m - 1;
							break;
						}
						if (++m >= i || (n = e[m]) < 32 || n > 126 && n < ke) {
							this._printHandler(e, u, m), u = m - 1;
							break;
						}
						if (++m >= i || (n = e[m]) < 32 || n > 126 && n < ke) {
							this._printHandler(e, u, m), u = m - 1;
							break;
						}
						if (++m >= i || (n = e[m]) < 32 || n > 126 && n < ke) {
							this._printHandler(e, u, m), u = m - 1;
							break;
						}
					}
					break;
				case 3:
					this._executeHandlers[n] ? this._executeHandlers[n]() : this._executeHandlerFb(n), this.precedingJoinState = 0;
					break;
				case 0: break;
				case 1:
					if (this._errorHandler({
						position: u,
						code: n,
						currentState: this.currentState,
						collect: this._collect,
						params: this._params,
						abort: !1
					}).abort) return;
					break;
				case 7:
					let c = this._csiHandlers[this._collect << 8 | n], d = c ? c.length - 1 : -1;
					for (; d >= 0 && (a = c[d](this._params), a !== !0); d--) if (a instanceof Promise) return this._preserveStack(3, c, d, o, u), a;
					d < 0 && this._csiHandlerFb(this._collect << 8 | n, this._params), this.precedingJoinState = 0;
					break;
				case 8:
					do
						switch (n) {
							case 59:
								this._params.addParam(0);
								break;
							case 58:
								this._params.addSubParam(-1);
								break;
							default: this._params.addDigit(n - 48);
						}
					while (++u < i && (n = e[u]) > 47 && n < 60);
					u--;
					break;
				case 9:
					this._collect <<= 8, this._collect |= n;
					break;
				case 10:
					let _ = this._escHandlers[this._collect << 8 | n], p = _ ? _.length - 1 : -1;
					for (; p >= 0 && (a = _[p](), a !== !0); p--) if (a instanceof Promise) return this._preserveStack(4, _, p, o, u), a;
					p < 0 && this._escHandlerFb(this._collect << 8 | n), this.precedingJoinState = 0;
					break;
				case 11:
					this._params.reset(), this._params.addParam(0), this._collect = 0;
					break;
				case 12:
					this._dcsParser.hook(this._collect << 8 | n, this._params);
					break;
				case 13:
					for (let m = u + 1;; ++m) if (m >= i || (n = e[m]) === 24 || n === 26 || n === 27 || n > 127 && n < ke) {
						this._dcsParser.put(e, u, m), u = m - 1;
						break;
					}
					break;
				case 14:
					if (a = this._dcsParser.unhook(n !== 24 && n !== 26), a) return this._preserveStack(6, [], 0, o, u), a;
					n === 27 && (o |= 1), this._params.reset(), this._params.addParam(0), this._collect = 0, this.precedingJoinState = 0;
					break;
				case 4:
					this._oscParser.start();
					break;
				case 5:
					for (let m = u + 1;; m++) if (m >= i || (n = e[m]) < 32 || n > 127 && n < ke) {
						this._oscParser.put(e, u, m), u = m - 1;
						break;
					}
					break;
				case 6:
					if (a = this._oscParser.end(n !== 24 && n !== 26), a) return this._preserveStack(5, [], 0, o, u), a;
					n === 27 && (o |= 1), this._params.reset(), this._params.addParam(0), this._collect = 0, this.precedingJoinState = 0;
			}
			this.currentState = o & 15;
		}
	}
};
var dc = /^([\da-f])\/([\da-f])\/([\da-f])$|^([\da-f]{2})\/([\da-f]{2})\/([\da-f]{2})$|^([\da-f]{3})\/([\da-f]{3})\/([\da-f]{3})$|^([\da-f]{4})\/([\da-f]{4})\/([\da-f]{4})$/;
var fc = /^[\da-f]+$/;
function Ws(s) {
	if (!s) return;
	let t = s.toLowerCase();
	if (t.indexOf("rgb:") === 0) {
		t = t.slice(4);
		let e = dc.exec(t);
		if (e) {
			let i = e[1] ? 15 : e[4] ? 255 : e[7] ? 4095 : 65535;
			return [
				Math.round(parseInt(e[1] || e[4] || e[7] || e[10], 16) / i * 255),
				Math.round(parseInt(e[2] || e[5] || e[8] || e[11], 16) / i * 255),
				Math.round(parseInt(e[3] || e[6] || e[9] || e[12], 16) / i * 255)
			];
		}
	} else if (t.indexOf("#") === 0 && (t = t.slice(1), fc.exec(t) && [
		3,
		6,
		9,
		12
	].includes(t.length))) {
		let e = t.length / 3, i = [
			0,
			0,
			0
		];
		for (let r = 0; r < 3; ++r) {
			let n = parseInt(t.slice(e * r, e * r + e), 16);
			i[r] = e === 1 ? n << 4 : e === 2 ? n : e === 3 ? n >> 4 : n >> 8;
		}
		return i;
	}
}
function Hs(s, t) {
	let e = s.toString(16), i = e.length < 2 ? "0" + e : e;
	switch (t) {
		case 4: return e[0];
		case 8: return i;
		case 12: return (i + i).slice(0, 3);
		default: return i + i;
	}
}
function ml(s, t = 16) {
	let [e, i, r] = s;
	return `rgb:${Hs(e, t)}/${Hs(i, t)}/${Hs(r, t)}`;
}
var mc = {
	"(": 0,
	")": 1,
	"*": 2,
	"+": 3,
	"-": 1,
	".": 2
};
var ut = 131072;
var _l = 10;
function bl(s, t) {
	if (s > 24) return t.setWinLines || !1;
	switch (s) {
		case 1: return !!t.restoreWin;
		case 2: return !!t.minimizeWin;
		case 3: return !!t.setWinPosition;
		case 4: return !!t.setWinSizePixels;
		case 5: return !!t.raiseWin;
		case 6: return !!t.lowerWin;
		case 7: return !!t.refreshWin;
		case 8: return !!t.setWinSizeChars;
		case 9: return !!t.maximizeWin;
		case 10: return !!t.fullscreenWin;
		case 11: return !!t.getWinState;
		case 13: return !!t.getWinPosition;
		case 14: return !!t.getWinSizePixels;
		case 15: return !!t.getScreenSizePixels;
		case 16: return !!t.getCellSizePixels;
		case 18: return !!t.getWinSizeChars;
		case 19: return !!t.getScreenSizeChars;
		case 20: return !!t.getIconTitle;
		case 21: return !!t.getWinTitle;
		case 22: return !!t.pushTitle;
		case 23: return !!t.popTitle;
		case 24: return !!t.setWinLines;
	}
	return !1;
}
var vl = 5e3;
var gl = 0;
var vn = class extends D {
	constructor(e, i, r, n, o, l, a, u, h = new bn()) {
		super();
		this._bufferService = e;
		this._charsetService = i;
		this._coreService = r;
		this._logService = n;
		this._optionsService = o;
		this._oscLinkService = l;
		this._coreMouseService = a;
		this._unicodeService = u;
		this._parser = h;
		this._parseBuffer = /* @__PURE__ */ new Uint32Array(4096);
		this._stringDecoder = new er();
		this._utf8Decoder = new tr();
		this._windowTitle = "";
		this._iconName = "";
		this._windowTitleStack = [];
		this._iconNameStack = [];
		this._curAttrData = X.clone();
		this._eraseAttrDataInternal = X.clone();
		this._onRequestBell = this._register(new v$1());
		this.onRequestBell = this._onRequestBell.event;
		this._onRequestRefreshRows = this._register(new v$1());
		this.onRequestRefreshRows = this._onRequestRefreshRows.event;
		this._onRequestReset = this._register(new v$1());
		this.onRequestReset = this._onRequestReset.event;
		this._onRequestSendFocus = this._register(new v$1());
		this.onRequestSendFocus = this._onRequestSendFocus.event;
		this._onRequestSyncScrollBar = this._register(new v$1());
		this.onRequestSyncScrollBar = this._onRequestSyncScrollBar.event;
		this._onRequestWindowsOptionsReport = this._register(new v$1());
		this.onRequestWindowsOptionsReport = this._onRequestWindowsOptionsReport.event;
		this._onA11yChar = this._register(new v$1());
		this.onA11yChar = this._onA11yChar.event;
		this._onA11yTab = this._register(new v$1());
		this.onA11yTab = this._onA11yTab.event;
		this._onCursorMove = this._register(new v$1());
		this.onCursorMove = this._onCursorMove.event;
		this._onLineFeed = this._register(new v$1());
		this.onLineFeed = this._onLineFeed.event;
		this._onScroll = this._register(new v$1());
		this.onScroll = this._onScroll.event;
		this._onTitleChange = this._register(new v$1());
		this.onTitleChange = this._onTitleChange.event;
		this._onColor = this._register(new v$1());
		this.onColor = this._onColor.event;
		this._parseStack = {
			paused: !1,
			cursorStartX: 0,
			cursorStartY: 0,
			decodedLength: 0,
			position: 0
		};
		this._specialColors = [
			256,
			257,
			258
		];
		this._register(this._parser), this._dirtyRowTracker = new Zi(this._bufferService), this._activeBuffer = this._bufferService.buffer, this._register(this._bufferService.buffers.onBufferActivate((c) => this._activeBuffer = c.activeBuffer)), this._parser.setCsiHandlerFallback((c, d) => {
			this._logService.debug("Unknown CSI code: ", {
				identifier: this._parser.identToString(c),
				params: d.toArray()
			});
		}), this._parser.setEscHandlerFallback((c) => {
			this._logService.debug("Unknown ESC code: ", { identifier: this._parser.identToString(c) });
		}), this._parser.setExecuteHandlerFallback((c) => {
			this._logService.debug("Unknown EXECUTE code: ", { code: c });
		}), this._parser.setOscHandlerFallback((c, d, _) => {
			this._logService.debug("Unknown OSC code: ", {
				identifier: c,
				action: d,
				data: _
			});
		}), this._parser.setDcsHandlerFallback((c, d, _) => {
			d === "HOOK" && (_ = _.toArray()), this._logService.debug("Unknown DCS code: ", {
				identifier: this._parser.identToString(c),
				action: d,
				payload: _
			});
		}), this._parser.setPrintHandler((c, d, _) => this.print(c, d, _)), this._parser.registerCsiHandler({ final: "@" }, (c) => this.insertChars(c)), this._parser.registerCsiHandler({
			intermediates: " ",
			final: "@"
		}, (c) => this.scrollLeft(c)), this._parser.registerCsiHandler({ final: "A" }, (c) => this.cursorUp(c)), this._parser.registerCsiHandler({
			intermediates: " ",
			final: "A"
		}, (c) => this.scrollRight(c)), this._parser.registerCsiHandler({ final: "B" }, (c) => this.cursorDown(c)), this._parser.registerCsiHandler({ final: "C" }, (c) => this.cursorForward(c)), this._parser.registerCsiHandler({ final: "D" }, (c) => this.cursorBackward(c)), this._parser.registerCsiHandler({ final: "E" }, (c) => this.cursorNextLine(c)), this._parser.registerCsiHandler({ final: "F" }, (c) => this.cursorPrecedingLine(c)), this._parser.registerCsiHandler({ final: "G" }, (c) => this.cursorCharAbsolute(c)), this._parser.registerCsiHandler({ final: "H" }, (c) => this.cursorPosition(c)), this._parser.registerCsiHandler({ final: "I" }, (c) => this.cursorForwardTab(c)), this._parser.registerCsiHandler({ final: "J" }, (c) => this.eraseInDisplay(c, !1)), this._parser.registerCsiHandler({
			prefix: "?",
			final: "J"
		}, (c) => this.eraseInDisplay(c, !0)), this._parser.registerCsiHandler({ final: "K" }, (c) => this.eraseInLine(c, !1)), this._parser.registerCsiHandler({
			prefix: "?",
			final: "K"
		}, (c) => this.eraseInLine(c, !0)), this._parser.registerCsiHandler({ final: "L" }, (c) => this.insertLines(c)), this._parser.registerCsiHandler({ final: "M" }, (c) => this.deleteLines(c)), this._parser.registerCsiHandler({ final: "P" }, (c) => this.deleteChars(c)), this._parser.registerCsiHandler({ final: "S" }, (c) => this.scrollUp(c)), this._parser.registerCsiHandler({ final: "T" }, (c) => this.scrollDown(c)), this._parser.registerCsiHandler({ final: "X" }, (c) => this.eraseChars(c)), this._parser.registerCsiHandler({ final: "Z" }, (c) => this.cursorBackwardTab(c)), this._parser.registerCsiHandler({ final: "`" }, (c) => this.charPosAbsolute(c)), this._parser.registerCsiHandler({ final: "a" }, (c) => this.hPositionRelative(c)), this._parser.registerCsiHandler({ final: "b" }, (c) => this.repeatPrecedingCharacter(c)), this._parser.registerCsiHandler({ final: "c" }, (c) => this.sendDeviceAttributesPrimary(c)), this._parser.registerCsiHandler({
			prefix: ">",
			final: "c"
		}, (c) => this.sendDeviceAttributesSecondary(c)), this._parser.registerCsiHandler({ final: "d" }, (c) => this.linePosAbsolute(c)), this._parser.registerCsiHandler({ final: "e" }, (c) => this.vPositionRelative(c)), this._parser.registerCsiHandler({ final: "f" }, (c) => this.hVPosition(c)), this._parser.registerCsiHandler({ final: "g" }, (c) => this.tabClear(c)), this._parser.registerCsiHandler({ final: "h" }, (c) => this.setMode(c)), this._parser.registerCsiHandler({
			prefix: "?",
			final: "h"
		}, (c) => this.setModePrivate(c)), this._parser.registerCsiHandler({ final: "l" }, (c) => this.resetMode(c)), this._parser.registerCsiHandler({
			prefix: "?",
			final: "l"
		}, (c) => this.resetModePrivate(c)), this._parser.registerCsiHandler({ final: "m" }, (c) => this.charAttributes(c)), this._parser.registerCsiHandler({ final: "n" }, (c) => this.deviceStatus(c)), this._parser.registerCsiHandler({
			prefix: "?",
			final: "n"
		}, (c) => this.deviceStatusPrivate(c)), this._parser.registerCsiHandler({
			intermediates: "!",
			final: "p"
		}, (c) => this.softReset(c)), this._parser.registerCsiHandler({
			intermediates: " ",
			final: "q"
		}, (c) => this.setCursorStyle(c)), this._parser.registerCsiHandler({ final: "r" }, (c) => this.setScrollRegion(c)), this._parser.registerCsiHandler({ final: "s" }, (c) => this.saveCursor(c)), this._parser.registerCsiHandler({ final: "t" }, (c) => this.windowOptions(c)), this._parser.registerCsiHandler({ final: "u" }, (c) => this.restoreCursor(c)), this._parser.registerCsiHandler({
			intermediates: "'",
			final: "}"
		}, (c) => this.insertColumns(c)), this._parser.registerCsiHandler({
			intermediates: "'",
			final: "~"
		}, (c) => this.deleteColumns(c)), this._parser.registerCsiHandler({
			intermediates: "\"",
			final: "q"
		}, (c) => this.selectProtected(c)), this._parser.registerCsiHandler({
			intermediates: "$",
			final: "p"
		}, (c) => this.requestMode(c, !0)), this._parser.registerCsiHandler({
			prefix: "?",
			intermediates: "$",
			final: "p"
		}, (c) => this.requestMode(c, !1)), this._parser.setExecuteHandler(b.BEL, () => this.bell()), this._parser.setExecuteHandler(b.LF, () => this.lineFeed()), this._parser.setExecuteHandler(b.VT, () => this.lineFeed()), this._parser.setExecuteHandler(b.FF, () => this.lineFeed()), this._parser.setExecuteHandler(b.CR, () => this.carriageReturn()), this._parser.setExecuteHandler(b.BS, () => this.backspace()), this._parser.setExecuteHandler(b.HT, () => this.tab()), this._parser.setExecuteHandler(b.SO, () => this.shiftOut()), this._parser.setExecuteHandler(b.SI, () => this.shiftIn()), this._parser.setExecuteHandler(Ai.IND, () => this.index()), this._parser.setExecuteHandler(Ai.NEL, () => this.nextLine()), this._parser.setExecuteHandler(Ai.HTS, () => this.tabSet()), this._parser.registerOscHandler(0, new pe((c) => (this.setTitle(c), this.setIconName(c), !0))), this._parser.registerOscHandler(1, new pe((c) => this.setIconName(c))), this._parser.registerOscHandler(2, new pe((c) => this.setTitle(c))), this._parser.registerOscHandler(4, new pe((c) => this.setOrReportIndexedColor(c))), this._parser.registerOscHandler(8, new pe((c) => this.setHyperlink(c))), this._parser.registerOscHandler(10, new pe((c) => this.setOrReportFgColor(c))), this._parser.registerOscHandler(11, new pe((c) => this.setOrReportBgColor(c))), this._parser.registerOscHandler(12, new pe((c) => this.setOrReportCursorColor(c))), this._parser.registerOscHandler(104, new pe((c) => this.restoreIndexedColor(c))), this._parser.registerOscHandler(110, new pe((c) => this.restoreFgColor(c))), this._parser.registerOscHandler(111, new pe((c) => this.restoreBgColor(c))), this._parser.registerOscHandler(112, new pe((c) => this.restoreCursorColor(c))), this._parser.registerEscHandler({ final: "7" }, () => this.saveCursor()), this._parser.registerEscHandler({ final: "8" }, () => this.restoreCursor()), this._parser.registerEscHandler({ final: "D" }, () => this.index()), this._parser.registerEscHandler({ final: "E" }, () => this.nextLine()), this._parser.registerEscHandler({ final: "H" }, () => this.tabSet()), this._parser.registerEscHandler({ final: "M" }, () => this.reverseIndex()), this._parser.registerEscHandler({ final: "=" }, () => this.keypadApplicationMode()), this._parser.registerEscHandler({ final: ">" }, () => this.keypadNumericMode()), this._parser.registerEscHandler({ final: "c" }, () => this.fullReset()), this._parser.registerEscHandler({ final: "n" }, () => this.setgLevel(2)), this._parser.registerEscHandler({ final: "o" }, () => this.setgLevel(3)), this._parser.registerEscHandler({ final: "|" }, () => this.setgLevel(3)), this._parser.registerEscHandler({ final: "}" }, () => this.setgLevel(2)), this._parser.registerEscHandler({ final: "~" }, () => this.setgLevel(1)), this._parser.registerEscHandler({
			intermediates: "%",
			final: "@"
		}, () => this.selectDefaultCharset()), this._parser.registerEscHandler({
			intermediates: "%",
			final: "G"
		}, () => this.selectDefaultCharset());
		for (let c in ne) this._parser.registerEscHandler({
			intermediates: "(",
			final: c
		}, () => this.selectCharset("(" + c)), this._parser.registerEscHandler({
			intermediates: ")",
			final: c
		}, () => this.selectCharset(")" + c)), this._parser.registerEscHandler({
			intermediates: "*",
			final: c
		}, () => this.selectCharset("*" + c)), this._parser.registerEscHandler({
			intermediates: "+",
			final: c
		}, () => this.selectCharset("+" + c)), this._parser.registerEscHandler({
			intermediates: "-",
			final: c
		}, () => this.selectCharset("-" + c)), this._parser.registerEscHandler({
			intermediates: ".",
			final: c
		}, () => this.selectCharset("." + c)), this._parser.registerEscHandler({
			intermediates: "/",
			final: c
		}, () => this.selectCharset("/" + c));
		this._parser.registerEscHandler({
			intermediates: "#",
			final: "8"
		}, () => this.screenAlignmentPattern()), this._parser.setErrorHandler((c) => (this._logService.error("Parsing error: ", c), c)), this._parser.registerDcsHandler({
			intermediates: "$",
			final: "q"
		}, new Xi((c, d) => this.requestStatusString(c, d)));
	}
	getAttrData() {
		return this._curAttrData;
	}
	_preserveStack(e, i, r, n) {
		this._parseStack.paused = !0, this._parseStack.cursorStartX = e, this._parseStack.cursorStartY = i, this._parseStack.decodedLength = r, this._parseStack.position = n;
	}
	_logSlowResolvingAsync(e) {
		this._logService.logLevel <= 3 && Promise.race([e, new Promise((i, r) => setTimeout(() => r("#SLOW_TIMEOUT"), vl))]).catch((i) => {
			if (i !== "#SLOW_TIMEOUT") throw i;
			console.warn(`async parser handler taking longer than ${vl} ms`);
		});
	}
	_getCurrentLinkId() {
		return this._curAttrData.extended.urlId;
	}
	parse(e, i) {
		let r, n = this._activeBuffer.x, o = this._activeBuffer.y, l = 0, a = this._parseStack.paused;
		if (a) {
			if (r = this._parser.parse(this._parseBuffer, this._parseStack.decodedLength, i)) return this._logSlowResolvingAsync(r), r;
			n = this._parseStack.cursorStartX, o = this._parseStack.cursorStartY, this._parseStack.paused = !1, e.length > ut && (l = this._parseStack.position + ut);
		}
		if (this._logService.logLevel <= 1 && this._logService.debug(`parsing data ${typeof e == "string" ? ` "${e}"` : ` "${Array.prototype.map.call(e, (c) => String.fromCharCode(c)).join("")}"`}`), this._logService.logLevel === 0 && this._logService.trace("parsing data (codes)", typeof e == "string" ? e.split("").map((c) => c.charCodeAt(0)) : e), this._parseBuffer.length < e.length && this._parseBuffer.length < ut && (this._parseBuffer = new Uint32Array(Math.min(e.length, ut))), a || this._dirtyRowTracker.clearRange(), e.length > ut) for (let c = l; c < e.length; c += ut) {
			let d = c + ut < e.length ? c + ut : e.length, _ = typeof e == "string" ? this._stringDecoder.decode(e.substring(c, d), this._parseBuffer) : this._utf8Decoder.decode(e.subarray(c, d), this._parseBuffer);
			if (r = this._parser.parse(this._parseBuffer, _)) return this._preserveStack(n, o, _, c), this._logSlowResolvingAsync(r), r;
		}
		else if (!a) {
			let c = typeof e == "string" ? this._stringDecoder.decode(e, this._parseBuffer) : this._utf8Decoder.decode(e, this._parseBuffer);
			if (r = this._parser.parse(this._parseBuffer, c)) return this._preserveStack(n, o, c, 0), this._logSlowResolvingAsync(r), r;
		}
		(this._activeBuffer.x !== n || this._activeBuffer.y !== o) && this._onCursorMove.fire();
		let u = this._dirtyRowTracker.end + (this._bufferService.buffer.ybase - this._bufferService.buffer.ydisp), h = this._dirtyRowTracker.start + (this._bufferService.buffer.ybase - this._bufferService.buffer.ydisp);
		h < this._bufferService.rows && this._onRequestRefreshRows.fire({
			start: Math.min(h, this._bufferService.rows - 1),
			end: Math.min(u, this._bufferService.rows - 1)
		});
	}
	print(e, i, r) {
		let n, o, l = this._charsetService.charset, a = this._optionsService.rawOptions.screenReaderMode, u = this._bufferService.cols, h = this._coreService.decPrivateModes.wraparound, c = this._coreService.modes.insertMode, d = this._curAttrData, _ = this._activeBuffer.lines.get(this._activeBuffer.ybase + this._activeBuffer.y);
		this._dirtyRowTracker.markDirty(this._activeBuffer.y), this._activeBuffer.x && r - i > 0 && _.getWidth(this._activeBuffer.x - 1) === 2 && _.setCellFromCodepoint(this._activeBuffer.x - 1, 0, 1, d);
		let p = this._parser.precedingJoinState;
		for (let m = i; m < r; ++m) {
			if (n = e[m], n < 127 && l) {
				let O = l[String.fromCharCode(n)];
				O && (n = O.charCodeAt(0));
			}
			let f = this._unicodeService.charProperties(n, p);
			o = Ae.extractWidth(f);
			let A = Ae.extractShouldJoin(f), R = A ? Ae.extractWidth(p) : 0;
			if (p = f, a && this._onA11yChar.fire(Ce(n)), this._getCurrentLinkId() && this._oscLinkService.addLineToLink(this._getCurrentLinkId(), this._activeBuffer.ybase + this._activeBuffer.y), this._activeBuffer.x + o - R > u) {
				if (h) {
					let O = _, I = this._activeBuffer.x - R;
					for (this._activeBuffer.x = R, this._activeBuffer.y++, this._activeBuffer.y === this._activeBuffer.scrollBottom + 1 ? (this._activeBuffer.y--, this._bufferService.scroll(this._eraseAttrData(), !0)) : (this._activeBuffer.y >= this._bufferService.rows && (this._activeBuffer.y = this._bufferService.rows - 1), this._activeBuffer.lines.get(this._activeBuffer.ybase + this._activeBuffer.y).isWrapped = !0), _ = this._activeBuffer.lines.get(this._activeBuffer.ybase + this._activeBuffer.y), R > 0 && _ instanceof Ze && _.copyCellsFrom(O, I, 0, R, !1); I < u;) O.setCellFromCodepoint(I++, 0, 1, d);
				} else if (this._activeBuffer.x = u - 1, o === 2) continue;
			}
			if (A && this._activeBuffer.x) {
				let O = _.getWidth(this._activeBuffer.x - 1) ? 1 : 2;
				_.addCodepointToCell(this._activeBuffer.x - O, n, o);
				for (let I = o - R; --I >= 0;) _.setCellFromCodepoint(this._activeBuffer.x++, 0, 0, d);
				continue;
			}
			if (c && (_.insertCells(this._activeBuffer.x, o - R, this._activeBuffer.getNullCell(d)), _.getWidth(u - 1) === 2 && _.setCellFromCodepoint(u - 1, 0, 1, d)), _.setCellFromCodepoint(this._activeBuffer.x++, n, o, d), o > 0) for (; --o;) _.setCellFromCodepoint(this._activeBuffer.x++, 0, 0, d);
		}
		this._parser.precedingJoinState = p, this._activeBuffer.x < u && r - i > 0 && _.getWidth(this._activeBuffer.x) === 0 && !_.hasContent(this._activeBuffer.x) && _.setCellFromCodepoint(this._activeBuffer.x, 0, 1, d), this._dirtyRowTracker.markDirty(this._activeBuffer.y);
	}
	registerCsiHandler(e, i) {
		return e.final === "t" && !e.prefix && !e.intermediates ? this._parser.registerCsiHandler(e, (r) => bl(r.params[0], this._optionsService.rawOptions.windowOptions) ? i(r) : !0) : this._parser.registerCsiHandler(e, i);
	}
	registerDcsHandler(e, i) {
		return this._parser.registerDcsHandler(e, new Xi(i));
	}
	registerEscHandler(e, i) {
		return this._parser.registerEscHandler(e, i);
	}
	registerOscHandler(e, i) {
		return this._parser.registerOscHandler(e, new pe(i));
	}
	bell() {
		return this._onRequestBell.fire(), !0;
	}
	lineFeed() {
		return this._dirtyRowTracker.markDirty(this._activeBuffer.y), this._optionsService.rawOptions.convertEol && (this._activeBuffer.x = 0), this._activeBuffer.y++, this._activeBuffer.y === this._activeBuffer.scrollBottom + 1 ? (this._activeBuffer.y--, this._bufferService.scroll(this._eraseAttrData())) : this._activeBuffer.y >= this._bufferService.rows ? this._activeBuffer.y = this._bufferService.rows - 1 : this._activeBuffer.lines.get(this._activeBuffer.ybase + this._activeBuffer.y).isWrapped = !1, this._activeBuffer.x >= this._bufferService.cols && this._activeBuffer.x--, this._dirtyRowTracker.markDirty(this._activeBuffer.y), this._onLineFeed.fire(), !0;
	}
	carriageReturn() {
		return this._activeBuffer.x = 0, !0;
	}
	backspace() {
		if (!this._coreService.decPrivateModes.reverseWraparound) return this._restrictCursor(), this._activeBuffer.x > 0 && this._activeBuffer.x--, !0;
		if (this._restrictCursor(this._bufferService.cols), this._activeBuffer.x > 0) this._activeBuffer.x--;
		else if (this._activeBuffer.x === 0 && this._activeBuffer.y > this._activeBuffer.scrollTop && this._activeBuffer.y <= this._activeBuffer.scrollBottom && this._activeBuffer.lines.get(this._activeBuffer.ybase + this._activeBuffer.y)?.isWrapped) {
			this._activeBuffer.lines.get(this._activeBuffer.ybase + this._activeBuffer.y).isWrapped = !1, this._activeBuffer.y--, this._activeBuffer.x = this._bufferService.cols - 1;
			let e = this._activeBuffer.lines.get(this._activeBuffer.ybase + this._activeBuffer.y);
			e.hasWidth(this._activeBuffer.x) && !e.hasContent(this._activeBuffer.x) && this._activeBuffer.x--;
		}
		return this._restrictCursor(), !0;
	}
	tab() {
		if (this._activeBuffer.x >= this._bufferService.cols) return !0;
		let e = this._activeBuffer.x;
		return this._activeBuffer.x = this._activeBuffer.nextStop(), this._optionsService.rawOptions.screenReaderMode && this._onA11yTab.fire(this._activeBuffer.x - e), !0;
	}
	shiftOut() {
		return this._charsetService.setgLevel(1), !0;
	}
	shiftIn() {
		return this._charsetService.setgLevel(0), !0;
	}
	_restrictCursor(e = this._bufferService.cols - 1) {
		this._activeBuffer.x = Math.min(e, Math.max(0, this._activeBuffer.x)), this._activeBuffer.y = this._coreService.decPrivateModes.origin ? Math.min(this._activeBuffer.scrollBottom, Math.max(this._activeBuffer.scrollTop, this._activeBuffer.y)) : Math.min(this._bufferService.rows - 1, Math.max(0, this._activeBuffer.y)), this._dirtyRowTracker.markDirty(this._activeBuffer.y);
	}
	_setCursor(e, i) {
		this._dirtyRowTracker.markDirty(this._activeBuffer.y), this._coreService.decPrivateModes.origin ? (this._activeBuffer.x = e, this._activeBuffer.y = this._activeBuffer.scrollTop + i) : (this._activeBuffer.x = e, this._activeBuffer.y = i), this._restrictCursor(), this._dirtyRowTracker.markDirty(this._activeBuffer.y);
	}
	_moveCursor(e, i) {
		this._restrictCursor(), this._setCursor(this._activeBuffer.x + e, this._activeBuffer.y + i);
	}
	cursorUp(e) {
		let i = this._activeBuffer.y - this._activeBuffer.scrollTop;
		return i >= 0 ? this._moveCursor(0, -Math.min(i, e.params[0] || 1)) : this._moveCursor(0, -(e.params[0] || 1)), !0;
	}
	cursorDown(e) {
		let i = this._activeBuffer.scrollBottom - this._activeBuffer.y;
		return i >= 0 ? this._moveCursor(0, Math.min(i, e.params[0] || 1)) : this._moveCursor(0, e.params[0] || 1), !0;
	}
	cursorForward(e) {
		return this._moveCursor(e.params[0] || 1, 0), !0;
	}
	cursorBackward(e) {
		return this._moveCursor(-(e.params[0] || 1), 0), !0;
	}
	cursorNextLine(e) {
		return this.cursorDown(e), this._activeBuffer.x = 0, !0;
	}
	cursorPrecedingLine(e) {
		return this.cursorUp(e), this._activeBuffer.x = 0, !0;
	}
	cursorCharAbsolute(e) {
		return this._setCursor((e.params[0] || 1) - 1, this._activeBuffer.y), !0;
	}
	cursorPosition(e) {
		return this._setCursor(e.length >= 2 ? (e.params[1] || 1) - 1 : 0, (e.params[0] || 1) - 1), !0;
	}
	charPosAbsolute(e) {
		return this._setCursor((e.params[0] || 1) - 1, this._activeBuffer.y), !0;
	}
	hPositionRelative(e) {
		return this._moveCursor(e.params[0] || 1, 0), !0;
	}
	linePosAbsolute(e) {
		return this._setCursor(this._activeBuffer.x, (e.params[0] || 1) - 1), !0;
	}
	vPositionRelative(e) {
		return this._moveCursor(0, e.params[0] || 1), !0;
	}
	hVPosition(e) {
		return this.cursorPosition(e), !0;
	}
	tabClear(e) {
		let i = e.params[0];
		return i === 0 ? delete this._activeBuffer.tabs[this._activeBuffer.x] : i === 3 && (this._activeBuffer.tabs = {}), !0;
	}
	cursorForwardTab(e) {
		if (this._activeBuffer.x >= this._bufferService.cols) return !0;
		let i = e.params[0] || 1;
		for (; i--;) this._activeBuffer.x = this._activeBuffer.nextStop();
		return !0;
	}
	cursorBackwardTab(e) {
		if (this._activeBuffer.x >= this._bufferService.cols) return !0;
		let i = e.params[0] || 1;
		for (; i--;) this._activeBuffer.x = this._activeBuffer.prevStop();
		return !0;
	}
	selectProtected(e) {
		let i = e.params[0];
		return i === 1 && (this._curAttrData.bg |= 536870912), (i === 2 || i === 0) && (this._curAttrData.bg &= -536870913), !0;
	}
	_eraseInBufferLine(e, i, r, n = !1, o = !1) {
		let l = this._activeBuffer.lines.get(this._activeBuffer.ybase + e);
		l.replaceCells(i, r, this._activeBuffer.getNullCell(this._eraseAttrData()), o), n && (l.isWrapped = !1);
	}
	_resetBufferLine(e, i = !1) {
		let r = this._activeBuffer.lines.get(this._activeBuffer.ybase + e);
		r && (r.fill(this._activeBuffer.getNullCell(this._eraseAttrData()), i), this._bufferService.buffer.clearMarkers(this._activeBuffer.ybase + e), r.isWrapped = !1);
	}
	eraseInDisplay(e, i = !1) {
		this._restrictCursor(this._bufferService.cols);
		let r;
		switch (e.params[0]) {
			case 0:
				for (r = this._activeBuffer.y, this._dirtyRowTracker.markDirty(r), this._eraseInBufferLine(r++, this._activeBuffer.x, this._bufferService.cols, this._activeBuffer.x === 0, i); r < this._bufferService.rows; r++) this._resetBufferLine(r, i);
				this._dirtyRowTracker.markDirty(r);
				break;
			case 1:
				for (r = this._activeBuffer.y, this._dirtyRowTracker.markDirty(r), this._eraseInBufferLine(r, 0, this._activeBuffer.x + 1, !0, i), this._activeBuffer.x + 1 >= this._bufferService.cols && (this._activeBuffer.lines.get(r + 1).isWrapped = !1); r--;) this._resetBufferLine(r, i);
				this._dirtyRowTracker.markDirty(0);
				break;
			case 2:
				if (this._optionsService.rawOptions.scrollOnEraseInDisplay) {
					for (r = this._bufferService.rows, this._dirtyRowTracker.markRangeDirty(0, r - 1); r-- && !this._activeBuffer.lines.get(this._activeBuffer.ybase + r)?.getTrimmedLength(););
					for (; r >= 0; r--) this._bufferService.scroll(this._eraseAttrData());
				} else {
					for (r = this._bufferService.rows, this._dirtyRowTracker.markDirty(r - 1); r--;) this._resetBufferLine(r, i);
					this._dirtyRowTracker.markDirty(0);
				}
				break;
			case 3:
				let n = this._activeBuffer.lines.length - this._bufferService.rows;
				n > 0 && (this._activeBuffer.lines.trimStart(n), this._activeBuffer.ybase = Math.max(this._activeBuffer.ybase - n, 0), this._activeBuffer.ydisp = Math.max(this._activeBuffer.ydisp - n, 0), this._onScroll.fire(0));
		}
		return !0;
	}
	eraseInLine(e, i = !1) {
		switch (this._restrictCursor(this._bufferService.cols), e.params[0]) {
			case 0:
				this._eraseInBufferLine(this._activeBuffer.y, this._activeBuffer.x, this._bufferService.cols, this._activeBuffer.x === 0, i);
				break;
			case 1:
				this._eraseInBufferLine(this._activeBuffer.y, 0, this._activeBuffer.x + 1, !1, i);
				break;
			case 2: this._eraseInBufferLine(this._activeBuffer.y, 0, this._bufferService.cols, !0, i);
		}
		return this._dirtyRowTracker.markDirty(this._activeBuffer.y), !0;
	}
	insertLines(e) {
		this._restrictCursor();
		let i = e.params[0] || 1;
		if (this._activeBuffer.y > this._activeBuffer.scrollBottom || this._activeBuffer.y < this._activeBuffer.scrollTop) return !0;
		let r = this._activeBuffer.ybase + this._activeBuffer.y, n = this._bufferService.rows - 1 - this._activeBuffer.scrollBottom, o = this._bufferService.rows - 1 + this._activeBuffer.ybase - n + 1;
		for (; i--;) this._activeBuffer.lines.splice(o - 1, 1), this._activeBuffer.lines.splice(r, 0, this._activeBuffer.getBlankLine(this._eraseAttrData()));
		return this._dirtyRowTracker.markRangeDirty(this._activeBuffer.y, this._activeBuffer.scrollBottom), this._activeBuffer.x = 0, !0;
	}
	deleteLines(e) {
		this._restrictCursor();
		let i = e.params[0] || 1;
		if (this._activeBuffer.y > this._activeBuffer.scrollBottom || this._activeBuffer.y < this._activeBuffer.scrollTop) return !0;
		let r = this._activeBuffer.ybase + this._activeBuffer.y, n;
		for (n = this._bufferService.rows - 1 - this._activeBuffer.scrollBottom, n = this._bufferService.rows - 1 + this._activeBuffer.ybase - n; i--;) this._activeBuffer.lines.splice(r, 1), this._activeBuffer.lines.splice(n, 0, this._activeBuffer.getBlankLine(this._eraseAttrData()));
		return this._dirtyRowTracker.markRangeDirty(this._activeBuffer.y, this._activeBuffer.scrollBottom), this._activeBuffer.x = 0, !0;
	}
	insertChars(e) {
		this._restrictCursor();
		let i = this._activeBuffer.lines.get(this._activeBuffer.ybase + this._activeBuffer.y);
		return i && (i.insertCells(this._activeBuffer.x, e.params[0] || 1, this._activeBuffer.getNullCell(this._eraseAttrData())), this._dirtyRowTracker.markDirty(this._activeBuffer.y)), !0;
	}
	deleteChars(e) {
		this._restrictCursor();
		let i = this._activeBuffer.lines.get(this._activeBuffer.ybase + this._activeBuffer.y);
		return i && (i.deleteCells(this._activeBuffer.x, e.params[0] || 1, this._activeBuffer.getNullCell(this._eraseAttrData())), this._dirtyRowTracker.markDirty(this._activeBuffer.y)), !0;
	}
	scrollUp(e) {
		let i = e.params[0] || 1;
		for (; i--;) this._activeBuffer.lines.splice(this._activeBuffer.ybase + this._activeBuffer.scrollTop, 1), this._activeBuffer.lines.splice(this._activeBuffer.ybase + this._activeBuffer.scrollBottom, 0, this._activeBuffer.getBlankLine(this._eraseAttrData()));
		return this._dirtyRowTracker.markRangeDirty(this._activeBuffer.scrollTop, this._activeBuffer.scrollBottom), !0;
	}
	scrollDown(e) {
		let i = e.params[0] || 1;
		for (; i--;) this._activeBuffer.lines.splice(this._activeBuffer.ybase + this._activeBuffer.scrollBottom, 1), this._activeBuffer.lines.splice(this._activeBuffer.ybase + this._activeBuffer.scrollTop, 0, this._activeBuffer.getBlankLine(X));
		return this._dirtyRowTracker.markRangeDirty(this._activeBuffer.scrollTop, this._activeBuffer.scrollBottom), !0;
	}
	scrollLeft(e) {
		if (this._activeBuffer.y > this._activeBuffer.scrollBottom || this._activeBuffer.y < this._activeBuffer.scrollTop) return !0;
		let i = e.params[0] || 1;
		for (let r = this._activeBuffer.scrollTop; r <= this._activeBuffer.scrollBottom; ++r) {
			let n = this._activeBuffer.lines.get(this._activeBuffer.ybase + r);
			n.deleteCells(0, i, this._activeBuffer.getNullCell(this._eraseAttrData())), n.isWrapped = !1;
		}
		return this._dirtyRowTracker.markRangeDirty(this._activeBuffer.scrollTop, this._activeBuffer.scrollBottom), !0;
	}
	scrollRight(e) {
		if (this._activeBuffer.y > this._activeBuffer.scrollBottom || this._activeBuffer.y < this._activeBuffer.scrollTop) return !0;
		let i = e.params[0] || 1;
		for (let r = this._activeBuffer.scrollTop; r <= this._activeBuffer.scrollBottom; ++r) {
			let n = this._activeBuffer.lines.get(this._activeBuffer.ybase + r);
			n.insertCells(0, i, this._activeBuffer.getNullCell(this._eraseAttrData())), n.isWrapped = !1;
		}
		return this._dirtyRowTracker.markRangeDirty(this._activeBuffer.scrollTop, this._activeBuffer.scrollBottom), !0;
	}
	insertColumns(e) {
		if (this._activeBuffer.y > this._activeBuffer.scrollBottom || this._activeBuffer.y < this._activeBuffer.scrollTop) return !0;
		let i = e.params[0] || 1;
		for (let r = this._activeBuffer.scrollTop; r <= this._activeBuffer.scrollBottom; ++r) {
			let n = this._activeBuffer.lines.get(this._activeBuffer.ybase + r);
			n.insertCells(this._activeBuffer.x, i, this._activeBuffer.getNullCell(this._eraseAttrData())), n.isWrapped = !1;
		}
		return this._dirtyRowTracker.markRangeDirty(this._activeBuffer.scrollTop, this._activeBuffer.scrollBottom), !0;
	}
	deleteColumns(e) {
		if (this._activeBuffer.y > this._activeBuffer.scrollBottom || this._activeBuffer.y < this._activeBuffer.scrollTop) return !0;
		let i = e.params[0] || 1;
		for (let r = this._activeBuffer.scrollTop; r <= this._activeBuffer.scrollBottom; ++r) {
			let n = this._activeBuffer.lines.get(this._activeBuffer.ybase + r);
			n.deleteCells(this._activeBuffer.x, i, this._activeBuffer.getNullCell(this._eraseAttrData())), n.isWrapped = !1;
		}
		return this._dirtyRowTracker.markRangeDirty(this._activeBuffer.scrollTop, this._activeBuffer.scrollBottom), !0;
	}
	eraseChars(e) {
		this._restrictCursor();
		let i = this._activeBuffer.lines.get(this._activeBuffer.ybase + this._activeBuffer.y);
		return i && (i.replaceCells(this._activeBuffer.x, this._activeBuffer.x + (e.params[0] || 1), this._activeBuffer.getNullCell(this._eraseAttrData())), this._dirtyRowTracker.markDirty(this._activeBuffer.y)), !0;
	}
	repeatPrecedingCharacter(e) {
		let i = this._parser.precedingJoinState;
		if (!i) return !0;
		let r = e.params[0] || 1, n = Ae.extractWidth(i), o = this._activeBuffer.x - n, a = this._activeBuffer.lines.get(this._activeBuffer.ybase + this._activeBuffer.y).getString(o), u = new Uint32Array(a.length * r), h = 0;
		for (let d = 0; d < a.length;) {
			let _ = a.codePointAt(d) || 0;
			u[h++] = _, d += _ > 65535 ? 2 : 1;
		}
		let c = h;
		for (let d = 1; d < r; ++d) u.copyWithin(c, 0, h), c += h;
		return this.print(u, 0, c), !0;
	}
	sendDeviceAttributesPrimary(e) {
		return e.params[0] > 0 || (this._is("xterm") || this._is("rxvt-unicode") || this._is("screen") ? this._coreService.triggerDataEvent(b.ESC + "[?1;2c") : this._is("linux") && this._coreService.triggerDataEvent(b.ESC + "[?6c")), !0;
	}
	sendDeviceAttributesSecondary(e) {
		return e.params[0] > 0 || (this._is("xterm") ? this._coreService.triggerDataEvent(b.ESC + "[>0;276;0c") : this._is("rxvt-unicode") ? this._coreService.triggerDataEvent(b.ESC + "[>85;95;0c") : this._is("linux") ? this._coreService.triggerDataEvent(e.params[0] + "c") : this._is("screen") && this._coreService.triggerDataEvent(b.ESC + "[>83;40003;0c")), !0;
	}
	_is(e) {
		return (this._optionsService.rawOptions.termName + "").indexOf(e) === 0;
	}
	setMode(e) {
		for (let i = 0; i < e.length; i++) switch (e.params[i]) {
			case 4:
				this._coreService.modes.insertMode = !0;
				break;
			case 20: this._optionsService.options.convertEol = !0;
		}
		return !0;
	}
	setModePrivate(e) {
		for (let i = 0; i < e.length; i++) switch (e.params[i]) {
			case 1:
				this._coreService.decPrivateModes.applicationCursorKeys = !0;
				break;
			case 2:
				this._charsetService.setgCharset(0, Je), this._charsetService.setgCharset(1, Je), this._charsetService.setgCharset(2, Je), this._charsetService.setgCharset(3, Je);
				break;
			case 3:
				this._optionsService.rawOptions.windowOptions.setWinLines && (this._bufferService.resize(132, this._bufferService.rows), this._onRequestReset.fire());
				break;
			case 6:
				this._coreService.decPrivateModes.origin = !0, this._setCursor(0, 0);
				break;
			case 7:
				this._coreService.decPrivateModes.wraparound = !0;
				break;
			case 12:
				this._optionsService.options.cursorBlink = !0;
				break;
			case 45:
				this._coreService.decPrivateModes.reverseWraparound = !0;
				break;
			case 66:
				this._logService.debug("Serial port requested application keypad."), this._coreService.decPrivateModes.applicationKeypad = !0, this._onRequestSyncScrollBar.fire();
				break;
			case 9:
				this._coreMouseService.activeProtocol = "X10";
				break;
			case 1e3:
				this._coreMouseService.activeProtocol = "VT200";
				break;
			case 1002:
				this._coreMouseService.activeProtocol = "DRAG";
				break;
			case 1003:
				this._coreMouseService.activeProtocol = "ANY";
				break;
			case 1004:
				this._coreService.decPrivateModes.sendFocus = !0, this._onRequestSendFocus.fire();
				break;
			case 1005:
				this._logService.debug("DECSET 1005 not supported (see #2507)");
				break;
			case 1006:
				this._coreMouseService.activeEncoding = "SGR";
				break;
			case 1015:
				this._logService.debug("DECSET 1015 not supported (see #2507)");
				break;
			case 1016:
				this._coreMouseService.activeEncoding = "SGR_PIXELS";
				break;
			case 25:
				this._coreService.isCursorHidden = !1;
				break;
			case 1048:
				this.saveCursor();
				break;
			case 1049: this.saveCursor();
			case 47:
			case 1047:
				this._bufferService.buffers.activateAltBuffer(this._eraseAttrData()), this._coreService.isCursorInitialized = !0, this._onRequestRefreshRows.fire(void 0), this._onRequestSyncScrollBar.fire();
				break;
			case 2004:
				this._coreService.decPrivateModes.bracketedPasteMode = !0;
				break;
			case 2026: this._coreService.decPrivateModes.synchronizedOutput = !0;
		}
		return !0;
	}
	resetMode(e) {
		for (let i = 0; i < e.length; i++) switch (e.params[i]) {
			case 4:
				this._coreService.modes.insertMode = !1;
				break;
			case 20: this._optionsService.options.convertEol = !1;
		}
		return !0;
	}
	resetModePrivate(e) {
		for (let i = 0; i < e.length; i++) switch (e.params[i]) {
			case 1:
				this._coreService.decPrivateModes.applicationCursorKeys = !1;
				break;
			case 3:
				this._optionsService.rawOptions.windowOptions.setWinLines && (this._bufferService.resize(80, this._bufferService.rows), this._onRequestReset.fire());
				break;
			case 6:
				this._coreService.decPrivateModes.origin = !1, this._setCursor(0, 0);
				break;
			case 7:
				this._coreService.decPrivateModes.wraparound = !1;
				break;
			case 12:
				this._optionsService.options.cursorBlink = !1;
				break;
			case 45:
				this._coreService.decPrivateModes.reverseWraparound = !1;
				break;
			case 66:
				this._logService.debug("Switching back to normal keypad."), this._coreService.decPrivateModes.applicationKeypad = !1, this._onRequestSyncScrollBar.fire();
				break;
			case 9:
			case 1e3:
			case 1002:
			case 1003:
				this._coreMouseService.activeProtocol = "NONE";
				break;
			case 1004:
				this._coreService.decPrivateModes.sendFocus = !1;
				break;
			case 1005:
				this._logService.debug("DECRST 1005 not supported (see #2507)");
				break;
			case 1006:
				this._coreMouseService.activeEncoding = "DEFAULT";
				break;
			case 1015:
				this._logService.debug("DECRST 1015 not supported (see #2507)");
				break;
			case 1016:
				this._coreMouseService.activeEncoding = "DEFAULT";
				break;
			case 25:
				this._coreService.isCursorHidden = !0;
				break;
			case 1048:
				this.restoreCursor();
				break;
			case 1049:
			case 47:
			case 1047:
				this._bufferService.buffers.activateNormalBuffer(), e.params[i] === 1049 && this.restoreCursor(), this._coreService.isCursorInitialized = !0, this._onRequestRefreshRows.fire(void 0), this._onRequestSyncScrollBar.fire();
				break;
			case 2004:
				this._coreService.decPrivateModes.bracketedPasteMode = !1;
				break;
			case 2026: this._coreService.decPrivateModes.synchronizedOutput = !1, this._onRequestRefreshRows.fire(void 0);
		}
		return !0;
	}
	requestMode(e, i) {
		let r;
		((P) => (P[P.NOT_RECOGNIZED = 0] = "NOT_RECOGNIZED", P[P.SET = 1] = "SET", P[P.RESET = 2] = "RESET", P[P.PERMANENTLY_SET = 3] = "PERMANENTLY_SET", P[P.PERMANENTLY_RESET = 4] = "PERMANENTLY_RESET"))(r ||= {});
		let n = this._coreService.decPrivateModes, { activeProtocol: o, activeEncoding: l } = this._coreMouseService, a = this._coreService, { buffers: u, cols: h } = this._bufferService, { active: c, alt: d } = u, _ = this._optionsService.rawOptions, p = (A, R) => (a.triggerDataEvent(`${b.ESC}[${i ? "" : "?"}${A};${R}$y`), !0), m = (A) => A ? 1 : 2, f = e.params[0];
		return i ? f === 2 ? p(f, 4) : f === 4 ? p(f, m(a.modes.insertMode)) : f === 12 ? p(f, 3) : f === 20 ? p(f, m(_.convertEol)) : p(f, 0) : f === 1 ? p(f, m(n.applicationCursorKeys)) : f === 3 ? p(f, _.windowOptions.setWinLines ? h === 80 ? 2 : h === 132 ? 1 : 0 : 0) : f === 6 ? p(f, m(n.origin)) : f === 7 ? p(f, m(n.wraparound)) : f === 8 ? p(f, 3) : f === 9 ? p(f, m(o === "X10")) : f === 12 ? p(f, m(_.cursorBlink)) : f === 25 ? p(f, m(!a.isCursorHidden)) : f === 45 ? p(f, m(n.reverseWraparound)) : f === 66 ? p(f, m(n.applicationKeypad)) : f === 67 ? p(f, 4) : f === 1e3 ? p(f, m(o === "VT200")) : f === 1002 ? p(f, m(o === "DRAG")) : f === 1003 ? p(f, m(o === "ANY")) : f === 1004 ? p(f, m(n.sendFocus)) : f === 1005 ? p(f, 4) : f === 1006 ? p(f, m(l === "SGR")) : f === 1015 ? p(f, 4) : f === 1016 ? p(f, m(l === "SGR_PIXELS")) : f === 1048 ? p(f, 1) : f === 47 || f === 1047 || f === 1049 ? p(f, m(c === d)) : f === 2004 ? p(f, m(n.bracketedPasteMode)) : f === 2026 ? p(f, m(n.synchronizedOutput)) : p(f, 0);
	}
	_updateAttrColor(e, i, r, n, o) {
		return i === 2 ? (e |= 50331648, e &= -16777216, e |= De.fromColorRGB([
			r,
			n,
			o
		])) : i === 5 && (e &= -50331904, e |= 33554432 | r & 255), e;
	}
	_extractColor(e, i, r) {
		let n = [
			0,
			0,
			-1,
			0,
			0,
			0
		], o = 0, l = 0;
		do {
			if (n[l + o] = e.params[i + l], e.hasSubParams(i + l)) {
				let a = e.getSubParams(i + l), u = 0;
				do
					n[1] === 5 && (o = 1), n[l + u + 1 + o] = a[u];
				while (++u < a.length && u + l + 1 + o < n.length);
				break;
			}
			if (n[1] === 5 && l + o >= 2 || n[1] === 2 && l + o >= 5) break;
			n[1] && (o = 1);
		} while (++l + i < e.length && l + o < n.length);
		for (let a = 2; a < n.length; ++a) n[a] === -1 && (n[a] = 0);
		switch (n[0]) {
			case 38:
				r.fg = this._updateAttrColor(r.fg, n[1], n[3], n[4], n[5]);
				break;
			case 48:
				r.bg = this._updateAttrColor(r.bg, n[1], n[3], n[4], n[5]);
				break;
			case 58: r.extended = r.extended.clone(), r.extended.underlineColor = this._updateAttrColor(r.extended.underlineColor, n[1], n[3], n[4], n[5]);
		}
		return l;
	}
	_processUnderline(e, i) {
		i.extended = i.extended.clone(), (!~e || e > 5) && (e = 1), i.extended.underlineStyle = e, i.fg |= 268435456, e === 0 && (i.fg &= -268435457), i.updateExtended();
	}
	_processSGR0(e) {
		e.fg = X.fg, e.bg = X.bg, e.extended = e.extended.clone(), e.extended.underlineStyle = 0, e.extended.underlineColor &= -67108864, e.updateExtended();
	}
	charAttributes(e) {
		if (e.length === 1 && e.params[0] === 0) return this._processSGR0(this._curAttrData), !0;
		let i = e.length, r, n = this._curAttrData;
		for (let o = 0; o < i; o++) r = e.params[o], r >= 30 && r <= 37 ? (n.fg &= -50331904, n.fg |= 16777216 | r - 30) : r >= 40 && r <= 47 ? (n.bg &= -50331904, n.bg |= 16777216 | r - 40) : r >= 90 && r <= 97 ? (n.fg &= -50331904, n.fg |= r - 90 | 16777224) : r >= 100 && r <= 107 ? (n.bg &= -50331904, n.bg |= r - 100 | 16777224) : r === 0 ? this._processSGR0(n) : r === 1 ? n.fg |= 134217728 : r === 3 ? n.bg |= 67108864 : r === 4 ? (n.fg |= 268435456, this._processUnderline(e.hasSubParams(o) ? e.getSubParams(o)[0] : 1, n)) : r === 5 ? n.fg |= 536870912 : r === 7 ? n.fg |= 67108864 : r === 8 ? n.fg |= 1073741824 : r === 9 ? n.fg |= 2147483648 : r === 2 ? n.bg |= 134217728 : r === 21 ? this._processUnderline(2, n) : r === 22 ? (n.fg &= -134217729, n.bg &= -134217729) : r === 23 ? n.bg &= -67108865 : r === 24 ? (n.fg &= -268435457, this._processUnderline(0, n)) : r === 25 ? n.fg &= -536870913 : r === 27 ? n.fg &= -67108865 : r === 28 ? n.fg &= -1073741825 : r === 29 ? n.fg &= 2147483647 : r === 39 ? (n.fg &= -67108864, n.fg |= X.fg & 16777215) : r === 49 ? (n.bg &= -67108864, n.bg |= X.bg & 16777215) : r === 38 || r === 48 || r === 58 ? o += this._extractColor(e, o, n) : r === 53 ? n.bg |= 1073741824 : r === 55 ? n.bg &= -1073741825 : r === 59 ? (n.extended = n.extended.clone(), n.extended.underlineColor = -1, n.updateExtended()) : r === 100 ? (n.fg &= -67108864, n.fg |= X.fg & 16777215, n.bg &= -67108864, n.bg |= X.bg & 16777215) : this._logService.debug("Unknown SGR attribute: %d.", r);
		return !0;
	}
	deviceStatus(e) {
		switch (e.params[0]) {
			case 5:
				this._coreService.triggerDataEvent(`${b.ESC}[0n`);
				break;
			case 6:
				let i = this._activeBuffer.y + 1, r = this._activeBuffer.x + 1;
				this._coreService.triggerDataEvent(`${b.ESC}[${i};${r}R`);
		}
		return !0;
	}
	deviceStatusPrivate(e) {
		switch (e.params[0]) {
			case 6:
				let i = this._activeBuffer.y + 1, r = this._activeBuffer.x + 1;
				this._coreService.triggerDataEvent(`${b.ESC}[?${i};${r}R`);
		}
		return !0;
	}
	softReset(e) {
		return this._coreService.isCursorHidden = !1, this._onRequestSyncScrollBar.fire(), this._activeBuffer.scrollTop = 0, this._activeBuffer.scrollBottom = this._bufferService.rows - 1, this._curAttrData = X.clone(), this._coreService.reset(), this._charsetService.reset(), this._activeBuffer.savedX = 0, this._activeBuffer.savedY = this._activeBuffer.ybase, this._activeBuffer.savedCurAttrData.fg = this._curAttrData.fg, this._activeBuffer.savedCurAttrData.bg = this._curAttrData.bg, this._activeBuffer.savedCharset = this._charsetService.charset, this._coreService.decPrivateModes.origin = !1, !0;
	}
	setCursorStyle(e) {
		let i = e.length === 0 ? 1 : e.params[0];
		if (i === 0) this._coreService.decPrivateModes.cursorStyle = void 0, this._coreService.decPrivateModes.cursorBlink = void 0;
		else {
			switch (i) {
				case 1:
				case 2:
					this._coreService.decPrivateModes.cursorStyle = "block";
					break;
				case 3:
				case 4:
					this._coreService.decPrivateModes.cursorStyle = "underline";
					break;
				case 5:
				case 6: this._coreService.decPrivateModes.cursorStyle = "bar";
			}
			let r = i % 2 === 1;
			this._coreService.decPrivateModes.cursorBlink = r;
		}
		return !0;
	}
	setScrollRegion(e) {
		let i = e.params[0] || 1, r;
		return (e.length < 2 || (r = e.params[1]) > this._bufferService.rows || r === 0) && (r = this._bufferService.rows), r > i && (this._activeBuffer.scrollTop = i - 1, this._activeBuffer.scrollBottom = r - 1, this._setCursor(0, 0)), !0;
	}
	windowOptions(e) {
		if (!bl(e.params[0], this._optionsService.rawOptions.windowOptions)) return !0;
		let i = e.length > 1 ? e.params[1] : 0;
		switch (e.params[0]) {
			case 14:
				i !== 2 && this._onRequestWindowsOptionsReport.fire(0);
				break;
			case 16:
				this._onRequestWindowsOptionsReport.fire(1);
				break;
			case 18:
				this._bufferService && this._coreService.triggerDataEvent(`${b.ESC}[8;${this._bufferService.rows};${this._bufferService.cols}t`);
				break;
			case 22:
				(i === 0 || i === 2) && (this._windowTitleStack.push(this._windowTitle), this._windowTitleStack.length > _l && this._windowTitleStack.shift()), (i === 0 || i === 1) && (this._iconNameStack.push(this._iconName), this._iconNameStack.length > _l && this._iconNameStack.shift());
				break;
			case 23: (i === 0 || i === 2) && this._windowTitleStack.length && this.setTitle(this._windowTitleStack.pop()), (i === 0 || i === 1) && this._iconNameStack.length && this.setIconName(this._iconNameStack.pop());
		}
		return !0;
	}
	saveCursor(e) {
		return this._activeBuffer.savedX = this._activeBuffer.x, this._activeBuffer.savedY = this._activeBuffer.ybase + this._activeBuffer.y, this._activeBuffer.savedCurAttrData.fg = this._curAttrData.fg, this._activeBuffer.savedCurAttrData.bg = this._curAttrData.bg, this._activeBuffer.savedCharset = this._charsetService.charset, !0;
	}
	restoreCursor(e) {
		return this._activeBuffer.x = this._activeBuffer.savedX || 0, this._activeBuffer.y = Math.max(this._activeBuffer.savedY - this._activeBuffer.ybase, 0), this._curAttrData.fg = this._activeBuffer.savedCurAttrData.fg, this._curAttrData.bg = this._activeBuffer.savedCurAttrData.bg, this._charsetService.charset = this._savedCharset, this._activeBuffer.savedCharset && (this._charsetService.charset = this._activeBuffer.savedCharset), this._restrictCursor(), !0;
	}
	setTitle(e) {
		return this._windowTitle = e, this._onTitleChange.fire(e), !0;
	}
	setIconName(e) {
		return this._iconName = e, !0;
	}
	setOrReportIndexedColor(e) {
		let i = [], r = e.split(";");
		for (; r.length > 1;) {
			let n = r.shift(), o = r.shift();
			if (/^\d+$/.exec(n)) {
				let l = parseInt(n);
				if (Sl(l)) if (o === "?") i.push({
					type: 0,
					index: l
				});
				else {
					let a = Ws(o);
					a && i.push({
						type: 1,
						index: l,
						color: a
					});
				}
			}
		}
		return i.length && this._onColor.fire(i), !0;
	}
	setHyperlink(e) {
		let i = e.indexOf(";");
		if (i === -1) return !0;
		let r = e.slice(0, i).trim(), n = e.slice(i + 1);
		return n ? this._createHyperlink(r, n) : r.trim() ? !1 : this._finishHyperlink();
	}
	_createHyperlink(e, i) {
		this._getCurrentLinkId() && this._finishHyperlink();
		let r = e.split(":"), n, o = r.findIndex((l) => l.startsWith("id="));
		return o !== -1 && (n = r[o].slice(3) || void 0), this._curAttrData.extended = this._curAttrData.extended.clone(), this._curAttrData.extended.urlId = this._oscLinkService.registerLink({
			id: n,
			uri: i
		}), this._curAttrData.updateExtended(), !0;
	}
	_finishHyperlink() {
		return this._curAttrData.extended = this._curAttrData.extended.clone(), this._curAttrData.extended.urlId = 0, this._curAttrData.updateExtended(), !0;
	}
	_setOrReportSpecialColor(e, i) {
		let r = e.split(";");
		for (let n = 0; n < r.length && !(i >= this._specialColors.length); ++n, ++i) if (r[n] === "?") this._onColor.fire([{
			type: 0,
			index: this._specialColors[i]
		}]);
		else {
			let o = Ws(r[n]);
			o && this._onColor.fire([{
				type: 1,
				index: this._specialColors[i],
				color: o
			}]);
		}
		return !0;
	}
	setOrReportFgColor(e) {
		return this._setOrReportSpecialColor(e, 0);
	}
	setOrReportBgColor(e) {
		return this._setOrReportSpecialColor(e, 1);
	}
	setOrReportCursorColor(e) {
		return this._setOrReportSpecialColor(e, 2);
	}
	restoreIndexedColor(e) {
		if (!e) return this._onColor.fire([{ type: 2 }]), !0;
		let i = [], r = e.split(";");
		for (let n = 0; n < r.length; ++n) if (/^\d+$/.exec(r[n])) {
			let o = parseInt(r[n]);
			Sl(o) && i.push({
				type: 2,
				index: o
			});
		}
		return i.length && this._onColor.fire(i), !0;
	}
	restoreFgColor(e) {
		return this._onColor.fire([{
			type: 2,
			index: 256
		}]), !0;
	}
	restoreBgColor(e) {
		return this._onColor.fire([{
			type: 2,
			index: 257
		}]), !0;
	}
	restoreCursorColor(e) {
		return this._onColor.fire([{
			type: 2,
			index: 258
		}]), !0;
	}
	nextLine() {
		return this._activeBuffer.x = 0, this.index(), !0;
	}
	keypadApplicationMode() {
		return this._logService.debug("Serial port requested application keypad."), this._coreService.decPrivateModes.applicationKeypad = !0, this._onRequestSyncScrollBar.fire(), !0;
	}
	keypadNumericMode() {
		return this._logService.debug("Switching back to normal keypad."), this._coreService.decPrivateModes.applicationKeypad = !1, this._onRequestSyncScrollBar.fire(), !0;
	}
	selectDefaultCharset() {
		return this._charsetService.setgLevel(0), this._charsetService.setgCharset(0, Je), !0;
	}
	selectCharset(e) {
		return e.length !== 2 ? (this.selectDefaultCharset(), !0) : (e[0] === "/" || this._charsetService.setgCharset(mc[e[0]], ne[e[1]] || Je), !0);
	}
	index() {
		return this._restrictCursor(), this._activeBuffer.y++, this._activeBuffer.y === this._activeBuffer.scrollBottom + 1 ? (this._activeBuffer.y--, this._bufferService.scroll(this._eraseAttrData())) : this._activeBuffer.y >= this._bufferService.rows && (this._activeBuffer.y = this._bufferService.rows - 1), this._restrictCursor(), !0;
	}
	tabSet() {
		return this._activeBuffer.tabs[this._activeBuffer.x] = !0, !0;
	}
	reverseIndex() {
		if (this._restrictCursor(), this._activeBuffer.y === this._activeBuffer.scrollTop) {
			let e = this._activeBuffer.scrollBottom - this._activeBuffer.scrollTop;
			this._activeBuffer.lines.shiftElements(this._activeBuffer.ybase + this._activeBuffer.y, e, 1), this._activeBuffer.lines.set(this._activeBuffer.ybase + this._activeBuffer.y, this._activeBuffer.getBlankLine(this._eraseAttrData())), this._dirtyRowTracker.markRangeDirty(this._activeBuffer.scrollTop, this._activeBuffer.scrollBottom);
		} else this._activeBuffer.y--, this._restrictCursor();
		return !0;
	}
	fullReset() {
		return this._parser.reset(), this._onRequestReset.fire(), !0;
	}
	reset() {
		this._curAttrData = X.clone(), this._eraseAttrDataInternal = X.clone();
	}
	_eraseAttrData() {
		return this._eraseAttrDataInternal.bg &= -67108864, this._eraseAttrDataInternal.bg |= this._curAttrData.bg & 67108863, this._eraseAttrDataInternal;
	}
	setgLevel(e) {
		return this._charsetService.setgLevel(e), !0;
	}
	screenAlignmentPattern() {
		let e = new q();
		e.content = 4194373, e.fg = this._curAttrData.fg, e.bg = this._curAttrData.bg, this._setCursor(0, 0);
		for (let i = 0; i < this._bufferService.rows; ++i) {
			let r = this._activeBuffer.ybase + this._activeBuffer.y + i, n = this._activeBuffer.lines.get(r);
			n && (n.fill(e), n.isWrapped = !1);
		}
		return this._dirtyRowTracker.markAllDirty(), this._setCursor(0, 0), !0;
	}
	requestStatusString(e, i) {
		let r = (a) => (this._coreService.triggerDataEvent(`${b.ESC}${a}${b.ESC}\\`), !0), n = this._bufferService.buffer, o = this._optionsService.rawOptions;
		return r(e === "\"q" ? `P1$r${this._curAttrData.isProtected() ? 1 : 0}"q` : e === "\"p" ? "P1$r61;1\"p" : e === "r" ? `P1$r${n.scrollTop + 1};${n.scrollBottom + 1}r` : e === "m" ? "P1$r0m" : e === " q" ? `P1$r${{
			block: 2,
			underline: 4,
			bar: 6
		}[o.cursorStyle] - (o.cursorBlink ? 1 : 0)} q` : "P0$r");
	}
	markRangeDirty(e, i) {
		this._dirtyRowTracker.markRangeDirty(e, i);
	}
};
var Zi = class {
	constructor(t) {
		this._bufferService = t;
		this.clearRange();
	}
	clearRange() {
		this.start = this._bufferService.buffer.y, this.end = this._bufferService.buffer.y;
	}
	markDirty(t) {
		t < this.start ? this.start = t : t > this.end && (this.end = t);
	}
	markRangeDirty(t, e) {
		t > e && (gl = t, t = e, e = gl), t < this.start && (this.start = t), e > this.end && (this.end = e);
	}
	markAllDirty() {
		this.markRangeDirty(0, this._bufferService.rows - 1);
	}
};
Zi = M([S(0, F)], Zi);
function Sl(s) {
	return 0 <= s && s < 256;
}
var _c = 5e7;
var El = 12;
var bc = 50;
var gn = class extends D {
	constructor(e) {
		super();
		this._action = e;
		this._writeBuffer = [];
		this._callbacks = [];
		this._pendingData = 0;
		this._bufferOffset = 0;
		this._isSyncWriting = !1;
		this._syncCalls = 0;
		this._didUserInput = !1;
		this._onWriteParsed = this._register(new v$1());
		this.onWriteParsed = this._onWriteParsed.event;
	}
	handleUserInput() {
		this._didUserInput = !0;
	}
	writeSync(e, i) {
		if (i !== void 0 && this._syncCalls > i) {
			this._syncCalls = 0;
			return;
		}
		if (this._pendingData += e.length, this._writeBuffer.push(e), this._callbacks.push(void 0), this._syncCalls++, this._isSyncWriting) return;
		this._isSyncWriting = !0;
		let r;
		for (; r = this._writeBuffer.shift();) {
			this._action(r);
			let n = this._callbacks.shift();
			n && n();
		}
		this._pendingData = 0, this._bufferOffset = 2147483647, this._isSyncWriting = !1, this._syncCalls = 0;
	}
	write(e, i) {
		if (this._pendingData > _c) throw new Error("write data discarded, use flow control to avoid losing data");
		if (!this._writeBuffer.length) {
			if (this._bufferOffset = 0, this._didUserInput) {
				this._didUserInput = !1, this._pendingData += e.length, this._writeBuffer.push(e), this._callbacks.push(i), this._innerWrite();
				return;
			}
			setTimeout(() => this._innerWrite());
		}
		this._pendingData += e.length, this._writeBuffer.push(e), this._callbacks.push(i);
	}
	_innerWrite(e = 0, i = !0) {
		let r = e || performance.now();
		for (; this._writeBuffer.length > this._bufferOffset;) {
			let n = this._writeBuffer[this._bufferOffset], o = this._action(n, i);
			if (o) {
				let a = (u) => performance.now() - r >= El ? setTimeout(() => this._innerWrite(0, u)) : this._innerWrite(r, u);
				o.catch((u) => (queueMicrotask(() => {
					throw u;
				}), Promise.resolve(!1))).then(a);
				return;
			}
			let l = this._callbacks[this._bufferOffset];
			if (l && l(), this._bufferOffset++, this._pendingData -= n.length, performance.now() - r >= El) break;
		}
		this._writeBuffer.length > this._bufferOffset ? (this._bufferOffset > bc && (this._writeBuffer = this._writeBuffer.slice(this._bufferOffset), this._callbacks = this._callbacks.slice(this._bufferOffset), this._bufferOffset = 0), setTimeout(() => this._innerWrite())) : (this._writeBuffer.length = 0, this._callbacks.length = 0, this._pendingData = 0, this._bufferOffset = 0), this._onWriteParsed.fire();
	}
};
var ui = class {
	constructor(t) {
		this._bufferService = t;
		this._nextId = 1;
		this._entriesWithId = /* @__PURE__ */ new Map();
		this._dataByLinkId = /* @__PURE__ */ new Map();
	}
	registerLink(t) {
		let e = this._bufferService.buffer;
		if (t.id === void 0) {
			let a = e.addMarker(e.ybase + e.y), u = {
				data: t,
				id: this._nextId++,
				lines: [a]
			};
			return a.onDispose(() => this._removeMarkerFromLink(u, a)), this._dataByLinkId.set(u.id, u), u.id;
		}
		let i = t, r = this._getEntryIdKey(i), n = this._entriesWithId.get(r);
		if (n) return this.addLineToLink(n.id, e.ybase + e.y), n.id;
		let o = e.addMarker(e.ybase + e.y), l = {
			id: this._nextId++,
			key: this._getEntryIdKey(i),
			data: i,
			lines: [o]
		};
		return o.onDispose(() => this._removeMarkerFromLink(l, o)), this._entriesWithId.set(l.key, l), this._dataByLinkId.set(l.id, l), l.id;
	}
	addLineToLink(t, e) {
		let i = this._dataByLinkId.get(t);
		if (i && i.lines.every((r) => r.line !== e)) {
			let r = this._bufferService.buffer.addMarker(e);
			i.lines.push(r), r.onDispose(() => this._removeMarkerFromLink(i, r));
		}
	}
	getLinkData(t) {
		return this._dataByLinkId.get(t)?.data;
	}
	_getEntryIdKey(t) {
		return `${t.id};;${t.uri}`;
	}
	_removeMarkerFromLink(t, e) {
		let i = t.lines.indexOf(e);
		i !== -1 && (t.lines.splice(i, 1), t.lines.length === 0 && (t.data.id !== void 0 && this._entriesWithId.delete(t.key), this._dataByLinkId.delete(t.id)));
	}
};
ui = M([S(0, F)], ui);
var Tl = !1;
var Sn = class extends D {
	constructor(e) {
		super();
		this._windowsWrappingHeuristics = this._register(new ye());
		this._onBinary = this._register(new v$1());
		this.onBinary = this._onBinary.event;
		this._onData = this._register(new v$1());
		this.onData = this._onData.event;
		this._onLineFeed = this._register(new v$1());
		this.onLineFeed = this._onLineFeed.event;
		this._onResize = this._register(new v$1());
		this.onResize = this._onResize.event;
		this._onWriteParsed = this._register(new v$1());
		this.onWriteParsed = this._onWriteParsed.event;
		this._onScroll = this._register(new v$1());
		this._instantiationService = new ln(), this.optionsService = this._register(new dn(e)), this._instantiationService.setService(H, this.optionsService), this._bufferService = this._register(this._instantiationService.createInstance(ni)), this._instantiationService.setService(F, this._bufferService), this._logService = this._register(this._instantiationService.createInstance(ii)), this._instantiationService.setService(nr, this._logService), this.coreService = this._register(this._instantiationService.createInstance(li)), this._instantiationService.setService(ge, this.coreService), this.coreMouseService = this._register(this._instantiationService.createInstance(ai)), this._instantiationService.setService(rr, this.coreMouseService), this.unicodeService = this._register(this._instantiationService.createInstance(Ae)), this._instantiationService.setService(Js, this.unicodeService), this._charsetService = this._instantiationService.createInstance(pn), this._instantiationService.setService(Zs, this._charsetService), this._oscLinkService = this._instantiationService.createInstance(ui), this._instantiationService.setService(sr, this._oscLinkService), this._inputHandler = this._register(new vn(this._bufferService, this._charsetService, this.coreService, this._logService, this.optionsService, this._oscLinkService, this.coreMouseService, this.unicodeService)), this._register($.forward(this._inputHandler.onLineFeed, this._onLineFeed)), this._register(this._inputHandler), this._register($.forward(this._bufferService.onResize, this._onResize)), this._register($.forward(this.coreService.onData, this._onData)), this._register($.forward(this.coreService.onBinary, this._onBinary)), this._register(this.coreService.onRequestScrollToBottom(() => this.scrollToBottom(!0))), this._register(this.coreService.onUserInput(() => this._writeBuffer.handleUserInput())), this._register(this.optionsService.onMultipleOptionChange(["windowsMode", "windowsPty"], () => this._handleWindowsPtyOptionChange())), this._register(this._bufferService.onScroll(() => {
			this._onScroll.fire({ position: this._bufferService.buffer.ydisp }), this._inputHandler.markRangeDirty(this._bufferService.buffer.scrollTop, this._bufferService.buffer.scrollBottom);
		})), this._writeBuffer = this._register(new gn((i, r) => this._inputHandler.parse(i, r))), this._register($.forward(this._writeBuffer.onWriteParsed, this._onWriteParsed));
	}
	get onScroll() {
		return this._onScrollApi || (this._onScrollApi = this._register(new v$1()), this._onScroll.event((e) => {
			this._onScrollApi?.fire(e.position);
		})), this._onScrollApi.event;
	}
	get cols() {
		return this._bufferService.cols;
	}
	get rows() {
		return this._bufferService.rows;
	}
	get buffers() {
		return this._bufferService.buffers;
	}
	get options() {
		return this.optionsService.options;
	}
	set options(e) {
		for (let i in e) this.optionsService.options[i] = e[i];
	}
	write(e, i) {
		this._writeBuffer.write(e, i);
	}
	writeSync(e, i) {
		this._logService.logLevel <= 3 && !Tl && (this._logService.warn("writeSync is unreliable and will be removed soon."), Tl = !0), this._writeBuffer.writeSync(e, i);
	}
	input(e, i = !0) {
		this.coreService.triggerDataEvent(e, i);
	}
	resize(e, i) {
		isNaN(e) || isNaN(i) || (e = Math.max(e, ks), i = Math.max(i, Cs), this._bufferService.resize(e, i));
	}
	scroll(e, i = !1) {
		this._bufferService.scroll(e, i);
	}
	scrollLines(e, i) {
		this._bufferService.scrollLines(e, i);
	}
	scrollPages(e) {
		this.scrollLines(e * (this.rows - 1));
	}
	scrollToTop() {
		this.scrollLines(-this._bufferService.buffer.ydisp);
	}
	scrollToBottom(e) {
		this.scrollLines(this._bufferService.buffer.ybase - this._bufferService.buffer.ydisp);
	}
	scrollToLine(e) {
		let i = e - this._bufferService.buffer.ydisp;
		i !== 0 && this.scrollLines(i);
	}
	registerEscHandler(e, i) {
		return this._inputHandler.registerEscHandler(e, i);
	}
	registerDcsHandler(e, i) {
		return this._inputHandler.registerDcsHandler(e, i);
	}
	registerCsiHandler(e, i) {
		return this._inputHandler.registerCsiHandler(e, i);
	}
	registerOscHandler(e, i) {
		return this._inputHandler.registerOscHandler(e, i);
	}
	_setup() {
		this._handleWindowsPtyOptionChange();
	}
	reset() {
		this._inputHandler.reset(), this._bufferService.reset(), this._charsetService.reset(), this.coreService.reset(), this.coreMouseService.reset();
	}
	_handleWindowsPtyOptionChange() {
		let e = !1, i = this.optionsService.rawOptions.windowsPty;
		i && i.buildNumber !== void 0 && i.buildNumber !== void 0 ? e = i.backend === "conpty" && i.buildNumber < 21376 : this.optionsService.rawOptions.windowsMode && (e = !0), e ? this._enableWindowsWrappingHeuristics() : this._windowsWrappingHeuristics.clear();
	}
	_enableWindowsWrappingHeuristics() {
		if (!this._windowsWrappingHeuristics.value) {
			let e = [];
			e.push(this.onLineFeed(Bs.bind(null, this._bufferService))), e.push(this.registerCsiHandler({ final: "H" }, () => (Bs(this._bufferService), !1))), this._windowsWrappingHeuristics.value = C(() => {
				for (let i of e) i.dispose();
			});
		}
	}
};
var gc = {
	48: ["0", ")"],
	49: ["1", "!"],
	50: ["2", "@"],
	51: ["3", "#"],
	52: ["4", "$"],
	53: ["5", "%"],
	54: ["6", "^"],
	55: ["7", "&"],
	56: ["8", "*"],
	57: ["9", "("],
	186: [";", ":"],
	187: ["=", "+"],
	188: [",", "<"],
	189: ["-", "_"],
	190: [".", ">"],
	191: ["/", "?"],
	192: ["`", "~"],
	219: ["[", "{"],
	220: ["\\", "|"],
	221: ["]", "}"],
	222: ["'", "\""]
};
function Il(s, t, e, i) {
	let r = {
		type: 0,
		cancel: !1,
		key: void 0
	}, n = (s.shiftKey ? 1 : 0) | (s.altKey ? 2 : 0) | (s.ctrlKey ? 4 : 0) | (s.metaKey ? 8 : 0);
	switch (s.keyCode) {
		case 0:
			s.key === "UIKeyInputUpArrow" ? t ? r.key = b.ESC + "OA" : r.key = b.ESC + "[A" : s.key === "UIKeyInputLeftArrow" ? t ? r.key = b.ESC + "OD" : r.key = b.ESC + "[D" : s.key === "UIKeyInputRightArrow" ? t ? r.key = b.ESC + "OC" : r.key = b.ESC + "[C" : s.key === "UIKeyInputDownArrow" && (t ? r.key = b.ESC + "OB" : r.key = b.ESC + "[B");
			break;
		case 8:
			r.key = s.ctrlKey ? "\b" : b.DEL, s.altKey && (r.key = b.ESC + r.key);
			break;
		case 9:
			if (s.shiftKey) {
				r.key = b.ESC + "[Z";
				break;
			}
			r.key = b.HT, r.cancel = !0;
			break;
		case 13:
			r.key = s.altKey ? b.ESC + b.CR : b.CR, r.cancel = !0;
			break;
		case 27:
			r.key = b.ESC, s.altKey && (r.key = b.ESC + b.ESC), r.cancel = !0;
			break;
		case 37:
			if (s.metaKey) break;
			n ? r.key = b.ESC + "[1;" + (n + 1) + "D" : t ? r.key = b.ESC + "OD" : r.key = b.ESC + "[D";
			break;
		case 39:
			if (s.metaKey) break;
			n ? r.key = b.ESC + "[1;" + (n + 1) + "C" : t ? r.key = b.ESC + "OC" : r.key = b.ESC + "[C";
			break;
		case 38:
			if (s.metaKey) break;
			n ? r.key = b.ESC + "[1;" + (n + 1) + "A" : t ? r.key = b.ESC + "OA" : r.key = b.ESC + "[A";
			break;
		case 40:
			if (s.metaKey) break;
			n ? r.key = b.ESC + "[1;" + (n + 1) + "B" : t ? r.key = b.ESC + "OB" : r.key = b.ESC + "[B";
			break;
		case 45:
			!s.shiftKey && !s.ctrlKey && (r.key = b.ESC + "[2~");
			break;
		case 46:
			n ? r.key = b.ESC + "[3;" + (n + 1) + "~" : r.key = b.ESC + "[3~";
			break;
		case 36:
			n ? r.key = b.ESC + "[1;" + (n + 1) + "H" : t ? r.key = b.ESC + "OH" : r.key = b.ESC + "[H";
			break;
		case 35:
			n ? r.key = b.ESC + "[1;" + (n + 1) + "F" : t ? r.key = b.ESC + "OF" : r.key = b.ESC + "[F";
			break;
		case 33:
			s.shiftKey ? r.type = 2 : s.ctrlKey ? r.key = b.ESC + "[5;" + (n + 1) + "~" : r.key = b.ESC + "[5~";
			break;
		case 34:
			s.shiftKey ? r.type = 3 : s.ctrlKey ? r.key = b.ESC + "[6;" + (n + 1) + "~" : r.key = b.ESC + "[6~";
			break;
		case 112:
			n ? r.key = b.ESC + "[1;" + (n + 1) + "P" : r.key = b.ESC + "OP";
			break;
		case 113:
			n ? r.key = b.ESC + "[1;" + (n + 1) + "Q" : r.key = b.ESC + "OQ";
			break;
		case 114:
			n ? r.key = b.ESC + "[1;" + (n + 1) + "R" : r.key = b.ESC + "OR";
			break;
		case 115:
			n ? r.key = b.ESC + "[1;" + (n + 1) + "S" : r.key = b.ESC + "OS";
			break;
		case 116:
			n ? r.key = b.ESC + "[15;" + (n + 1) + "~" : r.key = b.ESC + "[15~";
			break;
		case 117:
			n ? r.key = b.ESC + "[17;" + (n + 1) + "~" : r.key = b.ESC + "[17~";
			break;
		case 118:
			n ? r.key = b.ESC + "[18;" + (n + 1) + "~" : r.key = b.ESC + "[18~";
			break;
		case 119:
			n ? r.key = b.ESC + "[19;" + (n + 1) + "~" : r.key = b.ESC + "[19~";
			break;
		case 120:
			n ? r.key = b.ESC + "[20;" + (n + 1) + "~" : r.key = b.ESC + "[20~";
			break;
		case 121:
			n ? r.key = b.ESC + "[21;" + (n + 1) + "~" : r.key = b.ESC + "[21~";
			break;
		case 122:
			n ? r.key = b.ESC + "[23;" + (n + 1) + "~" : r.key = b.ESC + "[23~";
			break;
		case 123:
			n ? r.key = b.ESC + "[24;" + (n + 1) + "~" : r.key = b.ESC + "[24~";
			break;
		default: if (s.ctrlKey && !s.shiftKey && !s.altKey && !s.metaKey) s.keyCode >= 65 && s.keyCode <= 90 ? r.key = String.fromCharCode(s.keyCode - 64) : s.keyCode === 32 ? r.key = b.NUL : s.keyCode >= 51 && s.keyCode <= 55 ? r.key = String.fromCharCode(s.keyCode - 51 + 27) : s.keyCode === 56 ? r.key = b.DEL : s.keyCode === 219 ? r.key = b.ESC : s.keyCode === 220 ? r.key = b.FS : s.keyCode === 221 && (r.key = b.GS);
		else if ((!e || i) && s.altKey && !s.metaKey) {
			let l = gc[s.keyCode]?.[s.shiftKey ? 1 : 0];
			if (l) r.key = b.ESC + l;
			else if (s.keyCode >= 65 && s.keyCode <= 90) {
				let a = s.ctrlKey ? s.keyCode - 64 : s.keyCode + 32, u = String.fromCharCode(a);
				s.shiftKey && (u = u.toUpperCase()), r.key = b.ESC + u;
			} else if (s.keyCode === 32) r.key = b.ESC + (s.ctrlKey ? b.NUL : " ");
			else if (s.key === "Dead" && s.code.startsWith("Key")) {
				let a = s.code.slice(3, 4);
				s.shiftKey || (a = a.toLowerCase()), r.key = b.ESC + a, r.cancel = !0;
			}
		} else e && !s.altKey && !s.ctrlKey && !s.shiftKey && s.metaKey ? s.keyCode === 65 && (r.type = 1) : s.key && !s.ctrlKey && !s.altKey && !s.metaKey && s.keyCode >= 48 && s.key.length === 1 ? r.key = s.key : s.key && s.ctrlKey && (s.key === "_" && (r.key = b.US), s.key === "@" && (r.key = b.NUL));
	}
	return r;
}
var ee = 0;
var En = class {
	constructor(t) {
		this._getKey = t;
		this._array = [];
		this._insertedValues = [];
		this._flushInsertedTask = new Jt();
		this._isFlushingInserted = !1;
		this._deletedIndices = [];
		this._flushDeletedTask = new Jt();
		this._isFlushingDeleted = !1;
	}
	clear() {
		this._array.length = 0, this._insertedValues.length = 0, this._flushInsertedTask.clear(), this._isFlushingInserted = !1, this._deletedIndices.length = 0, this._flushDeletedTask.clear(), this._isFlushingDeleted = !1;
	}
	insert(t) {
		this._flushCleanupDeleted(), this._insertedValues.length === 0 && this._flushInsertedTask.enqueue(() => this._flushInserted()), this._insertedValues.push(t);
	}
	_flushInserted() {
		let t = this._insertedValues.sort((n, o) => this._getKey(n) - this._getKey(o)), e = 0, i = 0, r = new Array(this._array.length + this._insertedValues.length);
		for (let n = 0; n < r.length; n++) i >= this._array.length || this._getKey(t[e]) <= this._getKey(this._array[i]) ? (r[n] = t[e], e++) : r[n] = this._array[i++];
		this._array = r, this._insertedValues.length = 0;
	}
	_flushCleanupInserted() {
		!this._isFlushingInserted && this._insertedValues.length > 0 && this._flushInsertedTask.flush();
	}
	delete(t) {
		if (this._flushCleanupInserted(), this._array.length === 0) return !1;
		let e = this._getKey(t);
		if (e === void 0 || (ee = this._search(e), ee === -1) || this._getKey(this._array[ee]) !== e) return !1;
		do
			if (this._array[ee] === t) return this._deletedIndices.length === 0 && this._flushDeletedTask.enqueue(() => this._flushDeleted()), this._deletedIndices.push(ee), !0;
		while (++ee < this._array.length && this._getKey(this._array[ee]) === e);
		return !1;
	}
	_flushDeleted() {
		this._isFlushingDeleted = !0;
		let t = this._deletedIndices.sort((n, o) => n - o), e = 0, i = new Array(this._array.length - t.length), r = 0;
		for (let n = 0; n < this._array.length; n++) t[e] === n ? e++ : i[r++] = this._array[n];
		this._array = i, this._deletedIndices.length = 0, this._isFlushingDeleted = !1;
	}
	_flushCleanupDeleted() {
		!this._isFlushingDeleted && this._deletedIndices.length > 0 && this._flushDeletedTask.flush();
	}
	*getKeyIterator(t) {
		if (this._flushCleanupInserted(), this._flushCleanupDeleted(), this._array.length !== 0 && (ee = this._search(t), !(ee < 0 || ee >= this._array.length) && this._getKey(this._array[ee]) === t)) do
			yield this._array[ee];
		while (++ee < this._array.length && this._getKey(this._array[ee]) === t);
	}
	forEachByKey(t, e) {
		if (this._flushCleanupInserted(), this._flushCleanupDeleted(), this._array.length !== 0 && (ee = this._search(t), !(ee < 0 || ee >= this._array.length) && this._getKey(this._array[ee]) === t)) do
			e(this._array[ee]);
		while (++ee < this._array.length && this._getKey(this._array[ee]) === t);
	}
	values() {
		return this._flushCleanupInserted(), this._flushCleanupDeleted(), [...this._array].values();
	}
	_search(t) {
		let e = 0, i = this._array.length - 1;
		for (; i >= e;) {
			let r = e + i >> 1, n = this._getKey(this._array[r]);
			if (n > t) i = r - 1;
			else if (n < t) e = r + 1;
			else {
				for (; r > 0 && this._getKey(this._array[r - 1]) === t;) r--;
				return r;
			}
		}
		return e;
	}
};
var Us = 0;
var yl = 0;
var Tn = class extends D {
	constructor() {
		super();
		this._decorations = new En((e) => e?.marker.line);
		this._onDecorationRegistered = this._register(new v$1());
		this.onDecorationRegistered = this._onDecorationRegistered.event;
		this._onDecorationRemoved = this._register(new v$1());
		this.onDecorationRemoved = this._onDecorationRemoved.event;
		this._register(C(() => this.reset()));
	}
	get decorations() {
		return this._decorations.values();
	}
	registerDecoration(e) {
		if (e.marker.isDisposed) return;
		let i = new Ks(e);
		if (i) {
			let r = i.marker.onDispose(() => i.dispose()), n = i.onDispose(() => {
				n.dispose(), i && (this._decorations.delete(i) && this._onDecorationRemoved.fire(i), r.dispose());
			});
			this._decorations.insert(i), this._onDecorationRegistered.fire(i);
		}
		return i;
	}
	reset() {
		for (let e of this._decorations.values()) e.dispose();
		this._decorations.clear();
	}
	*getDecorationsAtCell(e, i, r) {
		let n = 0, o = 0;
		for (let l of this._decorations.getKeyIterator(i)) n = l.options.x ?? 0, o = n + (l.options.width ?? 1), e >= n && e < o && (!r || (l.options.layer ?? "bottom") === r) && (yield l);
	}
	forEachDecorationAtCell(e, i, r, n) {
		this._decorations.forEachByKey(i, (o) => {
			Us = o.options.x ?? 0, yl = Us + (o.options.width ?? 1), e >= Us && e < yl && (!r || (o.options.layer ?? "bottom") === r) && n(o);
		});
	}
};
var Ks = class extends Ee {
	constructor(e) {
		super();
		this.options = e;
		this.onRenderEmitter = this.add(new v$1());
		this.onRender = this.onRenderEmitter.event;
		this._onDispose = this.add(new v$1());
		this.onDispose = this._onDispose.event;
		this._cachedBg = null;
		this._cachedFg = null;
		this.marker = e.marker, this.options.overviewRulerOptions && !this.options.overviewRulerOptions.position && (this.options.overviewRulerOptions.position = "full");
	}
	get backgroundColorRGB() {
		return this._cachedBg === null && (this.options.backgroundColor ? this._cachedBg = z.toColor(this.options.backgroundColor) : this._cachedBg = void 0), this._cachedBg;
	}
	get foregroundColorRGB() {
		return this._cachedFg === null && (this.options.foregroundColor ? this._cachedFg = z.toColor(this.options.foregroundColor) : this._cachedFg = void 0), this._cachedFg;
	}
	dispose() {
		this._onDispose.fire(), super.dispose();
	}
};
var Sc = 1e3;
var In = class {
	constructor(t, e = Sc) {
		this._renderCallback = t;
		this._debounceThresholdMS = e;
		this._lastRefreshMs = 0;
		this._additionalRefreshRequested = !1;
	}
	dispose() {
		this._refreshTimeoutID && clearTimeout(this._refreshTimeoutID);
	}
	refresh(t, e, i) {
		this._rowCount = i, t = t !== void 0 ? t : 0, e = e !== void 0 ? e : this._rowCount - 1, this._rowStart = this._rowStart !== void 0 ? Math.min(this._rowStart, t) : t, this._rowEnd = this._rowEnd !== void 0 ? Math.max(this._rowEnd, e) : e;
		let r = performance.now();
		if (r - this._lastRefreshMs >= this._debounceThresholdMS) this._lastRefreshMs = r, this._innerRefresh();
		else if (!this._additionalRefreshRequested) {
			let n = r - this._lastRefreshMs, o = this._debounceThresholdMS - n;
			this._additionalRefreshRequested = !0, this._refreshTimeoutID = window.setTimeout(() => {
				this._lastRefreshMs = performance.now(), this._innerRefresh(), this._additionalRefreshRequested = !1, this._refreshTimeoutID = void 0;
			}, o);
		}
	}
	_innerRefresh() {
		if (this._rowStart === void 0 || this._rowEnd === void 0 || this._rowCount === void 0) return;
		let t = Math.max(this._rowStart, 0), e = Math.min(this._rowEnd, this._rowCount - 1);
		this._rowStart = void 0, this._rowEnd = void 0, this._renderCallback(t, e);
	}
};
var xl = 20;
var wl = !1;
var Tt = class extends D {
	constructor(e, i, r, n) {
		super();
		this._terminal = e;
		this._coreBrowserService = r;
		this._renderService = n;
		this._rowColumns = /* @__PURE__ */ new WeakMap();
		this._liveRegionLineCount = 0;
		this._charsToConsume = [];
		this._charsToAnnounce = "";
		let o = this._coreBrowserService.mainDocument;
		this._accessibilityContainer = o.createElement("div"), this._accessibilityContainer.classList.add("xterm-accessibility"), this._rowContainer = o.createElement("div"), this._rowContainer.setAttribute("role", "list"), this._rowContainer.classList.add("xterm-accessibility-tree"), this._rowElements = [];
		for (let l = 0; l < this._terminal.rows; l++) this._rowElements[l] = this._createAccessibilityTreeNode(), this._rowContainer.appendChild(this._rowElements[l]);
		if (this._topBoundaryFocusListener = (l) => this._handleBoundaryFocus(l, 0), this._bottomBoundaryFocusListener = (l) => this._handleBoundaryFocus(l, 1), this._rowElements[0].addEventListener("focus", this._topBoundaryFocusListener), this._rowElements[this._rowElements.length - 1].addEventListener("focus", this._bottomBoundaryFocusListener), this._accessibilityContainer.appendChild(this._rowContainer), this._liveRegion = o.createElement("div"), this._liveRegion.classList.add("live-region"), this._liveRegion.setAttribute("aria-live", "assertive"), this._accessibilityContainer.appendChild(this._liveRegion), this._liveRegionDebouncer = this._register(new In(this._renderRows.bind(this))), !this._terminal.element) throw new Error("Cannot enable accessibility before Terminal.open");
		wl ? (this._accessibilityContainer.classList.add("debug"), this._rowContainer.classList.add("debug"), this._debugRootContainer = o.createElement("div"), this._debugRootContainer.classList.add("xterm"), this._debugRootContainer.appendChild(o.createTextNode("------start a11y------")), this._debugRootContainer.appendChild(this._accessibilityContainer), this._debugRootContainer.appendChild(o.createTextNode("------end a11y------")), this._terminal.element.insertAdjacentElement("afterend", this._debugRootContainer)) : this._terminal.element.insertAdjacentElement("afterbegin", this._accessibilityContainer), this._register(this._terminal.onResize((l) => this._handleResize(l.rows))), this._register(this._terminal.onRender((l) => this._refreshRows(l.start, l.end))), this._register(this._terminal.onScroll(() => this._refreshRows())), this._register(this._terminal.onA11yChar((l) => this._handleChar(l))), this._register(this._terminal.onLineFeed(() => this._handleChar(`
`))), this._register(this._terminal.onA11yTab((l) => this._handleTab(l))), this._register(this._terminal.onKey((l) => this._handleKey(l.key))), this._register(this._terminal.onBlur(() => this._clearLiveRegion())), this._register(this._renderService.onDimensionsChange(() => this._refreshRowsDimensions())), this._register(L$1(o, "selectionchange", () => this._handleSelectionChange())), this._register(this._coreBrowserService.onDprChange(() => this._refreshRowsDimensions())), this._refreshRowsDimensions(), this._refreshRows(), this._register(C(() => {
			wl ? this._debugRootContainer.remove() : this._accessibilityContainer.remove(), this._rowElements.length = 0;
		}));
	}
	_handleTab(e) {
		for (let i = 0; i < e; i++) this._handleChar(" ");
	}
	_handleChar(e) {
		this._liveRegionLineCount < xl + 1 && (this._charsToConsume.length > 0 ? this._charsToConsume.shift() !== e && (this._charsToAnnounce += e) : this._charsToAnnounce += e, e === `
` && (this._liveRegionLineCount++, this._liveRegionLineCount === xl + 1 && (this._liveRegion.textContent += _i.get())));
	}
	_clearLiveRegion() {
		this._liveRegion.textContent = "", this._liveRegionLineCount = 0;
	}
	_handleKey(e) {
		this._clearLiveRegion(), /\p{Control}/u.test(e) || this._charsToConsume.push(e);
	}
	_refreshRows(e, i) {
		this._liveRegionDebouncer.refresh(e, i, this._terminal.rows);
	}
	_renderRows(e, i) {
		let r = this._terminal.buffer, n = r.lines.length.toString();
		for (let o = e; o <= i; o++) {
			let l = r.lines.get(r.ydisp + o), a = [], u = l?.translateToString(!0, void 0, void 0, a) || "", h = (r.ydisp + o + 1).toString(), c = this._rowElements[o];
			c && (u.length === 0 ? (c.textContent = "\xA0", this._rowColumns.set(c, [0, 1])) : (c.textContent = u, this._rowColumns.set(c, a)), c.setAttribute("aria-posinset", h), c.setAttribute("aria-setsize", n), this._alignRowWidth(c));
		}
		this._announceCharacters();
	}
	_announceCharacters() {
		this._charsToAnnounce.length !== 0 && (this._liveRegion.textContent += this._charsToAnnounce, this._charsToAnnounce = "");
	}
	_handleBoundaryFocus(e, i) {
		let r = e.target, n = this._rowElements[i === 0 ? 1 : this._rowElements.length - 2];
		if (r.getAttribute("aria-posinset") === (i === 0 ? "1" : `${this._terminal.buffer.lines.length}`) || e.relatedTarget !== n) return;
		let a, u;
		if (i === 0 ? (a = r, u = this._rowElements.pop(), this._rowContainer.removeChild(u)) : (a = this._rowElements.shift(), u = r, this._rowContainer.removeChild(a)), a.removeEventListener("focus", this._topBoundaryFocusListener), u.removeEventListener("focus", this._bottomBoundaryFocusListener), i === 0) {
			let h = this._createAccessibilityTreeNode();
			this._rowElements.unshift(h), this._rowContainer.insertAdjacentElement("afterbegin", h);
		} else {
			let h = this._createAccessibilityTreeNode();
			this._rowElements.push(h), this._rowContainer.appendChild(h);
		}
		this._rowElements[0].addEventListener("focus", this._topBoundaryFocusListener), this._rowElements[this._rowElements.length - 1].addEventListener("focus", this._bottomBoundaryFocusListener), this._terminal.scrollLines(i === 0 ? -1 : 1), this._rowElements[i === 0 ? 1 : this._rowElements.length - 2].focus(), e.preventDefault(), e.stopImmediatePropagation();
	}
	_handleSelectionChange() {
		if (this._rowElements.length === 0) return;
		let e = this._coreBrowserService.mainDocument.getSelection();
		if (!e) return;
		if (e.isCollapsed) {
			this._rowContainer.contains(e.anchorNode) && this._terminal.clearSelection();
			return;
		}
		if (!e.anchorNode || !e.focusNode) {
			console.error("anchorNode and/or focusNode are null");
			return;
		}
		let i = {
			node: e.anchorNode,
			offset: e.anchorOffset
		}, r = {
			node: e.focusNode,
			offset: e.focusOffset
		};
		if ((i.node.compareDocumentPosition(r.node) & Node.DOCUMENT_POSITION_PRECEDING || i.node === r.node && i.offset > r.offset) && ([i, r] = [r, i]), i.node.compareDocumentPosition(this._rowElements[0]) & (Node.DOCUMENT_POSITION_CONTAINED_BY | Node.DOCUMENT_POSITION_FOLLOWING) && (i = {
			node: this._rowElements[0].childNodes[0],
			offset: 0
		}), !this._rowContainer.contains(i.node)) return;
		let n = this._rowElements.slice(-1)[0];
		if (r.node.compareDocumentPosition(n) & (Node.DOCUMENT_POSITION_CONTAINED_BY | Node.DOCUMENT_POSITION_PRECEDING) && (r = {
			node: n,
			offset: n.textContent?.length ?? 0
		}), !this._rowContainer.contains(r.node)) return;
		let o = ({ node: u, offset: h }) => {
			let c = u instanceof Text ? u.parentNode : u, d = parseInt(c?.getAttribute("aria-posinset"), 10) - 1;
			if (isNaN(d)) return console.warn("row is invalid. Race condition?"), null;
			let _ = this._rowColumns.get(c);
			if (!_) return console.warn("columns is null. Race condition?"), null;
			let p = h < _.length ? _[h] : _.slice(-1)[0] + 1;
			return p >= this._terminal.cols && (++d, p = 0), {
				row: d,
				column: p
			};
		}, l = o(i), a = o(r);
		if (!(!l || !a)) {
			if (l.row > a.row || l.row === a.row && l.column >= a.column) throw new Error("invalid range");
			this._terminal.select(l.column, l.row, (a.row - l.row) * this._terminal.cols - l.column + a.column);
		}
	}
	_handleResize(e) {
		this._rowElements[this._rowElements.length - 1].removeEventListener("focus", this._bottomBoundaryFocusListener);
		for (let i = this._rowContainer.children.length; i < this._terminal.rows; i++) this._rowElements[i] = this._createAccessibilityTreeNode(), this._rowContainer.appendChild(this._rowElements[i]);
		for (; this._rowElements.length > e;) this._rowContainer.removeChild(this._rowElements.pop());
		this._rowElements[this._rowElements.length - 1].addEventListener("focus", this._bottomBoundaryFocusListener), this._refreshRowsDimensions();
	}
	_createAccessibilityTreeNode() {
		let e = this._coreBrowserService.mainDocument.createElement("div");
		return e.setAttribute("role", "listitem"), e.tabIndex = -1, this._refreshRowDimensions(e), e;
	}
	_refreshRowsDimensions() {
		if (this._renderService.dimensions.css.cell.height) {
			Object.assign(this._accessibilityContainer.style, {
				width: `${this._renderService.dimensions.css.canvas.width}px`,
				fontSize: `${this._terminal.options.fontSize}px`
			}), this._rowElements.length !== this._terminal.rows && this._handleResize(this._terminal.rows);
			for (let e = 0; e < this._terminal.rows; e++) this._refreshRowDimensions(this._rowElements[e]), this._alignRowWidth(this._rowElements[e]);
		}
	}
	_refreshRowDimensions(e) {
		e.style.height = `${this._renderService.dimensions.css.cell.height}px`;
	}
	_alignRowWidth(e) {
		e.style.transform = "";
		let i = e.getBoundingClientRect().width, r = this._rowColumns.get(e)?.slice(-1)?.[0];
		if (!r) return;
		let n = r * this._renderService.dimensions.css.cell.width;
		e.style.transform = `scaleX(${n / i})`;
	}
};
Tt = M([
	S(1, xt),
	S(2, ae),
	S(3, ce)
], Tt);
var hi = class extends D {
	constructor(e, i, r, n, o) {
		super();
		this._element = e;
		this._mouseService = i;
		this._renderService = r;
		this._bufferService = n;
		this._linkProviderService = o;
		this._linkCacheDisposables = [];
		this._isMouseOut = !0;
		this._wasResized = !1;
		this._activeLine = -1;
		this._onShowLinkUnderline = this._register(new v$1());
		this.onShowLinkUnderline = this._onShowLinkUnderline.event;
		this._onHideLinkUnderline = this._register(new v$1());
		this.onHideLinkUnderline = this._onHideLinkUnderline.event;
		this._register(C(() => {
			Ne(this._linkCacheDisposables), this._linkCacheDisposables.length = 0, this._lastMouseEvent = void 0, this._activeProviderReplies?.clear();
		})), this._register(this._bufferService.onResize(() => {
			this._clearCurrentLink(), this._wasResized = !0;
		})), this._register(L$1(this._element, "mouseleave", () => {
			this._isMouseOut = !0, this._clearCurrentLink();
		})), this._register(L$1(this._element, "mousemove", this._handleMouseMove.bind(this))), this._register(L$1(this._element, "mousedown", this._handleMouseDown.bind(this))), this._register(L$1(this._element, "mouseup", this._handleMouseUp.bind(this)));
	}
	get currentLink() {
		return this._currentLink;
	}
	_handleMouseMove(e) {
		this._lastMouseEvent = e;
		let i = this._positionFromMouseEvent(e, this._element, this._mouseService);
		if (!i) return;
		this._isMouseOut = !1;
		let r = e.composedPath();
		for (let n = 0; n < r.length; n++) {
			let o = r[n];
			if (o.classList.contains("xterm")) break;
			if (o.classList.contains("xterm-hover")) return;
		}
		(!this._lastBufferCell || i.x !== this._lastBufferCell.x || i.y !== this._lastBufferCell.y) && (this._handleHover(i), this._lastBufferCell = i);
	}
	_handleHover(e) {
		if (this._activeLine !== e.y || this._wasResized) {
			this._clearCurrentLink(), this._askForLink(e, !1), this._wasResized = !1;
			return;
		}
		this._currentLink && this._linkAtPosition(this._currentLink.link, e) || (this._clearCurrentLink(), this._askForLink(e, !0));
	}
	_askForLink(e, i) {
		(!this._activeProviderReplies || !i) && (this._activeProviderReplies?.forEach((n) => {
			n?.forEach((o) => {
				o.link.dispose && o.link.dispose();
			});
		}), this._activeProviderReplies = /* @__PURE__ */ new Map(), this._activeLine = e.y);
		let r = !1;
		for (let [n, o] of this._linkProviderService.linkProviders.entries()) i ? this._activeProviderReplies?.get(n) && (r = this._checkLinkProviderResult(n, e, r)) : o.provideLinks(e.y, (l) => {
			if (this._isMouseOut) return;
			let a = l?.map((u) => ({ link: u }));
			this._activeProviderReplies?.set(n, a), r = this._checkLinkProviderResult(n, e, r), this._activeProviderReplies?.size === this._linkProviderService.linkProviders.length && this._removeIntersectingLinks(e.y, this._activeProviderReplies);
		});
	}
	_removeIntersectingLinks(e, i) {
		let r = /* @__PURE__ */ new Set();
		for (let n = 0; n < i.size; n++) {
			let o = i.get(n);
			if (o) for (let l = 0; l < o.length; l++) {
				let a = o[l], u = a.link.range.start.y < e ? 0 : a.link.range.start.x, h = a.link.range.end.y > e ? this._bufferService.cols : a.link.range.end.x;
				for (let c = u; c <= h; c++) {
					if (r.has(c)) {
						o.splice(l--, 1);
						break;
					}
					r.add(c);
				}
			}
		}
	}
	_checkLinkProviderResult(e, i, r) {
		if (!this._activeProviderReplies) return r;
		let n = this._activeProviderReplies.get(e), o = !1;
		for (let l = 0; l < e; l++) (!this._activeProviderReplies.has(l) || this._activeProviderReplies.get(l)) && (o = !0);
		if (!o && n) {
			let l = n.find((a) => this._linkAtPosition(a.link, i));
			l && (r = !0, this._handleNewLink(l));
		}
		if (this._activeProviderReplies.size === this._linkProviderService.linkProviders.length && !r) for (let l = 0; l < this._activeProviderReplies.size; l++) {
			let a = this._activeProviderReplies.get(l)?.find((u) => this._linkAtPosition(u.link, i));
			if (a) {
				r = !0, this._handleNewLink(a);
				break;
			}
		}
		return r;
	}
	_handleMouseDown() {
		this._mouseDownLink = this._currentLink;
	}
	_handleMouseUp(e) {
		if (!this._currentLink) return;
		let i = this._positionFromMouseEvent(e, this._element, this._mouseService);
		i && this._mouseDownLink && Ec(this._mouseDownLink.link, this._currentLink.link) && this._linkAtPosition(this._currentLink.link, i) && this._currentLink.link.activate(e, this._currentLink.link.text);
	}
	_clearCurrentLink(e, i) {
		!this._currentLink || !this._lastMouseEvent || (!e || !i || this._currentLink.link.range.start.y >= e && this._currentLink.link.range.end.y <= i) && (this._linkLeave(this._element, this._currentLink.link, this._lastMouseEvent), this._currentLink = void 0, Ne(this._linkCacheDisposables), this._linkCacheDisposables.length = 0);
	}
	_handleNewLink(e) {
		if (!this._lastMouseEvent) return;
		let i = this._positionFromMouseEvent(this._lastMouseEvent, this._element, this._mouseService);
		i && this._linkAtPosition(e.link, i) && (this._currentLink = e, this._currentLink.state = {
			decorations: {
				underline: e.link.decorations === void 0 ? !0 : e.link.decorations.underline,
				pointerCursor: e.link.decorations === void 0 ? !0 : e.link.decorations.pointerCursor
			},
			isHovered: !0
		}, this._linkHover(this._element, e.link, this._lastMouseEvent), e.link.decorations = {}, Object.defineProperties(e.link.decorations, {
			pointerCursor: {
				get: () => this._currentLink?.state?.decorations.pointerCursor,
				set: (r) => {
					this._currentLink?.state && this._currentLink.state.decorations.pointerCursor !== r && (this._currentLink.state.decorations.pointerCursor = r, this._currentLink.state.isHovered && this._element.classList.toggle("xterm-cursor-pointer", r));
				}
			},
			underline: {
				get: () => this._currentLink?.state?.decorations.underline,
				set: (r) => {
					this._currentLink?.state && this._currentLink?.state?.decorations.underline !== r && (this._currentLink.state.decorations.underline = r, this._currentLink.state.isHovered && this._fireUnderlineEvent(e.link, r));
				}
			}
		}), this._linkCacheDisposables.push(this._renderService.onRenderedViewportChange((r) => {
			if (!this._currentLink) return;
			let n = r.start === 0 ? 0 : r.start + 1 + this._bufferService.buffer.ydisp, o = this._bufferService.buffer.ydisp + 1 + r.end;
			if (this._currentLink.link.range.start.y >= n && this._currentLink.link.range.end.y <= o && (this._clearCurrentLink(n, o), this._lastMouseEvent)) {
				let l = this._positionFromMouseEvent(this._lastMouseEvent, this._element, this._mouseService);
				l && this._askForLink(l, !1);
			}
		})));
	}
	_linkHover(e, i, r) {
		this._currentLink?.state && (this._currentLink.state.isHovered = !0, this._currentLink.state.decorations.underline && this._fireUnderlineEvent(i, !0), this._currentLink.state.decorations.pointerCursor && e.classList.add("xterm-cursor-pointer")), i.hover && i.hover(r, i.text);
	}
	_fireUnderlineEvent(e, i) {
		let r = e.range, n = this._bufferService.buffer.ydisp, o = this._createLinkUnderlineEvent(r.start.x - 1, r.start.y - n - 1, r.end.x, r.end.y - n - 1, void 0);
		(i ? this._onShowLinkUnderline : this._onHideLinkUnderline).fire(o);
	}
	_linkLeave(e, i, r) {
		this._currentLink?.state && (this._currentLink.state.isHovered = !1, this._currentLink.state.decorations.underline && this._fireUnderlineEvent(i, !1), this._currentLink.state.decorations.pointerCursor && e.classList.remove("xterm-cursor-pointer")), i.leave && i.leave(r, i.text);
	}
	_linkAtPosition(e, i) {
		let r = e.range.start.y * this._bufferService.cols + e.range.start.x, n = e.range.end.y * this._bufferService.cols + e.range.end.x, o = i.y * this._bufferService.cols + i.x;
		return r <= o && o <= n;
	}
	_positionFromMouseEvent(e, i, r) {
		let n = r.getCoords(e, i, this._bufferService.cols, this._bufferService.rows);
		if (n) return {
			x: n[0],
			y: n[1] + this._bufferService.buffer.ydisp
		};
	}
	_createLinkUnderlineEvent(e, i, r, n, o) {
		return {
			x1: e,
			y1: i,
			x2: r,
			y2: n,
			cols: this._bufferService.cols,
			fg: o
		};
	}
};
hi = M([
	S(1, Dt),
	S(2, ce),
	S(3, F),
	S(4, lr)
], hi);
function Ec(s, t) {
	return s.text === t.text && s.range.start.x === t.range.start.x && s.range.start.y === t.range.start.y && s.range.end.x === t.range.end.x && s.range.end.y === t.range.end.y;
}
var yn = class extends Sn {
	constructor(e = {}) {
		super(e);
		this._linkifier = this._register(new ye());
		this.browser = tn;
		this._keyDownHandled = !1;
		this._keyDownSeen = !1;
		this._keyPressHandled = !1;
		this._unprocessedDeadKey = !1;
		this._accessibilityManager = this._register(new ye());
		this._onCursorMove = this._register(new v$1());
		this.onCursorMove = this._onCursorMove.event;
		this._onKey = this._register(new v$1());
		this.onKey = this._onKey.event;
		this._onRender = this._register(new v$1());
		this.onRender = this._onRender.event;
		this._onSelectionChange = this._register(new v$1());
		this.onSelectionChange = this._onSelectionChange.event;
		this._onTitleChange = this._register(new v$1());
		this.onTitleChange = this._onTitleChange.event;
		this._onBell = this._register(new v$1());
		this.onBell = this._onBell.event;
		this._onFocus = this._register(new v$1());
		this._onBlur = this._register(new v$1());
		this._onA11yCharEmitter = this._register(new v$1());
		this._onA11yTabEmitter = this._register(new v$1());
		this._onWillOpen = this._register(new v$1());
		this._setup(), this._decorationService = this._instantiationService.createInstance(Tn), this._instantiationService.setService(Be, this._decorationService), this._linkProviderService = this._instantiationService.createInstance(Qr), this._instantiationService.setService(lr, this._linkProviderService), this._linkProviderService.registerLinkProvider(this._instantiationService.createInstance(wt)), this._register(this._inputHandler.onRequestBell(() => this._onBell.fire())), this._register(this._inputHandler.onRequestRefreshRows((i) => this.refresh(i?.start ?? 0, i?.end ?? this.rows - 1))), this._register(this._inputHandler.onRequestSendFocus(() => this._reportFocus())), this._register(this._inputHandler.onRequestReset(() => this.reset())), this._register(this._inputHandler.onRequestWindowsOptionsReport((i) => this._reportWindowsOptions(i))), this._register(this._inputHandler.onColor((i) => this._handleColorEvent(i))), this._register($.forward(this._inputHandler.onCursorMove, this._onCursorMove)), this._register($.forward(this._inputHandler.onTitleChange, this._onTitleChange)), this._register($.forward(this._inputHandler.onA11yChar, this._onA11yCharEmitter)), this._register($.forward(this._inputHandler.onA11yTab, this._onA11yTabEmitter)), this._register(this._bufferService.onResize((i) => this._afterResize(i.cols, i.rows))), this._register(C(() => {
			this._customKeyEventHandler = void 0, this.element?.parentNode?.removeChild(this.element);
		}));
	}
	get linkifier() {
		return this._linkifier.value;
	}
	get onFocus() {
		return this._onFocus.event;
	}
	get onBlur() {
		return this._onBlur.event;
	}
	get onA11yChar() {
		return this._onA11yCharEmitter.event;
	}
	get onA11yTab() {
		return this._onA11yTabEmitter.event;
	}
	get onWillOpen() {
		return this._onWillOpen.event;
	}
	_handleColorEvent(e) {
		if (this._themeService) for (let i of e) {
			let r, n = "";
			switch (i.index) {
				case 256:
					r = "foreground", n = "10";
					break;
				case 257:
					r = "background", n = "11";
					break;
				case 258:
					r = "cursor", n = "12";
					break;
				default: r = "ansi", n = "4;" + i.index;
			}
			switch (i.type) {
				case 0:
					let o = U.toColorRGB(r === "ansi" ? this._themeService.colors.ansi[i.index] : this._themeService.colors[r]);
					this.coreService.triggerDataEvent(`${b.ESC}]${n};${ml(o)}${fs.ST}`);
					break;
				case 1:
					if (r === "ansi") this._themeService.modifyColors((l) => l.ansi[i.index] = j.toColor(...i.color));
					else {
						let l = r;
						this._themeService.modifyColors((a) => a[l] = j.toColor(...i.color));
					}
					break;
				case 2: this._themeService.restoreColor(i.index);
			}
		}
	}
	_setup() {
		super._setup(), this._customKeyEventHandler = void 0;
	}
	get buffer() {
		return this.buffers.active;
	}
	focus() {
		this.textarea && this.textarea.focus({ preventScroll: !0 });
	}
	_handleScreenReaderModeOptionChange(e) {
		e ? !this._accessibilityManager.value && this._renderService && (this._accessibilityManager.value = this._instantiationService.createInstance(Tt, this)) : this._accessibilityManager.clear();
	}
	_handleTextAreaFocus(e) {
		this.coreService.decPrivateModes.sendFocus && this.coreService.triggerDataEvent(b.ESC + "[I"), this.element.classList.add("focus"), this._showCursor(), this._onFocus.fire();
	}
	blur() {
		return this.textarea?.blur();
	}
	_handleTextAreaBlur() {
		this.textarea.value = "", this.refresh(this.buffer.y, this.buffer.y), this.coreService.decPrivateModes.sendFocus && this.coreService.triggerDataEvent(b.ESC + "[O"), this.element.classList.remove("focus"), this._onBlur.fire();
	}
	_syncTextArea() {
		if (!this.textarea || !this.buffer.isCursorInViewport || this._compositionHelper.isComposing || !this._renderService) return;
		let e = this.buffer.ybase + this.buffer.y, i = this.buffer.lines.get(e);
		if (!i) return;
		let r = Math.min(this.buffer.x, this.cols - 1), n = this._renderService.dimensions.css.cell.height, o = i.getWidth(r), l = this._renderService.dimensions.css.cell.width * o, a = this.buffer.y * this._renderService.dimensions.css.cell.height, u = r * this._renderService.dimensions.css.cell.width;
		this.textarea.style.left = u + "px", this.textarea.style.top = a + "px", this.textarea.style.width = l + "px", this.textarea.style.height = n + "px", this.textarea.style.lineHeight = n + "px", this.textarea.style.zIndex = "-5";
	}
	_initGlobal() {
		this._bindKeys(), this._register(L$1(this.element, "copy", (i) => {
			this.hasSelection() && Vs(i, this._selectionService);
		}));
		let e = (i) => qs(i, this.textarea, this.coreService, this.optionsService);
		this._register(L$1(this.textarea, "paste", e)), this._register(L$1(this.element, "paste", e)), Ss ? this._register(L$1(this.element, "mousedown", (i) => {
			i.button === 2 && Pn(i, this.textarea, this.screenElement, this._selectionService, this.options.rightClickSelectsWord);
		})) : this._register(L$1(this.element, "contextmenu", (i) => {
			Pn(i, this.textarea, this.screenElement, this._selectionService, this.options.rightClickSelectsWord);
		})), Bi && this._register(L$1(this.element, "auxclick", (i) => {
			i.button === 1 && Mn(i, this.textarea, this.screenElement);
		}));
	}
	_bindKeys() {
		this._register(L$1(this.textarea, "keyup", (e) => this._keyUp(e), !0)), this._register(L$1(this.textarea, "keydown", (e) => this._keyDown(e), !0)), this._register(L$1(this.textarea, "keypress", (e) => this._keyPress(e), !0)), this._register(L$1(this.textarea, "compositionstart", () => this._compositionHelper.compositionstart())), this._register(L$1(this.textarea, "compositionupdate", (e) => this._compositionHelper.compositionupdate(e))), this._register(L$1(this.textarea, "compositionend", () => this._compositionHelper.compositionend())), this._register(L$1(this.textarea, "input", (e) => this._inputEvent(e), !0)), this._register(this.onRender(() => this._compositionHelper.updateCompositionElements()));
	}
	open(e) {
		if (!e) throw new Error("Terminal requires a parent element.");
		if (e.isConnected || this._logService.debug("Terminal.open was called on an element that was not attached to the DOM"), this.element?.ownerDocument.defaultView && this._coreBrowserService) {
			this.element.ownerDocument.defaultView !== this._coreBrowserService.window && (this._coreBrowserService.window = this.element.ownerDocument.defaultView);
			return;
		}
		this._document = e.ownerDocument, this.options.documentOverride && this.options.documentOverride instanceof Document && (this._document = this.optionsService.rawOptions.documentOverride), this.element = this._document.createElement("div"), this.element.dir = "ltr", this.element.classList.add("terminal"), this.element.classList.add("xterm"), e.appendChild(this.element);
		let i = this._document.createDocumentFragment();
		this._viewportElement = this._document.createElement("div"), this._viewportElement.classList.add("xterm-viewport"), i.appendChild(this._viewportElement), this.screenElement = this._document.createElement("div"), this.screenElement.classList.add("xterm-screen"), this._register(L$1(this.screenElement, "mousemove", (o) => this.updateCursorStyle(o))), this._helperContainer = this._document.createElement("div"), this._helperContainer.classList.add("xterm-helpers"), this.screenElement.appendChild(this._helperContainer), i.appendChild(this.screenElement);
		let r = this.textarea = this._document.createElement("textarea");
		this.textarea.classList.add("xterm-helper-textarea"), this.textarea.setAttribute("aria-label", mi.get()), Ts || this.textarea.setAttribute("aria-multiline", "false"), this.textarea.setAttribute("autocorrect", "off"), this.textarea.setAttribute("autocapitalize", "off"), this.textarea.setAttribute("spellcheck", "false"), this.textarea.tabIndex = 0, this._register(this.optionsService.onSpecificOptionChange("disableStdin", () => r.readOnly = this.optionsService.rawOptions.disableStdin)), this.textarea.readOnly = this.optionsService.rawOptions.disableStdin, this._coreBrowserService = this._register(this._instantiationService.createInstance(Jr, this.textarea, e.ownerDocument.defaultView ?? window, this._document ?? typeof window < "u" ? window.document : null)), this._instantiationService.setService(ae, this._coreBrowserService), this._register(L$1(this.textarea, "focus", (o) => this._handleTextAreaFocus(o))), this._register(L$1(this.textarea, "blur", () => this._handleTextAreaBlur())), this._helperContainer.appendChild(this.textarea), this._charSizeService = this._instantiationService.createInstance(jt, this._document, this._helperContainer), this._instantiationService.setService(nt, this._charSizeService), this._themeService = this._instantiationService.createInstance(ti), this._instantiationService.setService(Re, this._themeService), this._characterJoinerService = this._instantiationService.createInstance(ct), this._instantiationService.setService(or, this._characterJoinerService), this._renderService = this._register(this._instantiationService.createInstance(Qt, this.rows, this.screenElement)), this._instantiationService.setService(ce, this._renderService), this._register(this._renderService.onRenderedViewportChange((o) => this._onRender.fire(o))), this.onResize((o) => this._renderService.resize(o.cols, o.rows)), this._compositionView = this._document.createElement("div"), this._compositionView.classList.add("composition-view"), this._compositionHelper = this._instantiationService.createInstance($t, this.textarea, this._compositionView), this._helperContainer.appendChild(this._compositionView), this._mouseService = this._instantiationService.createInstance(Xt), this._instantiationService.setService(Dt, this._mouseService);
		let n = this._linkifier.value = this._register(this._instantiationService.createInstance(hi, this.screenElement));
		this.element.appendChild(i);
		try {
			this._onWillOpen.fire(this.element);
		} catch {}
		this._renderService.hasRenderer() || this._renderService.setRenderer(this._createRenderer()), this._register(this.onCursorMove(() => {
			this._renderService.handleCursorMove(), this._syncTextArea();
		})), this._register(this.onResize(() => this._renderService.handleResize(this.cols, this.rows))), this._register(this.onBlur(() => this._renderService.handleBlur())), this._register(this.onFocus(() => this._renderService.handleFocus())), this._viewport = this._register(this._instantiationService.createInstance(zt, this.element, this.screenElement)), this._register(this._viewport.onRequestScrollLines((o) => {
			super.scrollLines(o, !1), this.refresh(0, this.rows - 1);
		})), this._selectionService = this._register(this._instantiationService.createInstance(ei, this.element, this.screenElement, n)), this._instantiationService.setService(Qs, this._selectionService), this._register(this._selectionService.onRequestScrollLines((o) => this.scrollLines(o.amount, o.suppressScrollEvent))), this._register(this._selectionService.onSelectionChange(() => this._onSelectionChange.fire())), this._register(this._selectionService.onRequestRedraw((o) => this._renderService.handleSelectionChanged(o.start, o.end, o.columnSelectMode))), this._register(this._selectionService.onLinuxMouseSelection((o) => {
			this.textarea.value = o, this.textarea.focus(), this.textarea.select();
		})), this._register($.any(this._onScroll.event, this._inputHandler.onScroll)(() => {
			this._selectionService.refresh(), this._viewport?.queueSync();
		})), this._register(this._instantiationService.createInstance(Gt, this.screenElement)), this._register(L$1(this.element, "mousedown", (o) => this._selectionService.handleMouseDown(o))), this.coreMouseService.areMouseEventsActive ? (this._selectionService.disable(), this.element.classList.add("enable-mouse-events")) : this._selectionService.enable(), this.options.screenReaderMode && (this._accessibilityManager.value = this._instantiationService.createInstance(Tt, this)), this._register(this.optionsService.onSpecificOptionChange("screenReaderMode", (o) => this._handleScreenReaderModeOptionChange(o))), this.options.overviewRuler.width && (this._overviewRulerRenderer = this._register(this._instantiationService.createInstance(bt, this._viewportElement, this.screenElement))), this.optionsService.onSpecificOptionChange("overviewRuler", (o) => {
			!this._overviewRulerRenderer && o && this._viewportElement && this.screenElement && (this._overviewRulerRenderer = this._register(this._instantiationService.createInstance(bt, this._viewportElement, this.screenElement)));
		}), this._charSizeService.measure(), this.refresh(0, this.rows - 1), this._initGlobal(), this.bindMouse();
	}
	_createRenderer() {
		return this._instantiationService.createInstance(Yt, this, this._document, this.element, this.screenElement, this._viewportElement, this._helperContainer, this.linkifier);
	}
	bindMouse() {
		let e = this, i = this.element;
		function r(l) {
			let a = e._mouseService.getMouseReportCoords(l, e.screenElement);
			if (!a) return !1;
			let u, h;
			switch (l.overrideType || l.type) {
				case "mousemove":
					h = 32, l.buttons === void 0 ? (u = 3, l.button !== void 0 && (u = l.button < 3 ? l.button : 3)) : u = l.buttons & 1 ? 0 : l.buttons & 4 ? 1 : l.buttons & 2 ? 2 : 3;
					break;
				case "mouseup":
					h = 0, u = l.button < 3 ? l.button : 3;
					break;
				case "mousedown":
					h = 1, u = l.button < 3 ? l.button : 3;
					break;
				case "wheel":
					if (e._customWheelEventHandler && e._customWheelEventHandler(l) === !1) return !1;
					let c = l.deltaY;
					if (c === 0 || e.coreMouseService.consumeWheelEvent(l, e._renderService?.dimensions?.device?.cell?.height, e._coreBrowserService?.dpr) === 0) return !1;
					h = c < 0 ? 0 : 1, u = 4;
					break;
				default: return !1;
			}
			return h === void 0 || u === void 0 || u > 4 ? !1 : e.coreMouseService.triggerMouseEvent({
				col: a.col,
				row: a.row,
				x: a.x,
				y: a.y,
				button: u,
				action: h,
				ctrl: l.ctrlKey,
				alt: l.altKey,
				shift: l.shiftKey
			});
		}
		let n = {
			mouseup: null,
			wheel: null,
			mousedrag: null,
			mousemove: null
		}, o = {
			mouseup: (l) => (r(l), l.buttons || (this._document.removeEventListener("mouseup", n.mouseup), n.mousedrag && this._document.removeEventListener("mousemove", n.mousedrag)), this.cancel(l)),
			wheel: (l) => (r(l), this.cancel(l, !0)),
			mousedrag: (l) => {
				l.buttons && r(l);
			},
			mousemove: (l) => {
				l.buttons || r(l);
			}
		};
		this._register(this.coreMouseService.onProtocolChange((l) => {
			l ? (this.optionsService.rawOptions.logLevel === "debug" && this._logService.debug("Binding to mouse events:", this.coreMouseService.explainEvents(l)), this.element.classList.add("enable-mouse-events"), this._selectionService.disable()) : (this._logService.debug("Unbinding from mouse events."), this.element.classList.remove("enable-mouse-events"), this._selectionService.enable()), l & 8 ? n.mousemove || (i.addEventListener("mousemove", o.mousemove), n.mousemove = o.mousemove) : (i.removeEventListener("mousemove", n.mousemove), n.mousemove = null), l & 16 ? n.wheel || (i.addEventListener("wheel", o.wheel, { passive: !1 }), n.wheel = o.wheel) : (i.removeEventListener("wheel", n.wheel), n.wheel = null), l & 2 ? n.mouseup || (n.mouseup = o.mouseup) : (this._document.removeEventListener("mouseup", n.mouseup), n.mouseup = null), l & 4 ? n.mousedrag || (n.mousedrag = o.mousedrag) : (this._document.removeEventListener("mousemove", n.mousedrag), n.mousedrag = null);
		})), this.coreMouseService.activeProtocol = this.coreMouseService.activeProtocol, this._register(L$1(i, "mousedown", (l) => {
			if (l.preventDefault(), this.focus(), !(!this.coreMouseService.areMouseEventsActive || this._selectionService.shouldForceSelection(l))) return r(l), n.mouseup && this._document.addEventListener("mouseup", n.mouseup), n.mousedrag && this._document.addEventListener("mousemove", n.mousedrag), this.cancel(l);
		})), this._register(L$1(i, "wheel", (l) => {
			if (!n.wheel) {
				if (this._customWheelEventHandler && this._customWheelEventHandler(l) === !1) return !1;
				if (!this.buffer.hasScrollback) {
					if (l.deltaY === 0) return !1;
					if (e.coreMouseService.consumeWheelEvent(l, e._renderService?.dimensions?.device?.cell?.height, e._coreBrowserService?.dpr) === 0) return this.cancel(l, !0);
					let h = b.ESC + (this.coreService.decPrivateModes.applicationCursorKeys ? "O" : "[") + (l.deltaY < 0 ? "A" : "B");
					return this.coreService.triggerDataEvent(h, !0), this.cancel(l, !0);
				}
			}
		}, { passive: !1 }));
	}
	refresh(e, i) {
		this._renderService?.refreshRows(e, i);
	}
	updateCursorStyle(e) {
		this._selectionService?.shouldColumnSelect(e) ? this.element.classList.add("column-select") : this.element.classList.remove("column-select");
	}
	_showCursor() {
		this.coreService.isCursorInitialized || (this.coreService.isCursorInitialized = !0, this.refresh(this.buffer.y, this.buffer.y));
	}
	scrollLines(e, i) {
		this._viewport ? this._viewport.scrollLines(e) : super.scrollLines(e, i), this.refresh(0, this.rows - 1);
	}
	scrollPages(e) {
		this.scrollLines(e * (this.rows - 1));
	}
	scrollToTop() {
		this.scrollLines(-this._bufferService.buffer.ydisp);
	}
	scrollToBottom(e) {
		e && this._viewport ? this._viewport.scrollToLine(this.buffer.ybase, !0) : this.scrollLines(this._bufferService.buffer.ybase - this._bufferService.buffer.ydisp);
	}
	scrollToLine(e) {
		let i = e - this._bufferService.buffer.ydisp;
		i !== 0 && this.scrollLines(i);
	}
	paste(e) {
		Cn(e, this.textarea, this.coreService, this.optionsService);
	}
	attachCustomKeyEventHandler(e) {
		this._customKeyEventHandler = e;
	}
	attachCustomWheelEventHandler(e) {
		this._customWheelEventHandler = e;
	}
	registerLinkProvider(e) {
		return this._linkProviderService.registerLinkProvider(e);
	}
	registerCharacterJoiner(e) {
		if (!this._characterJoinerService) throw new Error("Terminal must be opened first");
		let i = this._characterJoinerService.register(e);
		return this.refresh(0, this.rows - 1), i;
	}
	deregisterCharacterJoiner(e) {
		if (!this._characterJoinerService) throw new Error("Terminal must be opened first");
		this._characterJoinerService.deregister(e) && this.refresh(0, this.rows - 1);
	}
	get markers() {
		return this.buffer.markers;
	}
	registerMarker(e) {
		return this.buffer.addMarker(this.buffer.ybase + this.buffer.y + e);
	}
	registerDecoration(e) {
		return this._decorationService.registerDecoration(e);
	}
	hasSelection() {
		return this._selectionService ? this._selectionService.hasSelection : !1;
	}
	select(e, i, r) {
		this._selectionService.setSelection(e, i, r);
	}
	getSelection() {
		return this._selectionService ? this._selectionService.selectionText : "";
	}
	getSelectionPosition() {
		if (!(!this._selectionService || !this._selectionService.hasSelection)) return {
			start: {
				x: this._selectionService.selectionStart[0],
				y: this._selectionService.selectionStart[1]
			},
			end: {
				x: this._selectionService.selectionEnd[0],
				y: this._selectionService.selectionEnd[1]
			}
		};
	}
	clearSelection() {
		this._selectionService?.clearSelection();
	}
	selectAll() {
		this._selectionService?.selectAll();
	}
	selectLines(e, i) {
		this._selectionService?.selectLines(e, i);
	}
	_keyDown(e) {
		if (this._keyDownHandled = !1, this._keyDownSeen = !0, this._customKeyEventHandler && this._customKeyEventHandler(e) === !1) return !1;
		let i = this.browser.isMac && this.options.macOptionIsMeta && e.altKey;
		if (!i && !this._compositionHelper.keydown(e)) return this.options.scrollOnUserInput && this.buffer.ybase !== this.buffer.ydisp && this.scrollToBottom(!0), !1;
		!i && (e.key === "Dead" || e.key === "AltGraph") && (this._unprocessedDeadKey = !0);
		let r = Il(e, this.coreService.decPrivateModes.applicationCursorKeys, this.browser.isMac, this.options.macOptionIsMeta);
		if (this.updateCursorStyle(e), r.type === 3 || r.type === 2) {
			let n = this.rows - 1;
			return this.scrollLines(r.type === 2 ? -n : n), this.cancel(e, !0);
		}
		if (r.type === 1 && this.selectAll(), this._isThirdLevelShift(this.browser, e) || (r.cancel && this.cancel(e, !0), !r.key) || e.key && !e.ctrlKey && !e.altKey && !e.metaKey && e.key.length === 1 && e.key.charCodeAt(0) >= 65 && e.key.charCodeAt(0) <= 90) return !0;
		if (this._unprocessedDeadKey) return this._unprocessedDeadKey = !1, !0;
		if ((r.key === b.ETX || r.key === b.CR) && (this.textarea.value = ""), this._onKey.fire({
			key: r.key,
			domEvent: e
		}), this._showCursor(), this.coreService.triggerDataEvent(r.key, !0), !this.optionsService.rawOptions.screenReaderMode || e.altKey || e.ctrlKey) return this.cancel(e, !0);
		this._keyDownHandled = !0;
	}
	_isThirdLevelShift(e, i) {
		let r = e.isMac && !this.options.macOptionIsMeta && i.altKey && !i.ctrlKey && !i.metaKey || e.isWindows && i.altKey && i.ctrlKey && !i.metaKey || e.isWindows && i.getModifierState("AltGraph");
		return i.type === "keypress" ? r : r && (!i.keyCode || i.keyCode > 47);
	}
	_keyUp(e) {
		this._keyDownSeen = !1, !(this._customKeyEventHandler && this._customKeyEventHandler(e) === !1) && (Tc(e) || this.focus(), this.updateCursorStyle(e), this._keyPressHandled = !1);
	}
	_keyPress(e) {
		let i;
		if (this._keyPressHandled = !1, this._keyDownHandled || this._customKeyEventHandler && this._customKeyEventHandler(e) === !1) return !1;
		if (this.cancel(e), e.charCode) i = e.charCode;
		else if (e.which === null || e.which === void 0) i = e.keyCode;
		else if (e.which !== 0 && e.charCode !== 0) i = e.which;
		else return !1;
		return !i || (e.altKey || e.ctrlKey || e.metaKey) && !this._isThirdLevelShift(this.browser, e) ? !1 : (i = String.fromCharCode(i), this._onKey.fire({
			key: i,
			domEvent: e
		}), this._showCursor(), this.coreService.triggerDataEvent(i, !0), this._keyPressHandled = !0, this._unprocessedDeadKey = !1, !0);
	}
	_inputEvent(e) {
		if (e.data && e.inputType === "insertText" && (!e.composed || !this._keyDownSeen) && !this.optionsService.rawOptions.screenReaderMode) {
			if (this._keyPressHandled) return !1;
			this._unprocessedDeadKey = !1;
			let i = e.data;
			return this.coreService.triggerDataEvent(i, !0), this.cancel(e), !0;
		}
		return !1;
	}
	resize(e, i) {
		if (e === this.cols && i === this.rows) {
			this._charSizeService && !this._charSizeService.hasValidSize && this._charSizeService.measure();
			return;
		}
		super.resize(e, i);
	}
	_afterResize(e, i) {
		this._charSizeService?.measure();
	}
	clear() {
		if (!(this.buffer.ybase === 0 && this.buffer.y === 0)) {
			this.buffer.clearAllMarkers(), this.buffer.lines.set(0, this.buffer.lines.get(this.buffer.ybase + this.buffer.y)), this.buffer.lines.length = 1, this.buffer.ydisp = 0, this.buffer.ybase = 0, this.buffer.y = 0;
			for (let e = 1; e < this.rows; e++) this.buffer.lines.push(this.buffer.getBlankLine(X));
			this._onScroll.fire({ position: this.buffer.ydisp }), this.refresh(0, this.rows - 1);
		}
	}
	reset() {
		this.options.rows = this.rows, this.options.cols = this.cols;
		let e = this._customKeyEventHandler;
		this._setup(), super.reset(), this._selectionService?.reset(), this._decorationService.reset(), this._customKeyEventHandler = e, this.refresh(0, this.rows - 1);
	}
	clearTextureAtlas() {
		this._renderService?.clearTextureAtlas();
	}
	_reportFocus() {
		this.element?.classList.contains("focus") ? this.coreService.triggerDataEvent(b.ESC + "[I") : this.coreService.triggerDataEvent(b.ESC + "[O");
	}
	_reportWindowsOptions(e) {
		if (this._renderService) switch (e) {
			case 0:
				let i = this._renderService.dimensions.css.canvas.width.toFixed(0), r = this._renderService.dimensions.css.canvas.height.toFixed(0);
				this.coreService.triggerDataEvent(`${b.ESC}[4;${r};${i}t`);
				break;
			case 1:
				let n = this._renderService.dimensions.css.cell.width.toFixed(0), o = this._renderService.dimensions.css.cell.height.toFixed(0);
				this.coreService.triggerDataEvent(`${b.ESC}[6;${o};${n}t`);
		}
	}
	cancel(e, i) {
		if (!(!this.options.cancelEvents && !i)) return e.preventDefault(), e.stopPropagation(), !1;
	}
};
function Tc(s) {
	return s.keyCode === 16 || s.keyCode === 17 || s.keyCode === 18;
}
var xn = class {
	constructor() {
		this._addons = [];
	}
	dispose() {
		for (let t = this._addons.length - 1; t >= 0; t--) this._addons[t].instance.dispose();
	}
	loadAddon(t, e) {
		let i = {
			instance: e,
			dispose: e.dispose,
			isDisposed: !1
		};
		this._addons.push(i), e.dispose = () => this._wrappedAddonDispose(i), e.activate(t);
	}
	_wrappedAddonDispose(t) {
		if (t.isDisposed) return;
		let e = -1;
		for (let i = 0; i < this._addons.length; i++) if (this._addons[i] === t) {
			e = i;
			break;
		}
		if (e === -1) throw new Error("Could not dispose an addon that has not been loaded");
		t.isDisposed = !0, t.dispose.apply(t.instance), this._addons.splice(e, 1);
	}
};
var wn = class {
	constructor(t) {
		this._line = t;
	}
	get isWrapped() {
		return this._line.isWrapped;
	}
	get length() {
		return this._line.length;
	}
	getCell(t, e) {
		if (!(t < 0 || t >= this._line.length)) return e ? (this._line.loadCell(t, e), e) : this._line.loadCell(t, new q());
	}
	translateToString(t, e, i) {
		return this._line.translateToString(t, e, i);
	}
};
var Ji = class {
	constructor(t, e) {
		this._buffer = t;
		this.type = e;
	}
	init(t) {
		return this._buffer = t, this;
	}
	get cursorY() {
		return this._buffer.y;
	}
	get cursorX() {
		return this._buffer.x;
	}
	get viewportY() {
		return this._buffer.ydisp;
	}
	get baseY() {
		return this._buffer.ybase;
	}
	get length() {
		return this._buffer.lines.length;
	}
	getLine(t) {
		let e = this._buffer.lines.get(t);
		if (e) return new wn(e);
	}
	getNullCell() {
		return new q();
	}
};
var Dn = class extends D {
	constructor(e) {
		super();
		this._core = e;
		this._onBufferChange = this._register(new v$1());
		this.onBufferChange = this._onBufferChange.event;
		this._normal = new Ji(this._core.buffers.normal, "normal"), this._alternate = new Ji(this._core.buffers.alt, "alternate"), this._core.buffers.onBufferActivate(() => this._onBufferChange.fire(this.active));
	}
	get active() {
		if (this._core.buffers.active === this._core.buffers.normal) return this.normal;
		if (this._core.buffers.active === this._core.buffers.alt) return this.alternate;
		throw new Error("Active buffer is neither normal nor alternate");
	}
	get normal() {
		return this._normal.init(this._core.buffers.normal);
	}
	get alternate() {
		return this._alternate.init(this._core.buffers.alt);
	}
};
var Rn = class {
	constructor(t) {
		this._core = t;
	}
	registerCsiHandler(t, e) {
		return this._core.registerCsiHandler(t, (i) => e(i.toArray()));
	}
	addCsiHandler(t, e) {
		return this.registerCsiHandler(t, e);
	}
	registerDcsHandler(t, e) {
		return this._core.registerDcsHandler(t, (i, r) => e(i, r.toArray()));
	}
	addDcsHandler(t, e) {
		return this.registerDcsHandler(t, e);
	}
	registerEscHandler(t, e) {
		return this._core.registerEscHandler(t, e);
	}
	addEscHandler(t, e) {
		return this.registerEscHandler(t, e);
	}
	registerOscHandler(t, e) {
		return this._core.registerOscHandler(t, e);
	}
	addOscHandler(t, e) {
		return this.registerOscHandler(t, e);
	}
};
var Ln = class {
	constructor(t) {
		this._core = t;
	}
	register(t) {
		this._core.unicodeService.register(t);
	}
	get versions() {
		return this._core.unicodeService.versions;
	}
	get activeVersion() {
		return this._core.unicodeService.activeVersion;
	}
	set activeVersion(t) {
		this._core.unicodeService.activeVersion = t;
	}
};
var Ic = ["cols", "rows"];
var Ue = 0;
var Dl = class extends D {
	constructor(t) {
		super(), this._core = this._register(new yn(t)), this._addonManager = this._register(new xn()), this._publicOptions = { ...this._core.options };
		let e = (r) => this._core.options[r], i = (r, n) => {
			this._checkReadonlyOptions(r), this._core.options[r] = n;
		};
		for (let r in this._core.options) {
			let n = {
				get: e.bind(this, r),
				set: i.bind(this, r)
			};
			Object.defineProperty(this._publicOptions, r, n);
		}
	}
	_checkReadonlyOptions(t) {
		if (Ic.includes(t)) throw new Error(`Option "${t}" can only be set in the constructor`);
	}
	_checkProposedApi() {
		if (!this._core.optionsService.rawOptions.allowProposedApi) throw new Error("You must set the allowProposedApi option to true to use proposed API");
	}
	get onBell() {
		return this._core.onBell;
	}
	get onBinary() {
		return this._core.onBinary;
	}
	get onCursorMove() {
		return this._core.onCursorMove;
	}
	get onData() {
		return this._core.onData;
	}
	get onKey() {
		return this._core.onKey;
	}
	get onLineFeed() {
		return this._core.onLineFeed;
	}
	get onRender() {
		return this._core.onRender;
	}
	get onResize() {
		return this._core.onResize;
	}
	get onScroll() {
		return this._core.onScroll;
	}
	get onSelectionChange() {
		return this._core.onSelectionChange;
	}
	get onTitleChange() {
		return this._core.onTitleChange;
	}
	get onWriteParsed() {
		return this._core.onWriteParsed;
	}
	get element() {
		return this._core.element;
	}
	get parser() {
		return this._parser || (this._parser = new Rn(this._core)), this._parser;
	}
	get unicode() {
		return this._checkProposedApi(), new Ln(this._core);
	}
	get textarea() {
		return this._core.textarea;
	}
	get rows() {
		return this._core.rows;
	}
	get cols() {
		return this._core.cols;
	}
	get buffer() {
		return this._buffer || (this._buffer = this._register(new Dn(this._core))), this._buffer;
	}
	get markers() {
		return this._checkProposedApi(), this._core.markers;
	}
	get modes() {
		let t = this._core.coreService.decPrivateModes, e = "none";
		switch (this._core.coreMouseService.activeProtocol) {
			case "X10":
				e = "x10";
				break;
			case "VT200":
				e = "vt200";
				break;
			case "DRAG":
				e = "drag";
				break;
			case "ANY": e = "any";
		}
		return {
			applicationCursorKeysMode: t.applicationCursorKeys,
			applicationKeypadMode: t.applicationKeypad,
			bracketedPasteMode: t.bracketedPasteMode,
			insertMode: this._core.coreService.modes.insertMode,
			mouseTrackingMode: e,
			originMode: t.origin,
			reverseWraparoundMode: t.reverseWraparound,
			sendFocusMode: t.sendFocus,
			synchronizedOutputMode: t.synchronizedOutput,
			wraparoundMode: t.wraparound
		};
	}
	get options() {
		return this._publicOptions;
	}
	set options(t) {
		for (let e in t) this._publicOptions[e] = t[e];
	}
	blur() {
		this._core.blur();
	}
	focus() {
		this._core.focus();
	}
	input(t, e = !0) {
		this._core.input(t, e);
	}
	resize(t, e) {
		this._verifyIntegers(t, e), this._core.resize(t, e);
	}
	open(t) {
		this._core.open(t);
	}
	attachCustomKeyEventHandler(t) {
		this._core.attachCustomKeyEventHandler(t);
	}
	attachCustomWheelEventHandler(t) {
		this._core.attachCustomWheelEventHandler(t);
	}
	registerLinkProvider(t) {
		return this._core.registerLinkProvider(t);
	}
	registerCharacterJoiner(t) {
		return this._checkProposedApi(), this._core.registerCharacterJoiner(t);
	}
	deregisterCharacterJoiner(t) {
		this._checkProposedApi(), this._core.deregisterCharacterJoiner(t);
	}
	registerMarker(t = 0) {
		return this._verifyIntegers(t), this._core.registerMarker(t);
	}
	registerDecoration(t) {
		return this._checkProposedApi(), this._verifyPositiveIntegers(t.x ?? 0, t.width ?? 0, t.height ?? 0), this._core.registerDecoration(t);
	}
	hasSelection() {
		return this._core.hasSelection();
	}
	select(t, e, i) {
		this._verifyIntegers(t, e, i), this._core.select(t, e, i);
	}
	getSelection() {
		return this._core.getSelection();
	}
	getSelectionPosition() {
		return this._core.getSelectionPosition();
	}
	clearSelection() {
		this._core.clearSelection();
	}
	selectAll() {
		this._core.selectAll();
	}
	selectLines(t, e) {
		this._verifyIntegers(t, e), this._core.selectLines(t, e);
	}
	dispose() {
		super.dispose();
	}
	scrollLines(t) {
		this._verifyIntegers(t), this._core.scrollLines(t);
	}
	scrollPages(t) {
		this._verifyIntegers(t), this._core.scrollPages(t);
	}
	scrollToTop() {
		this._core.scrollToTop();
	}
	scrollToBottom() {
		this._core.scrollToBottom();
	}
	scrollToLine(t) {
		this._verifyIntegers(t), this._core.scrollToLine(t);
	}
	clear() {
		this._core.clear();
	}
	write(t, e) {
		this._core.write(t, e);
	}
	writeln(t, e) {
		this._core.write(t), this._core.write(`\r
`, e);
	}
	paste(t) {
		this._core.paste(t);
	}
	refresh(t, e) {
		this._verifyIntegers(t, e), this._core.refresh(t, e);
	}
	reset() {
		this._core.reset();
	}
	clearTextureAtlas() {
		this._core.clearTextureAtlas();
	}
	loadAddon(t) {
		this._addonManager.loadAddon(this, t);
	}
	static get strings() {
		return {
			get promptLabel() {
				return mi.get();
			},
			set promptLabel(t) {
				mi.set(t);
			},
			get tooMuchOutput() {
				return _i.get();
			},
			set tooMuchOutput(t) {
				_i.set(t);
			}
		};
	}
	_verifyIntegers(...t) {
		for (Ue of t) if (Ue === 1 / 0 || isNaN(Ue) || Ue % 1 !== 0) throw new Error("This API only accepts integers");
	}
	_verifyPositiveIntegers(...t) {
		for (Ue of t) if (Ue && (Ue === 1 / 0 || isNaN(Ue) || Ue % 1 !== 0 || Ue < 0)) throw new Error("This API only accepts positive integers");
	}
};
//#endregion
//#region node_modules/@xterm/addon-fit/lib/addon-fit.mjs
/**
* Copyright (c) 2014-2024 The xterm.js authors. All rights reserved.
* @license MIT
*
* Copyright (c) 2012-2013, Christopher Jeffrey (MIT License)
* @license MIT
*
* Originally forked from (with the author's permission):
*   Fabrice Bellard's javascript vt100 for jslinux:
*   http://bellard.org/jslinux/
*   Copyright (c) 2011 Fabrice Bellard
*/
var h = 2;
var _$1 = 1;
var o = class {
	activate(e) {
		this._terminal = e;
	}
	dispose() {}
	fit() {
		let e = this.proposeDimensions();
		if (!e || !this._terminal || isNaN(e.cols) || isNaN(e.rows)) return;
		let t = this._terminal._core;
		(this._terminal.rows !== e.rows || this._terminal.cols !== e.cols) && (t._renderService.clear(), this._terminal.resize(e.cols, e.rows));
	}
	proposeDimensions() {
		if (!this._terminal || !this._terminal.element || !this._terminal.element.parentElement) return;
		let t = this._terminal._core._renderService.dimensions;
		if (t.css.cell.width === 0 || t.css.cell.height === 0) return;
		let s = this._terminal.options.scrollback === 0 ? 0 : this._terminal.options.overviewRuler?.width || 14, r = window.getComputedStyle(this._terminal.element.parentElement), l = parseInt(r.getPropertyValue("height")), a = Math.max(0, parseInt(r.getPropertyValue("width"))), i = window.getComputedStyle(this._terminal.element), n = {
			top: parseInt(i.getPropertyValue("padding-top")),
			bottom: parseInt(i.getPropertyValue("padding-bottom")),
			right: parseInt(i.getPropertyValue("padding-right")),
			left: parseInt(i.getPropertyValue("padding-left"))
		}, m = n.top + n.bottom, d = n.right + n.left, c = l - m, p = a - d - s;
		return {
			cols: Math.max(h, Math.floor(p / t.css.cell.width)),
			rows: Math.max(_$1, Math.floor(c / t.css.cell.height))
		};
	}
};
//#endregion
//#region node_modules/@xterm/addon-web-links/lib/addon-web-links.mjs
/**
* Copyright (c) 2014-2024 The xterm.js authors. All rights reserved.
* @license MIT
*
* Copyright (c) 2012-2013, Christopher Jeffrey (MIT License)
* @license MIT
*
* Originally forked from (with the author's permission):
*   Fabrice Bellard's javascript vt100 for jslinux:
*   http://bellard.org/jslinux/
*   Copyright (c) 2011 Fabrice Bellard
*/
var v = class {
	constructor(e, t, n, o = {}) {
		this._terminal = e;
		this._regex = t;
		this._handler = n;
		this._options = o;
	}
	provideLinks(e, t) {
		let n = g.computeLink(e, this._regex, this._terminal, this._handler);
		t(this._addCallbacks(n));
	}
	_addCallbacks(e) {
		return e.map((t) => (t.leave = this._options.leave, t.hover = (n, o) => {
			if (this._options.hover) {
				let { range: p } = t;
				this._options.hover(n, o, p);
			}
		}, t));
	}
};
function k(l) {
	try {
		let e = new URL(l), t = e.password && e.username ? `${e.protocol}//${e.username}:${e.password}@${e.host}` : e.username ? `${e.protocol}//${e.username}@${e.host}` : `${e.protocol}//${e.host}`;
		return l.toLocaleLowerCase().startsWith(t.toLocaleLowerCase());
	} catch {
		return !1;
	}
}
var g = class l {
	static computeLink(e, t, n, o) {
		let p = new RegExp(t.source, (t.flags || "") + "g"), [i, r] = l._getWindowedLineStrings(e - 1, n), s = i.join(""), a, d = [];
		for (; a = p.exec(s);) {
			let u = a[0];
			if (!k(u)) continue;
			let [c, h] = l._mapStrIdx(n, r, 0, a.index), [m, f] = l._mapStrIdx(n, c, h, u.length);
			if (c === -1 || h === -1 || m === -1 || f === -1) continue;
			let b = {
				start: {
					x: h + 1,
					y: c + 1
				},
				end: {
					x: f,
					y: m + 1
				}
			};
			d.push({
				range: b,
				text: u,
				activate: o
			});
		}
		return d;
	}
	static _getWindowedLineStrings(e, t) {
		let n, o = e, p = e, i = 0, r = "", s = [];
		if (n = t.buffer.active.getLine(e)) {
			let a = n.translateToString(!0);
			if (n.isWrapped && a[0] !== " ") {
				for (i = 0; (n = t.buffer.active.getLine(--o)) && i < 2048 && (r = n.translateToString(!0), i += r.length, s.push(r), !(!n.isWrapped || r.indexOf(" ") !== -1)););
				s.reverse();
			}
			for (s.push(a), i = 0; (n = t.buffer.active.getLine(++p)) && n.isWrapped && i < 2048 && (r = n.translateToString(!0), i += r.length, s.push(r), r.indexOf(" ") === -1););
		}
		return [s, o];
	}
	static _mapStrIdx(e, t, n, o) {
		let p = e.buffer.active, i = p.getNullCell(), r = n;
		for (; o;) {
			let s = p.getLine(t);
			if (!s) return [-1, -1];
			for (let a = r; a < s.length; ++a) {
				s.getCell(a, i);
				let d = i.getChars();
				if (i.getWidth() && (o -= d.length || 1, a === s.length - 1 && d === "")) {
					let c = p.getLine(t + 1);
					c && c.isWrapped && (c.getCell(0, i), i.getWidth() === 2 && (o += 1));
				}
				if (o < 0) return [t, a];
			}
			t++, r = 0;
		}
		return [t, r];
	}
};
var _ = /(https?|HTTPS?):[/]{2}[^\s"'!*(){}|\\\^<>`]*[^\s"':,.!?{}|\\\^~\[\]`()<>]/;
function w(l, e) {
	let t = window.open();
	if (t) {
		try {
			t.opener = null;
		} catch {}
		t.location.href = e;
	} else console.warn("Opening link blocked as opener could not be cleared");
}
var L = class {
	constructor(e = w, t = {}) {
		this._handler = e;
		this._options = t;
	}
	activate(e) {
		this._terminal = e;
		let t = this._options, n = t.urlRegex || _;
		this._linkProvider = this._terminal.registerLinkProvider(new v(this._terminal, n, this._handler, t));
	}
	dispose() {
		this._linkProvider?.dispose();
	}
};
//#endregion
//#region src/lib/serverPaths.ts
var windowsServer = false;
function noteServerHome(home) {
	if (typeof home === "string" && home) windowsServer = isWindowsFullPath(home);
}
function serverIsWindows() {
	return windowsServer;
}
function isWindowsFullPath(text) {
	return /^[A-Za-z]:[\\/]/.test(text) || /^\\\\[^\\]/.test(text);
}
function splitPath(path) {
	const t = path.length > 1 ? path.replace(/[\\/]+$/, "") || path.slice(0, 1) : path;
	const i = Math.max(t.lastIndexOf("/"), t.lastIndexOf("\\"));
	if (i < 0) return {
		parent: "",
		name: t
	};
	const head = t.slice(0, i);
	const name = t.slice(i + 1);
	if (i === 0) return {
		parent: name ? t[0] : "",
		name
	};
	if (/^[A-Za-z]:$/.test(head)) return {
		parent: head + t[i],
		name
	};
	return {
		parent: head,
		name
	};
}
function pathLeaf(path) {
	return splitPath(path).name;
}
function fullPathHint() {
	return windowsServer ? "a full path like C:\\Users\\you\\project" : "a full path starting with / or ~";
}
//#endregion
//#region src/lib/agentNames.ts
var AGENT_NAMES = {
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
	trae: "TRAE CLI"
};
function agentName(provider) {
	return AGENT_NAMES[provider] || (provider ? provider.charAt(0).toUpperCase() + provider.slice(1) : "Agent");
}
//#endregion
//#region src/lib/format.ts
function errMsg(err) {
	const msg = err?.message;
	if (typeof msg === "string" && msg) return msg;
	if (typeof err === "string" && err) return err;
	return "Something went wrong, and MindFlock got no reason why.";
}
function fmtTokens(n) {
	n = n || 0;
	if (n < 1e3) return String(n);
	if (n < 1e6) return (n / 1e3).toFixed(n < 1e4 ? 1 : 0) + "k";
	return (n / 1e6).toFixed(1) + "M";
}
function fmtUsd(u) {
	u = u || 0;
	if (u <= 0) return "$0";
	if (u < .01) return "<$0.01";
	if (u < 10) return "$" + u.toFixed(2);
	if (u < 1e3) return "$" + u.toFixed(1);
	return "$" + (u / 1e3).toFixed(1) + "k";
}
function provLabel(name) {
	if (!name) return "";
	return agentName(name).replace(/ Code$/, "");
}
function relTime(ts, opts = {}) {
	const suffix = opts.suffix ?? " ago";
	const secs = Math.max(0, Math.floor((opts.now ?? Date.now() / 1e3) - ts));
	if (secs < 60) return secs + "s" + suffix;
	if (secs < 3600) return Math.floor(secs / 60) + "m" + suffix;
	if (secs < 86400) return Math.floor(secs / 3600) + "h" + suffix;
	return Math.floor(secs / 86400) + "d" + suffix;
}
function fmtDurationShort(ms) {
	const mm = Math.max(1, Math.round(ms / 6e4));
	return mm >= 60 ? Math.floor(mm / 60) + "h " + mm % 60 + "m" : "~" + mm + "m";
}
function displayBranch(inst) {
	const full = inst.branch || "";
	let m = full.match(/^feature\/sc-\d+\/(.+)$/);
	if (m) return m[1];
	m = full.match(/^mindflock\/(.+)$/);
	if (m) return m[1];
	return full || inst.program || "";
}
function humanSize$1(bytes) {
	if (bytes < 1024) return bytes + " B";
	if (bytes < 1048576) return (bytes / 1024).toFixed(1) + " KB";
	if (bytes < 1073741824) return (bytes / 1048576).toFixed(1) + " MB";
	return (bytes / 1073741824).toFixed(2) + " GB";
}
function pathBasename(p) {
	const s = (p || "").replace(/[\\/]+$/, "");
	const i = Math.max(s.lastIndexOf("/"), s.lastIndexOf("\\"));
	return i >= 0 ? s.slice(i + 1) : s;
}
function firstLine(text) {
	for (const l of String(text || "").split("\n")) {
		const t = l.trim();
		if (t) return t;
	}
	return "";
}
//#endregion
//#region src/lib/stateWords.ts
var STATE_WORDS = {
	permission: {
		label: "Asks permission",
		tone: "attention",
		needsYou: true
	},
	question: {
		label: "Question",
		tone: "attention",
		needsYou: true
	},
	your_step: {
		label: "Your turn",
		tone: "attention",
		needsYou: true
	},
	paused: {
		label: "Paused",
		tone: "attention",
		needsYou: true
	},
	halted: {
		label: "Step failed",
		tone: "failed",
		needsYou: true
	},
	offline: {
		label: "Agent closed",
		tone: "failed",
		needsYou: false
	},
	couldnt_start: {
		label: "Couldn't start",
		tone: "failed",
		needsYou: false
	},
	trying_again: {
		label: "Trying again",
		tone: "quiet",
		needsYou: false
	},
	working: {
		label: "Working",
		tone: "working",
		needsYou: false
	},
	idle: {
		label: "Awaiting task",
		tone: "quiet",
		needsYou: false
	},
	ready_to_check: {
		label: "Ready to check",
		tone: "quiet",
		needsYou: false
	}
};
var ACTION_WORDS = {
	answer: "Answer",
	done: "Done",
	carryOn: "Carry on",
	retry: "Retry",
	skip: "Skip",
	restart: "Restart",
	open: "Open"
};
function toneClass(tone) {
	return "mf-tone-" + tone;
}
var NEED_YOU_COUNT_CLASS = "mf-count-need-you";
function toneOf(t) {
	switch (t) {
		case "attention": return "attention";
		case "broken": return "failed";
		case "working":
		case "verifying": return "working";
		default: return "quiet";
	}
}
function askWordKey(inst) {
	const a = inst?.asking;
	return a && typeof a === "object" && a.kind === "dialog" && !a.select ? "permission" : "question";
}
function stateWordKey(ss, inst) {
	if (ss.state === "needs_you") switch (ss.reason) {
		case "question": return askWordKey(inst);
		case "flight_you": return "your_step";
		case "flight_paused": return "paused";
		case "flight_halted": return "halted";
		default: return null;
	}
	if (ss.state === "offline") {
		if (ss.label === STATE_WORDS.couldnt_start.label) return "couldnt_start";
		return ss.label === STATE_WORDS.offline.label ? "offline" : null;
	}
	if (ss.state === "starting") return ss.label === STATE_WORDS.trying_again.label ? "trying_again" : null;
	if (ss.state === "working") return ss.label === STATE_WORDS.working.label ? "working" : null;
	if (ss.state === "idle") {
		if (ss.label === STATE_WORDS.ready_to_check.label) return "ready_to_check";
		return ss.label === STATE_WORDS.idle.label && !ss.end ? "idle" : null;
	}
	return null;
}
function chipOf(ss, inst) {
	const key = stateWordKey(ss, inst);
	if (key) return {
		key,
		label: STATE_WORDS[key].label,
		tone: STATE_WORDS[key].tone
	};
	return {
		key: null,
		label: ss.label,
		tone: toneOf(ss.tone)
	};
}
function chipSaidWords(ss, chipLabel, namesState = true, inst) {
	const out = [String(chipLabel || "").trim().toLowerCase()];
	if (!namesState) return out.filter(Boolean);
	const key = stateWordKey(ss, inst);
	if (key === "working") out.push("working");
	else if (key === "idle") out.push("idle");
	else if (key === "offline") out.push("offline");
	else if (key === "permission" || key === "question") out.push("needs you", "needs your answer", "question");
	if (ss.state === "limit") out.push("usage limit — waiting", "usage limit", "waiting on limit");
	if (ss.waiting || ss.state === "starting" && /^waiting\b/i.test(ss.label)) out.push("waiting");
	if (/^sleeping$/i.test(ss.label)) out.push("sleeping");
	return out.filter(Boolean);
}
var LEAD_GLYPH = /^[?✓✗!⇡⇄]\s*/;
var AGE = /^\d+[smhd](\s+\d+[smhd])*$/;
function withoutChipWords(text, said) {
	const words = [...said].map((w) => w.toLowerCase().replace(LEAD_GLYPH, "").trim()).filter(Boolean);
	words.sort((a, b) => b.length - a.length);
	const keep = [];
	for (const part of String(text || "").split(" · ")) {
		const p = part.trim();
		if (!p) continue;
		const bare = p.replace(LEAD_GLYPH, "");
		const low = bare.toLowerCase();
		let kept = p;
		for (const w of words) {
			if (low === w) {
				kept = null;
				break;
			}
			if (low.startsWith(w + " ")) {
				const rest = bare.slice(w.length).trim();
				if (AGE.test(rest)) kept = rest;
				else if (rest.startsWith("— ")) kept = rest.slice(2).trim() || null;
				else continue;
				break;
			}
		}
		if (kept) keep.push(kept);
	}
	return keep.join(" · ");
}
//#endregion
//#region src/lib/autopilot.ts
var LANE_ORDER = [
	"leave",
	"commit",
	"push",
	"pr",
	"merge"
];
var LANE_CHOICES = LANE_ORDER;
var SESSION_DEPTHS = [
	"commit",
	"push",
	"pr",
	"merge"
];
var SOURCE_DEPTHS = [
	"commit",
	"push",
	"pr"
];
var SOURCE_OFF_LABEL = "Agent only";
var SOURCE_RUNGS = ["leave", ...SOURCE_DEPTHS];
function capSourceDepth(v) {
	if (!String(v || "").trim()) return "leave";
	const lane = normalizeLane(v);
	if (lane === "leave") return "leave";
	return lane && SOURCE_DEPTHS.includes(lane) ? lane : "pr";
}
function sourceRungLabel(lane) {
	return lane === "leave" ? SOURCE_OFF_LABEL : LANE_LABEL[lane];
}
var ROUTE_OF_LANE = {
	leave: "none",
	commit: "builtin:lane-commit",
	push: "builtin:lane-push",
	pr: "builtin:lane-pr",
	merge: "builtin:lane-merge"
};
var ROUTE_LABEL = {
	leave: "Just the agent",
	commit: "Commit",
	push: "Push",
	pr: "Open a PR",
	merge: "Merge when green"
};
function routeOfLane(lane) {
	return ROUTE_OF_LANE[normalizeLane(lane) || "leave"];
}
function laneOfRoute(route) {
	const r = String(route || "").trim();
	if (!r) return "";
	return Object.keys(ROUTE_OF_LANE).find((l) => ROUTE_OF_LANE[l] === r) ?? "";
}
var LANE_LABEL = {
	leave: "Agent only",
	commit: "Commit",
	push: "Push",
	pr: "Open PR",
	merge: "Merge when green"
};
var LANE_SHORT = {
	leave: "off",
	commit: "Commit",
	push: "Push",
	pr: "PR",
	merge: "Merge"
};
var LANE_DESC = {
	leave: "MindFlock doesn't commit anything — you take it from there",
	commit: "Commit with a message written from the diff once the agent stops and your hooks pass",
	push: "Commit and push once the agent stops and your hooks pass",
	pr: "Commit, push and open a PR once the agent stops and your hooks pass",
	merge: "Commit, push, open a PR and merge it once its checks pass"
};
function normalizeLane(v) {
	const s = String(v || "").trim().toLowerCase();
	if (s === "agent" || s === "off" || s === "none") return "leave";
	return LANE_ORDER.includes(s) ? s : "";
}
function laneDefault(setting) {
	return normalizeLane(setting) || "leave";
}
function laneLabel(value) {
	if (!String(value || "").trim()) return LANE_LABEL.leave;
	const lane = normalizeLane(value);
	return lane ? LANE_LABEL[lane] : String(value);
}
function autopilotChipTitle(run) {
	const target = laneLabel(run.depth);
	if (run.state === "halted") return "Shipping halted: " + (run.reason || "unknown reason") + (run.note ? "\n" + run.note : "");
	if (run.state === "done") return "Reached " + target + " — done; it is back to Just the agent.";
	const where = run.note ? " — " + run.note : run.step ? " (last step: " + run.step + ")" : " (waiting to start)";
	const skipped = run.skipped?.length ? "\nSkipped hooks: " + run.skipped.join(", ") : "";
	return "Going as far as " + target + where + skipped;
}
function mergeBlockerLabel(ms) {
	switch (ms.state) {
		case "dirty": return "conflicts";
		case "behind": return "behind base";
		case "draft": return "draft PR";
		case "blocked":
			if (ms.checks === "failed") return "checks failed";
			if (ms.checks === "pending") return "checks…";
			return "review needed";
		default: return ms.mergeable === null ? "checking…" : "can't merge";
	}
}
//#endregion
//#region src/lib/flights.ts
var MAIN_TRIGGERS = ["main_push", "main_red"];
function parallelSpan(steps, i) {
	const pid = steps[i]?.parallel?.id || "";
	if (!pid) return [i, i + 1];
	let lo = i;
	let hi = i + 1;
	while (lo > 0 && steps[lo - 1]?.parallel?.id === pid) lo--;
	while (hi < steps.length && steps[hi]?.parallel?.id === pid) hi++;
	return [lo, hi];
}
var PARALLEL_UNSAFE = /* @__PURE__ */ new Set([
	"agent",
	"ship",
	"reviews",
	"verify",
	"split",
	"join",
	"land",
	"sync",
	"loop",
	"judge"
]);
function isParallelSafe(kind, kinds) {
	const def = kinds?.find((k) => k.kind === kind);
	if (def && typeof def.parallel_safe === "boolean") return def.parallel_safe;
	return !PARALLEL_UNSAFE.has(kind);
}
function repeatsOf(rec) {
	const raw = rec?.repeats;
	if (!Array.isArray(raw)) return [];
	return raw.filter((r) => r && typeof r === "object" && String(r.why ?? "").trim()).map((r) => ({
		run: Number(r.run) || 2,
		at: Number(r.at) || 0,
		why: String(r.why).trim()
	}));
}
function repeatLines(rec) {
	return repeatsOf(rec).map((r) => "Run " + r.run + ": " + r.why);
}
function isLive(f) {
	return f.state === "running" || f.state === "waiting_you" || f.state === "paused" || f.state === "halted";
}
function isShown$1(f) {
	return isLive(f) || f.state === "ready";
}
function flightDrives(f) {
	return !!f && (f.state === "running" || f.state === "waiting_you" || f.state === "paused");
}
function perchLabel(title) {
	const t = String(title || "").trim().replace(/^(you|perch|wait for me):\s*/i, "");
	return t ? "Wait for me: " + t : "Wait for me";
}
function perchedOnYou(stepTitle) {
	const t = String(stepTitle || "").trim().replace(/^(you|perch|wait for me|your step|your turn|needs you):\s*/i, "");
	return STATE_WORDS.your_step.label + (t ? ": " + t : "");
}
function stepStateOf(f, step, index) {
	const rec = f.step_states?.[step.id]?.state;
	if (rec) return rec;
	if (index < f.cursor) return "done";
	if (index === f.cursor && isLive(f)) return f.state === "waiting_you" ? "waiting_you" : f.state === "paused" ? "pending" : "running";
	return "pending";
}
function flightProgress(f) {
	const states = f.steps.map((s, i) => stepStateOf(f, s, i));
	const current = f.steps[f.cursor] || null;
	return {
		done: states.filter((s) => s === "done" || s === "skipped").length,
		total: f.steps.length,
		current,
		currentState: current ? f.step_states?.[current.id] || null : null,
		states
	};
}
function stepActor(step, kinds) {
	const def = kinds?.find((k) => k.kind === step.kind);
	if (def) return def.actor;
	return step.kind === "you" ? "you" : "robot";
}
function currentElapsed(f, now = Date.now()) {
	const cur = f.steps[f.cursor];
	const since = cur ? Number(f.step_states?.[cur.id]?.since) || 0 : 0;
	return since > 0 ? relTime(since, {
		now: now / 1e3,
		suffix: ""
	}) : "";
}
function stripDots(f) {
	const total = "steps" in f ? f.steps.length : Math.max(0, Number(f.total) || 0);
	if (total <= 1) return "";
	return "Step " + Math.min(Math.max(1, (Number(f.cursor) || 0) + 1), total) + " of " + total;
}
function haltedWhy(stopTitle, reason) {
	const r = String(reason || "").trim();
	const t = String(stopTitle || "").trim();
	if (t && r.toLowerCase().startsWith(t.toLowerCase() + " ")) {
		const rest = r.slice(t.length).trim();
		return rest ? rest[0].toUpperCase() + rest.slice(1) : r;
	}
	return r;
}
var short$1 = (s, n = 48) => {
	const t = s.replace(/\s+/g, " ").trim();
	return t.length > n ? t.slice(0, n - 1).trimEnd() + "…" : t;
};
function waitsFor(f, title, max = 48) {
	let what = "";
	if ("steps" in f) {
		const cur = f.steps[f.cursor];
		const ss = cur ? f.step_states?.[cur.id] : void 0;
		const failed = String(ss?.detail?.failed_reason ?? "").trim();
		what = failed ? "Failed: " + failed : youText(f);
	} else what = String(f.reason ?? "");
	what = max > 0 ? short$1(haltedWhy(title, what), max) : haltedWhy(title, what).replace(/\s+/g, " ").trim();
	return what.toLowerCase() === title.trim().toLowerCase() ? "" : what;
}
function stripParts(f, now = Date.now()) {
	const title = "steps" in f ? f.steps[f.cursor]?.title || "" : f.step?.title || "";
	if (!(f.state === "halted" || f.state === "waiting_you")) {
		const line = stripLabel(f, now);
		return {
			plan: line,
			dots: "",
			state: "",
			what: "",
			stop: "",
			whole: line
		};
	}
	const elapsed = "steps" in f ? currentElapsed(f, now) : "";
	const what = f.state === "halted" ? haltedWhy(title, String(f.reason ?? "")).replace(/\s+/g, " ").trim() : waitsFor(f, title, 0);
	const out = {
		plan: f.plan_name || "",
		dots: stripDots(f),
		state: f.state === "halted" ? STATE_WORDS.halted.label : STATE_WORDS.your_step.label,
		what,
		stop: title + (elapsed ? " (" + elapsed + ")" : "")
	};
	return {
		...out,
		whole: [
			out.plan,
			out.dots,
			out.state,
			out.what,
			out.stop
		].filter((x) => x.trim()).join(" · ")
	};
}
function stripLabel(f, now = Date.now()) {
	const title = "steps" in f ? f.steps[f.cursor]?.title || "" : f.step?.title || "";
	const elapsed = "steps" in f ? currentElapsed(f, now) : "";
	let lead = "";
	if (f.state === "paused") lead = STATE_WORDS.paused.label + " · ";
	else if (f.state === "halted") {
		const why = short$1(haltedWhy(title, String(f.reason ?? "")));
		lead = STATE_WORDS.halted.label + " · " + (why ? why + " · " : "");
	} else if (f.state === "waiting_you") {
		const what = waitsFor(f, title);
		lead = STATE_WORDS.your_step.label + " · " + (what ? what + " · " : "");
	}
	const tail = f.state === "done" ? "Finished" : f.state === "cancelled" ? "Cancelled" : lead + title + (elapsed ? " (" + elapsed + ")" : "");
	return [
		f.plan_name,
		stripDots(f),
		tail
	].filter((x) => x.trim()).join(" · ");
}
function rowWaitsOnYou(row) {
	return !!row && row.state === "waiting_you";
}
function youItems(step) {
	const raw = step?.config?.items;
	return (Array.isArray(raw) ? raw : typeof raw === "string" ? raw.split("\n") : []).map((x) => String(x).trim()).filter(Boolean);
}
function youText(f) {
	const cur = f.steps[f.cursor];
	return String(cur?.config?.text ?? "").trim() || (cur ? f.step_states?.[cur.id]?.note || "" : "") || f.reason || "";
}
var WAITING_KIND_HEAD = {
	tickets: "Tickets",
	prs: "Pull requests",
	issues: "Issues"
};
var WAITING_KIND_BADGE = {
	tickets: "Ticket",
	prs: "PR",
	issues: "Issue"
};
function waitingAuto(kind, status) {
	if (!status) return false;
	if (kind === "tickets") return !!status.available && !!(status.desired ?? status.running);
	if (kind === "prs") return status.pr_enabled === true;
	return status.issues_enabled === true;
}
function builtinPlanFor(kind, plans) {
	const own = kind === "prs" || kind === "pr" ? "builtin:pr" : kind === "issues" || kind === "issue" ? "builtin:issue" : kind === "tickets" || kind === "ticket" ? "builtin:ticket" : "builtin:" + kind;
	if (plans) return plans.some((p) => p.id === own) ? own : "builtin:ticket";
	return own === "builtin:issue" ? "builtin:ticket" : own;
}
function fieldOptions(f) {
	return (f.options || []).map((o) => {
		const value = typeof o === "string" ? o : String(o.value);
		return {
			value,
			label: optionLabel(f, value, typeof o === "string" ? o : String(o.label || o.value))
		};
	});
}
function optionLabel(f, value, fallback) {
	const l = f?.option_labels?.[value];
	return typeof l === "string" && l.trim() ? l : fallback;
}
function stopsBefore(steps, step) {
	const list = steps || [];
	const at = list.findIndex((s) => s.id === step.id);
	const before = at >= 0 ? list.slice(0, at) : list.slice();
	const g = step.group?.name;
	const out = [{
		value: "",
		label: g ? "the first stop of " + g : "the first stop"
	}];
	for (const s of before) {
		const c = {
			value: s.id,
			label: (s.title || "").trim() || s.kind
		};
		if (s.group?.name) c.group = s.group.name;
		out.push(c);
	}
	return out;
}
var STOP_MIME = "application/x-mindflock-stop";
function newStep(def, taken) {
	const config = {};
	for (const f of def.fields) if (f.default !== void 0) config[f.name] = f.default;
	let n = taken.length + 1;
	while (taken.includes("s" + n)) n++;
	return {
		id: "s" + n,
		kind: def.kind,
		title: def.default_title || def.label,
		config,
		on_fail: defaultOnFail(def)
	};
}
function defaultOnFail(def) {
	const v = def?.default_on_fail;
	return v && Object.prototype.hasOwnProperty.call(ON_FAIL_LABEL, v) ? v : "halt";
}
function planFromSteps(name, steps, trigger) {
	return {
		name: name.trim() || "New route",
		description: "",
		builtin: false,
		trigger: trigger ? { ...trigger } : {
			kind: "manual",
			schedule: null,
			paused: false
		},
		session: {
			repo_path: "",
			program: "",
			model: "",
			in_place: false
		},
		steps: steps.map((s, i) => {
			const config = {};
			for (const [k, v] of Object.entries(s.config || {})) {
				if (k.startsWith("_") || v === void 0) continue;
				config[k] = Array.isArray(v) ? v.slice() : v && typeof v === "object" ? JSON.parse(JSON.stringify(v)) : v;
			}
			const out = {
				id: "s" + (i + 1),
				kind: s.kind,
				title: s.title,
				config,
				on_fail: s.on_fail || "halt"
			};
			if (s.when?.trim()) out.when = s.when.trim();
			return out;
		})
	};
}
var TRIGGER_LABEL = {
	manual: "By hand",
	ticket: "Ticket",
	pr: "Pull request",
	issue: "Issue",
	schedule: "Schedule",
	main_push: "When main moves",
	main_red: "When main is red",
	hook: "When a hook fires"
};
var TRIGGER_GROUPS = [
	{
		v: "manual",
		label: "By hand"
	},
	{
		v: "schedule",
		label: "On a schedule"
	},
	{
		v: "event",
		label: "When something happens"
	}
];
var EVENT_TRIGGERS = [
	"ticket",
	"pr",
	"issue",
	"main_push",
	"main_red",
	"hook"
];
var EVENT_LABEL = {
	ticket: "A ticket",
	pr: "A pull request",
	issue: "An issue",
	main_push: "Main moves",
	main_red: "Main is red",
	hook: "A hook fires"
};
var EVENT_GROUP_HINT = "A ticket, a PR, an issue, main moves or goes red, a hook.";
var TRIGGER_HINT = {
	manual: "Nothing starts it by itself: you run it from Stops, or on a session's route.",
	schedule: "",
	ticket: "Incoming work starts it for a new ticket, when that ticket's source takes this route.",
	pr: "Incoming work starts it for a pull request, when that repository's PR source takes this route.",
	issue: "Incoming work starts it for a new issue, when that repository's issue source takes this route.",
	main_push: "Its default branch (origin/HEAD, else main) is fetched every minute; a new tip starts it.",
	main_red: "The CI checks of its default branch's tip, once per commit; red starts it.",
	hook: "POST anything here — Grafana, Slack, CI; a JSON title or text (else the first 80 characters) names the run."
};
function triggerGroup(kind) {
	return kind === "manual" ? "manual" : kind === "schedule" ? "schedule" : "event";
}
function kindOfGroup(group, current) {
	if (group === "manual") return "manual";
	if (group === "schedule") return "schedule";
	return EVENT_TRIGGERS.includes(current) ? current : EVENT_TRIGGERS[0];
}
function triggerPausable(kind) {
	return kind === "schedule" || kind === "hook" || MAIN_TRIGGERS.includes(kind);
}
function triggerMakesSession(kind) {
	return kind === "manual" || kind === "schedule" || kind === "hook" || MAIN_TRIGGERS.includes(kind);
}
function hookUrl(trigger, origin) {
	const token = trigger.token || "";
	if (!token) return "";
	return (origin ?? (typeof window !== "undefined" && window.location ? window.location.origin : "")) + "/api/hooks/flyway/" + token;
}
var ON_FAIL_LABEL = {
	halt: "Halt",
	agent: "Let the agent fix it",
	skip: "Skip",
	you: "Ask me"
};
function legacyFlightsRoute(target) {
	const raw = String(target || "").trim();
	const cut = raw.indexOf("/");
	const word = cut < 0 ? raw : raw.slice(0, cut);
	const rest = cut < 0 ? "" : raw.slice(cut + 1);
	if (word === "flyways" || word === "plans") return {
		to: "flyways",
		plan: rest
	};
	if (word === "sources") return {
		to: "intake",
		target: rest || null
	};
	if (word === "checklists") return {
		to: "sky",
		focus: "",
		behaviors: rest ? { branch: rest } : { board: true }
	};
	if (word === "schedule") return {
		to: "schedule",
		target: rest || null
	};
	return {
		to: "sky",
		focus: word === "sky" ? rest : ""
	};
}
function extrasFormOf(s) {
	return {
		precheck: s?.precheck?.command || "",
		precheckTimeout: Number(s?.precheck?.timeout_s) || 0,
		spread: s?.spread === true
	};
}
function extrasOf(f) {
	const out = {};
	const command = f.precheck.trim();
	if (command) out.precheck = f.precheckTimeout ? {
		command,
		timeout_s: f.precheckTimeout
	} : { command };
	if (f.spread && f.days !== "once") out.spread = true;
	return out;
}
function whenFormOf(s) {
	const base = {
		days: "daily",
		at: "21:00",
		date: "",
		cron: "0 21 * * 1-5",
		seeded: "",
		...extrasFormOf(s)
	};
	if (!s) return base;
	if ("once" in s && s.once) return {
		...base,
		days: "once",
		at: s.once.slice(11, 16),
		date: s.once.slice(0, 10)
	};
	if ("cron" in s && s.cron) return {
		...base,
		days: "cron",
		cron: s.cron
	};
	if ("at" in s && s.at) return {
		...base,
		days: s.days === "weekdays" ? "weekdays" : "daily",
		at: s.at
	};
	return base;
}
function scheduleOfWhen(f) {
	const extra = extrasOf(f);
	if (f.days === "cron") return f.cron.trim() ? {
		cron: f.cron.trim(),
		...extra
	} : null;
	if (f.days === "once") return f.date && f.at ? {
		once: f.date + "T" + f.at,
		...extra
	} : null;
	return f.at ? {
		at: f.at,
		days: f.days,
		...extra
	} : null;
}
function planChoices(plans, kind, value = "") {
	const builtin = plans.find((p) => p.id === builtinPlanFor(kind, plans));
	const ordered = [...plans.filter((p) => p.builtin), ...plans.filter((p) => !p.builtin)];
	const out = [{
		value: "",
		label: "Default · " + (builtin?.name || "built-in stops")
	}];
	for (const p of ordered) out.push({
		value: p.id,
		label: p.name,
		builtin: p.builtin
	});
	if (value && !plans.some((p) => p.id === value)) out.push({
		value,
		label: value + " (not found)"
	});
	return out;
}
var SHIP_WORD = {
	commit: "Commit",
	push: "Push",
	pr: "Open PR",
	merge: "Merge when green"
};
var LADDER = [
	"commit",
	"push",
	"pr",
	"merge"
];
function stopsSummaryWords(steps) {
	return (steps || []).map((s) => s.kind === "agent" ? "Agent" : String(s.title || "").trim() || (s.kind === "ship" ? SHIP_WORD[String(s.config?.lane || "")] || "" : "") || s.kind);
}
var LADDER_BASE = {
	tickets: "builtin:ticket",
	issues: "builtin:ticket",
	prs: "builtin:pr"
};
function sourceReach(kind, src, plans) {
	const rung = capSourceDepth(src.depth);
	const plan = String(src.plan || "").trim();
	const found = plan && plans ? plans.find((p) => p.id === plan) : void 0;
	if (plan && (found || !plans)) return {
		choice: "plan:" + plan,
		words: found?.name || plan,
		own: true,
		rung,
		missing: "",
		steps: found ? stopsSummaryWords(found.steps) : [],
		planId: plan
	};
	const ship = rung === "leave" ? [] : LADDER.slice(0, LADDER.indexOf(rung) + 1);
	return {
		choice: rung,
		words: sourceRungLabel(rung),
		own: false,
		rung,
		missing: plan,
		steps: ["Agent", ...ship.map((l) => SHIP_WORD[l])],
		planId: rung === "leave" ? "" : LADDER_BASE[kind] + "@" + rung
	};
}
function sourcePlanOptions(plans, kind) {
	const triggers = {
		tickets: ["ticket"],
		prs: ["pr"],
		issues: ["issue", "ticket"]
	};
	const mine = (plans || []).filter((p) => !p.builtin);
	const ours = (plans || []).filter((p) => p.builtin && triggers[kind].includes(String(p.trigger?.kind || "")));
	return [...mine, ...ours].map((p) => ({
		value: p.id,
		label: p.name,
		builtin: !!p.builtin
	}));
}
var PLAN_FIELD = "plan";
function normalizeFlightRows(rows) {
	return rows.map((r) => {
		const f = r.flight;
		if (!f || f.id) return r;
		return {
			...r,
			flight: null,
			flight_branch: f.branch && f.branch.step ? {
				parent: f.branch.parent,
				step: f.branch.step
			} : null
		};
	});
}
function nextIsHaltPoint(flight) {
	for (let k = flight.cursor + 1; k < flight.steps.length; k++) {
		const s = flight.steps[k];
		const ss = flight.step_states?.[s.id];
		if (ss && (ss.state === "done" || ss.state === "skipped")) continue;
		return !!s.halt && !ss?.detail?.halt_hit;
	}
	return false;
}
function skipCarriesOn(flight) {
	if (flight.state !== "paused") return false;
	return flight.steps.slice(flight.cursor + 1).some((s) => {
		const st = flight.step_states?.[s.id]?.state;
		return st !== "done" && st !== "skipped";
	}) && !nextIsHaltPoint(flight);
}
function sessionGone(flight, rows) {
	return !!rows && !!flight.session && !rows.some((r) => r.title === flight.session);
}
function canFixStep(flight) {
	if (!flight || !flight.session || flight.state !== "halted" && flight.state !== "waiting_you") return false;
	const step = flight.steps[flight.cursor];
	const ss = step ? flight.step_states?.[step.id] : void 0;
	if (!ss) return false;
	if (ss.state === "failed") return !ss.detail?.moved_on;
	return ss.state === "waiting_you" && !!ss.detail?.failed_reason;
}
var FIX_LEADS = /* @__PURE__ */ new Set([
	"test",
	"checks",
	"verify"
]);
function retryWorksGone(kind, kinds) {
	const def = kinds?.find((k) => k?.kind === kind);
	return !!def && def.needs_session === false;
}
function haltedRemedies(o) {
	if (o.gone) {
		const out = [];
		if (o.state === "halted") out.push("again");
		if (o.retryWorks) out.push("retry");
		return [
			...out,
			"skip",
			"stop"
		];
	}
	if (o.canFix && FIX_LEADS.has(o.kind)) return [
		"fix",
		"retry",
		"skip"
	];
	return o.canFix ? [
		"retry",
		"fix",
		"skip"
	] : ["retry", "skip"];
}
//#endregion
//#region src/lib/toast.ts
var timers = /* @__PURE__ */ new WeakMap();
var MAIN_ID = "cs-toast";
var HELD_ID = "cs-toast-held";
var BASE_BOTTOM = 18;
var HELD_STEP = 42;
var HALF_WIDTH = 180;
function toastBottom() {
	let lift = BASE_BOTTOM;
	if (typeof document === "undefined" || typeof window === "undefined" || !document.querySelectorAll) return lift;
	const vw = window.innerWidth;
	const vh = window.innerHeight;
	const cx = vw / 2;
	for (const el of Array.from(document.querySelectorAll("[data-toast-clear]"))) {
		const r = el.getBoundingClientRect();
		if (!r.height || !r.width || r.right < cx - HALF_WIDTH || r.left > cx + HALF_WIDTH) continue;
		if (r.top < vh / 2 || r.top >= vh) continue;
		lift = Math.max(lift, Math.round(vh - r.top + 10));
	}
	return lift;
}
var ACTION_LINGER_MS = 2e3;
function looksLikeError(msg) {
	return /^(couldn[’']t|could not|can[’']t|cannot|error\b)|\bfailed\b/i.test(String(msg || "").trim());
}
function toastDuration(msg, o = {}) {
	if (o.duration) return o.duration;
	const err = o.error ?? looksLikeError(msg);
	const floor = o.action || o.onClick ? 6e3 : err ? 2500 : 1400;
	const read = 600 + 45 * String(msg || "").length;
	return Math.min(1e4, Math.max(floor, read));
}
function retire(box) {
	clearTimeout(timers.get(box));
	box.classList.remove("show", "clickable", "has-action");
	box.onclick = null;
	if (box.id === HELD_ID) setTimeout(() => box.remove?.(), 200);
}
function setTimer(box, ms) {
	clearTimeout(timers.get(box));
	timers.set(box, setTimeout(() => retire(box), ms));
}
function dropHeld() {
	const held = document.getElementById(HELD_ID);
	if (!held) return;
	clearTimeout(timers.get(held));
	held.remove?.();
}
var sink = null;
function setToastSink(s) {
	sink = s;
}
function toast(msg, opts) {
	const o = opts || {};
	if (sink) return sink.show(msg, o);
	let el = document.getElementById(MAIN_ID);
	if (el && o.action) dropHeld();
	else if (el && el.classList.contains("has-action") && el.classList.contains("show")) {
		dropHeld();
		el.id = HELD_ID;
		el.classList.add("held");
		if (el.style) el.style.bottom = toastBottom() + HELD_STEP + "px";
		el = null;
	}
	if (!el) {
		el = document.createElement("div");
		el.id = MAIN_ID;
		document.body.appendChild(el);
	}
	const box = el;
	if (box.style) box.style.bottom = toastBottom() + "px";
	const err = o.error ?? looksLikeError(msg);
	box.setAttribute?.("role", err ? "alert" : "status");
	box.setAttribute?.("aria-live", err ? "assertive" : "polite");
	const hide = () => retire(box);
	const linger = () => setTimer(box, ACTION_LINGER_MS);
	const hold = () => clearTimeout(timers.get(box));
	if (o.action) {
		const act = o.action;
		const text = document.createElement("span");
		text.className = "cs-toast-msg";
		text.textContent = msg;
		const btn = document.createElement("button");
		btn.type = "button";
		btn.className = "cs-toast-act";
		btn.textContent = act.label;
		btn.setAttribute("aria-label", act.ariaLabel || act.label + ": " + msg);
		if (o.title) btn.title = o.title;
		btn.onfocus = hold;
		btn.onblur = linger;
		btn.onclick = (e) => {
			e.stopPropagation();
			hide();
			act.onClick();
		};
		box.replaceChildren(text, btn);
	} else box.textContent = msg;
	box.title = o.title || "";
	box.classList.toggle("clickable", !!o.onClick);
	box.classList.toggle("has-action", !!o.action);
	box.classList.toggle("is-error", err);
	box.onclick = o.onClick ? () => {
		hide();
		o.onClick();
	} : null;
	box.onmouseenter = o.action ? hold : null;
	box.onmouseleave = o.action ? linger : null;
	box.classList.add("show");
	setTimer(box, toastDuration(msg, o));
}
function retractToast(msg) {
	sink?.retract(msg);
	if (typeof document === "undefined") return;
	for (const id of [MAIN_ID, HELD_ID]) {
		const el = document.getElementById(id);
		if (!el || !el.classList.contains("show")) continue;
		if ((el.querySelector?.(".cs-toast-msg")?.textContent ?? el.textContent) === msg) retire(el);
	}
}
function publishToast() {
	const w = window;
	w.mindflock = w.mindflock || {};
	w.mindflock.toast = toast;
}
//#endregion
//#region src/api/guardNotice.ts
var clip$2 = (s, n = 80) => s.length > n ? s.slice(0, n - 1) + "…" : s;
function guardNoticeText(body) {
	if (!body || typeof body !== "object") return "";
	const g = body.guard;
	if (!g || typeof g !== "object") return "";
	const parts = [];
	if (g.rewritten) parts.push("Your guard hook rewrote this prompt: sent “" + clip$2(String(g.sent_text ?? "")) + "” instead of “" + clip$2(String(g.original ?? "")) + "”");
	for (const w of Array.isArray(g.warnings) ? g.warnings : []) parts.push(String(w));
	return parts.join(" · ");
}
function mayCarryGuard(text) {
	return text.includes("\"guard\"");
}
//#endregion
//#region src/api/client.ts
var ApiError = class extends Error {
	status;
	body;
	constructor(status, message, body) {
		super(message);
		this.status = status;
		this.body = body;
	}
};
async function request(path, opts) {
	const init = { ...opts };
	if (opts && "json" in opts && opts.json !== void 0) {
		init.method = init.method || "POST";
		init.headers = {
			"Content-Type": "application/json",
			...init.headers || {}
		};
		init.body = JSON.stringify(opts.json);
	}
	let r;
	try {
		r = await fetch(path, init);
	} catch (err) {
		if (err?.name === "AbortError") throw err;
		throw new ApiError(0, UNREACHABLE, null);
	}
	if (r.status === 401) {
		location.reload();
		throw new ApiError(401, "unauthorized", null);
	}
	const text = await r.text();
	if (!r.ok) {
		const body = parse(text);
		let msg = statusSentence(r.status);
		if (body && typeof body === "object") {
			const b = body;
			const listed = validationSentence(b.detail);
			if (typeof b.detail === "string" && b.detail) msg = b.detail;
			else if (listed) msg = listed;
			else if (typeof b.error === "string" && b.error) msg = b.error;
		}
		throw new ApiError(r.status, msg, body);
	}
	if (mayCarryGuard(text)) {
		const note = guardNoticeText(parse(text));
		if (note && typeof document !== "undefined") toast(note, { duration: 6e3 });
	}
	return text;
}
var UNREACHABLE = "Couldn't reach MindFlock. Is it still running?";
function validationSentence(detail) {
	if (!Array.isArray(detail) || !detail.length) return "";
	const first = detail[0];
	const msg = typeof first?.msg === "string" ? first.msg.trim() : "";
	if (!msg) return "";
	const loc = Array.isArray(first?.loc) ? first.loc : [];
	const field = loc.length > 1 ? loc[loc.length - 1] : "";
	return typeof field === "string" && field ? field + ": " + msg : msg;
}
function statusSentence(status) {
	if (status === 404) return "MindFlock couldn't find that — it may have just been removed.";
	if (status >= 500) return "MindFlock hit an error (details in the log).";
	return "MindFlock couldn't do that (error " + status + ").";
}
function parse(text) {
	try {
		return text ? JSON.parse(text) : null;
	} catch {
		return text;
	}
}
async function api(path, opts) {
	return parse(await request(path, opts));
}
function apiText(path, opts) {
	return request(path, opts);
}
async function apiRaw(path, init) {
	const r = await fetch(path, init);
	if (r.status === 401) {
		location.reload();
		throw new ApiError(401, "unauthorized", null);
	}
	return r;
}
function instApi(title, suffix, opts) {
	return api("/api/instances/" + encodeURIComponent(title) + suffix, opts);
}
//#endregion
//#region src/lib/guest.ts
var locked = [];
var listeners$2 = /* @__PURE__ */ new Set();
function splitLockedRows(list) {
	if (!Array.isArray(list)) {
		setLocked([]);
		return list;
	}
	if (!list.some((i) => i.locked)) {
		if (locked.length) setLocked([]);
		return list;
	}
	const keep = [];
	const out = [];
	for (const i of list) if (i.locked) out.push({
		title: i.title,
		status: i.status,
		device: i.device
	});
	else keep.push(i);
	setLocked(out);
	return keep;
}
function setLocked(rows) {
	if (rows.length === locked.length && rows.every((r, i) => r.title === locked[i].title && r.status === locked[i].status && r.device === locked[i].device)) return;
	locked = rows;
	for (const l of listeners$2) l();
}
function guestNote(guest) {
	if (!guest) return "";
	const n = guest.sessions.length;
	const where = n === 1 ? "one session" : `${n} sessions`;
	const who = guest.name || guest.label;
	return who ? `You're here as ${who} — ${where}` : `Guest link — ${where}`;
}
//#endregion
//#region src/lib/usageRefresh.ts
var USAGE_COALESCE_MS = 5e3;
function nudgeUsage(now, lastRefreshAt, trailingQueued, coalesceMs = USAGE_COALESCE_MS) {
	if (lastRefreshAt == null) return { action: "refresh" };
	const elapsed = now - lastRefreshAt;
	if (elapsed < 0 || elapsed >= coalesceMs) return { action: "refresh" };
	if (trailingQueued) return { action: "skip" };
	return {
		action: "schedule",
		delayMs: coalesceMs - elapsed
	};
}
//#endregion
//#region node_modules/zustand/esm/vanilla.mjs
var createStoreImpl = (createState) => {
	let state;
	const listeners = /* @__PURE__ */ new Set();
	const setState = (partial, replace) => {
		const nextState = typeof partial === "function" ? partial(state) : partial;
		if (!Object.is(nextState, state)) {
			const previousState = state;
			state = (replace != null ? replace : typeof nextState !== "object" || nextState === null) ? nextState : Object.assign({}, state, nextState);
			listeners.forEach((listener) => listener(state, previousState));
		}
	};
	const getState = () => state;
	const getInitialState = () => initialState;
	const subscribe = (listener) => {
		listeners.add(listener);
		return () => listeners.delete(listener);
	};
	const api = {
		setState,
		getState,
		getInitialState,
		subscribe
	};
	const initialState = state = createState(setState, getState, api);
	return api;
};
var createStore = ((createState) => createState ? createStoreImpl(createState) : createStoreImpl);
//#endregion
//#region node_modules/zustand/esm/react.mjs
var identity = (arg) => arg;
function useStore(api, selector = identity) {
	const slice = import_react.useSyncExternalStore(api.subscribe, import_react.useCallback(() => selector(api.getState()), [api, selector]), () => selector(api.getInitialState()));
	import_react.useDebugValue(slice);
	return slice;
}
var createImpl = (createState) => {
	const api = createStore(createState);
	const useBoundStore = (selector) => useStore(api, selector);
	Object.assign(useBoundStore, api);
	return useBoundStore;
};
var create = ((createState) => createState ? createImpl(createState) : createImpl);
//#endregion
//#region src/lib/breakTimer.ts
var BREAK_MIN_MINUTES = 5;
var BREAK_MAX_MINUTES = 480;
var BREAK_DEFAULT_MINUTES = 60;
var SNOOZE_MS = 3e5;
var IDLE_MIN_MINUTES = 1;
var IDLE_MAX_MINUTES = 480;
var IDLE_DEFAULT_MINUTES = 10;
var BREAK_ARM_KEY = "mf_break_due";
var BREAK_SEEN_KEY = "mf_break_seen";
var AWAY_GAP_MS = 3e5;
function clampBreakMinutes(value) {
	if (value === null || value === void 0) return BREAK_DEFAULT_MINUTES;
	if (typeof value === "string" && value.trim() === "") return BREAK_DEFAULT_MINUTES;
	const n = Math.round(Number(value));
	if (!isFinite(n)) return BREAK_DEFAULT_MINUTES;
	return Math.min(BREAK_MAX_MINUTES, Math.max(BREAK_MIN_MINUTES, n));
}
function clampIdleMinutes(value) {
	if (value === null || value === void 0) return IDLE_DEFAULT_MINUTES;
	if (typeof value === "string" && value.trim() === "") return IDLE_DEFAULT_MINUTES;
	const n = Math.round(Number(value));
	if (!isFinite(n)) return IDLE_DEFAULT_MINUTES;
	return Math.min(IDLE_MAX_MINUTES, Math.max(IDLE_MIN_MINUTES, n));
}
function armBreak(now, everyMin) {
	const every = clampBreakMinutes(everyMin);
	return {
		at: now + every * 6e4,
		every
	};
}
function snoozeArm(now, everyMin) {
	return {
		at: now + SNOOZE_MS,
		every: clampBreakMinutes(everyMin)
	};
}
function nextArm(now, everyMin, saved) {
	const every = clampBreakMinutes(everyMin);
	if (saved && saved.every === every && typeof saved.at === "number" && isFinite(saved.at) && saved.at <= now + every * 6e4) return {
		at: saved.at,
		every
	};
	return armBreak(now, every);
}
function wasAway(now, seen) {
	if (seen === null || seen === void 0 || !isFinite(seen)) return true;
	const gap = now - seen;
	return gap < 0 || gap > AWAY_GAP_MS;
}
function openArm(now, everyMin, saved, seen, reloaded) {
	const every = clampBreakMinutes(everyMin);
	if (!reloaded) return armBreak(now, every);
	if (wasAway(now, seen)) return armBreak(now, every);
	return nextArm(now, every, saved);
}
function wasReload() {
	try {
		const nav = performance.getEntriesByType("navigation")[0];
		if (!nav || typeof nav.type !== "string") return true;
		return nav.type === "reload";
	} catch {
		return true;
	}
}
function fmtElapsed(ms) {
	const total = Math.max(0, Math.floor(ms / 1e3));
	const m = Math.floor(total / 60);
	const s = total % 60;
	return m + ":" + String(s).padStart(2, "0");
}
function loadArm() {
	try {
		const raw = localStorage.getItem(BREAK_ARM_KEY);
		if (!raw) return null;
		const v = JSON.parse(raw);
		if (!v || typeof v.at !== "number" || typeof v.every !== "number") return null;
		return v;
	} catch {
		return null;
	}
}
function loadSeen() {
	try {
		const raw = localStorage.getItem(BREAK_SEEN_KEY);
		if (!raw) return null;
		const n = Number(raw);
		return isFinite(n) ? n : null;
	} catch {
		return null;
	}
}
function saveSeen(now) {
	try {
		localStorage.setItem(BREAK_SEEN_KEY, String(now));
	} catch {}
}
function saveArm(arm) {
	try {
		if (arm) localStorage.setItem(BREAK_ARM_KEY, JSON.stringify(arm));
		else localStorage.removeItem(BREAK_ARM_KEY);
	} catch {}
}
//#endregion
//#region src/components/sidebar/barDefs.ts
var SIDEBAR_BARS = [
	{
		key: "usage",
		label: "Usage"
	},
	{
		key: "memory",
		label: "Memory"
	},
	{
		key: "ingestion",
		label: "Tickets"
	},
	{
		key: "pr-review",
		label: "GitHub PRs"
	},
	{
		key: "issue-handling",
		label: "GitHub issues"
	},
	{
		key: "assistant",
		label: "Assistant"
	},
	{
		key: "hub",
		label: "Shared files"
	},
	{
		key: "prompts",
		label: "Prompts"
	}
];
var LATE_BARS = /* @__PURE__ */ new Set(["prompts"]);
var FOLLOWS = {
	memory: ["usage"],
	hub: ["ext:todo", "assistant"]
};
var DEFAULT_VISIBLE_BARS = ["usage", "memory"];
var calmExtra = [];
function setCalmBarDefaults(keys) {
	const next = [...new Set(keys)].sort();
	if (next.join("\n") === calmExtra.join("\n")) return false;
	calmExtra = next;
	return true;
}
var extDefaults = [];
function setExtBarDefaults(keys) {
	const next = [...new Set(keys)].sort();
	if (next.join("\n") === extDefaults.join("\n")) return false;
	extDefaults = next;
	return true;
}
var DEFAULT_HIDDEN_EXT_BARS = ["ext:todo"];
var GAUGE_BARS = ["usage", "memory"];
function defaultHiddenBars() {
	const visible = new Set(DEFAULT_VISIBLE_BARS);
	const out = SIDEBAR_BARS.map((b) => b.key).filter((k) => !visible.has(k));
	for (const k of DEFAULT_HIDDEN_EXT_BARS) if (!out.includes(k)) out.push(k);
	for (const k of extDefaults) if (!out.includes(k)) out.push(k);
	for (const k of calmExtra) if (!out.includes(k)) out.push(k);
	return out;
}
var SESSIONS_KEY = "sessions";
var DEFAULT_SECTION_ORDER = [...SIDEBAR_BARS.map((b) => b.key), SESSIONS_KEY];
var EXT_BAR_PREFIX = "ext:";
function orderedSections(order, extraKeys = []) {
	const known = /* @__PURE__ */ new Set([...DEFAULT_SECTION_ORDER, ...extraKeys]);
	const seen = /* @__PURE__ */ new Set();
	const out = [];
	for (const key of order) if (known.has(key) && !seen.has(key)) {
		out.push(key);
		seen.add(key);
	}
	const lateMissing = [];
	for (const key of DEFAULT_SECTION_ORDER) if (!seen.has(key)) {
		if (order.length && LATE_BARS.has(key)) lateMissing.push(key);
		else out.push(key);
		seen.add(key);
	}
	if (lateMissing.length) out.splice(out.indexOf(SESSIONS_KEY), 0, ...lateMissing);
	const missingExtras = extraKeys.filter((key) => {
		if (seen.has(key)) return false;
		seen.add(key);
		return true;
	});
	if (missingExtras.length) out.splice(out.indexOf(SESSIONS_KEY), 0, ...missingExtras);
	const said = new Set(order);
	for (const [key, partners] of Object.entries(FOLLOWS)) {
		if (said.has(key) || !out.includes(key)) continue;
		const partner = partners.find((p) => p !== key && out.includes(p));
		if (!partner) continue;
		out.splice(out.indexOf(key), 1);
		out.splice(out.indexOf(partner) + 1, 0, key);
	}
	return out;
}
function orderedBars(order, extraDefs = []) {
	const byKey = new Map([...SIDEBAR_BARS, ...extraDefs].map((b) => [b.key, b]));
	return orderedSections(order, extraDefs.map((b) => b.key)).map((key) => byKey.get(key)).filter((b) => !!b);
}
//#endregion
//#region src/lib/prefs.ts
var PREF_DEFAULTS = {
	keymap: {},
	prompt_presets: [],
	theme: "",
	diff_mode: "",
	diff_base: "",
	hidden_bars: null,
	bar_order: [],
	reduce_motion: null,
	break_on: null,
	break_every: null,
	idle_flock: null,
	idle_after: null,
	hints: null,
	map_tour: null,
	settings_advanced: null,
	welcome_tour: null,
	tours_seen: [],
	pane_header: null
};
var PREF_MAP = [
	{
		ls: "mf_keymap",
		field: "keymap",
		kind: "json-object"
	},
	{
		ls: "mindflock.prompt_presets",
		field: "prompt_presets",
		kind: "json-list"
	},
	{
		ls: "cs_theme",
		field: "theme",
		kind: "raw",
		values: ["light", "dark"]
	},
	{
		ls: "cs_diffmode",
		field: "diff_mode",
		kind: "raw",
		values: ["split", "unified"]
	},
	{
		ls: "mf_diffbase",
		field: "diff_base",
		kind: "raw",
		values: ["fork", "head"]
	},
	{
		ls: "mf_hiddenbars",
		field: "hidden_bars",
		kind: "json-list"
	},
	{
		ls: "mf_barorder",
		field: "bar_order",
		kind: "json-list"
	},
	{
		ls: "mf_reduce_motion",
		field: "reduce_motion",
		kind: "json-bool"
	},
	{
		ls: "mf_break_on",
		field: "break_on",
		kind: "json-bool"
	},
	{
		ls: "mf_break_every",
		field: "break_every",
		kind: "json-number"
	},
	{
		ls: "mf_idle_flock",
		field: "idle_flock",
		kind: "json-bool"
	},
	{
		ls: "mf_idle_after",
		field: "idle_after",
		kind: "json-number"
	},
	{
		ls: "mf_hints",
		field: "hints",
		kind: "json-bool"
	},
	{
		ls: "mf_map_tour",
		field: "map_tour",
		kind: "json-bool"
	},
	{
		ls: "mf_settings_advanced",
		field: "settings_advanced",
		kind: "json-bool"
	},
	{
		ls: "mf_welcome_tour",
		field: "welcome_tour",
		kind: "json-bool"
	},
	{
		ls: "mf_tours_seen",
		field: "tours_seen",
		kind: "json-list"
	},
	{
		ls: "mf_paneheader",
		field: "pane_header",
		kind: "json-object"
	}
];
var BY_LS = new Map(PREF_MAP.map((p) => [p.ls, p]));
var BY_FIELD = new Map(PREF_MAP.map((p) => [p.field, p]));
var THEME_CHANGED = "mf-theme-changed";
var SEEDED_KEY = "mf_prefs_seeded";
function storage() {
	try {
		return globalThis.localStorage || null;
	} catch {
		return null;
	}
}
function prefFieldFor(lsKey) {
	return BY_LS.get(lsKey)?.field ?? null;
}
function lsKeyFor(field) {
	return BY_FIELD.get(field).ls;
}
function coerce(p, v) {
	switch (p.kind) {
		case "json-object": return v && typeof v === "object" && !Array.isArray(v) ? v : void 0;
		case "json-list": return Array.isArray(v) ? v : void 0;
		case "json-bool": return typeof v === "boolean" ? v : void 0;
		case "json-number": return typeof v === "number" && isFinite(v) ? v : void 0;
		case "raw": return typeof v === "string" && (!p.values || p.values.includes(v)) ? v : void 0;
	}
}
function readLocal(field, kv = storage()) {
	const p = BY_FIELD.get(field);
	if (!p || !kv) return void 0;
	let raw = null;
	try {
		raw = kv.getItem(p.ls);
	} catch {
		return;
	}
	if (raw === null) return void 0;
	if (p.kind === "raw") return coerce(p, raw);
	try {
		return coerce(p, JSON.parse(raw));
	} catch {
		return;
	}
}
function readAllLocal(kv = storage()) {
	const out = {};
	for (const p of PREF_MAP) {
		const v = readLocal(p.field, kv);
		if (v !== void 0) out[p.field] = v;
	}
	return out;
}
function writeLocal(field, value, kv = storage()) {
	const p = BY_FIELD.get(field);
	if (!p || !kv) return;
	try {
		if (isUnset(field, value)) kv.removeItem(p.ls);
		else kv.setItem(p.ls, p.kind === "raw" ? String(value) : JSON.stringify(value));
	} catch {}
}
function isUnset(field, v) {
	if (v === void 0 || v === null) return true;
	const p = BY_FIELD.get(field);
	if (!p) return true;
	if (coerce(p, v) === void 0) return true;
	if (field === "keymap") {
		const km = v;
		const empty = (o) => !o || typeof o !== "object" || !Object.keys(o).length;
		return empty(km.keys) && empty(km.chords);
	}
	if (field === "hidden_bars") return false;
	if (Array.isArray(v)) return v.length === 0;
	if (typeof v === "string") return v === "";
	return false;
}
function same(a, b) {
	return JSON.stringify(a) === JSON.stringify(b);
}
function presetKey(name) {
	return String(name || "").trim().toLowerCase();
}
function normalizePresets(list) {
	const at = /* @__PURE__ */ new Map();
	const out = [];
	const dropped = [];
	for (const p of Array.isArray(list) ? list : []) {
		if (!p || typeof p.name !== "string") continue;
		const name = p.name.trim();
		if (!name) continue;
		const entry = {
			...p,
			name
		};
		const k = presetKey(name);
		const i = at.get(k);
		if (i === void 0) {
			at.set(k, out.length);
			out.push(entry);
		} else {
			dropped.push(out[i].name);
			out[i] = entry;
		}
	}
	return {
		list: out,
		dropped
	};
}
function mergePresets(server, local) {
	const mine = /* @__PURE__ */ new Map();
	for (const p of normalizePresets(local).list) mine.set(presetKey(p.name), p);
	const out = [];
	const seen = /* @__PURE__ */ new Set();
	for (const p of normalizePresets(server).list) {
		const k = presetKey(p.name);
		seen.add(k);
		out.push(mine.get(k) || p);
	}
	for (const [k, p] of mine) if (!seen.has(k)) out.push(p);
	return out;
}
function planBoot(server, local, seeded, dirty = /* @__PURE__ */ new Set()) {
	const upload = {};
	const apply = {};
	for (const p of PREF_MAP) {
		const f = p.field;
		const s = server[f];
		const l = local[f];
		const localSet = !isUnset(f, l);
		if (dirty.has(f)) {
			if (!same(s, l)) upload[f] = l === void 0 ? null : l;
		} else if (!isUnset(f, s)) {
			if (f === "prompt_presets" && !seeded && localSet) {
				const merged = mergePresets(s, l);
				if (!same(merged, s)) upload[f] = merged;
				if (!same(merged, l)) apply[f] = merged;
			} else if (!localSet || !same(s, l)) apply[f] = s;
		} else if (localSet) {
			if (seeded && f in server) apply[f] = PREF_DEFAULTS[f];
			else if (seeded) continue;
			else upload[f] = l;
		}
	}
	return {
		upload,
		apply
	};
}
var DEBOUNCE_MS = 500;
var RETRY_MIN_MS = 5e3;
var RETRY_MAX_MS$1 = 12e4;
var DIRTY_KEY = "mf_prefs_dirty";
var pending$1 = /* @__PURE__ */ new Set();
var gen = /* @__PURE__ */ new Map();
var timer = null;
var retryMs = 0;
var suspended = 0;
var sender = (body) => api("/api/prefs", { json: body });
var beacon = (body) => fetch("/api/prefs", {
	method: "POST",
	keepalive: true,
	headers: { "Content-Type": "application/json" },
	body: JSON.stringify(body)
}).then(async (r) => {
	let parsed = null;
	try {
		parsed = await r.json();
	} catch {}
	if (!r.ok) throw new PrefPostError(r.status, parsed);
	return parsed;
});
var PrefPostError = class extends Error {
	status;
	body;
	constructor(status, body = null) {
		super("/api/prefs -> " + status);
		this.status = status;
		this.body = body;
	}
};
function refusedFields(resOrErr) {
	const o = resOrErr;
	const list = o && (Array.isArray(o.refused) ? o.refused : o.body?.refused);
	if (!Array.isArray(list)) return null;
	return list.filter((f) => FIELDS.has(f));
}
function refusalReason(resOrErr) {
	const o = resOrErr;
	const why = o && (typeof o.error === "string" ? o.error : o.body?.error);
	return typeof why === "string" ? why : "";
}
var FIELD_WORDS = {
	keymap: "keyboard shortcuts",
	prompt_presets: "saved prompts"
};
var onRefused = () => {};
var told = /* @__PURE__ */ new Set();
function setRefusedListener(fn) {
	const prev = onRefused;
	onRefused = fn;
	return prev;
}
function noteRefused(fields, resOrErr = null) {
	const fresh = fields.filter((f) => !told.has(f));
	if (!fresh.length) return;
	for (const f of fresh) told.add(f);
	const what = fresh.map((f) => FIELD_WORDS[f] || f).join(" and ");
	const why = refusalReason(resOrErr);
	onRefused(fresh, "Your " + what + " are kept in this browser only — this device didn't save them" + (why ? ": " + why : "."));
}
function setPrefSender(fn) {
	const prev = sender;
	sender = fn;
	return prev;
}
function setPrefBeacon(fn) {
	const prev = beacon;
	beacon = fn;
	return prev;
}
var FIELDS = new Set(PREF_MAP.map((p) => p.field));
function dirtyFields(kv = storage()) {
	const out = /* @__PURE__ */ new Set();
	if (!kv) return out;
	try {
		const arr = JSON.parse(kv.getItem(DIRTY_KEY) || "[]");
		if (Array.isArray(arr)) {
			for (const f of arr) if (FIELDS.has(f)) out.add(f);
		}
	} catch {}
	return out;
}
function saveDirty(set, kv) {
	if (!kv) return;
	try {
		if (set.size) kv.setItem(DIRTY_KEY, JSON.stringify([...set].sort()));
		else kv.removeItem(DIRTY_KEY);
	} catch {}
}
function markDirty(field, kv) {
	const d = dirtyFields(kv);
	if (d.has(field)) return;
	d.add(field);
	saveDirty(d, kv);
}
function settleFields(fields, sentGen = null, kv = storage()) {
	const d = dirtyFields(kv);
	let changed = false;
	for (const f of fields) {
		if (sentGen && (gen.get(f) || 0) !== (sentGen.get(f) || 0)) continue;
		if (pending$1.has(f)) continue;
		if (d.delete(f)) changed = true;
	}
	if (changed) saveDirty(d, kv);
}
function writeGens(fields) {
	const m = /* @__PURE__ */ new Map();
	for (const f of fields) m.set(f, gen.get(f) || 0);
	return m;
}
function withoutEcho(fn) {
	suspended++;
	try {
		return fn();
	} finally {
		suspended--;
	}
}
function pendingFields(kv = storage()) {
	const out = dirtyFields(kv);
	for (const f of pending$1) out.add(f);
	return out;
}
function notePrefWrite(lsKey, kv = storage()) {
	const field = prefFieldFor(lsKey);
	if (!field || suspended) return;
	pending$1.add(field);
	gen.set(field, (gen.get(field) || 0) + 1);
	markDirty(field, kv);
	retryMs = 0;
	if (timer) clearTimeout(timer);
	timer = setTimeout(() => void flushPrefWrites(), DEBOUNCE_MS);
}
function permanent(e) {
	const st = e?.status;
	return typeof st === "number" && st >= 400 && st < 500 && st !== 401 && st !== 408 && st !== 409 && st !== 429;
}
function bodyFor(fields, kv) {
	const body = {};
	for (const f of fields) {
		const v = readLocal(f, kv);
		body[f] = v === void 0 ? null : v;
	}
	return body;
}
async function flushPrefWrites(kv = storage()) {
	if (timer) clearTimeout(timer);
	timer = null;
	const fields = /* @__PURE__ */ new Set([...pending$1, ...dirtyFields(kv)]);
	pending$1.clear();
	if (!fields.size) return;
	const sentGen = writeGens(fields);
	let res;
	try {
		res = await sender(bodyFor(fields, kv));
	} catch (e) {
		const refused = refusedFields(e);
		if (refused) {
			settleExcept(fields, refused, sentGen, kv, e);
			return;
		}
		if (permanent(e)) {
			settleFields(fields, sentGen, kv);
			return;
		}
		retryMs = Math.min(RETRY_MAX_MS$1, retryMs ? retryMs * 2 : RETRY_MIN_MS);
		if (!timer) timer = setTimeout(() => void flushPrefWrites(), retryMs);
		return;
	}
	retryMs = 0;
	settleExcept(fields, refusedFields(res) || [], sentGen, kv, res);
}
function settleExcept(fields, refused, sentGen, kv, resOrErr) {
	const keep = new Set(refused);
	settleFields([...fields].filter((f) => !keep.has(f)), sentGen, kv);
	const mine = refused.filter((f) => fields.has(f));
	if (mine.length) noteRefused(mine, resOrErr);
}
function flushPrefsOnHide(kv = storage()) {
	if (timer) clearTimeout(timer);
	timer = null;
	const fields = /* @__PURE__ */ new Set([...pending$1, ...dirtyFields(kv)]);
	pending$1.clear();
	if (!fields.size) return;
	const sentGen = writeGens(fields);
	beacon(bodyFor(fields, kv)).then((res) => settleExcept(fields, refusedFields(res) || [], sentGen, kv, res), (e) => {
		const refused = refusedFields(e);
		if (refused) settleExcept(fields, refused, sentGen, kv, e);
		else if (permanent(e)) settleFields(fields, sentGen, kv);
	});
}
//#endregion
//#region src/lib/shell.ts
function winctl() {
	if (typeof window === "undefined") return void 0;
	return window.winctl;
}
async function isFullScreen() {
	try {
		return await winctl()?.isFullScreen?.() === true;
	} catch {
		return false;
	}
}
function bridge$1() {
	if (typeof window === "undefined") return void 0;
	return window.mfshell;
}
function inShell() {
	return !!bridge$1();
}
function isDevShell() {
	return bridge$1()?.dev === true;
}
function hasNativeWindowControls() {
	return bridge$1()?.nativeTitleBar === true;
}
function onFullScreenChanged(cb) {
	const off = winctl()?.onFullScreenChanged?.(cb);
	return typeof off === "function" ? off : () => {};
}
//#endregion
//#region src/lib/popout.ts
var POPOUT_PARAM = "popout";
var VIEW_PARAM = "popview";
var CHANNEL = "mf-popouts";
var HEARTBEAT_MS = 2e3;
var EXPIRE_MS = 6500;
var DEFAULT_SIZE = {
	width: 900,
	height: 640
};
var MIN_SIZE = {
	width: 720,
	height: 520
};
var MIN_MAIN_WIDTH = 760;
var POP_VIEWS = ["sky", "todo"];
var VIEW_LABEL = {
	sky: "Overview",
	todo: "Decisions"
};
var VIEW_KEY_PREFIX = "view:";
function viewKey(v) {
	return VIEW_KEY_PREFIX + v;
}
function keyView(key) {
	if (!key || !key.startsWith(VIEW_KEY_PREFIX)) return null;
	const v = key.slice(6);
	return POP_VIEWS.includes(v) ? v : null;
}
function bridge() {
	if (typeof window === "undefined") return void 0;
	return window.mfwin;
}
function popoutTitle(search) {
	const s = search ?? (typeof location !== "undefined" ? location.search : "");
	try {
		const t = new URLSearchParams(s).get(POPOUT_PARAM);
		return t && t.trim() ? t : null;
	} catch {
		return null;
	}
}
function popoutView(search) {
	const s = search ?? (typeof location !== "undefined" ? location.search : "");
	try {
		const v = new URLSearchParams(s).get(VIEW_PARAM);
		return v && POP_VIEWS.includes(v) ? v : null;
	} catch {
		return null;
	}
}
function isPopoutWindow() {
	return popoutTitle() !== null || popoutView() !== null;
}
function isViewWindow() {
	return popoutTitle() === null && popoutView() !== null;
}
function thisWindowKey() {
	const t = popoutTitle();
	if (t !== null) return t;
	const v = popoutView();
	return v ? viewKey(v) : null;
}
function popoutUrl(title, origin) {
	const base = origin ?? (typeof location !== "undefined" ? location.origin : "");
	const v = keyView(title);
	if (v) return `${base}/?${VIEW_PARAM}=${v}`;
	return `${base}/?${POPOUT_PARAM}=${encodeURIComponent(title)}`;
}
function popoutMayWrite(key) {
	if (!isPopoutWindow()) return true;
	return popoutView() === "sky" && popoutTitle() === null && key.startsWith("mf_sky_");
}
function popoutSupported() {
	if (typeof window === "undefined" || isPopoutWindow()) return false;
	if (inShell()) return !!bridge();
	if (typeof BroadcastChannel === "undefined") return false;
	return (window.innerWidth || 0) > MIN_MAIN_WIDTH;
}
function viewPopoutSupported() {
	if (!popoutSupported()) return false;
	return !inShell() || !!bridge()?.views;
}
function splitKeys$1(keys) {
	const titles = /* @__PURE__ */ new Set();
	const views = /* @__PURE__ */ new Set();
	for (const k of keys) {
		if (!k) continue;
		const v = keyView(k);
		if (v) views.add(v);
		else if (!k.startsWith(VIEW_KEY_PREFIX)) titles.add(k);
	}
	return {
		titles,
		views
	};
}
var usePopouts = create((set, get) => ({
	titles: /* @__PURE__ */ new Set(),
	views: /* @__PURE__ */ new Set(),
	set: (keys) => set(splitKeys$1(keys)),
	drop: (key) => set(splitKeys$1(allKeys(get()).filter((k) => k !== key)))
}));
function allKeys(s) {
	return [...s.titles, ...[...s.views].map(viewKey)];
}
function poppedKeys() {
	return allKeys(usePopouts.getState());
}
function usePoppedViews() {
	return usePopouts((s) => s.views);
}
function isViewPoppedOut(v) {
	return usePopouts.getState().views.has(v);
}
function usePoppedOut() {
	return usePopouts((s) => s.titles);
}
function poppedOut() {
	return usePopouts.getState().titles;
}
function isPoppedOut(title) {
	return poppedOut().has(title);
}
function isKeyOut(key) {
	const v = keyView(key);
	return v ? isViewPoppedOut(v) : isPoppedOut(key);
}
var heard = /* @__PURE__ */ new Map();
var channel$1 = null;
var sweep = null;
function chan$1() {
	if (channel$1 || typeof BroadcastChannel === "undefined") return channel$1;
	try {
		channel$1 = new BroadcastChannel(CHANNEL);
	} catch {
		channel$1 = null;
	}
	return channel$1;
}
function post(m) {
	try {
		chan$1()?.postMessage(m);
	} catch {}
}
function publishHeard(now = Date.now()) {
	for (const [t, at] of heard) if (now - at > EXPIRE_MS) heard.delete(t);
	const next = [...heard.keys()].sort();
	const cur = poppedKeys().sort();
	if (next.join("\0") !== cur.join("\0")) usePopouts.getState().set(next);
}
var registryInstalled = false;
function installPopoutRegistry() {
	if (registryInstalled || popoutTitle() !== null || typeof window === "undefined") return () => {};
	registryInstalled = true;
	const b = bridge();
	if (b) {
		const off = b.onChanged((titles) => usePopouts.getState().set(titles || []));
		b.list().then((titles) => usePopouts.getState().set(titles || []), () => {});
		return () => {
			off();
			registryInstalled = false;
		};
	}
	const c = chan$1();
	if (!c) return () => {};
	const onMsg = (e) => {
		const m = e.data;
		if (!m || typeof m !== "object") return;
		if (m.t === "here") {
			heard.set(m.title, Date.now());
			publishHeard();
		} else if (m.t === "bye") {
			heard.delete(m.title);
			publishHeard();
		}
	};
	c.addEventListener("message", onMsg);
	post({ t: "who" });
	sweep = setInterval(() => publishHeard(), HEARTBEAT_MS);
	return () => {
		c.removeEventListener("message", onMsg);
		if (sweep) clearInterval(sweep);
		sweep = null;
		registryInstalled = false;
	};
}
async function openPopout(title, at = {}) {
	if (!title || !popoutSupported()) return false;
	return openKey(title, at);
}
async function openViewPopout(v, at = {}) {
	if (!viewPopoutSupported()) return false;
	return openKey(viewKey(v), at);
}
async function openKey(title, at) {
	const width = Math.round(Math.max(at.width || DEFAULT_SIZE.width, MIN_SIZE.width));
	const height = Math.round(Math.max(at.height || DEFAULT_SIZE.height, MIN_SIZE.height));
	const b = bridge();
	if (b) try {
		return !!await b.open({
			title,
			x: at.x,
			y: at.y,
			width,
			height
		});
	} catch {
		return false;
	}
	const feats = [
		`popup`,
		`width=${width}`,
		`height=${height}`
	];
	if (at.x != null) feats.push(`left=${Math.round(at.x)}`);
	if (at.y != null) feats.push(`top=${Math.round(at.y)}`);
	let w = null;
	try {
		w = window.open(popoutUrl(title), popoutName(title), feats.join(","));
	} catch {
		w = null;
	}
	if (!w) return false;
	heard.set(title, Date.now());
	publishHeard();
	return true;
}
function focusPopout(title) {
	if (!isKeyOut(title)) return false;
	const b = bridge();
	if (b) {
		b.focus(title).catch(() => {});
		return true;
	}
	post({
		t: "focus",
		title
	});
	try {
		window.open("", popoutName(title))?.focus();
	} catch {}
	return true;
}
function closePopout(title) {
	const b = bridge();
	if (b) {
		b.close(title).catch(() => {});
		return;
	}
	post({
		t: "close",
		title
	});
	heard.delete(title);
	publishHeard();
}
function focusViewPopout(v) {
	return focusPopout(viewKey(v));
}
function closeViewPopout(v) {
	closePopout(viewKey(v));
	usePopouts.getState().drop(viewKey(v));
}
function renamePopout(from, to) {
	if (!from || !to || from === to) return;
	const b = bridge();
	if (b) {
		b.rename(from, to).catch(() => {});
		return;
	}
	if (heard.has(from)) {
		heard.set(to, heard.get(from) || Date.now());
		heard.delete(from);
		publishHeard();
	}
	post({
		t: "rename",
		from,
		to
	});
}
function focusMainWindow() {
	bridge()?.focusMain().catch(() => {});
}
function popoutName(title) {
	let h = 0;
	for (let i = 0; i < title.length; i++) h = h * 31 + title.charCodeAt(i) | 0;
	return `mf-popout-${(h >>> 0).toString(36)}`;
}
function announcePopout(getTitle, h = {}) {
	if (bridge()) return () => {};
	const c = chan$1();
	if (!c) return () => {};
	const here = () => post({
		t: "here",
		title: getTitle()
	});
	const onMsg = (e) => {
		const m = e.data;
		if (!m || typeof m !== "object") return;
		const me = getTitle();
		if (m.t === "who") here();
		else if (m.t === "focus" && m.title === me) try {
			window.focus();
		} catch {}
		else if (m.t === "close" && m.title === me) h.onClose ? h.onClose() : window.close();
		else if (m.t === "rename" && m.from === me) h.onRename?.(m.to);
	};
	c.addEventListener("message", onMsg);
	here();
	const beat = setInterval(here, HEARTBEAT_MS);
	const bye = () => post({
		t: "bye",
		title: getTitle()
	});
	window.addEventListener("pagehide", bye);
	return () => {
		clearInterval(beat);
		c.removeEventListener("message", onMsg);
		window.removeEventListener("pagehide", bye);
		bye();
	};
}
function closeThisPopout() {
	const title = thisWindowKey();
	const b = bridge();
	if (b && title) {
		b.close(title).catch(() => window.close());
		return;
	}
	if (title) post({
		t: "bye",
		title
	});
	window.close();
}
var SESSION_DRAG_MIME = "application/x-mf-session";
//#endregion
//#region src/lib/windowLink.ts
var LINK_CHANNEL = "mf-window-link";
var channel = null;
function chan() {
	if (channel || typeof BroadcastChannel === "undefined") return channel;
	try {
		channel = new BroadcastChannel(LINK_CHANNEL);
	} catch {
		channel = null;
	}
	return channel;
}
function postLink(m) {
	try {
		chan()?.postMessage(m);
	} catch {}
}
function isLinkMsg(m) {
	if (!m || typeof m !== "object") return false;
	switch (m.t) {
		case "held": return Array.isArray(m.titles);
		case "select": return typeof m.title === "string" && !!m.title;
		case "dialog": return typeof m.name === "string" && !!m.name;
		case "dock-view": return typeof m.view === "string";
		case "held?":
		case "sky?":
		case "sky":
		case "todo": return true;
		default: return false;
	}
}
function onLink(cb) {
	const c = chan();
	if (!c) return () => {};
	const h = (e) => {
		if (isLinkMsg(e.data)) cb(e.data);
	};
	c.addEventListener("message", h);
	return () => c.removeEventListener("message", h);
}
var useHeld = create((set) => ({
	held: /* @__PURE__ */ new Set(),
	setHeld: (titles) => set({ held: new Set(titles) })
}));
function useHeldByMain(title) {
	return useHeld((s) => s.held.has(title));
}
var lastHeld = [];
function sameTitles(a, b) {
	if (a.length !== b.length) return false;
	const sa = [...a].sort();
	const sb = [...b].sort();
	return sa.every((t, i) => t === sb[i]);
}
function publishHeld(titles) {
	if (sameTitles(lastHeld, titles)) return;
	lastHeld = [...titles];
	postLink({
		t: "held",
		titles: lastHeld
	});
}
function installMainLink(h) {
	return onLink((m) => {
		if (m.t === "held?") postLink({
			t: "held",
			titles: lastHeld
		});
		else if (m.t === "select") h.select(m.title);
		else if (m.t === "dialog") h.dialog(m.name, m.target ?? null);
		else if (m.t === "sky?" && h.sky) postLink({
			t: "sky",
			...h.sky(),
			raise: false
		});
		else if (m.t === "dock-view") h.dockView?.(m.view);
	});
}
function installPopoutLink(h = {}) {
	const off = onLink((m) => {
		if (m.t === "held") useHeld.getState().setHeld(m.titles.filter((t) => typeof t === "string"));
		else if (m.t === "sky") h.sky?.(m.focus ?? null, m.mode ?? null, !!m.raise);
		else if (m.t === "todo") h.todo?.(m.target ?? null, !!m.pick);
	});
	postLink({ t: "held?" });
	if (h.sky) postLink({ t: "sky?" });
	return off;
}
//#endregion
//#region src/lib/paneHeader.ts
var TAB_ICON = {
	agent: "agent",
	shell: "terminal",
	diff: "diff",
	map: "k-plan",
	queue: "queue",
	flight: "route",
	thread: "send"
};
var PANE_TABS = [
	{
		id: "agent",
		kind: "tab",
		label: "Agent",
		note: "The session's agent, named after it — always shown",
		on: true,
		locked: true
	},
	{
		id: "shell",
		kind: "tab",
		label: "Shell",
		note: "A shell in the session's folder (not for a shared folder)",
		on: true
	},
	{
		id: "diff",
		kind: "tab",
		label: "Diff",
		note: "What the session changed (git sessions)",
		on: true
	},
	{
		id: "queue",
		kind: "tab",
		label: "Queue",
		note: "Send a message now or queue prompts to run when idle",
		on: true
	},
	{
		id: "map",
		kind: "tab",
		label: "Map",
		note: "A picture of the code: where each agent is working, what could break, and which folders an agent may touch. Off, it still shows up by itself when it helps (a merge with conflicts, a rule hit, a plan to approve)",
		on: false
	},
	{
		id: "flight",
		kind: "tab",
		label: "Route",
		note: "The session's live diagram: its route — how far it goes — and its workers — once it has one (More → Add a stop… always opens it)",
		on: true
	}
];
var PANE_BUTTONS = [
	{
		id: "copy",
		kind: "button",
		label: "Copy entire history",
		note: "The open terminal tab's whole scrollback to the clipboard",
		on: false
	},
	{
		id: "next",
		kind: "button",
		label: "Next step (Commit…)",
		note: "The guided button: Commit…, then Push, then Open PR",
		on: false
	},
	{
		id: "history",
		kind: "button",
		label: "History",
		note: "Scroll and select the full history like a page",
		on: false
	},
	{
		id: "cost",
		kind: "button",
		label: "Cost",
		note: "What the session has cost, click for its tokens",
		on: false
	},
	{
		id: "diffstat",
		kind: "button",
		label: "Diff stats",
		note: "+added −removed · files, against the base branch",
		on: false
	},
	{
		id: "memory",
		kind: "button",
		label: "Memory",
		note: "What the session's processes hold — agent, MCP servers, tests, servers it runs",
		on: false
	},
	{
		id: "hide",
		kind: "button",
		label: "Hide −",
		note: "Hide the window — the session keeps running",
		on: false
	}
];
var PANE_ITEMS = [...PANE_TABS, ...PANE_BUTTONS];
var BY_ID = new Map(PANE_ITEMS.map((d) => [d.id, d]));
function paneItemDef(id) {
	return BY_ID.get(id);
}
function asPaneHeaderPref(v) {
	if (!v || typeof v !== "object" || Array.isArray(v)) return null;
	const o = v;
	const strs = (x) => Array.isArray(x) ? x.filter((s) => typeof s === "string") : null;
	const order = strs(o.order);
	const hidden = strs(o.hidden);
	if (!order || !hidden) return null;
	return {
		order,
		hidden
	};
}
function orderedKind(defs, saved) {
	const known = new Set(defs.map((d) => d.id));
	const out = [];
	for (const id of saved) if (known.has(id) && !out.includes(id)) out.push(id);
	defs.forEach((d, i) => {
		if (out.includes(d.id)) return;
		let at = 0;
		for (let j = i - 1; j >= 0; j--) {
			const k = out.indexOf(defs[j].id);
			if (k >= 0) {
				at = k + 1;
				break;
			}
		}
		out.splice(at, 0, d.id);
	});
	return out;
}
function resolvePaneHeader(pref) {
	const order = pref?.order ?? [];
	const mentioned = new Set(order);
	const hidden = new Set(pref?.hidden ?? []);
	const shown = /* @__PURE__ */ new Set();
	for (const d of PANE_ITEMS) if (d.locked || (mentioned.has(d.id) ? !hidden.has(d.id) : d.on)) shown.add(d.id);
	return {
		tabs: orderedKind(PANE_TABS, order),
		buttons: orderedKind(PANE_BUTTONS, order),
		shown
	};
}
function toPref(r) {
	const order = [...r.tabs, ...r.buttons];
	return {
		order,
		hidden: order.filter((id) => !r.shown.has(id))
	};
}
function togglePaneItem(pref, id) {
	const r = resolvePaneHeader(pref);
	if (!paneItemDef(id)?.locked) {
		if (r.shown.has(id)) r.shown.delete(id);
		else r.shown.add(id);
	}
	return toPref(r);
}
function movePaneItem(pref, id, dir) {
	const r = resolvePaneHeader(pref);
	const list = paneItemDef(id).kind === "tab" ? r.tabs : r.buttons;
	const i = list.indexOf(id);
	const j = i + dir;
	if (i >= 0 && j >= 0 && j < list.length) [list[i], list[j]] = [list[j], list[i]];
	return toPref(r);
}
function placePaneItem(pref, id, before) {
	const r = resolvePaneHeader(pref);
	const list = paneItemDef(id).kind === "tab" ? r.tabs : r.buttons;
	if (before && paneItemDef(before).kind !== paneItemDef(id).kind) return toPref(r);
	const from = list.indexOf(id);
	if (from < 0 || id === before) return toPref(r);
	list.splice(from, 1);
	const to = before ? list.indexOf(before) : list.length;
	list.splice(to < 0 ? list.length : to, 0, id);
	return toPref(r);
}
function headerItems(pref, ctx) {
	const r = resolvePaneHeader(pref);
	const possible = (id) => !(id === "shell" && ctx.sharedFolder) && !((id === "diff" || id === "map") && !ctx.git) && !(id === "thread" && !ctx.thread) && !(id === "flight" && !ctx.flight && ctx.active !== "flight");
	const calmFolds = (id) => ctx.calm && pref === null && id === "queue" && !ctx.queueBusy;
	const tabs = r.tabs.filter((id) => possible(id) && (id === ctx.active || r.shown.has(id) && !calmFolds(id) || id === "map" && !!ctx.mapArrived));
	if (ctx.thread) tabs.push("thread");
	return {
		tabs,
		buttons: r.buttons.filter((id) => r.shown.has(id) && !calmFolds(id))
	};
}
var TITLE_ROOM_PX = 110;
var BRANCH_ROOM_PX = 72;
var FIT_HYSTERESIS_PX = 24;
function fitDecision(cur, avail, need, hyst = FIT_HYSTERESIS_PX) {
	if (avail <= 0) return cur;
	if (!cur.icons) return {
		icons: need > avail,
		textNeed: need
	};
	if (cur.textNeed === null) return {
		icons: false,
		textNeed: null
	};
	return {
		icons: avail < cur.textNeed + hyst,
		textNeed: cur.textNeed
	};
}
var FIT_START = Array.from({ length: 3 }, () => ({
	icons: false,
	textNeed: null
}));
function fitLevelOf(s) {
	const i = s.findIndex((x) => !x.icons);
	return i < 0 ? s.length : i;
}
function fitForget(s) {
	return s.map((x) => ({
		...x,
		textNeed: null
	}));
}
function fitStep(s, avail, need, hyst = FIT_HYSTERESIS_PX) {
	if (avail <= 0) return s;
	const level = fitLevelOf(s);
	const next = s.slice();
	if (level > 0) {
		next[level - 1] = fitDecision(s[level - 1], avail, need, hyst);
		if (!next[level - 1].icons) return next;
	}
	if (level < s.length) next[level] = fitDecision(s[level], avail, need, hyst);
	return next;
}
var TAB_NAME = {
	copilot: "Copilot",
	droid: "Droid",
	"command-code": "Command Code",
	"mimo-code": "MiMo",
	"minimax-code": "MiniMax"
};
function agentTabName(provider) {
	if (TAB_NAME[provider]) return TAB_NAME[provider];
	const full = AGENT_NAMES[provider] || (provider ? provider.charAt(0).toUpperCase() + provider.slice(1) : "Agent");
	return full.replace(/\s+(Code|CLI|Build|Agent|Dev|Harness)$/, "") || full;
}
function diffTab(files) {
	const n = Math.max(0, files || 0);
	if (!n) return {
		label: "Diff",
		tip: "What this session changed"
	};
	return {
		label: "Diff " + n,
		tip: n + (n === 1 ? " file changed" : " files changed")
	};
}
function accountSwitched(pin, appDefault) {
	const p = pin || "";
	const d = appDefault || "";
	if (!p) return false;
	if (p === "default") return !!d;
	return p !== d;
}
var PLACED = /* @__PURE__ */ new Set([
	"resume",
	"wake",
	"rename",
	"popout",
	"dock",
	"showWindow",
	"history",
	"copy-history",
	"move",
	"moveToRepo",
	"moveToDevice",
	"keep-open",
	"hide",
	"workers",
	"thread",
	"close",
	"flyway"
]);
var DETAIL_MAX = 26;
var ICON_OF = {
	resume: "play",
	wake: "play",
	rename: "edit",
	popout: "popout",
	dock: "popout",
	showWindow: "popout",
	history: "restart",
	"copy-history": "copy",
	"keep-open": "pin",
	favorite: "pin",
	commit: "commit",
	push: "push",
	pr: "pr",
	merge: "merge",
	viewPr: "external",
	message: "send",
	queue: "queue",
	pause: "pause",
	delete: "trash"
};
function row(item, x, label, detail) {
	const note = detail ?? item.note;
	const out = {
		id: item.key,
		label: label ?? item.label,
		icon: item.checked === void 0 ? item.icon ?? (item.external ? "external" : ICON_OF[item.key]) : void 0,
		shortcut: item.keys,
		detail: note && note.length <= DETAIL_MAX ? note : void 0,
		danger: item.danger,
		checked: item.checked
	};
	if (item.disabled) {
		out.disabled = (item.note || item.title || "not now").slice(0, 60);
		out.detail = void 0;
		return out;
	}
	out.onSelect = item.confirm ? () => x.onConfirm({
		label: item.label,
		question: item.confirm,
		run: () => item.run()
	}) : () => void item.run();
	return out;
}
function tileMenuEntries(model, x) {
	const all = /* @__PURE__ */ new Map();
	for (const g of model.groups) for (const it of g.items) all.set(it.key, it);
	for (const it of model.more) all.set(it.key, it);
	const take = (key) => all.get(key);
	const out = [];
	const push = (e) => {
		if (e) out.push(e);
	};
	const group = () => out.push({ kind: "group" });
	if (model.groups.length === 1 && model.groups[0].id === "danger" && !take("close")) return model.groups[0].items.map((it) => row(it, x));
	const resume = take("resume");
	const wake = take("wake");
	if (resume) push(row(resume, x, "Resume"));
	if (wake) push(row(wake, x));
	const rename = take("rename");
	if (rename) push(row(rename, x));
	const win = take("popout") || take("dock") || take("showWindow");
	if (win) push(row(win, x, win.key === "popout" ? "Open in its own window" : void 0, ""));
	const r = x.route;
	if (r) push({
		id: "route",
		label: "Route",
		icon: "route",
		detail: r.name,
		submenu: [
			{
				id: "route-switch",
				label: "Switch route…",
				onSelect: r.onSwitch
			},
			r.paused ? {
				id: "route-resume",
				label: "Carry on with the route",
				icon: "play",
				onSelect: r.onResume
			} : {
				id: "route-pause",
				label: "Pause the route",
				icon: "pause",
				onSelect: r.onPause
			},
			{
				id: "route-stop",
				label: "Stop the route…",
				icon: "stop",
				onSelect: r.onStop
			},
			{
				id: "route-edit",
				label: "Edit “" + r.name + "”…",
				icon: "edit",
				onSelect: r.onEdit
			}
		]
	});
	else if (x.onPutOnRoute && take("flyway")) push({
		id: "route",
		label: "Route",
		icon: "route",
		submenu: [{
			id: "route-put",
			label: "Put on a route…",
			onSelect: x.onPutOnRoute
		}]
	});
	const ship = model.groups.find((g) => g.id === "ship")?.items || [];
	if (ship.length) push({
		id: "git",
		label: "Git",
		icon: "branch",
		submenu: ship.map((it) => {
			if (it.key === "pr") return row(it, x, "Open pull request…");
			if (it.key === "push" && (x.behind || 0) > 0) return row(it, x, void 0, x.behind + " behind");
			return row(it, x);
		})
	});
	for (const it of ship) all.delete(it.key);
	group();
	const hist = take("history");
	if (hist) push(row(hist, x, "History", ""));
	const copy = take("copy-history");
	if (copy) push(row(copy, x, "Copy history", ""));
	if (x.cost) push({
		id: "cost",
		label: "Cost",
		detail: x.cost.detail,
		onSelect: x.cost.run
	});
	if (x.memory) push({
		id: "memory",
		label: "Memory",
		icon: "memory",
		detail: x.memory
	});
	group();
	const accounts = x.accounts || [];
	if (accounts.length && x.onAccount) {
		const pick = x.onAccount;
		push({
			id: "account",
			label: "Account",
			icon: "account",
			detail: accounts.find((a) => a.current)?.label,
			submenu: [...accounts.map((a) => ({
				id: "acct-" + (a.id || "inherit"),
				label: a.label,
				checked: a.current,
				onSelect: () => pick(a.id)
			})), ...x.onAccountSettings ? [{ kind: "group" }, {
				id: "acct-settings",
				label: "Accounts & limits…",
				onSelect: x.onAccountSettings
			}] : []]
		});
	} else if (x.onAccountSettings) push({
		id: "account",
		label: "Account",
		icon: "account",
		submenu: [{
			id: "acct-settings",
			label: "Accounts & limits…",
			onSelect: x.onAccountSettings
		}]
	});
	const moves = [
		"move",
		"moveToRepo",
		"moveToDevice"
	].map((k) => take(k)).filter((it) => !!it).map((it) => row(it, x, {
		move: "A folder…",
		moveToRepo: "Another repo…",
		moveToDevice: "Another device…"
	}[it.key]));
	if (moves.length) push({
		id: "move-to",
		label: "Move to",
		icon: "k-move",
		submenu: moves
	});
	const keep = take("keep-open");
	if (keep) push(row(keep, x, void 0, ""));
	const hide = take("hide");
	if (hide) push(row(hide, x, hide.label.replace(/ window$/, ""), ""));
	if (x.reset) {
		const reset = x.reset;
		push({
			id: "reset",
			label: "Reset",
			icon: "undo",
			detail: "back to idle",
			onSelect: () => reset.run()
		});
	}
	group();
	const workerRows = (x.workers || []).map((m) => ({
		id: "workers-" + m.key,
		label: m.label,
		shortcut: m.keys,
		checked: m.checked,
		disabled: m.why || void 0,
		onSelect: m.why ? void 0 : () => void m.run()
	}));
	if (x.team) {
		const team = x.team;
		push({
			id: "team",
			label: "Team · " + team.count + (team.count === 1 ? " worker" : " workers"),
			icon: "flock",
			submenu: [{
				id: "team-open",
				label: "Open the Team tab",
				onSelect: team.open
			}, ...workerRows.length ? [{ kind: "group" }, ...workerRows] : []]
		});
	} else if (workerRows.length && take("workers")) push({
		id: "workers",
		label: "Workers",
		icon: "flock",
		submenu: workerRows
	});
	const rest = [];
	for (const [key, it] of all) {
		if (PLACED.has(key)) continue;
		rest.push(row(it, x, key === "customize-header" ? "Customize tile head…" : void 0));
	}
	if (rest.length) push({
		id: "more",
		label: "More",
		icon: "more",
		submenu: rest
	});
	const close = take("close");
	if (close) push({
		id: "close",
		label: "Close session…",
		icon: "x",
		shortcut: close.keys,
		danger: true,
		onSelect: x.onClose
	});
	return out;
}
//#endregion
//#region src/lib/jobExpectation.ts
var MIN = 60;
var HOUR = 3600;
var DAY = 86400;
var EXPECT_MIN_S = MIN;
var EXPECT_MAX_S = 14 * DAY;
var EXPECT_PRESETS = [
	{
		label: "30 min",
		secs: 1800
	},
	{
		label: "1 h",
		secs: HOUR
	},
	{
		label: "6 h",
		secs: 6 * HOUR
	},
	{
		label: "24 h",
		secs: DAY
	}
];
function formatSpan(secs) {
	const s = Math.max(0, Number(secs) || 0);
	const m = Math.round(s / MIN);
	if (m < 1) return "<1m";
	if (m < 60) return m + "m";
	if (s < 2 * DAY) {
		const h = Math.floor(m / 60);
		const mm = m % 60;
		return mm ? h + "h " + mm + "m" : h + "h";
	}
	const d = Math.floor(s / DAY);
	const h = Math.round((s - d * DAY) / HOUR);
	return h ? d + "d " + h + "h" : d + "d";
}
var UNIT = {
	s: 1,
	m: MIN,
	h: HOUR,
	d: DAY
};
function parseDuration(input) {
	let secs;
	if (typeof input === "number") secs = input;
	else {
		const t = String(input || "").trim().toLowerCase().replace(/\s+/g, "");
		if (!t) return null;
		if (/^\d+(\.\d+)?$/.test(t)) secs = parseFloat(t);
		else {
			const m = /^(?:(\d+(?:\.\d+)?)d)?(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m)?(?:(\d+(?:\.\d+)?)s)?$/.exec(t);
			if (!m || !(m[1] || m[2] || m[3] || m[4])) return null;
			secs = [
				"d",
				"h",
				"m",
				"s"
			].reduce((sum, u, i) => sum + (m[i + 1] ? parseFloat(m[i + 1]) * UNIT[u] : 0), 0);
		}
	}
	if (!Number.isFinite(secs)) return null;
	secs = Math.round(secs);
	return secs >= EXPECT_MIN_S && secs <= EXPECT_MAX_S ? secs : null;
}
function etaClock(eta, now) {
	const a = /* @__PURE__ */ new Date(eta * 1e3);
	const b = /* @__PURE__ */ new Date(now * 1e3);
	const sameDay = a.toDateString() === b.toDateString();
	const clock = String(a.getHours()).padStart(2, "0") + ":" + String(a.getMinutes()).padStart(2, "0");
	return (sameDay ? "" : a.toLocaleDateString(void 0, { weekday: "short" }) + " ") + clock;
}
function expectOf(job) {
	const e = Number(job.expect_s);
	return e > 0 ? e : null;
}
var BY = {
	you: "you",
	agent: "the agent",
	command: "its command"
};
function expectWords(expect, by) {
	return "~" + formatSpan(expect) + (by && BY[by] ? ", set by " + BY[by] : "");
}
function oneLine$1(cmd) {
	const s = String(cmd || "").replace(/\s+/g, " ").trim();
	return s.length > 140 ? s.slice(0, 139) + "…" : s;
}
function jobChipText(job, now) {
	const cmd = oneLine$1(job.command);
	const started = Number(job.started) || 0;
	const elapsed = started > 0 ? Math.max(0, now - started) : 0;
	const expect = expectOf(job);
	const eta = Number(job.eta) || (expect && started > 0 ? started + expect : 0);
	const past = !!expect && (job.past_expected ?? (started > 0 && elapsed > expect));
	const quiet = Number(job.quiet_s) || 0;
	const progress = expect && started > 0 ? formatSpan(elapsed) + " of ~" + formatSpan(expect) : "";
	if (job.state === "stuck") return {
		kind: "stuck",
		label: "job stuck",
		cls: "bgchip bg-stuck",
		title: "Background job stuck (" + (job.reason || "no CPU or output for " + formatSpan(quiet)) + "): " + cmd
	};
	if (job.state === "running") return {
		kind: "running",
		label: "job running" + (progress && !past ? " · " + progress : ""),
		cls: "bgchip bg-running",
		title: "Turn ended; a background job is still running" + (expect ? " (" + (past ? "past its expected " + expectWords(expect, job.expected_by) : progress + (eta ? ", done about " + etaClock(eta, now) : "")) + ")" : "") + ": " + cmd
	};
	if (past && expect) return {
		kind: "past",
		label: "job past ~" + formatSpan(expect),
		cls: "bgchip bg-waiting bg-past",
		title: "Past its expected " + expectWords(expect, job.expected_by) + " — " + formatSpan(elapsed) + " in, quiet " + formatSpan(quiet) + (Number(job.threshold_s) > quiet ? "; called stuck after " + formatSpan(Number(job.threshold_s)) + " quiet" : "") + ": " + cmd
	};
	if (expect && progress) return {
		kind: "waiting",
		label: "waiting on job · " + progress,
		cls: "bgchip bg-waiting",
		title: "Expected to take " + expectWords(expect, job.expected_by) + (eta ? " — done about " + etaClock(eta, now) : "") + "; quiet " + formatSpan(quiet) + ": " + cmd
	};
	return {
		kind: "waiting",
		label: "job waiting",
		cls: "bgchip bg-waiting",
		title: "The turn ended, but a background job is still waiting (" + (Number(job.longest_gap_s) > 0 && job.reason ? job.reason : "quiet " + formatSpan(quiet)) + "): " + cmd + " — the agent resumes when it finishes"
	};
}
function jobPastExpectedNote(name, expectS) {
	return "Job on " + name + " is past its expected ~" + formatSpan(expectS) + " — still quiet";
}
function jobPastExpectedRow(expectS) {
	return "job is past its expected ~" + formatSpan(expectS) + " — still quiet";
}
//#endregion
//#region src/lib/backgroundJobs.ts
function backgroundJobs(inst) {
	return Array.isArray(inst.background) ? inst.background.filter((j) => j && typeof j.pid === "number") : [];
}
var nowS = () => Date.now() / 1e3;
function backgroundChip(inst, now = nowS()) {
	const jobs = backgroundJobs(inst);
	const local = !inst.device;
	const stuck = jobs.filter((j) => j.state === "stuck");
	if (stuck.length) {
		const j = stuck[0];
		const t = jobChipText(j, now);
		if (!local) return {
			label: stuck.length > 1 ? stuck.length + " jobs stuck" : "job stuck",
			cls: t.cls,
			title: t.title
		};
		return {
			label: stuck.length > 1 ? stuck.length + " jobs stuck" : t.label,
			cls: t.cls,
			title: t.title + " — click to stop it or say how long it should take" + (stuck.length > 1 ? " (" + (stuck.length - 1) + " more after this one)" : ""),
			stopPid: j.pid,
			job: j
		};
	}
	const waiting = jobs.filter((j) => j.state === "waiting");
	if (waiting.length) {
		const texts = waiting.map((j) => ({
			j,
			t: jobChipText(j, now)
		}));
		const { j, t } = texts.find((x) => x.t.kind === "past") || texts[0];
		return {
			label: waiting.length > 1 ? waiting.length + " jobs waiting" : t.label,
			cls: t.cls,
			title: t.title + (local ? " — click to say how long it should take" : ""),
			...local ? { job: j } : {}
		};
	}
	return null;
}
function backgroundHint(inst, now = nowS()) {
	const running = backgroundJobs(inst).find((j) => j.state === "running");
	if (running) return jobChipText(running, now).title;
	const chip = backgroundChip(inst, now);
	return chip ? chip.title.replace(/ — click to .*$/, "") : "";
}
STATE_WORDS.offline.label;
function isHeldOffline(inst) {
	if (!inst || !inst.held_offline) return false;
	if (inst.device || inst.status === "paused" || inst.workspace_missing) return false;
	return true;
}
function heldSince(reason) {
	return "Offline since " + (String(reason || "").trim().replace(/[.\s]+$/, "") || "a crash") + ".";
}
function heldLine(reason) {
	return heldSince(reason) + " It won't start by itself.";
}
function heldHint(reason) {
	return heldSince(reason) + " It won't start by itself. Press Restart to bring it back.";
}
function isHeldRefusal(err) {
	if (!(err instanceof ApiError) || err.status !== 409) return false;
	const b = err.body;
	return !!b && typeof b === "object" && b.held === true;
}
function heldWasQueued(err) {
	const b = err instanceof ApiError ? err.body : null;
	return !(b && typeof b === "object" && b.queued === false);
}
function heldQueuedText(name, queued = true) {
	return queued ? "Queued — " + name + " is offline; press Restart to send it." : name + " is offline since a crash — press Restart, then send it again.";
}
function heldRows(instances, missing) {
	return instances.filter((i) => !i.pending && !i.sleeping && isHeldOffline(i) && !(missing && missing(i)));
}
function heldNoticeText(n) {
	return n === 1 ? "1 session crashed and is offline." : n + " sessions crashed and are offline.";
}
function heldNoticeKey(rows) {
	return rows.map((r) => r.title).sort().join("\n");
}
function heldNoticeHidden(dismissed, current) {
	if (!dismissed || !current) return !current;
	const seen = new Set(dismissed.split("\n"));
	return current.split("\n").every((t) => seen.has(t));
}
//#endregion
//#region src/lib/waitWhy.ts
var WAIT_WHYS = [
	"memory",
	"warming",
	"cap",
	"spacing",
	"queue",
	"restart",
	"drive"
];
function asWaitWhy(v) {
	return typeof v === "string" && WAIT_WHYS.includes(v) ? v : null;
}
function whyFromReason(reason) {
	const r = String(reason || "");
	if (/automatic starts stop at/i.test(r)) return "cap";
	if (/automatic starts are \d+\s*s apart|the last agent started/i.test(r)) return "spacing";
	if (/before the restart/i.test(r)) return "restart";
	if (/isn't answering/i.test(r)) return "drive";
	if (/still starting/i.test(r)) return "warming";
	return "memory";
}
function waitWhyOf(w) {
	return asWaitWhy(w?.why) ?? whyFromReason(w?.reason);
}
function gateWhy(g) {
	if (!g || !g.holding || !g.queued?.length) return null;
	const head = g.queued[0];
	return asWaitWhy(g.why) ?? asWaitWhy(head?.why) ?? whyFromReason(g.reason || head?.reason);
}
function waitChip(why, position = 1) {
	switch (why) {
		case "memory": return "Waiting for memory";
		case "warming": return "Waiting — other agents are still starting";
		case "spacing": return "Starting shortly";
		case "cap": return "Waiting for a free agent slot";
		case "queue": {
			const ahead = Math.max(0, (Number(position) || 1) - 1);
			return ahead ? "Queued — " + ahead + " ahead" : "Queued";
		}
		case "restart": return "Queued";
		case "drive": return "Waiting for the drive";
	}
}
function waitClears(why) {
	switch (why) {
		case "memory": return "It starts by itself once there is room";
		case "warming": return "It starts by itself once the agents starting now have settled";
		case "spacing": return "Automatic starts are spaced out, so it starts in a few seconds";
		case "cap": return "It starts by itself when a running agent finishes or goes to sleep";
		case "queue": return "It starts by itself after the ones ahead of it";
		case "restart": return "It was waiting before MindFlock restarted and starts by itself when its turn comes";
		case "drive": return "A drive agents read at start isn't answering; it starts by itself once it does (a minute at most)";
	}
}
function waitKindWord(kind, creates) {
	switch (String(kind || "")) {
		case "spawn": return "New worker";
		case "ticket": return "New ticket session";
		case "queued prompt": return "Restart for a queued prompt";
		case "wake": return "Wake";
		case "revive": return "Restart";
		default: return creates ? "New session" : "Start";
	}
}
function ordinal(n) {
	const k = Math.max(0, Math.floor(Number(n) || 0));
	return k + (k % 100 >= 11 && k % 100 <= 13 ? "th" : k % 10 === 1 ? "st" : k % 10 === 2 ? "nd" : k % 10 === 3 ? "rd" : "th");
}
function waitedFor(sinceS, nowMs) {
	const since = Number(sinceS) || 0;
	if (since <= 0) return "";
	return "waiting " + relTime(since, {
		suffix: "",
		now: nowMs / 1e3
	});
}
function inLine(position) {
	const p = Math.floor(Number(position) || 0);
	if (p < 1) return "";
	return p === 1 ? "next in line" : ordinal(p) + " in line";
}
function waitLine(w, nowMs) {
	return [
		waitKindWord(w.kind, !!w.creates),
		waitedFor(w.since, nowMs),
		inLine(w.position)
	].filter(Boolean).join(" · ");
}
function waitHint(w, nowMs) {
	const why = waitWhyOf(w);
	const reason = String(w.reason || "").trim();
	return waitChip(why, Number(w.position) || 1) + (reason ? " — " + reason : "") + "\n" + waitLine(w, nowMs) + "\n" + waitClears(why) + ". Start anyway starts it now; Stop waiting cancels it.";
}
function gateCover(w) {
	if (!w) return {
		head: "Waiting to start",
		body: "It starts by itself when its turn comes."
	};
	const why = waitWhyOf(w);
	return {
		head: waitChip(why, Number(w.position) || 1),
		body: waitClears(why) + "."
	};
}
var SESSIONS_AT_ONCE_HINT = "A session you start yourself starts at once, however many are running. Agents that start by themselves (workers, tickets, schedules, a sleeping session you open) wait while memory is short or the agent limit is reached: the row says which, and Start anyway starts it now. The limit is one agent per 1.2 GB of memory unless max_live_agents is set under [general] in config.toml.";
function holdHead(why) {
	switch (why) {
		case "memory": return "Memory low — new agents wait";
		case "warming": return "Agents still starting — new agents wait";
		case "cap": return "Agent limit reached — new agents wait";
		case "spacing": return "Starting agents one at a time";
		case "queue":
		case "restart": return "New agents queued";
		case "drive": return "A drive isn't answering — new agents wait";
	}
}
function runWaitBadge(why) {
	switch (why) {
		case "memory": return {
			label: "memory",
			title: "Memory is low — queued tasks start once it recovers"
		};
		case "warming": return {
			label: "starting",
			title: "Other agents are still starting and need memory — queued tasks start once they settle"
		};
		case "cap": return {
			label: "agent limit",
			title: "The live-agent limit is reached — queued tasks start as agents finish"
		};
		case "spacing": return {
			label: "starting",
			title: "Automatic starts are spaced out — queued tasks start in a moment"
		};
		case "queue":
		case "restart": return {
			label: "queued",
			title: "Queued tasks start in turn"
		};
		case "drive": return {
			label: "drive",
			title: "A drive agents read at start isn't answering — queued tasks start once it does"
		};
	}
}
function runWaitLine(why) {
	switch (why) {
		case "memory": return "waiting for memory — queued lines start once it recovers";
		case "warming": return "waiting — other agents are still starting; queued lines start once they settle";
		case "cap": return "waiting for a free agent slot — queued lines start as agents finish";
		case "spacing": return "starting queued lines one at a time";
		case "queue":
		case "restart": return "queued lines start in turn";
		case "drive": return "waiting for a drive that isn't answering — queued lines start once it does";
	}
}
function gaugeOkWords(why) {
	switch (why) {
		case "memory": return "OK, but no room for one more agent — new agents wait";
		case "warming": return "OK — new agents wait while others start";
		case "cap": return "OK — agent limit reached, new agents wait";
		case "spacing": return "OK — starting agents one at a time";
		case "queue":
		case "restart": return "OK — new agents queued";
		case "drive": return "OK — a drive isn't answering, new agents wait";
	}
}
function stopWaitingToast(name, creates) {
	return creates ? "Cancelled " + name + " — it won't be started" : name + " stopped waiting — start it yourself when you need it";
}
//#endregion
//#region src/lib/sessionState.ts
function setupHolds(setup) {
	if (!setup || setup.state !== "running" && setup.state !== "failed") return false;
	return setup.hold !== false;
}
var actShown = /* @__PURE__ */ new Map();
var actPending = /* @__PURE__ */ new Map();
function noteActivity(inst) {
	const title = inst.title;
	if (inst.sleeping) {
		dropActivity(title);
		return;
	}
	const raw = inst.activity || "idle";
	if (!actShown.has(title)) {
		actShown.set(title, raw);
		return;
	}
	if (actShown.get(title) === raw) {
		actPending.delete(title);
		return;
	}
	if (raw === "offline" || actShown.get(title) === "offline") {
		actShown.set(title, raw);
		actPending.delete(title);
		return;
	}
	const p = actPending.get(title);
	if (p && p.value === raw) {
		p.count += 1;
		if (p.count >= 2) {
			actShown.set(title, raw);
			actPending.delete(title);
		}
	} else actPending.set(title, {
		value: raw,
		count: 1
	});
}
function forceActivity(title, value) {
	if (!title) return;
	actShown.set(title, value || "idle");
	actPending.delete(title);
}
function dropActivity(title) {
	actShown.delete(title);
	actPending.delete(title);
}
function effectiveActivity(inst) {
	return actShown.get(inst.title || "") || inst.activity || "idle";
}
function readyToCheckOf(inst) {
	const r = inst.ready_to_check;
	if (!r || typeof r !== "object" || !r.card) return null;
	return {
		card: String(r.card),
		since: Number(r.since) || 0
	};
}
var READY_TO_CHECK_HINT = "Finished — its work is waiting in To-do → Ready to check";
var WRITING_LABEL = "Writing…";
var focusedTitle = null;
function noteFocusedSession(title) {
	focusedTitle = title;
}
function showsDraft(inst, focused) {
	return !!inst.draft && Number(inst.draft.at) > 0 && !!inst.title && inst.title !== focused;
}
var UNCOMMITTED_IDLE_S = 1200;
var STATE_LABEL = {
	starting: "Starting",
	working: "Working",
	idle: "Awaiting task",
	limit: "Waiting on limit",
	offline: "Agent closed"
};
var REASON_LABEL = {
	question: "Question",
	flight_you: "Your turn",
	flight_paused: "Paused before its halt point",
	flight_halted: "Step failed",
	precommit_failed: "Pre-commit failed",
	checks_failing: "Checks failing",
	setup_failed: "Setup failed",
	verify_confirm: "Confirm verified",
	verify_failed: "Verify failed",
	verify_blocked: "Verify blocked"
};
var VERIFYING_LABEL = "Verifying";
var VERIFIED_LABEL = "Verified";
var NOTIFY_RULE = {
	question: "needs_input",
	flight_you: "flight_needs_you",
	flight_paused: "flight_needs_you",
	flight_halted: "flight_finished",
	precommit_failed: "precommit_failed",
	setup_failed: "setup_failed",
	checks_failing: "checks_failing",
	verify_confirm: "verify_needs_you",
	verify_failed: "verify_failed",
	verify_blocked: "verify_failed",
	offline: "session_offline"
};
function notifyRuleFor(ss) {
	if (ss.state === "offline") return NOTIFY_RULE.offline;
	if (ss.reason) return NOTIFY_RULE[ss.reason];
	return "";
}
function attentionPriority(ss) {
	if (ss.reason === "question") return 0;
	if (ss.reason === "checks_failing") return 2;
	return 1;
}
function fmtClock(epochS) {
	const d = /* @__PURE__ */ new Date(epochS * 1e3);
	const hh = String(d.getHours()).padStart(2, "0");
	const mm = String(d.getMinutes()).padStart(2, "0");
	return hh + ":" + mm;
}
function spanWord(secs) {
	if (secs < 3600) return Math.max(1, Math.round(secs / 60)) + "m";
	if (secs < 86400) return Math.round(secs / 3600) + "h";
	return Math.round(secs / 86400) + "d";
}
function idleUncommittedOf(inst, idleS) {
	if (!(idleS > UNCOMMITTED_IDLE_S)) return null;
	const un = inst.diff_stat?.uncommitted;
	const files = Number(un?.files) || 0;
	const additions = Number(un?.additions) || 0;
	const deletions = Number(un?.deletions) || 0;
	if (files + additions + deletions <= 0) return null;
	if (inst.in_place) return null;
	if (backgroundJobs(inst).some((j) => j.state !== "stuck")) return null;
	if (inst.flight?.state === "running") return null;
	return {
		files,
		additions,
		deletions,
		idleS
	};
}
function uncommittedWhat(u) {
	if (u.files > 0) return u.files + (u.files === 1 ? " file" : " files") + " uncommitted";
	return "+" + u.additions + " −" + u.deletions + " uncommitted";
}
function idleUncommittedText(u) {
	return uncommittedWhat(u) + " · idle " + spanWord(u.idleS);
}
function idleUncommittedHint(u) {
	return idleUncommittedText(u) + (u.files > 0 ? " (+" + u.additions + " −" + u.deletions + ")" : "") + "\nThe agent stopped with changes nobody has committed. Nothing is waiting on you — Commit… keeps them, Carry on tells the agent to finish.";
}
function askedInWords(inst) {
	const a = inst.asking;
	return !!a && typeof a === "object" && a.kind === "question";
}
function needsYou(reason, hint) {
	return {
		state: "needs_you",
		reason,
		label: REASON_LABEL[reason],
		tone: "attention",
		inBell: true,
		restartable: false,
		hint
	};
}
function flightYouLabel(stepTitle) {
	return perchedOnYou(stepTitle);
}
function haltPointLabel(stepTitle) {
	const t = String(stepTitle || "").trim();
	return t ? "Paused before " + t : REASON_LABEL.flight_paused;
}
function haltedHint(fl) {
	const at = String(fl.step?.title || "").trim();
	const f = fl.failure;
	const why = f?.text ? f.text + (f.fix ? " — " + f.fix : "") : haltedWhy(at, fl.reason);
	return REASON_LABEL.flight_halted + (at ? " at " + at : "") + (why ? " — " + why : "") + "\nRoute “" + (fl.plan_name || "") + "” waits for Retry or Skip on its strip, the Overview or the bell";
}
function haltedState(fl) {
	return {
		...needsYou("flight_halted", haltedHint(fl)),
		tone: "broken"
	};
}
var PAUSED_FLIGHT_LABEL = "Paused route";
var PAUSED_BY_YOU_LABEL = "Paused by you";
function isPausedRouteChip(ss) {
	return ss?.label === PAUSED_FLIGHT_LABEL || ss?.label === PAUSED_BY_YOU_LABEL;
}
var HELD_WORKER_LABEL = "Waiting";
function waitingState(w, now) {
	return {
		state: "starting",
		label: waitChip(waitWhyOf(w), Number(w.position) || 1),
		tone: "muted",
		inBell: false,
		restartable: false,
		waiting: true,
		hint: waitHint(w, now)
	};
}
var START_FAILED_LABEL = "Couldn't start";
function startFailedHint(f) {
	const err = String(f.error || "").trim() || "it failed to start";
	const at = Number(f.at) || 0;
	let hint = START_FAILED_LABEL + (at > 0 ? " at " + fmtClock(at) : "") + ": " + err;
	const prompt = String(f.prompt_preview || "").trim();
	if (prompt) hint += "\nIts prompt: " + prompt;
	return hint + "\nNothing retries it by itself — its More menu has what you can do.";
}
function agentStartHint(a) {
	const lines = [String(a.text || "").trim() || "Couldn't start.", String(a.detail || "").trim()];
	if (a.state === "gave_up") lines.push("Try again starts it again. Its task is kept until the agent starts.");
	else lines.push("Its task is kept and goes to the agent once it starts.");
	return lines.filter(Boolean).join("\n");
}
function agentStartState(inst, a) {
	if (a.state === "gave_up") return {
		state: "offline",
		label: STATE_WORDS.couldnt_start.label,
		tone: "broken",
		inBell: false,
		restartable: !inst.device,
		restartLabel: "Try again",
		hint: agentStartHint(a)
	};
	return {
		state: "starting",
		label: STATE_WORDS.trying_again.label,
		tone: "muted",
		inBell: false,
		restartable: false,
		hint: agentStartHint(a)
	};
}
function startFailedState(f) {
	return {
		state: "offline",
		label: START_FAILED_LABEL,
		tone: "broken",
		inBell: false,
		restartable: false,
		startFailed: true,
		hint: startFailedHint(f)
	};
}
var STOPPED_BY_YOU_LABEL = "Stopped by you";
var CANT_CONFIRM_LABEL = "Can't confirm it finished";
var STOPPED_GLYPH = "■";
var CANT_CONFIRM_GLYPH = "◌";
function stoppedState(at) {
	return {
		state: "idle",
		label: STOPPED_BY_YOU_LABEL,
		tone: "neutral",
		inBell: false,
		restartable: false,
		end: "stopped",
		glyph: STOPPED_GLYPH,
		hint: "You stopped it" + (at > 0 ? " at " + fmtClock(at) : "") + " (Esc / Ctrl+C) while it was working. Its turn did not finish — nothing went wrong; send it a prompt to carry on."
	};
}
function cantConfirmState(why) {
	return {
		state: "idle",
		label: CANT_CONFIRM_LABEL,
		tone: "muted",
		inBell: false,
		restartable: false,
		end: "unconfirmed",
		glyph: CANT_CONFIRM_GLYPH,
		hint: why === "probe" ? "MindFlock couldn't read this session just now, so this is its last known reading — it may still be working. Open it to look." : "Its turn ended, but the agent didn't report finishing (its turn-end signal is missing or old) — open it to check before relying on the result."
	};
}
var SLEEPING_LABEL = "Sleeping";
function sleepingState(info, now) {
	const since = Number(info.since) || 0;
	const freed = Number(info.freed_mb) || 0;
	let hint = "Asleep";
	if (since > 0) hint += " since " + fmtClock(since) + " (" + spanWord(now / 1e3 - since) + ")";
	if (info.reason === "shutdown") {
		hint += " — the computer was turned off or restarted";
		if (info.mid_turn) hint += " in the middle of its work; when it wakes it is asked to continue where it left off";
		return {
			state: "idle",
			label: SLEEPING_LABEL,
			tone: "muted",
			inBell: false,
			restartable: false,
			hint: hint + ". Opening it or sending it anything wakes it, resuming the conversation."
		};
	}
	hint += info.reason === "memory" ? " — memory was low" : info.reason === "manual" ? "" : " — it was idle";
	if (freed > 0) hint += "; freed ~" + (freed >= 1024 ? (freed / 1024).toFixed(1) + " GB" : freed + " MB");
	hint += ". Opening it or sending it anything wakes it, resuming the conversation.";
	return {
		state: "idle",
		label: SLEEPING_LABEL,
		tone: "muted",
		inBell: false,
		restartable: false,
		hint
	};
}
function verifyOf(inst) {
	const v = inst.verify;
	return v && typeof v === "object" && typeof v.state === "string" ? v : null;
}
function verifyProgress(v) {
	const total = Number(v.steps?.total) || 0;
	const human = Number(v.steps?.human) || 0;
	const done = Number(v.steps?.agent_done) || 0;
	const mine = Math.max(0, total - human);
	if (!total) return "writing its steps";
	if (!mine) return "every step needs a person";
	return Math.min(done, mine) + " of " + mine + (mine === 1 ? " step" : " steps") + " done";
}
function verifyStepLines(steps) {
	return steps.map((s) => {
		const tail = String(s.expect || s.note || "").trim();
		const paste = String(s.paste || "").trim();
		return "• " + String(s.text || "").trim() + (tail ? " — " + tail : "") + (paste ? "\n    Paste: " + paste : "");
	}).join("\n");
}
function verifyWord(state) {
	switch (state) {
		case "verifying": return VERIFYING_LABEL;
		case "needs_you": return REASON_LABEL.verify_confirm;
		case "failed": return REASON_LABEL.verify_failed;
		case "blocked": return REASON_LABEL.verify_blocked;
		case "passed": return VERIFIED_LABEL;
	}
	return "";
}
function verifyGlyph(state) {
	switch (state) {
		case "verifying": return "…";
		case "needs_you": return "?";
		case "failed": return "st-failed";
		case "blocked": return "!";
		case "passed": return "check";
	}
	return "";
}
function signOffOnly(v) {
	return !(v.human_steps || []).length && !(Number(v.steps?.human) || 0);
}
function verifyHint(v) {
	const human = Number(v.steps?.human) || 0;
	switch (v.state) {
		case "verifying": return "Checking its work: " + verifyProgress(v) + (human ? " · " + human + (human === 1 ? " step needs" : " steps need") + " a person after" : "");
		case "needs_you": {
			if (signOffOnly(v)) {
				const said = String(v.detail || "").trim();
				return "The agent did its steps" + (said ? " — " + said : "") + ". Press Confirm verified once you're sure it works (or Not verified…)";
			}
			const list = verifyStepLines(v.human_steps || []);
			return "The agent checked what it can. Do " + (((v.human_steps || []).length || human) === 1 ? "this step" : "these steps") + ", then press Confirm verified (or Not verified…):" + (list ? "\n" + list : "");
		}
		case "failed": {
			const list = verifyStepLines(v.failed_steps || []);
			return "Verify failed" + (list ? ":\n" + list : v.detail ? " — " + v.detail : "");
		}
		case "blocked": return "Verify couldn't go on" + (v.detail ? " — " + v.detail : "") + ". Open the session to see why";
		case "passed": return "Verified" + (v.detail ? " — " + v.detail : "");
	}
	return "";
}
function verifyLine(v) {
	const detail = String(v.detail || "").trim();
	switch (v.state) {
		case "verifying": return "Verifying — " + verifyProgress(v);
		case "needs_you":
			if (signOffOnly(v)) return REASON_LABEL.verify_confirm + " — " + (detail || "the agent did its steps; confirm it works");
			return REASON_LABEL.verify_confirm + " — the agent did its steps; do yours, then confirm";
		case "failed": {
			const n = (v.failed_steps || []).length;
			return REASON_LABEL.verify_failed + (n ? " — " + n + (n === 1 ? " step" : " steps") : detail ? " — " + detail : "");
		}
		case "blocked": return REASON_LABEL.verify_blocked + (detail ? " — " + detail : "");
		case "passed": return VERIFIED_LABEL + (detail ? " — " + detail : "");
	}
	return "";
}
function verifyNeedsYou(v) {
	if (v.state === "needs_you") return needsYou("verify_confirm", verifyHint(v));
	if (v.state === "failed") return {
		...needsYou("verify_failed", verifyHint(v)),
		tone: "broken"
	};
	if (v.state === "blocked") return {
		...needsYou("verify_blocked", verifyHint(v)),
		tone: "broken"
	};
	return null;
}
function turnFailureOf(inst) {
	const v = inst.turn_failure;
	return v && typeof v === "object" && typeof v.kind === "string" ? v : null;
}
function deriveSessionState(inst, extras) {
	const now = extras?.now ?? Date.now();
	if (inst.workspace_missing) return {
		state: "offline",
		label: "Missing",
		tone: "broken",
		inBell: false,
		restartable: false,
		hint: "Workspace directory no longer exists — delete this session"
	};
	if (inst.status === "paused") return {
		state: "idle",
		label: "Paused",
		tone: "muted",
		inBell: false,
		restartable: false,
		hint: "Session paused"
	};
	if (inst.moving) return {
		state: "starting",
		label: "Moving…",
		tone: "muted",
		inBell: false,
		restartable: false,
		hint: "Moving the session's folder — it resumes there when the move is done"
	};
	if (inst.waiting_for_memory) return waitingState(inst.waiting_for_memory, now);
	if (inst.start_failed) return startFailedState(inst.start_failed);
	if (inst.agent_start) return agentStartState(inst, inst.agent_start);
	if (inst.pending || inst.status === "loading") return {
		state: "starting",
		label: STATE_LABEL.starting,
		tone: "muted",
		inBell: false,
		restartable: false,
		hint: "Provisioning workspace"
	};
	if (isHeldOffline(inst)) return {
		state: "offline",
		label: STATE_LABEL.offline,
		tone: "broken",
		inBell: false,
		restartable: true,
		held: true,
		hint: heldHint(inst.held_reason)
	};
	if (inst.sleeping) return sleepingState(inst.sleeping, now);
	if (inst.setup && inst.setup.state === "running" && setupHolds(inst.setup)) return {
		state: "starting",
		label: STATE_LABEL.starting,
		tone: "muted",
		inBell: false,
		restartable: false,
		hint: "Worktree setup running (deps / env files) — queued prompts are held until it finishes"
	};
	if (inst.setup && inst.setup.state === "failed" && setupHolds(inst.setup)) return needsYou("setup_failed", "Worktree setup failed — prompts are held; re-run it from the actions menu (log: .mindflock_setup.log)");
	const act = extras?.activity ?? effectiveActivity(inst);
	if (act === "clarify") {
		const word = askWordKey(inst);
		return {
			...needsYou("question", word === "permission" ? "The agent asks permission — answer it in its pane or from To-do" : "The agent asked you a question — answer it in its pane or from To-do"),
			label: STATE_WORDS[word].label
		};
	}
	const fl = inst.flight;
	const verifyEarly = verifyOf(inst);
	const verifySpeaks = fl?.step?.kind === "verify" && !!verifyEarly && !!verifyNeedsYou(verifyEarly);
	if (fl && fl.state === "waiting_you" && fl.step && (fl.step.actor === "you" || !verifySpeaks)) {
		const perch = fl.step.actor === "you";
		const label = flightYouLabel(fl.step.title);
		const why = String(fl.step.note ?? "").trim();
		return {
			perch,
			...needsYou("flight_you", label + " — route “" + fl.plan_name + "” needs you" + (!perch && why ? ": " + why : "") + (perch ? "; press Done on its strip, the Overview or the bell" : "; answer it on its strip, the Overview or the bell")),
			label
		};
	}
	if (fl && fl.id && fl.state === "halted" && !askedInWords(inst)) return haltedState(fl);
	if (fl && fl.id && fl.state === "paused" && fl.reason === "halt point" && !askedInWords(inst)) return {
		...needsYou("flight_paused", "Route “" + fl.plan_name + "” reached its halt point before " + (fl.step?.title || "its next stop") + " — Carry on from its strip, its stop on the Overview or the bell"),
		label: haltPointLabel(fl.step?.title)
	};
	const bgHint = backgroundHint(inst);
	const verify = verifyOf(inst);
	if (verify?.state === "verifying" && act !== "limit" && act !== "offline") return {
		state: "working",
		label: VERIFYING_LABEL,
		tone: "verifying",
		inBell: false,
		restartable: false,
		hint: verifyHint(verify)
	};
	if (act === "working") return {
		state: "working",
		label: STATE_LABEL.working,
		tone: "working",
		inBell: false,
		restartable: false,
		hint: bgHint || "Agent is working"
	};
	if (act === "limit") {
		const until = Number(inst.queue?.limited_until) || 0;
		const resumeAt = until > now / 1e3 ? until : void 0;
		return {
			state: "limit",
			label: STATE_LABEL.limit + (resumeAt ? ", resumes " + fmtClock(resumeAt) : ""),
			tone: "waiting",
			inBell: false,
			resumeAt,
			restartable: false,
			hint: "Usage limit reached — the queue waits out the window and auto-resumes when it resets"
		};
	}
	if (act === "offline" && inst.order?.state === "held") return {
		state: "starting",
		label: HELD_WORKER_LABEL,
		tone: "muted",
		inBell: false,
		restartable: false,
		hint: "Waiting its turn" + (inst.order.detail ? " — " + inst.order.detail : "") + ". Its agent starts when the workers before it finish; Start starts it early."
	};
	if (act === "offline") {
		const revive = inst.auto_revive;
		return {
			state: "offline",
			label: STATE_LABEL.offline,
			tone: "broken",
			inBell: revive?.state !== "pending",
			restartable: !inst.device,
			hint: revive?.reason || "The agent's terminal is gone — Restart relaunches it (resuming the conversation)"
		};
	}
	const verifyYou = verify && verifyNeedsYou(verify);
	if (verifyYou) return verifyYou;
	if (askedInWords(inst)) return needsYou("question", "The agent asked you a question in its reply — answer it from the pop-up, the bell or its pane");
	if (inst.stage === "interrupt") {
		const step = (inst.failed_step || "").trim();
		return needsYou("precommit_failed", step ? "Pre-commit failed at: " + step : "Pre-commit failed");
	}
	if (inst.check && inst.check.state === "failed" && !inst.check.stale) return needsYou("checks_failing", "Checks failed — push is gated until they pass (or push anyway)");
	if (act === "idle" && Number(inst.stopped_by_you) > 0) return stoppedState(Number(inst.stopped_by_you));
	if (act === "idle" && inst.end_unconfirmed) return cantConfirmState(String(inst.end_unconfirmed));
	if (act === "idle" && showsDraft(inst, extras?.focused !== void 0 ? extras.focused : focusedTitle)) return {
		state: "idle",
		label: WRITING_LABEL,
		tone: "writing",
		inBell: false,
		restartable: false,
		hint: "Unsent text in the prompt box"
	};
	if (inst.flight?.state === "paused") {
		const why = String(inst.flight.reason || "").trim();
		return {
			state: "idle",
			label: why ? PAUSED_FLIGHT_LABEL : PAUSED_BY_YOU_LABEL,
			tone: "neutral",
			inBell: false,
			restartable: false,
			hint: "Route “" + inst.flight.plan_name + "” " + (why ? "is paused at " : "was paused by you at ") + (inst.flight.step?.title || "its current stop") + (why ? " (" + why + ")" : "") + " — Carry on from its strip or its stop on the Overview"
		};
	}
	if (verify?.state === "passed") return {
		state: "idle",
		label: VERIFIED_LABEL,
		tone: "verified",
		inBell: false,
		restartable: false,
		hint: verifyHint(verify)
	};
	if (readyToCheckOf(inst)) return {
		state: "idle",
		label: STATE_WORDS.ready_to_check.label,
		tone: "neutral",
		inBell: false,
		restartable: false,
		readyToCheck: true,
		hint: READY_TO_CHECK_HINT
	};
	const since = Number(inst.activity_since) || 0;
	const left = idleUncommittedOf(inst, since > 0 ? now / 1e3 - since : 0);
	if (left) return {
		state: "idle",
		label: STATE_LABEL.idle,
		tone: "neutral",
		inBell: false,
		restartable: false,
		uncommitted: left,
		hint: idleUncommittedHint(left)
	};
	return {
		state: "idle",
		label: STATE_LABEL.idle,
		tone: "neutral",
		inBell: false,
		restartable: false,
		hint: bgHint || "Agent is idle — waiting for input"
	};
}
function needsYouAction(ss, prUrl) {
	if (ss.state !== "needs_you") return null;
	switch (ss.reason) {
		case "question": return {
			act: "bell",
			aria: ss.label + " — answer it in the bell"
		};
		case "flight_you": return {
			act: "bell",
			aria: ss.label + (ss.perch ? " — press Done in the bell" : " — answer it in the bell")
		};
		case "flight_paused": return {
			act: "bell",
			aria: ss.label + " — your halt point: Carry on in the bell"
		};
		case "flight_halted": return {
			act: "bell",
			aria: "Halted — Retry or Skip in the bell"
		};
		case "precommit_failed": return {
			act: "terminal",
			aria: "Pre-commit failed — open its Terminal"
		};
		case "setup_failed": return {
			act: "setup",
			aria: "Setup failed — re-run worktree setup"
		};
		case "verify_confirm": return {
			act: "verify",
			aria: "Confirm verified — open the session to confirm"
		};
		case "verify_failed": return {
			act: "verify",
			aria: "Verify failed — open the session to see what failed"
		};
		case "verify_blocked": return {
			act: "verify",
			aria: "Verify blocked — open the session to see why"
		};
		case "checks_failing": return prUrl ? {
			act: "pr",
			aria: "Checks failing — open the PR"
		} : {
			act: "terminal",
			aria: "Checks failing — open its Terminal (output in .mindflock_check.log)"
		};
		default: return null;
	}
}
function attentionReason(ss) {
	return ss.label;
}
function agentMissing(inst, logins, activity = effectiveActivity(inst)) {
	if (!logins || !logins.length || inst.device || inst.pending) return null;
	if (activity === "working" || activity === "clarify" || activity === "limit") return null;
	const name = String(inst.provider || inst.program || "").trim();
	if (!name) return null;
	const row = logins.find((l) => l.name === name);
	return row && row.installed === false ? name : null;
}
function agentMissingState(name) {
	return {
		state: "offline",
		label: "Failed: " + name + " isn't installed",
		tone: "broken",
		inBell: true,
		restartable: false,
		hint: name + " isn't installed on this computer, so this session's agent couldn't start — install it, then Restart"
	};
}
function agentBlocked(inst, logins, activity = effectiveActivity(inst)) {
	const missing = agentMissing(inst, logins, activity);
	if (missing) return {
		name: missing,
		why: "missing",
		exited: activity === "offline"
	};
	const failed = turnFailureOf(inst);
	if (failed && failed.kind === "auth" && activity === "idle" && !inst.device && !inst.pending) {
		const who = String(inst.provider || inst.program || "").trim();
		if (who) return {
			name: who,
			why: "signed_out",
			exited: false,
			reported: failed.error || "auth"
		};
	}
	if (!logins || !logins.length || inst.device || inst.pending) return null;
	if (activity === "working" || activity === "limit") return null;
	if (inst.profile_effective) return null;
	const name = String(inst.provider || inst.program || "").trim();
	if (!name) return null;
	const row = logins.find((l) => l.name === name);
	if (!row || !row.installed || row.logged_in !== false) return null;
	return {
		name,
		why: "signed_out",
		exited: activity === "offline"
	};
}
function agentBlockedState(b) {
	if (b.why === "missing") return agentMissingState(b.name);
	const who = agentName(b.name);
	return {
		state: "needs_you",
		label: "Not signed in",
		tone: "attention",
		inBell: true,
		restartable: false,
		hint: b.exited ? who + " isn't signed in, so its agent stopped — sign in, then it restarts" : b.reported ? who + " says its login failed (" + b.reported + ") — sign in again in its terminal (/login), or switch the session's account" : who + " isn't signed in, so this session can't start on its task — finish signing in in its terminal"
	};
}
function agentBlockedLine(b) {
	return b.why === "missing" ? "Failed: " + b.name + " isn't installed" : "Not signed in";
}
//#endregion
//#region src/lib/railSort.ts
var RAIL_SORT_LABEL = {
	manual: "Manual",
	needs_you: "Needs you first"
};
function normRailSort(v) {
	return v === "needs_you" ? "needs_you" : "manual";
}
var CLASS_NEEDS_YOU = 0;
var CLASS_DONE = 1;
var CLASS_WORKING = 2;
var CLASS_IDLE = 3;
var CLASS_RESTING = 4;
var SETTLE_MS = 3e3;
var LEAVE_GRACE_MS = 3e4;
var NEW_GRACE_MS = 12e4;
function railClassOf(inst, needsKind) {
	if (needsKind && needsKind !== "ready") return CLASS_NEEDS_YOU;
	if (needsKind === "ready") return CLASS_DONE;
	const ss = deriveSessionState(inst);
	if (ss.inBell) return CLASS_NEEDS_YOU;
	if (ss.readyToCheck || ss.label === VERIFYING_LABEL || ss.label === VERIFIED_LABEL) return CLASS_DONE;
	if (ss.state === "offline" || ss.label === SLEEPING_LABEL || inst.status === "paused") return CLASS_RESTING;
	if (ss.state === "working" || ss.state === "starting" || ss.state === "limit") return CLASS_WORKING;
	if (inst.check?.state === "running") return CLASS_DONE;
	return CLASS_IDLE;
}
function sortRailBlocks(keys, parentOf, classOf) {
	const present = new Set(keys);
	const rootOf = (k) => {
		let r = k;
		for (let hops = 0; hops <= keys.length; hops++) {
			const p = parentOf(r) || "";
			if (!p || p === r || !present.has(p)) return r;
			r = p;
			if (r === k) return k;
		}
		return k;
	};
	const blocks = /* @__PURE__ */ new Map();
	for (const k of keys) {
		const r = rootOf(k);
		if (!blocks.has(r)) blocks.set(r, []);
		blocks.get(r).push(k);
	}
	const rank = (members) => Math.min(...members.map((k) => classOf(k) ?? CLASS_IDLE));
	const out = [...blocks.values()].map((members, i) => ({
		members,
		i,
		c: rank(members)
	})).sort((a, b) => a.c - b.c || a.i - b.i).flatMap((b) => b.members);
	return out.every((k, i) => k === keys[i]) ? keys : out;
}
function railSortStep(prev, input) {
	const { mode, keys, parentOf, classOf, frozen, now } = input;
	if (mode === "manual") return {
		state: {
			mode,
			applied: /* @__PURE__ */ new Map(),
			firstSeen: /* @__PURE__ */ new Map(),
			leftAt: /* @__PURE__ */ new Map(),
			due: null
		},
		keys,
		wakeAt: null
	};
	if (prev && prev.mode === mode && !keys.length) return {
		state: prev,
		keys,
		wakeAt: null
	};
	const fresh = !prev || prev.mode !== mode;
	const applied = /* @__PURE__ */ new Map();
	const firstSeen = /* @__PURE__ */ new Map();
	const leftAt = /* @__PURE__ */ new Map();
	const want = /* @__PURE__ */ new Map();
	let wakeAt = null;
	const wake = (t) => {
		if (t > now && (wakeAt === null || t < wakeAt)) wakeAt = t;
	};
	for (const k of keys) {
		let live = classOf(k);
		if (fresh) {
			applied.set(k, live);
			want.set(k, live);
			continue;
		}
		const seen = prev.firstSeen.get(k) ?? (prev.applied.has(k) ? void 0 : now);
		if (seen !== void 0 && now - seen < NEW_GRACE_MS) {
			firstSeen.set(k, seen);
			wake(seen + NEW_GRACE_MS);
			if (live > CLASS_WORKING) live = CLASS_WORKING;
		}
		const sorted = prev.applied.get(k) ?? live;
		applied.set(k, sorted);
		let w = live;
		if (sorted === CLASS_NEEDS_YOU && live !== CLASS_NEEDS_YOU) {
			const left = prev.leftAt.get(k) ?? now;
			leftAt.set(k, left);
			if (now - left < LEAVE_GRACE_MS) {
				wake(left + LEAVE_GRACE_MS);
				w = CLASS_NEEDS_YOU;
			}
		}
		want.set(k, w);
	}
	let due = fresh ? null : prev.due;
	if (!keys.some((k) => want.get(k) !== applied.get(k))) due = null;
	else {
		if (due === null) due = now + SETTLE_MS;
		if (now >= due && !frozen) {
			for (const k of keys) applied.set(k, want.get(k));
			due = null;
		} else if (!frozen) wake(due);
	}
	return {
		state: {
			mode,
			applied,
			firstSeen,
			leftAt,
			due
		},
		keys: sortRailBlocks(keys, parentOf, (k) => applied.get(k)),
		wakeAt
	};
}
function inRailOrder(titles, railOrder) {
	const at = new Map(railOrder.map((k, i) => [k, i]));
	return titles.map((t, i) => ({
		t,
		i,
		r: at.get(t) ?? Infinity
	})).sort((a, b) => a.r - b.r || a.i - b.i).map((x) => x.t);
}
//#endregion
//#region src/lib/featureTips.ts
var FEATURE_TIPS = [
	{
		id: "palette",
		feature: "Command palette",
		text: "The magnifier finds a session; the command palette (its shortcut) finds any action or setting by name.",
		anchor: "#palette-btn",
		keys: "palette",
		tryLabel: "Open it",
		used: (w) => w.openDialog === "palette"
	},
	{
		id: "todo",
		feature: "To-do",
		text: "To-do gathers what waits on you: questions, approvals and work ready to check.",
		anchor: "#todo-btn",
		keys: "todo",
		tryLabel: "Open To-do",
		used: (w) => w.openDialog === "todo"
	},
	{
		id: "rail-needs-you",
		feature: "Needs you first",
		text: "This switches the session list to Needs you first: sessions waiting on you rise to the top.",
		anchor: "#rail-sort-toggle",
		tryLabel: "Switch order",
		used: (w) => w.railSort === "needs_you"
	},
	{
		id: "queue",
		feature: "Prompt queue",
		text: "The Queue tab holds prompts that run one after another, and waits out a usage limit for you.",
		anchor: "#grid [data-tab=\"queue\"]",
		tryLabel: "Show the queue",
		used: (w) => Object.values(w.lastTab).includes("queue")
	},
	{
		id: "sky",
		feature: "Routes",
		text: "Routes shows every session's route, what runs by itself, and the Canvas: every route at once on one map.",
		anchor: "#view-routes-btn",
		keys: "routes",
		tryLabel: "Show Routes",
		used: (w) => w.view === "sky" || w.view === "routes"
	},
	{
		id: "intake",
		feature: "Incoming work",
		text: "Incoming work lists your tickets, pull requests and issues, and starts a session from any of them.",
		anchor: "#intake-btn",
		keys: "intake",
		tryLabel: "Open Incoming work",
		used: (w) => w.openDialog === "intake"
	},
	{
		id: "phone",
		feature: "Your phone",
		text: "Settings → Your phone has a QR code that opens your sessions on your phone, to answer and steer them.",
		anchor: "#settings-btn",
		tryLabel: "Show the code",
		used: (w) => w.settingsScreen === "mobile" || w.openDialog === "settings" && w.dialogTarget === "mobile"
	},
	{
		id: "shortcuts",
		feature: "Keyboard shortcuts",
		text: "Help → Keyboard shortcuts lists every key, and lets you change them.",
		anchor: "#help-btn",
		keys: "sheet",
		tryLabel: "Show shortcuts",
		used: (w) => w.openDialog === "shortcuts"
	}
];
var QUIET_AFTER_LOAD_MS = 6e4;
var TIP_GAP_MS = 144e5;
var TIP_VISIBLE_MS = 4e4;
var MAX_SHOWS = 3;
var TYPING_QUIET_MS = 8e3;
var TIPS_PROGRESS_KEY = "mf_feature_tips";
var EMPTY_PROGRESS = {
	used: [],
	dismissed: [],
	shown: {},
	last: 0
};
function parseProgress(raw) {
	const o = raw && typeof raw === "object" ? raw : {};
	const strs = (v) => Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
	const shown = {};
	if (o.shown && typeof o.shown === "object") {
		for (const [k, v] of Object.entries(o.shown)) if (typeof v === "number" && isFinite(v)) shown[k] = v;
	}
	return {
		used: strs(o.used),
		dismissed: strs(o.dismissed),
		shown,
		last: Number(o.last) || 0
	};
}
function loadTipsProgress() {
	try {
		const raw = localStorage.getItem(TIPS_PROGRESS_KEY);
		return parseProgress(raw ? JSON.parse(raw) : null);
	} catch {
		return { ...EMPTY_PROGRESS };
	}
}
function saveTipsProgress(p) {
	try {
		localStorage.setItem(TIPS_PROGRESS_KEY, JSON.stringify(p));
	} catch {}
}
function markUsed(p, w) {
	const add = FEATURE_TIPS.filter((t) => !p.used.includes(t.id) && t.used(w)).map((t) => t.id);
	return add.length ? {
		...p,
		used: [...p.used, ...add]
	} : p;
}
function markDismissed(p, id) {
	return p.dismissed.includes(id) ? p : {
		...p,
		dismissed: [...p.dismissed, id]
	};
}
function markShown(p, id, now) {
	return {
		...p,
		shown: {
			...p.shown,
			[id]: (p.shown[id] || 0) + 1
		},
		last: now
	};
}
function rearm(p) {
	return {
		...p,
		dismissed: [],
		shown: {}
	};
}
function retired(p, id) {
	return p.used.includes(id) || p.dismissed.includes(id) || (p.shown[id] || 0) >= MAX_SHOWS;
}
function tipBlocker(p, c) {
	if (!c.enabled) return "off";
	if (c.guest) return "guest";
	if (c.hidden) return "hidden";
	if (c.sessions < 1) return "first run";
	if (c.now - c.loadedAt < QUIET_AFTER_LOAD_MS) return "just loaded";
	if (p.last && c.now - p.last < TIP_GAP_MS) return "too soon";
	if (c.overlay) return "dialog";
	if (c.lastTypedAt && c.now - c.lastTypedAt < TYPING_QUIET_MS) return "typing";
	return "";
}
function nextTip(p, c) {
	if (tipBlocker(p, c)) return null;
	return FEATURE_TIPS.find((t) => !retired(p, t.id) && c.anchorShown(t.anchor)) || null;
}
function tipShouldHide(tip, shownAt, c, hovered = false) {
	if (!c.enabled || c.overlay || c.hidden) return true;
	if (c.lastTypedAt > shownAt) return true;
	if (!c.anchorShown(tip.anchor)) return true;
	return !hovered && c.now - shownAt >= TIP_VISIBLE_MS;
}
//#endregion
//#region src/lib/behaviorsFocus.ts
var _n$1 = 0;
var useBehaviorsFocus = create((set) => ({
	request: null,
	openPlan: "",
	boardRequested: false,
	setOpenPlan: (id) => set({ openPlan: id }),
	take: () => set({ request: null }),
	setBoardRequested: (v) => set({ boardRequested: v })
}));
function openBehaviors(target = { board: true }) {
	useUi.getState().showSky();
	useBehaviorsFocus.setState({
		request: {
			...target,
			n: ++_n$1
		},
		...target.board ? { boardRequested: true } : {}
	});
}
function findPlan(plans, t) {
	const list = plans || [];
	if (t.planId) {
		const p = list.find((x) => x.id === t.planId);
		if (p) return p;
	}
	if (t.title) {
		const p = list.find((x) => x.id === t.title);
		if (p) return p;
	}
	if (t.branch) return list.find((x) => x.branch === t.branch) || null;
	return null;
}
function behaviorsHash(planId = "") {
	return "#behaviors" + (planId ? "/" + encodeURIComponent(planId) : "");
}
function parseBehaviorsHash(hash) {
	const [head, ...rest] = hash.replace(/^#/, "").split("/");
	const tail = rest.length ? decodeURIComponent(rest.join("/")) : "";
	if (head === "behaviors") return tail ? { planId: tail } : { board: true };
	if (head === "verify") return tail ? { branch: tail } : { next: true };
	return null;
}
function verifyDialogTarget(target) {
	const t = String(target || "").trim();
	return t ? {
		planId: t,
		title: t,
		branch: t
	} : { next: true };
}
function installVerifyRedirect() {
	const land = () => {
		const s = useUi.getState();
		if (s.openDialog !== "verify") return;
		const target = s.dialogTarget;
		s.closeDialog();
		openBehaviors(verifyDialogTarget(target));
	};
	land();
	return useUi.subscribe((s, prev) => {
		if (s.openDialog === "verify" && prev.openDialog !== "verify") land();
	});
}
//#endregion
//#region src/lib/deckMode.ts
var DECK_MODE_KEY = "mf_decisions_mode_pick";
var OLD_DECK_MODE_KEYS = ["mf_decisions_mode", "mf_todo_layout"];
var DEFAULT_DECK_MODE = "cards";
function deckMode(kv = safeStorage()) {
	try {
		const v = kv?.getItem(DECK_MODE_KEY);
		return v === "cards" || v === "list" ? v : DEFAULT_DECK_MODE;
	} catch {
		return DEFAULT_DECK_MODE;
	}
}
function dropOldDeckMode(kv = safeStorage()) {
	try {
		for (const k of OLD_DECK_MODE_KEYS) kv?.removeItem(k);
	} catch {}
}
var MODE_HINT_KEY = "mf_decisions_mode_hint2";
function modeHintSeen(kv = safeStorage()) {
	try {
		return !kv || kv.getItem(MODE_HINT_KEY) !== null;
	} catch {
		return true;
	}
}
function markModeHintSeen(kv = safeStorage()) {
	try {
		kv?.setItem(MODE_HINT_KEY, "1");
	} catch {}
}
function modeHintWords(mode) {
	return mode === "list" ? "Everything waiting on you, in one list. For one card at a time, switch here." : "One card at a time. To see everything on one screen, switch to List here.";
}
function setDeckMode(v, kv = safeStorage()) {
	try {
		kv?.setItem(DECK_MODE_KEY, v);
	} catch {}
	for (const l of [...deckModeListeners]) l(v);
}
var deckModeListeners = /* @__PURE__ */ new Set();
function subscribeDeckMode(fn) {
	deckModeListeners.add(fn);
	return () => deckModeListeners.delete(fn);
}
function safeStorage() {
	try {
		return typeof localStorage === "undefined" ? null : localStorage;
	} catch {
		return null;
	}
}
var DECK_MODE_WORDS = {
	cards: {
		label: "One at a time",
		title: "One card at a time, with its two answers (Y / N) — the session you were on first"
	},
	list: {
		label: "List",
		title: "Everything waiting on one screen, most urgent first: one button a row, the picked one whole on the right"
	}
};
//#endregion
//#region src/state/store.ts
var TAB_TARGET = {
	todo: "todo:list",
	couldnt: "couldnt-do",
	leftovers: "leftovers",
	history: "todo:history"
};
function tabForTarget(target) {
	for (const [k, v] of Object.entries(TAB_TARGET)) if (v === target) return k;
	return null;
}
function loadView(v) {
	return v === "routes" || v === "sky" || v === "decisions" ? v : "grid";
}
var loadSkyMode = () => {
	const m = load("mf_sky_view", "one", false);
	return m === "all" || m === "mine" || m === "perched" ? m : "one";
};
var SIDEBAR_MIN_W = 260;
var SIDEBAR_MAX_W = 560;
var SIDEBAR_DEFAULT_W = 260;
function clampSidebarWidth(px) {
	if (!isFinite(px)) return SIDEBAR_DEFAULT_W;
	return Math.round(Math.min(SIDEBAR_MAX_W, Math.max(SIDEBAR_MIN_W, px)));
}
function load(key, fallback, parse = true) {
	try {
		const raw = localStorage.getItem(key);
		if (raw === null) return fallback;
		return parse ? JSON.parse(raw) : raw;
	} catch {
		return fallback;
	}
}
function loadToursSeen() {
	const v = load("mf_tours_seen", []);
	return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
}
function firstRun(key) {
	try {
		return localStorage.getItem(key) === null;
	} catch {
		return false;
	}
}
function save(key, value, stringify = true) {
	if (!popoutMayWrite(key)) return;
	try {
		localStorage.setItem(key, stringify ? JSON.stringify(value) : String(value));
	} catch {}
	notePrefWrite(key);
}
function drop(key) {
	if (isPopoutWindow()) return;
	try {
		localStorage.removeItem(key);
	} catch {}
	notePrefWrite(key);
}
function windowKey(kind, ref = "") {
	return kind === "logs" ? "\0mindflock-logs" : kind === "syslogs" ? "\0system-logs" : kind === "verify" ? "\0verify:" + ref : kind === "ext" ? "\0ext:" + ref : "\0assistant-chat";
}
var _selectSession = null;
function setSessionSelector(fn) {
	_selectSession = fn;
}
var _threadSeq = 0;
var _focusSeq = 0;
dropOldDeckMode();
var useUi = create((set, get) => ({
	focused: null,
	prevFocused: null,
	railPulse: null,
	viewMode: load("cs_viewmode", "auto", false),
	view: popoutView() === "sky" ? "sky" : loadView(load("mf_view", "grid", false)),
	skyMode: loadSkyMode(),
	skyShelf: null,
	deckStart: null,
	deckReturn: null,
	setDeckReturn: (r) => set({ deckReturn: r }),
	deckScope: null,
	gridRows: load("cs_gridrows", []),
	sidebarHidden: load("cs_sidebar", "", false) === "hidden",
	sidebarWidth: clampSidebarWidth(load("mf_sidebar_w", SIDEBAR_DEFAULT_W)),
	order: load("cs_order", []),
	railSort: normRailSort(load("mf_rail_sort", "manual", false)),
	railOrder: [],
	mru: load("cs_mru", []),
	filter: "",
	ending: {},
	hidden: new Set(load("mf_hidden", [])),
	verifyPanes: [],
	extPanes: [],
	specialOpen: [],
	bulkMode: false,
	bulkSelected: /* @__PURE__ */ new Set(),
	bulkAnchor: null,
	aliases: load("mf_aliases", {}),
	collapsedDevices: new Set(load("cs_devcollapse", [])),
	collapsedRuns: new Set(load("mf_runcollapse", [])),
	barsExplicit: !firstRun("mf_hiddenbars"),
	narrow: false,
	hiddenBars: new Set(firstRun("mf_hiddenbars") ? defaultHiddenBars() : load("mf_hiddenbars", [])),
	barOrder: load("mf_barorder", []),
	paneHeader: asPaneHeaderPref(load("mf_paneheader", null)),
	customizePage: load("mf_customize_page", "sidebar") === "pane" ? "pane" : "sidebar",
	memoryPopAsk: 0,
	showFilter: load("mf_show_filter", true),
	reduceMotion: load("mf_reduce_motion", false),
	skyBirds: load("mf_sky_flock", false) === true,
	breakReminder: load("mf_break_on", false),
	breakEveryMin: clampBreakMinutes(load("mf_break_every", BREAK_DEFAULT_MINUTES)),
	idleFlock: load("mf_idle_flock", true),
	idleFlockAfterMin: clampIdleMinutes(load("mf_idle_after", IDLE_DEFAULT_MINUTES)),
	hintsEnabled: load("mf_hints", true),
	dismissedHints: new Set(load("mf_hints_seen", [])),
	tipsEnabled: load("mf_feature_tips_on", load("mf_hints", true)) !== false,
	tourOpen: false,
	mapTourSeen: load("mf_map_tour", false) === true,
	welcomeTourSeen: load("mf_welcome_tour", false) === true,
	coachTour: null,
	toursSeen: loadToursSeen(),
	themeLight: typeof document !== "undefined" && document.documentElement.classList.contains("light"),
	lastTab: load("cs_lasttab", {}),
	openDialog: null,
	dialogTarget: null,
	prBaseByRepo: load("mf_prbase", {}),
	threadComposeTarget: null,
	mapFocus: null,
	diffFocus: null,
	threadLastSeen: load("mf_thread_seen", {}),
	newPrefill: "",
	newPrefillBatch: false,
	newPrefillForm: null,
	setFocused: (title) => {
		noteFocusedSession(title);
		const was = get().focused;
		if (was && title && was !== title) set({
			focused: title,
			prevFocused: was
		});
		else set({ focused: title });
	},
	pulseRail: (key) => set({ railPulse: {
		key,
		n: (get().railPulse?.n || 0) + 1
	} }),
	touchMru: (title) => {
		const mru = [title, ...get().mru.filter((t) => t !== title)].slice(0, 50);
		save("cs_mru", mru);
		set({ mru });
	},
	setOrderlessMru: (mru) => {
		save("cs_mru", mru);
		set({ mru });
	},
	setViewMode: (v) => {
		save("cs_viewmode", v, false);
		set({ viewMode: v });
	},
	setView: (v) => {
		if (v === "sky" && !isPopoutWindow() && isViewPoppedOut("sky")) {
			postLink({
				t: "sky",
				focus: get().focused,
				mode: get().skyMode,
				raise: true
			});
			focusViewPopout("sky");
			if (get().view === "sky") {
				save("mf_view", "grid", false);
				set({ view: "grid" });
			}
			return;
		}
		if (popoutView() === "sky") {
			const f = get().focused;
			if (v === "grid" && f) postLink({
				t: "select",
				title: f
			});
			if (v === "grid") focusMainWindow();
			return;
		}
		if (v === get().view) return;
		save("mf_view", v, false);
		set({ view: v });
		const f = get().focused;
		if (v === "grid" && f && _selectSession) _selectSession(f, { noKeyboard: true });
	},
	setSkyMode: (m) => {
		save("mf_sky_view", m, false);
		set({ skyMode: m });
	},
	showSky: (focus = "") => {
		if (get().openDialog) set({
			openDialog: null,
			dialogTarget: null
		});
		if (focus) {
			if (_selectSession) _selectSession(focus, { noKeyboard: true });
			else get().setFocused(focus);
			get().setSkyMode("one");
		}
		get().setView("sky");
	},
	showFlyways: (plan = "") => {
		get().showSky();
		set({ skyShelf: {
			plan,
			n: (get().skyShelf?.n || 0) + 1
		} });
	},
	takeSkyShelf: () => set({ skyShelf: null }),
	openDecisions: (opts = {}) => {
		const target = opts.target ?? get().focused ?? "";
		const plain = opts.target === void 0 && !opts.tab;
		const deckStart = {
			target: target || "",
			n: (get().deckStart?.n || 0) + 1,
			...opts.tab ? { tab: opts.tab } : {},
			...plain && get().deckReturn ? { back: get().deckReturn } : {}
		};
		if (!isPopoutWindow() && isViewPoppedOut("todo")) {
			postLink({
				t: "todo",
				target: opts.tab ? TAB_TARGET[opts.tab] : target || null
			});
			focusViewPopout("todo");
			return;
		}
		set({
			deckStart,
			deckScope: opts.scope ?? null
		});
		if (get().openDialog) get().closeDialog();
		if (!isPopoutWindow()) get().setView("decisions");
	},
	setDeckScope: (scope) => set({ deckScope: scope }),
	setGridRows: (rows) => {
		save("cs_gridrows", rows);
		set({ gridRows: rows });
	},
	toggleSidebar: () => {
		const hidden = !get().sidebarHidden;
		if (!get().narrow) save("cs_sidebar", hidden ? "hidden" : "", false);
		set({ sidebarHidden: hidden });
	},
	setSidebarWidth: (px) => {
		const w = clampSidebarWidth(px);
		if (w === get().sidebarWidth) return;
		save("mf_sidebar_w", w);
		set({ sidebarWidth: w });
	},
	setOrder: (order) => {
		save("cs_order", order);
		set({ order });
	},
	setRailSort: (mode) => {
		save("mf_rail_sort", mode, false);
		set({ railSort: mode });
	},
	setRailOrder: (keys) => {
		const cur = get().railOrder;
		if (cur.length === keys.length && cur.every((k, i) => k === keys[i])) return;
		set({ railOrder: keys });
	},
	moveInOrder: (title, before) => {
		const order = get().order.filter((t) => t !== title);
		const i = before === null ? order.length : order.indexOf(before);
		order.splice(i < 0 ? order.length : i, 0, title);
		save("cs_order", order);
		set({ order });
	},
	setFilter: (filter) => set({ filter: filter.trim() ? filter : "" }),
	setEnding: (title, kind) => {
		const { [title]: _was, ...rest } = get().ending;
		set({ ending: kind ? {
			...rest,
			[title]: kind
		} : rest });
	},
	setHidden: (title, hidden) => {
		const next = new Set(get().hidden);
		if (hidden) next.add(title);
		else next.delete(title);
		save("mf_hidden", [...next]);
		set({ hidden: next });
	},
	openVerifyPane: (title) => {
		if (!title) return;
		get().touchMru(windowKey("verify", title));
		if (get().verifyPanes.includes(title)) return;
		set({ verifyPanes: [...get().verifyPanes, title] });
	},
	closeVerifyPane: (title) => set({ verifyPanes: get().verifyPanes.filter((t) => t !== title) }),
	openExtPane: (key, title) => {
		if (!key) return;
		get().touchMru(windowKey("ext", key));
		const cur = get().extPanes;
		const existing = cur.find((p) => p.key === key);
		if (existing) {
			if (existing.title !== title) set({ extPanes: cur.map((p) => p.key === key ? {
				...p,
				title
			} : p) });
			return;
		}
		set({ extPanes: [...cur, {
			key,
			title
		}] });
	},
	closeExtPane: (key) => set({ extPanes: get().extPanes.filter((p) => p.key !== key) }),
	retitleExtPane: (key, title) => set({ extPanes: get().extPanes.map((p) => p.key === key ? {
		...p,
		title
	} : p) }),
	toggleSpecial: (kind) => {
		const cur = get().specialOpen;
		if (!cur.includes(kind)) get().touchMru(windowKey(kind));
		set({ specialOpen: cur.includes(kind) ? cur.filter((k) => k !== kind) : [...cur, kind] });
	},
	setBulkMode: (on) => set(on ? { bulkMode: true } : {
		bulkMode: false,
		bulkSelected: /* @__PURE__ */ new Set(),
		bulkAnchor: null
	}),
	toggleBulk: (title) => {
		const next = new Set(get().bulkSelected);
		if (next.has(title)) next.delete(title);
		else next.add(title);
		set({
			bulkSelected: next,
			bulkAnchor: title,
			bulkMode: true
		});
	},
	pickRow: (title, range) => {
		const { bulkAnchor, railOrder, bulkSelected } = get();
		const from = range && bulkAnchor ? railOrder.indexOf(bulkAnchor) : -1;
		const to = railOrder.indexOf(title);
		if (from < 0 || to < 0) {
			get().toggleBulk(title);
			return;
		}
		const next = new Set(bulkSelected);
		const [a, b] = from < to ? [from, to] : [to, from];
		for (const k of railOrder.slice(a, b + 1)) if (!k.startsWith("\0")) next.add(k);
		set({
			bulkSelected: next,
			bulkAnchor: title,
			bulkMode: true
		});
	},
	setBulk: (titles, on) => {
		const next = new Set(get().bulkSelected);
		for (const t of titles) if (on) next.add(t);
		else next.delete(t);
		set({ bulkSelected: next });
	},
	clearBulk: () => set({
		bulkSelected: /* @__PURE__ */ new Set(),
		bulkAnchor: null
	}),
	setShowFilter: (on) => {
		save("mf_show_filter", on);
		set({ showFilter: on });
	},
	setAlias: (title, alias) => {
		const prev = get().aliases[title] || "";
		const write = (value) => {
			const aliases = { ...get().aliases };
			if (value) aliases[title] = value;
			else delete aliases[title];
			save("mf_aliases", aliases);
			set({ aliases });
		};
		write(alias);
		api("/api/aliases", { json: {
			title,
			alias: alias || ""
		} }).catch((err) => {
			if (!(err instanceof ApiError) || err.status !== 409) return;
			if ((get().aliases[title] || "") === alias) write(prev);
			toast(err.message || `Another session is already named “${alias}”`);
		});
	},
	toggleDeviceCollapsed: (device) => {
		const next = new Set(get().collapsedDevices);
		if (next.has(device)) next.delete(device);
		else next.add(device);
		save("cs_devcollapse", [...next]);
		set({ collapsedDevices: next });
	},
	toggleRunCollapsed: (runId) => {
		const next = new Set(get().collapsedRuns);
		if (next.has(runId)) next.delete(runId);
		else next.add(runId);
		save("mf_runcollapse", [...next]);
		set({ collapsedRuns: next });
	},
	toggleBarHidden: (key) => {
		const next = new Set(get().hiddenBars);
		if (next.has(key)) next.delete(key);
		else next.add(key);
		save("mf_hiddenbars", [...next]);
		set({
			hiddenBars: next,
			barsExplicit: true
		});
	},
	applyDefaultBars: () => {
		if (get().barsExplicit) return;
		const next = new Set(defaultHiddenBars());
		const cur = get().hiddenBars;
		if (next.size === cur.size && [...next].every((k) => cur.has(k))) return;
		set({ hiddenBars: next });
	},
	setNarrow: (on) => {
		if (on === get().narrow) return;
		if (on) set({
			narrow: true,
			sidebarHidden: true
		});
		else set({
			narrow: false,
			sidebarHidden: load("cs_sidebar", "", false) === "hidden"
		});
	},
	setBarOrder: (order) => {
		save("mf_barorder", order);
		set({ barOrder: order });
	},
	resetSidebarBars: () => {
		drop("mf_hiddenbars");
		drop("mf_barorder");
		save("mf_show_filter", true);
		set({
			hiddenBars: new Set(defaultHiddenBars()),
			barsExplicit: false,
			barOrder: [],
			showFilter: true
		});
	},
	setPaneHeader: (pref) => {
		if (pref) save("mf_paneheader", pref);
		else drop("mf_paneheader");
		set({ paneHeader: pref });
	},
	setCustomizePage: (page) => {
		save("mf_customize_page", page);
		set({ customizePage: page });
	},
	askMemoryPop: () => set({ memoryPopAsk: get().memoryPopAsk + 1 }),
	setReduceMotion: (on) => {
		save("mf_reduce_motion", on);
		set({ reduceMotion: on });
	},
	setSkyBirds: (on) => {
		save("mf_sky_flock", on);
		set({ skyBirds: on });
	},
	setBreakReminder: (on) => {
		save("mf_break_on", on);
		set({ breakReminder: on });
	},
	setBreakEveryMin: (min) => {
		const every = clampBreakMinutes(min);
		save("mf_break_every", every);
		set({ breakEveryMin: every });
	},
	setIdleFlock: (on) => {
		save("mf_idle_flock", on);
		set({ idleFlock: on });
	},
	setIdleFlockAfterMin: (min) => {
		const after = clampIdleMinutes(min);
		save("mf_idle_after", after);
		set({ idleFlockAfterMin: after });
	},
	setHintsEnabled: (on) => {
		save("mf_hints", on);
		if (on) {
			save("mf_hints_seen", []);
			set({
				hintsEnabled: true,
				dismissedHints: /* @__PURE__ */ new Set()
			});
		} else set({ hintsEnabled: false });
	},
	setTipsEnabled: (on) => {
		save("mf_feature_tips_on", on);
		if (on) saveTipsProgress(rearm(loadTipsProgress()));
		set({ tipsEnabled: on });
	},
	dismissHint: (key) => {
		const next = new Set(get().dismissedHints);
		next.add(key);
		save("mf_hints_seen", [...next]);
		set({ dismissedHints: next });
	},
	markMapTourSeen: () => {
		if (get().mapTourSeen) return;
		save("mf_map_tour", true);
		set({ mapTourSeen: true });
	},
	markWelcomeTourSeen: () => {
		if (get().welcomeTourSeen) return;
		save("mf_welcome_tour", true);
		set({ welcomeTourSeen: true });
	},
	openCoachTour: (id) => set({ coachTour: {
		id,
		step: 0
	} }),
	setCoachStep: (step) => {
		const t = get().coachTour;
		if (t && t.step !== step) set({ coachTour: {
			...t,
			step
		} });
	},
	closeCoachTour: () => {
		const t = get().coachTour;
		if (!t) return;
		const seen = get().toursSeen;
		if (seen.includes(t.id)) set({ coachTour: null });
		else {
			const next = [...seen, t.id];
			save("mf_tours_seen", next);
			set({
				coachTour: null,
				toursSeen: next
			});
		}
	},
	openTour: () => set({ tourOpen: true }),
	finishTour: () => set({ tourOpen: false }),
	setLastTab: (title, tab) => {
		const lastTab = {
			...get().lastTab,
			[title]: tab
		};
		save("cs_lasttab", lastTab);
		set({ lastTab });
	},
	openDialogFor: (name, target = null) => {
		if (name === "todo") {
			const tab = tabForTarget(target);
			get().openDecisions(tab ? { tab } : {
				target: target || "",
				...target ? {} : { tab: "todo" }
			});
			return;
		}
		if (name !== "flights") {
			set({
				openDialog: name === "templates" ? "schedule" : name,
				dialogTarget: target
			});
			return;
		}
		const r = legacyFlightsRoute(target);
		if (r.to === "sky") {
			get().showSky(r.focus);
			if (r.behaviors) openBehaviors(r.behaviors);
		} else if (r.to === "flyways") get().showFlyways(r.plan);
		else set({
			openDialog: r.to,
			dialogTarget: r.target
		});
	},
	closeDialog: () => set({
		openDialog: null,
		dialogTarget: null
	}),
	setPrBase: (repo, base) => {
		if (!repo) return;
		const next = { ...get().prBaseByRepo };
		if (base) next[repo] = base;
		else delete next[repo];
		save("mf_prbase", next);
		set({ prBaseByRepo: next });
	},
	threadOpen: (title, opts) => {
		if (!title) return;
		if (_selectSession) _selectSession(title, {
			noKeyboard: true,
			open: true
		});
		else {
			get().setHidden(title, false);
			get().touchMru(title);
			get().setFocused(title);
		}
		get().setLastTab(title, "thread");
		set({ threadComposeTarget: {
			title,
			to: opts?.composeTo || title,
			seq: ++_threadSeq
		} });
	},
	openMap: (title, focus) => {
		if (!title) return;
		if (_selectSession) _selectSession(title, {
			noKeyboard: true,
			open: true
		});
		else {
			get().setHidden(title, false);
			get().touchMru(title);
			get().setFocused(title);
		}
		get().setLastTab(title, "map");
		set({ mapFocus: {
			title,
			path: focus?.path || void 0,
			section: focus?.section,
			seq: ++_focusSeq
		} });
	},
	openDiff: (title, path) => {
		if (!title) return;
		if (_selectSession) _selectSession(title, {
			noKeyboard: true,
			open: true
		});
		else {
			get().setHidden(title, false);
			get().touchMru(title);
			get().setFocused(title);
		}
		get().setLastTab(title, "diff");
		set({ diffFocus: {
			title,
			path: path || void 0,
			seq: ++_focusSeq
		} });
	},
	setThreadLastSeen: (title, ts) => {
		if (!title) return;
		const threadLastSeen = {
			...get().threadLastSeen,
			[title]: ts ?? Date.now()
		};
		save("mf_thread_seen", threadLastSeen);
		set({ threadLastSeen });
	},
	openNewWith: (text, opts) => set({
		newPrefill: text,
		newPrefillBatch: opts?.batch !== false,
		newPrefillForm: opts?.form ?? null,
		openDialog: "new-session",
		dialogTarget: null
	}),
	takeNewPrefillForm: () => {
		const f = get().newPrefillForm;
		if (f) set({ newPrefillForm: null });
		return f;
	},
	takeNewPrefill: () => {
		const t = get().newPrefill;
		if (t) set({
			newPrefill: "",
			newPrefillBatch: false
		});
		return t;
	}
}));
function effectiveViewMode(s) {
	return s.narrow && s.viewMode === "auto" ? "1" : s.viewMode;
}
function displayName(title) {
	return useUi.getState().aliases[title] || title;
}
var LAST_NEW_SESSION_KEY = "mf_new_session_last";
function readLastNew(kv) {
	try {
		const raw = kv ? JSON.parse(kv.getItem(LAST_NEW_SESSION_KEY) || "null") : null;
		if (raw && typeof raw === "object") return {
			folder: typeof raw.folder === "string" ? raw.folder : "",
			byRepo: raw.byRepo && typeof raw.byRepo === "object" ? raw.byRepo : {}
		};
	} catch {}
	return {
		folder: "",
		byRepo: {}
	};
}
function lsKV() {
	try {
		return typeof localStorage !== "undefined" ? localStorage : null;
	} catch {
		return null;
	}
}
function lastNewSessionChoice(repo, kv = lsKV()) {
	const last = readLastNew(kv);
	const key = (repo || "").trim() || last.folder;
	return {
		folder: last.folder,
		choice: key && last.byRepo[key] || null
	};
}
function forgetNewSessionProfile(repo, kv = lsKV()) {
	if (!kv) return;
	const last = readLastNew(kv);
	const key = (repo || "").trim() || last.folder;
	const choice = key ? last.byRepo[key] : null;
	if (!choice || !choice.profile_id) return;
	const byRepo = {
		...last.byRepo,
		[key]: {
			...choice,
			profile_id: ""
		}
	};
	try {
		kv.setItem(LAST_NEW_SESSION_KEY, JSON.stringify({
			folder: last.folder,
			byRepo
		}));
	} catch {}
}
function rememberNewSessionChoice(repo, choice, kv = lsKV()) {
	const folder = (repo || "").trim();
	if (!folder || !kv) return;
	const byRepo = { ...readLastNew(kv).byRepo };
	delete byRepo[folder];
	const entries = Object.entries(byRepo).slice(-31);
	entries.push([folder, {
		template: choice.template || "",
		program: choice.program || "",
		profile_id: choice.profile_id || ""
	}]);
	try {
		kv.setItem(LAST_NEW_SESSION_KEY, JSON.stringify({
			folder,
			byRepo: Object.fromEntries(entries)
		}));
	} catch {}
}
//#endregion
//#region src/lib/openSettings.ts
var DEFAULT_SETTINGS_SCREEN = "connections";
function openSettings(screen) {
	useUi.getState().openDialogFor("settings", screen ?? null);
}
//#endregion
//#region src/lib/pushGuard.ts
function pushWarning(inst, name) {
	const u = inst?.diff_stat?.uncommitted;
	const files = Number(u?.files) || 0;
	const lines = (Number(u?.additions) || 0) + (Number(u?.deletions) || 0);
	if (!files && !lines) return null;
	return {
		title: files ? files + (files === 1 ? " file isn't" : " files aren't") + " committed" : "Some changes aren't committed",
		detail: name + ": Push sends only what is committed. " + (files === 1 ? "That file" : "Those changes") + " would stay behind on this computer."
	};
}
var COMMIT_AND_PUSH = "Commit and push";
var PUSH_COMMITTED_ONLY = "Push what is committed";
function prBlock(inst, name) {
	if (inst && inst.has_origin === false) return {
		title: "No remote to open a pull request on",
		detail: name + "'s repository has no “origin” remote, so there is nowhere to push its branch or open a pull request. Add one in its Shell tab (git remote add origin <url>), then try again."
	};
	return null;
}
function pushedTail(inst) {
	const files = Number(inst?.diff_stat?.uncommitted?.files) || 0;
	return files ? ". " + files + (files === 1 ? " uncommitted file" : " uncommitted files") + " stayed here" : "";
}
var PUSH_WAIT_MS = 2e5;
function pushNoWord(name) {
	return "No word on " + name + "'s push. Look at its Shell tab for what git said, then press Push again.";
}
//#endregion
//#region src/lib/memoryConfirm.ts
function memoryConfirmOf(e) {
	const err = e;
	if (!err || typeof err !== "object" || err.status !== 409) return null;
	const b = err.body;
	if (!b || typeof b !== "object" || b.memory_confirm !== true) return null;
	return {
		memory_confirm: true,
		level: b.level === "critical" ? "critical" : "low",
		message: typeof b.message === "string" && b.message ? b.message : "Memory is low.",
		error: b.error,
		reason: typeof b.reason === "string" ? b.reason : void 0,
		free: b.free,
		total: b.total,
		warming: b.warming,
		live: b.live
	};
}
var pending = null;
var listeners$1 = /* @__PURE__ */ new Set();
function emit() {
	for (const l of listeners$1) l();
}
function subscribeMemoryConfirm(fn) {
	listeners$1.add(fn);
	return () => listeners$1.delete(fn);
}
function currentMemoryConfirm() {
	return pending;
}
function askMemoryConfirm(body, what, canSleep = true) {
	return new Promise((resolve) => {
		if (pending) pending.resolve("cancel");
		const me = {
			body,
			what,
			canSleep,
			resolve(choice) {
				if (pending === me) {
					pending = null;
					emit();
				}
				resolve(choice);
			}
		};
		pending = me;
		emit();
	});
}
var memoryConfirmDeps = {
	ask: askMemoryConfirm,
	sleepIdle: () => api("/api/server/sleep-idle", { json: {} }),
	say: (line) => toast(line)
};
var MemoryCancelled = class extends Error {
	constructor() {
		super("Not started: memory is low");
	}
};
function isMemoryCancel(e) {
	return e instanceof MemoryCancelled;
}
async function withMemoryConfirm(what, send, onSlept) {
	let slept = false;
	for (;;) try {
		return await send(false);
	} catch (e) {
		const body = memoryConfirmOf(e);
		if (!body) throw e;
		const choice = await memoryConfirmDeps.ask(body, what, !slept);
		if (choice === "start") return await send(true);
		if (choice === "cancel" || slept) throw new MemoryCancelled();
		slept = true;
		const a = await memoryConfirmDeps.sleepIdle();
		try {
			if (onSlept) onSlept(a);
			else memoryConfirmDeps.say(sleptLine(a));
		} catch {}
	}
}
function sleptLine(a) {
	const n = a.slept.length;
	if (!n) return "No agent was idle and unwatched, so none was put to sleep.";
	const freed = a.freed_mb >= 1024 ? (a.freed_mb / 1024).toFixed(1) + " GB" : a.freed_mb + " MB";
	return "Put " + n + " idle agent" + (n === 1 ? "" : "s") + " to sleep (freed ~" + freed + ").";
}
//#endregion
//#region src/lib/agentMessages.ts
var MESSAGE_SNIPPET = 80;
function snippet(text, max = MESSAGE_SNIPPET) {
	const s = String(text ?? "").replace(/\s+/g, " ").trim();
	return s.length > max ? s.slice(0, max - 1).trimEnd() + "…" : s;
}
function senderName(from, nameOf) {
	return from ? nameOf(from) : "external";
}
function resultStatus(d) {
	return String(d.status || "").trim().toLowerCase();
}
function messageToastText(recipient, data, nameOf) {
	const d = data || {};
	const from = senderName(String(d.from || ""), nameOf);
	const body = snippet(d.text);
	if (d.kind === "result") {
		const status = resultStatus(d);
		const head = "Worker " + from + " reported";
		if (status) return head + ": " + status + (body ? " — " + body : "");
		return head + (body ? ": " + body : "");
	}
	return "✉ " + from + " → " + nameOf(recipient) + (body ? ": " + body : "");
}
function messageNotif(data, nameOf) {
	const d = data || {};
	if (d.kind !== "result") return null;
	const status = resultStatus(d);
	const from = senderName(String(d.from || ""), nameOf);
	const body = snippet(d.text);
	const warn = status === "blocked" || status === "failed";
	return {
		text: "worker " + from + " reported" + (status ? " " + status : "") + (body ? " — " + body : ""),
		cls: warn ? "n-warn" : "n-done"
	};
}
function lineageMark(parent, spawned, nameOf, origin) {
	const p = String(parent || "");
	const s = !!spawned;
	if (!p && origin && origin.label) {
		const agent = origin.by === "agent";
		return {
			text: origin.label,
			title: (agent ? "Started by the agent in “" + origin.session + "” on " + origin.device_name + " (another of your devices) — the session name is as that device reported it. It reports back there and closes itself once it is done." : "Started by you from " + origin.device_name + " (another of your devices).") + (origin.verified ? "" : "\nThe device was not identified by its tailnet address: it only said so."),
			spawned: agent
		};
	}
	if (!p && !s) return null;
	if (p) {
		const name = nameOf(p);
		return {
			text: "from " + name,
			title: s ? "Spawned by the agent in “" + name + "”" : "Child of “" + name + "” (adopted)",
			spawned: s
		};
	}
	return {
		text: "from an agent",
		title: "Spawned by an agent — its parent session is gone, or it was an external MCP client",
		spawned: true
	};
}
function isChildOf(row, title) {
	return !!title && row.title !== title && String(row.parent || "") === title && !row.pending && !row.device;
}
function childrenOf(title, rows) {
	return rows.filter((r) => isChildOf(r, title));
}
var rawActivity = (r) => String(r.activity || "idle");
function currentReport(row, act) {
	const r = row.last_report;
	if (!r || !String(r.status || "").trim()) return null;
	if ((act === "working" || act === "clarify" || act === "limit") && Number(row.activity_since) > Number(r.ts)) return null;
	return r;
}
function workerState(row, act) {
	if (act === "clarify") return "ask";
	const r = currentReport(row, act);
	if (r) {
		const s = String(r.status).trim().toLowerCase();
		return s === "blocked" || s === "failed" ? s : "done";
	}
	if (act === "limit") return "limit";
	if (act === "working") return "working";
	if (row.order?.state === "held") return "waiting";
	return "idle";
}
var isReported$1 = (s) => s === "done" || s === "blocked" || s === "failed";
var since$1 = (ts, now) => relTime(ts, {
	suffix: "",
	now
});
function workerLine(row, opts) {
	const act = opts.act ?? rawActivity(row);
	const now = opts.now ?? Date.now() / 1e3;
	const state = workerState(row, act);
	const r = currentReport(row, act);
	let text;
	let cls;
	if (state === "ask") {
		text = "? needs you · question";
		cls = "rep-ask";
	} else if (state === "blocked" || state === "failed") {
		text = state;
		cls = "rep-blocked";
	} else if (state === "done") {
		text = "reported";
		cls = "rep-done";
	} else if (state === "limit") {
		text = "usage limit — waiting";
		cls = "rep-blocked";
	} else if (state === "working") {
		const t = Number(row.activity_since) || 0;
		text = t > 0 ? "working · " + since$1(t, now) : "working";
		cls = "rep-work";
	} else if (state === "waiting") {
		text = "waiting" + (row.order?.detail ? " · " + row.order.detail : "");
		cls = "rep-idle";
	} else {
		text = "idle — no report";
		cls = "rep-idle";
	}
	const lead = laneLead(row.lane);
	if (lead && (state === "working" || state === "idle" || state === "done" || state === "limit")) text = lead + " · " + text;
	const parent = opts.parentName;
	let detail;
	if (state === "ask") detail = "it is waiting on a prompt — answer it here or in its pane";
	else if (r) detail = "reported " + String(r.status).trim().toLowerCase() + " " + since$1(Number(r.ts), now) + " ago" + (r.summary ? ": " + snippet(r.summary, 140) : "");
	else if (state === "working") detail = "still working, no report yet";
	else if (state === "limit") detail = "hit the usage limit; its queue resumes when the window resets";
	else if (state === "waiting") detail = "MindFlock holds its task until its turn" + (row.order?.detail ? " (" + row.order.detail + ")" : "");
	else detail = "stopped without reporting back";
	return {
		text: opts.nested || !parent ? text : "from " + parent + " · " + text,
		cls,
		title: (parent ? "Worker of “" + parent + "” — " : "") + detail,
		state
	};
}
var plural$1 = (n, word) => n + " " + word + (n === 1 ? "" : "s");
function rollup(children, nameOf, actOf = rawActivity, now = Date.now() / 1e3) {
	const n = children.length;
	if (!n) return null;
	const states = children.map((c) => workerState(c, actOf(c)));
	const count = (s) => states.filter((x) => x === s).length;
	const ask = count("ask");
	const failed = count("failed");
	const blocked = count("blocked");
	const reported = states.filter(isReported$1).length;
	const working = count("working");
	const waiting = count("waiting");
	const parts = [];
	const firstIn = (s) => children[states.indexOf(s)]?.title;
	if (ask) parts.push({
		text: ask + " needs you",
		cls: "needs",
		open: firstIn("ask")
	});
	if (failed) parts.push({
		text: failed + " failed",
		cls: "bad",
		open: firstIn("failed")
	});
	if (blocked) parts.push({
		text: blocked + " blocked",
		cls: "bad",
		open: firstIn("blocked")
	});
	if (ask) parts.push({
		text: plural$1(n, "worker"),
		cls: ""
	});
	else if (reported === n) parts.push({
		text: n === 1 ? "worker reported" : "all " + n + " reported",
		cls: "ok"
	});
	else if (reported) parts.push({
		text: reported + " of " + n + " reported",
		cls: ""
	});
	else if (working === n) parts.push({
		text: n + " working",
		cls: ""
	});
	else if (working) parts.push({
		text: working + " of " + n + " working",
		cls: ""
	});
	else if (waiting) parts.push({
		text: waiting + " of " + n + " waiting their turn",
		cls: ""
	});
	else parts.push({
		text: plural$1(n, "worker") + " · no reports",
		cls: ""
	});
	const lines = children.map((c) => nameOf(c.title) + " — " + workerLine(c, {
		nested: true,
		parentName: "",
		act: actOf(c),
		now
	}).text);
	const rank = (s) => s === "ask" ? 0 : s === "failed" || s === "blocked" ? 1 : 2;
	let at = 0;
	states.forEach((s, i) => {
		if (rank(s) < rank(states[at])) at = i;
	});
	const first = children[at].title;
	return {
		parts,
		title: lines.join("\n") + "\nClick to open " + nameOf(first),
		first
	};
}
function parentChip(parent, children, nameOf, actOf = rawActivity, blocked = "") {
	const n = children.length;
	if (!n || actOf(parent) !== "idle") return null;
	if (parent.status && parent.status !== "running") return null;
	const name = nameOf(parent.title);
	const reported = children.filter((c) => isReported$1(workerState(c, actOf(c)))).length;
	if (reported === n && blocked) return {
		kind: "blocked",
		label: "wrap up",
		cls: "s-waiting",
		title: (n === 1 ? "Its worker has reported" : "All " + n + " workers reported") + " — " + blocked
	};
	if (reported === n) return {
		kind: "wrap",
		label: "wrap up",
		cls: "wrapchip",
		title: (n === 1 ? "Its worker has reported" : "All " + n + " workers reported") + " — paste the Wrap up prompt into " + name + " (you press Enter; it merges, runs the tests, and asks before deleting)"
	};
	return {
		kind: "waiting",
		label: "waiting",
		cls: "s-waiting",
		title: name + " is idle — " + (n - reported) + " of " + n + " workers haven't reported yet"
	};
}
function childrenByParent(rows) {
	const live = new Set(rows.filter((r) => !r.device).map((r) => r.title));
	const out = /* @__PURE__ */ new Map();
	for (const r of rows) {
		const p = String(r.parent || "");
		if (!live.has(p) || !isChildOf(r, p)) continue;
		if (!out.has(p)) out.set(p, []);
		out.get(p).push(r);
	}
	return out;
}
function inFamily(row, isWorker, kids) {
	return isWorker || kids > 0 || !!row.playbook;
}
var LANE_HEAD = {
	leave: "agent only",
	commit: "→ commit",
	push: "→ push",
	pr: "→ PR",
	merge: "→ merge"
};
var LANE_MEANS = {
	leave: "MindFlock commits nothing for it",
	commit: "MindFlock commits it with a message written from the diff once its agent stops and your hooks pass",
	push: "MindFlock commits and pushes it once its agent stops and your hooks pass",
	pr: "MindFlock commits, pushes and opens its PR once its agent stops and your hooks pass",
	merge: "MindFlock commits, pushes, opens its PR and merges it once checks pass"
};
var LANE_RANK = {
	leave: 0,
	commit: 1,
	push: 2,
	pr: 3,
	merge: 4
};
function laneOf(row) {
	const l = row.lane;
	if (l && l.target && l.target in LANE_RANK) return l;
	const ap = row.autopilot;
	if (ap && ap.depth) {
		const target = ap.depth === "agent" ? "leave" : ap.depth;
		if (target in LANE_RANK) return {
			target,
			ask_first: false
		};
	}
	return null;
}
function laneLead(lane) {
	const t = String(lane?.target || "");
	if (!t || t === "leave") return "";
	return LANE_HEAD[t] || "→ " + t;
}
var LANE_DEPTH_RANK = {
	agent: 0,
	commit: 1,
	push: 2,
	pr: 3,
	merge: 4
};
function awaitingApproval(row) {
	const lane = laneOf(row);
	const ap = row.autopilot;
	if (!lane || !lane.ask_first || !ap || ap.state !== "done") return false;
	return (LANE_DEPTH_RANK[ap.depth] ?? 0) < (LANE_RANK[lane.target] ?? 0);
}
function prNumber(row) {
	const n = row.merge_state?.number;
	if (n) return String(n);
	const m = String(row.pr_url || "").match(/\/pull\/(\d+)/);
	return m ? m[1] : "";
}
function checksText(row) {
	const c = String(row.merge_state?.checks || "");
	if (c === "ok") return {
		text: "checks pass",
		bad: false
	};
	if (c === "failed") return {
		text: "checks failed",
		bad: true
	};
	if (c === "pending") return {
		text: "checks…",
		bad: false
	};
	return {
		text: "",
		bad: false
	};
}
function stageRank(stage) {
	return stage === "committed" ? 1 : stage === "pushed" ? 2 : stage === "pr" ? 3 : 0;
}
function escalationText(reason) {
	const r = String(reason || "").trim();
	switch (r) {
		case "stuck": return "stalled twice — no diff, no report";
		case "blocked": return "its agent reported blocked";
		case "ship_halted": return "hooks failed twice";
		case "conflict": return "merge conflict";
		case "budget": return "the team run's budget is used up";
		case "restart": return "couldn't pick it back up after a restart";
		case "": return "needs you";
		default: return r;
	}
}
function shipLine(row, opts = {}) {
	const lane = laneOf(row);
	if (!lane && !row.run) return null;
	const target = lane?.target || "leave";
	if (target === "leave" && !row.run) return null;
	const act = opts.act ?? rawActivity(row);
	const now = opts.now ?? Date.now() / 1e3;
	const task = opts.task || null;
	const ap = row.autopilot || null;
	const stage = String(row.stage || "");
	const head = (LANE_HEAD[target] || "→ " + target) + (lane?.ask_first ? ", asks first" : "");
	const copy = lane?.owner && lane.owner !== row.title ? "\nThis session shares its branch with “" + lane.owner + "”, which carries it." : "";
	const means = (LANE_MEANS[target] || "") + (lane?.ask_first ? ", and asks you first in the bell before anything leaves this machine" : "");
	const base = {
		restCls: "",
		title: (means ? "Route: " + means + "." : "") + copy
	};
	const line = (lead, rest, cls, state, why = "") => ({
		...base,
		lead,
		rest,
		cls,
		state,
		title: (why ? why + "\n" : "") + base.title
	});
	if (act === "clarify") return line("? needs you · question", "", "rep-ask", "ask", "Its agent is waiting on a prompt — answer it here, in the bell, or in its pane.");
	const tstate = String(task?.state || "");
	const reason = String(task?.reason || "");
	if (tstate === "needs_you" && reason && reason !== "prompt" && reason !== "approve") return line("! " + escalationText(reason), " — open the bell", "rep-blocked", "escalated", "MindFlock stopped and needs you: " + escalationText(reason) + ".");
	if (tstate === "failed") return line("! failed", reason ? " — " + escalationText(reason) : " — open the bell", "rep-blocked", "escalated", "This line failed" + (reason ? ": " + reason : "") + ".");
	if (ap && ap.state === "halted") return line("! shipping halted", ap.reason ? " — " + ap.reason : "", "rep-blocked", "escalated", "Shipping halted" + (ap.reason ? ": " + ap.reason : "") + ".");
	if (tstate === "integrated" && task?.sameFolder) return line("committed", "", "rep-done", "shipped", "MindFlock committed its paths on its lead's branch.");
	if (tstate === "integrating" && task?.sameFolder) return line("⇡ committing", "", "rep-ship", "shipping", "MindFlock is committing its paths on its lead's branch.");
	if (tstate === "integrated") return line("merged back", "", "rep-done", "shipped", "Merged back into its lead's branch.");
	if (tstate === "integrating" && (reason === "conflict" || !!task?.conflict)) return line("! conflict", " — see its team run", "rep-ask", "shipping", "Merging it back conflicted — its lead is resolving it; the lead's Team run tab shows where it is.");
	if (tstate === "integrating") return line("merging", "", "rep-ship", "shipping", "MindFlock is merging it back into its lead's branch.");
	const rank = LANE_RANK[target] ?? 0;
	const merges = row.run?.grouping === "together" && row.run?.role !== "lead";
	if ((tstate === "shipped" || tstate === "integrated" || rank > 0 && target !== "merge" && !merges && stageRank(stage) >= rank || target === "merge" && !!ap && ap.state === "done" && ap.step === "merge") && rank > 0) {
		if (target === "pr" || target === "merge") {
			const n = prNumber(row);
			const pr = n ? "PR #" + n : "PR";
			if (target === "merge" && ap?.state === "done" && ap.step === "merge") return line("merged", n ? " · " + pr : "", "rep-done", "shipped", "Merged.");
			const ck = checksText(row);
			return {
				...line(pr + " open", ck.text ? " · " + ck.text : "", "rep-done", "shipped", "Its PR is open."),
				restCls: ck.bad ? "bad" : ""
			};
		}
		return line(target === "push" ? "pushed" : "committed", "", "rep-done", "shipped", "Done: its route reached " + target + ".");
	}
	if ((tstate === "shipping" || tstate === "integrating" || !!ap && ap.state === "running" && act !== "working" && !!ap.step && ap.step !== "agent") && rank > 0) {
		const s = stageRank(stage);
		const note = String(ap?.note || "");
		const verb = ap?.step === "check" || /\bcheck/i.test(note) ? "running checks" : tstate === "integrating" ? "merging back" : s === 0 ? "committing" : s === 1 ? "pushing" : s === 2 ? "opening PR" : "merging";
		return line("⇡ " + verb, "", "rep-ship", "shipping", note ? "MindFlock: " + note : "MindFlock is " + verb + ".");
	}
	if (tstate === "needs_you" && reason === "approve" || !tstate && awaitingApproval(row)) return line(head, " · ready — approve in the bell", "rep-ask", "approve", "It stopped where you asked: the bell shows the commit message and PR title before anything is pushed.");
	let rest;
	let state = "idle";
	if (act === "working") {
		const t = Number(row.activity_since) || 0;
		rest = t > 0 ? " · working " + since$1(t, now) : " · working";
		state = "working";
	} else if (act === "limit") {
		rest = " · usage limit — waiting";
		state = "limit";
	} else if (act === "offline") rest = row.sleeping ? " · sleeping" : " · offline";
	else rest = " · idle";
	return line(head, rest, "rep-lane", state);
}
//#endregion
//#region src/components/dialogs/verifySession.ts
var VERIFY_SESSION_PREFIX = "verify-";
var VERIFY_HIDDEN_BY = "verify";
function isVerifySession(session) {
	if (typeof session !== "string") {
		const by = session?.hidden_by;
		if (by !== void 0 && by !== null) return by === VERIFY_HIDDEN_BY;
	}
	return ((typeof session === "string" ? session : session?.title) || "").startsWith(VERIFY_SESSION_PREFIX);
}
//#endregion
//#region src/components/sidebar/ordering.ts
var VERIFY_REASONS = /* @__PURE__ */ new Set([
	"verify_confirm",
	"verify_failed",
	"verify_blocked"
]);
function orderedKeys(keys, order) {
	const present = new Set(keys);
	const out = [];
	const seen = /* @__PURE__ */ new Set();
	for (const k of order) if (present.has(k) && !seen.has(k)) {
		out.push(k);
		seen.add(k);
	}
	for (const k of keys) if (!seen.has(k)) {
		out.push(k);
		seen.add(k);
	}
	return out;
}
function orderedInstances(instances, order) {
	if (!instances.length) return {
		rows: [],
		nextOrder: order
	};
	const byTitle = new Map(instances.map((i) => [i.title, i]));
	const rows = orderedKeys([...byTitle.keys()], order).map((t) => byTitle.get(t));
	return {
		rows,
		nextOrder: rows.map((i) => i.title)
	};
}
function movedRailOrder(opts) {
	const { saved, live, drag, target, before, stale } = opts;
	if (!drag || drag === target) return saved;
	const seen = new Set(saved);
	const order = saved.concat(live.filter((k) => !seen.has(k))).filter((k) => k !== drag && !(stale && stale(k)));
	let to = order.indexOf(target);
	if (to < 0) to = order.length;
	else if (!before) to += 1;
	order.splice(to, 0, drag);
	const savedSet = new Set(saved);
	while (order.length) {
		const last = order[order.length - 1];
		if (last !== drag && last.startsWith("\0") && !savedSet.has(last)) order.pop();
		else break;
	}
	return order;
}
function orderWithAfter(order, title, after) {
	if (!title || !after || title === after) return order;
	const next = order.filter((t) => t !== title);
	const at = next.indexOf(after);
	if (at < 0) return order;
	next.splice(at + 1, 0, title);
	return next;
}
function keepFamiliesTogether(keys, parentOf) {
	const present = new Set(keys);
	const up = (k) => {
		const p = parentOf(k) || "";
		return p && p !== k && present.has(p) ? p : "";
	};
	const kids = /* @__PURE__ */ new Map();
	const roots = [];
	for (const k of keys) {
		const p = up(k);
		let q = p;
		for (let hops = 0; q && q !== k && hops <= keys.length; hops++) q = up(q);
		if (!p || q === k) roots.push(k);
		else kids.set(p, [...kids.get(p) || [], k]);
	}
	if (!kids.size) return keys;
	const out = [];
	const done = /* @__PURE__ */ new Set();
	const emit = (k) => {
		if (done.has(k)) return;
		done.add(k);
		out.push(k);
		for (const c of kids.get(k) || []) emit(c);
	};
	roots.forEach(emit);
	for (const k of keys) emit(k);
	return out.every((k, i) => k === keys[i]) ? keys : out;
}
var NEST_MAX = 3;
function railNesting(rows) {
	const out = rows.map(() => ({
		depth: 0,
		more: false,
		guides: [],
		stem: false
	}));
	let chain = [];
	rows.forEach((r, i) => {
		const p = r.parent || "";
		const at = p ? chain.findIndex((j) => rows[j].key === p) : -1;
		if (at >= 0 && at + 1 <= NEST_MAX) {
			chain = chain.slice(0, at + 1);
			out[i].depth = at + 1;
			chain.push(i);
		} else chain = [i];
	});
	for (let i = 0; i < rows.length; i++) {
		const d = out[i].depth;
		if (i + 1 < rows.length && out[i + 1].depth === d + 1) out[i].stem = true;
		if (!d) continue;
		for (let j = i + 1; j < rows.length && out[j].depth >= d; j++) if (out[j].depth === d) {
			out[i].more = rows[j].parent === rows[i].parent;
			break;
		}
	}
	const open = [];
	for (let i = 0; i < rows.length; i++) {
		const d = out[i].depth;
		open.length = Math.max(d, 0);
		out[i].guides = [];
		for (let k = 1; k < d; k++) out[i].guides[k] = !!open[k];
		if (d) open[d] = out[i].more;
	}
	return out;
}
function sameNest(a, b) {
	if (a.depth !== b.depth || a.more !== b.more || a.stem !== b.stem) return false;
	for (let k = 1; k < a.depth; k++) if (!!a.guides[k] !== !!b.guides[k]) return false;
	return true;
}
function deviceLineage(rows) {
	return rows.map((r) => r.device && r.parent && !r.parent.includes("::") ? {
		...r,
		parent: r.device + "::" + r.parent
	} : r);
}
function placeNewWorkers(saved, live) {
	const parentOf = new Map(live.map((r) => [r.title, r.parent || ""]));
	const seen = new Set(saved);
	const depthOf = (t) => {
		let d = 0;
		for (let p = parentOf.get(t); p && d <= live.length; p = parentOf.get(p)) d++;
		return d;
	};
	const fresh = live.filter((r) => r.parent && r.parent !== r.title && parentOf.has(r.parent) && !seen.has(r.title)).map((r) => r.title).sort((a, b) => depthOf(a) - depthOf(b));
	if (!fresh.length) return saved;
	const isUnder = (t, anc) => {
		let hops = 0;
		for (let p = parentOf.get(t); p && hops <= live.length; p = parentOf.get(p), hops++) if (p === anc) return true;
		return false;
	};
	let order = saved.concat(live.map((r) => r.title).filter((t) => !seen.has(t)));
	const pending = new Set(fresh);
	for (const t of fresh) {
		pending.delete(t);
		const p = parentOf.get(t);
		const rest = order.filter((x) => x !== t);
		let at = rest.indexOf(p);
		if (at < 0) continue;
		while (at + 1 < rest.length && !pending.has(rest[at + 1]) && isUnder(rest[at + 1], p)) at++;
		order = orderWithAfter(order, t, rest[at]);
	}
	return order;
}
function placeNewRunMembers(saved, live) {
	const seen = new Set(saved);
	const fresh = live.filter((r) => r.run?.id && !seen.has(r.title));
	if (!fresh.length) return saved;
	const runOf = new Map(live.map((r) => [r.title, r.run?.id || ""]));
	let order = saved.concat(live.map((r) => r.title).filter((t) => !seen.has(t)));
	const placed = /* @__PURE__ */ new Set();
	for (const r of fresh) {
		const rest = order.filter((t) => t !== r.title);
		let at = -1;
		rest.forEach((t, i) => {
			if (runOf.get(t) === r.run.id && (seen.has(t) || placed.has(t))) at = i;
		});
		placed.add(r.title);
		if (at >= 0) order = orderWithAfter(order, r.title, rest[at]);
	}
	return order;
}
function askedQuestion(inst) {
	const a = inst.asking;
	if (!a || a.kind !== "question" || effectiveActivity(inst) === "clarify") return void 0;
	return String(a.text || "");
}
function verifySnippet(inst) {
	const v = verifyOf(inst);
	if (!v) return void 0;
	if (v.state === "needs_you") return (v.human_steps || []).map((s) => s.text).join(" · ") || void 0;
	if (v.state === "failed") return (v.failed_steps || []).map((s) => s.text).join(" · ") || v.detail || void 0;
	if (v.state === "blocked") return v.detail || void 0;
}
function attentionItems(instances) {
	const items = [];
	for (const inst of instances || []) {
		if (inst.workspace_missing || inst.status === "paused") continue;
		const ss = deriveSessionState(inst);
		if (isVerifySession(inst) && !VERIFY_REASONS.has(String(ss.reason || ""))) continue;
		if (ss.inBell) {
			const step = ss.reason === "precommit_failed" ? (inst.failed_step || "").trim() : "";
			items.push({
				p: attentionPriority(ss),
				title: inst.title,
				reason: attentionReason(ss) + (step ? " at " + step : ""),
				snippet: ss.reason === "question" ? askedQuestion(inst) ?? (inst.last_turn || "") : verifySnippet(inst),
				question: ss.reason === "question" ? askedQuestion(inst) : void 0
			});
		} else if (ss.state === "idle" && inst.stage === "pushed") {
			if (laneOf(inst)?.target !== "push" && !inst.pr_merged) items.push({
				p: 3,
				title: inst.title,
				reason: "pushed — ready for PR"
			});
		}
	}
	return items.sort((a, b) => a.p - b.p || a.title.localeCompare(b.title));
}
//#endregion
//#region src/components/grid/layout.ts
var MAX_VISIBLE = 9;
var DROP_PH = "\0drop";
function viewCap(viewMode) {
	return viewMode === "auto" ? Infinity : parseInt(viewMode, 10);
}
function offGrid(opts) {
	const out = opts.poppedOut;
	return (t) => opts.hidden.has(t) || !!out && out.has(t);
}
function capTitles(all, cap, mru) {
	if (all.length <= cap) return all;
	const byMru = mru.filter((t) => all.includes(t));
	const rest = all.filter((t) => !byMru.includes(t));
	const chosen = new Set(byMru.concat(rest).slice(0, cap));
	return all.filter((t) => chosen.has(t));
}
function computeVisible(instances, opts) {
	const { rows } = orderedInstances(instances, opts.order);
	const off = offGrid(opts);
	const shown = rows.filter((i) => !off(i.title));
	const cap = Math.min(viewCap(opts.viewMode), MAX_VISIBLE);
	const chosen = new Set(capTitles(shown.map((i) => i.title), cap, opts.mru));
	return shown.filter((i) => chosen.has(i.title));
}
function computeVisibleSlots(instances, specialKeys, opts) {
	return capTitles(orderedKeys(instances.map((i) => i.title).concat(specialKeys), opts.order).filter((t) => !offGrid(opts)(t)), Math.min(viewCap(opts.viewMode), MAX_VISIBLE), opts.mru);
}
function balancedRows(titles) {
	const n = titles.length;
	if (!n) return [];
	const perRow = Math.ceil(n / Math.max(1, Math.round(Math.sqrt(n))));
	const rows = [];
	for (let i = 0; i < n; i += perRow) rows.push(titles.slice(i, i + perRow));
	return rows;
}
function insertIntoGrid(rows, title) {
	const n = rows.flat().length + 1;
	const perRow = Math.ceil(n / Math.max(1, Math.round(Math.sqrt(n))));
	const last = rows[rows.length - 1];
	if (last && last.length < perRow) last.push(title);
	else rows.push([title]);
	return rows;
}
function reconcileGridRows(prev, visibleTitles) {
	const vis = new Set(visibleTitles);
	const kept = new Set(prev.flat().filter((t) => vis.has(t)));
	const incoming = visibleTitles.filter((t) => !kept.has(t));
	let rows = prev.map((r) => r.map((t) => vis.has(t) ? t : incoming.shift() || null).filter(Boolean)).filter((r) => r.length);
	if (!rows.length) return balancedRows(visibleTitles);
	for (const t of incoming) rows = insertIntoGrid(rows, t);
	return rows;
}
function withParked(slotTitles, prevRows, poppedOut, live, hidden) {
	if (!poppedOut.size) return slotTitles;
	const have = new Set(slotTitles);
	const parked = prevRows.flat().filter((t) => poppedOut.has(t) && live.has(t) && !hidden.has(t) && !have.has(t));
	return parked.length ? slotTitles.concat(parked) : slotTitles;
}
function withoutParked(rows, poppedOut) {
	if (!poppedOut.size || !rows.some((r) => r.some((t) => poppedOut.has(t)))) return rows;
	return rows.map((r) => r.filter((t) => !poppedOut.has(t))).filter((r) => r.length);
}
function insertBeside(prev, removeTitle, token, targetTitle, side) {
	const rows = prev.map((r) => r.filter((t) => t !== removeTitle)).filter((r) => r.length);
	let ri = -1, ci = -1;
	rows.forEach((r, i) => {
		const j = r.indexOf(targetTitle);
		if (j >= 0) {
			ri = i;
			ci = j;
		}
	});
	if (ri < 0) rows.push([token]);
	else if (side === "left") rows[ri].splice(ci, 0, token);
	else if (side === "right") rows[ri].splice(ci + 1, 0, token);
	else if (side === "top") rows.splice(ri, 0, [token]);
	else rows.splice(ri + 1, 0, [token]);
	return rows;
}
function placeInGrid(prev, dragTitle, targetTitle, side) {
	if (!dragTitle || dragTitle === targetTitle) return prev;
	return insertBeside(prev, dragTitle, dragTitle, targetTitle, side);
}
function previewRowsFor(prev, dragTitle, targetTitle, side) {
	return insertBeside(prev, dragTitle, DROP_PH, targetTitle, side);
}
function dropSideFor(rect, clientX, clientY) {
	const dx = (clientX - rect.left) / rect.width - .5;
	const dy = (clientY - rect.top) / rect.height - .5;
	if (Math.abs(dx) >= Math.abs(dy)) return dx < 0 ? "left" : "right";
	return dy < 0 ? "top" : "bottom";
}
//#endregion
//#region src/lib/decisionsPick.ts
var DECISIONS_PICK_HELP = "Click a session on the left to see what it needs; click it again, or one that needs nothing, to go to it. Needs you brings you back here.";
var LOOK = [
	"waiting",
	"couldnt",
	"leftovers"
];
function decisionsPick(title, s) {
	if (!title) return {
		kind: "open",
		why: "nothing"
	};
	if (s.front && s.front === title) return {
		kind: "open",
		why: "front"
	};
	const on = (tab) => tab === "waiting" ? s.waiting.includes(title) || s.elsewhere.includes(title) : (tab === "couldnt" ? s.couldnt : s.leftovers).includes(title);
	const order = LOOK.includes(s.tab) ? [s.tab, ...LOOK.filter((t) => t !== s.tab)] : LOOK;
	for (const tab of order) {
		if (!on(tab)) continue;
		return {
			kind: "show",
			tab,
			target: title,
			unscope: tab === "waiting" && !s.waiting.includes(title)
		};
	}
	return {
		kind: "open",
		why: "nothing"
	};
}
function doorStart(door, hasWaiting) {
	if (door.tab) return {
		tab: door.tab,
		target: ""
	};
	if (door.target && hasWaiting(door.target)) return {
		tab: "waiting",
		target: door.target
	};
	if (door.back) return {
		tab: door.back.tab,
		target: door.back.target
	};
	return {
		tab: "waiting",
		target: door.target
	};
}
var picker = null;
function setDecisionsPicker(fn) {
	picker = fn;
}
function pickInDecisions(title) {
	return picker ? picker(title) : "open";
}
//#endregion
//#region src/lib/stageWatch.ts
var inflight$1 = /* @__PURE__ */ new Map();
function freshStage(title) {
	if (!title) return Promise.resolve(null);
	const live = inflight$1.get(title);
	if (live) return live;
	const p = instApi(title, "/stage").then((row) => {
		if (row && row.title) patchInstance(title, row);
		return row ?? null;
	}).catch(() => null).finally(() => {
		inflight$1.delete(title);
	});
	inflight$1.set(title, p);
	return p;
}
//#endregion
//#region src/lib/hubRef.ts
var HUB_MIME = "application/x-mf-hub-ref";
var REF_RE = /(?<![A-Za-z0-9_./:@-])(?:file|hub)(?:@[A-Za-z0-9][A-Za-z0-9-]{0,62})?:([A-Za-z0-9]{4,8})(?![A-Za-z0-9_])/i;
function setDragItems(dt, items) {
	const list = items.map((i) => ({
		id: i.id,
		ref: i.ref,
		name: i.name
	}));
	if (!list.length) return;
	dt.setData(HUB_MIME, JSON.stringify({
		...list[0],
		items: list
	}));
	dt.setData("text/plain", list.map((i) => i.ref).join(" "));
	dt.effectAllowed = "copy";
}
function dragItems(dt) {
	if (!dt) return [];
	try {
		const v = JSON.parse(dt.getData(HUB_MIME));
		return (Array.isArray(v?.items) && v.items.length ? v.items : v?.ref ? [v] : []).filter((i) => typeof i?.ref === "string" && REF_RE.test(i.ref));
	} catch {
		return [];
	}
}
async function expandRefs(text) {
	if (!REF_RE.test(text)) return {
		text,
		note: ""
	};
	try {
		const r = await api("/api/hub/expand", { json: { text } });
		return {
			text: r.text,
			note: r.note || ""
		};
	} catch {
		return {
			text,
			note: ""
		};
	}
}
async function typeIntoAgent(session, text) {
	try {
		return {
			ok: true,
			note: (await instApi(session, "/send", { json: {
				text,
				submit: false,
				dialog_safe: true
			} }))?.hub_note || ""
		};
	} catch (err) {
		const e = err;
		if (e?.status === 409 && e.body?.in_dialog) return {
			ok: false,
			note: "The agent is asking something on screen — answer it first; nothing was typed"
		};
		return {
			ok: false,
			note: "Couldn't type it into the agent: " + (e?.message || "error")
		};
	}
}
//#endregion
//#region src/lib/clipboard.ts
function copyText(text) {
	if (!text) return Promise.resolve(false);
	if (window.mfclip?.writeText) try {
		window.mfclip.writeText(text);
		return Promise.resolve(true);
	} catch {}
	if (navigator.clipboard?.writeText) return navigator.clipboard.writeText(text).then(() => true, () => fallbackCopy(text));
	return Promise.resolve(fallbackCopy(text));
}
var clipBridgeBroken = false;
function readClipboardText() {
	if (window.mfclip?.readText) try {
		const v = window.mfclip.readText();
		clipBridgeBroken = false;
		return Promise.resolve(v);
	} catch {
		clipBridgeBroken = true;
	}
	if (navigator.clipboard?.readText) return navigator.clipboard.readText().catch(() => "");
	return Promise.resolve("");
}
function readClipboardImage() {
	if (window.mfclip?.readImagePNG) try {
		const b64 = window.mfclip.readImagePNG();
		if (!b64) return Promise.resolve(null);
		const bin = atob(b64);
		const buf = new Uint8Array(bin.length);
		for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
		return Promise.resolve(new Blob([buf], { type: "image/png" }));
	} catch {
		clipBridgeBroken = true;
		return Promise.resolve(null);
	}
	if (navigator.clipboard?.read) return navigator.clipboard.read().then((items) => {
		for (const it of items) {
			const t = (it.types || []).find((x) => x.startsWith("image/"));
			if (t) return it.getType(t);
		}
		return null;
	}, () => null);
	return Promise.resolve(null);
}
async function pasteClipboard(term, session, canSend) {
	if (canSend && !canSend()) return;
	const text = await readClipboardText();
	if (text) {
		term.paste(text);
		toast("Pasted " + text.length + " chars");
		return;
	}
	const img = await readClipboardImage();
	if (!img) {
		toast(clipBridgeBroken ? "Clipboard is unavailable in this desktop-app build — update/rebuild the app to fix paste (Ctrl+Shift+V may still work)" : "Clipboard is empty", clipBridgeBroken ? { duration: 6e3 } : void 0);
		return;
	}
	try {
		const r = await api("/api/paste-image" + (session ? "?session=" + encodeURIComponent(session) : ""), {
			method: "POST",
			headers: { "Content-Type": img.type || "image/png" },
			body: img
		});
		term.paste(r.path);
		toast("Pasted image → " + r.path);
	} catch (err) {
		toast("Image paste failed: " + (err?.message || "error"));
	}
}
async function uploadFileToWorkspace(blob, session, name) {
	let q = session ? "?session=" + encodeURIComponent(session) : "";
	if (name) q += (q ? "&" : "?") + "name=" + encodeURIComponent(name);
	return (await api("/api/paste-image" + q, {
		method: "POST",
		headers: { "Content-Type": blob.type || "application/octet-stream" },
		body: blob
	})).path;
}
async function uploadFilesAsPathText(files, session) {
	const list = Array.from(files || []);
	if (!list.length) return "";
	toast("Uploading " + (list.length === 1 ? list[0].name || "file" : list.length + " files") + "…");
	const paths = [];
	for (const f of list) try {
		paths.push(await uploadFileToWorkspace(f, session, f.name));
	} catch (err) {
		toast("Upload failed: " + (f.name || "file") + " — " + (err?.message || "error"));
	}
	if (!paths.length) return "";
	toast(paths.length === 1 ? "File → " + paths[0] : paths.length + " files → workspace");
	return paths.map((p) => /\s/.test(p) ? "\"" + p + "\"" : p).join(" ");
}
async function pasteFilesAsPaths(files, term, session, canSend) {
	if (canSend && !canSend()) return;
	const text = await uploadFilesAsPathText(files, session);
	if (text) term.paste(text + " ");
}
var dtHasFiles = (dt) => !!dt && Array.from(dt.types || []).indexOf("Files") !== -1;
function attachFileDrop(host, term, session, canSend) {
	const onPaste = (ev) => {
		const cd = ev.clipboardData;
		if (!cd) return;
		ev.preventDefault();
		ev.stopPropagation();
		const files = Array.from(cd.files || []);
		const text = cd.getData("text/plain");
		const onlyImages = files.length > 0 && files.every((f) => (f.type || "").startsWith("image/"));
		if (files.length && !(text && onlyImages)) pasteFilesAsPaths(files, term, session, canSend);
		else if (text) {
			if (canSend && !canSend()) return;
			if (REF_RE.test(text)) {
				if (session) typeIntoAgent(session, text).then((r) => {
					toast(r.ok ? r.note || "Pasted with the shared file's path" : r.note);
				});
				else expandRefs(text).then((r) => {
					term.paste(r.text);
					toast(r.note || "Pasted " + text.length + " chars");
				});
				return;
			}
			term.paste(text);
			toast("Pasted " + text.length + " chars");
		} else pasteClipboard(term, session, canSend);
	};
	const isHub = (ev) => Array.from(ev.dataTransfer?.types || []).includes(HUB_MIME);
	const onDragOver = (ev) => {
		if (isHub(ev)) {
			ev.preventDefault();
			ev.stopPropagation();
			ev.dataTransfer.dropEffect = "copy";
			host.classList.add("file-drop");
			return;
		}
		if (!dtHasFiles(ev.dataTransfer)) return;
		ev.preventDefault();
		ev.stopPropagation();
		ev.dataTransfer.dropEffect = "copy";
		host.classList.add("file-drop");
	};
	const onDragLeave = (ev) => {
		if (!host.contains(ev.relatedTarget)) host.classList.remove("file-drop");
	};
	const onDrop = (ev) => {
		if (isHub(ev)) {
			ev.preventDefault();
			ev.stopPropagation();
			host.classList.remove("file-drop");
			if (canSend && !canSend()) return;
			const ref = ev.dataTransfer.getData("text/plain");
			if (session) typeIntoAgent(session, ref + " ").then((r) => {
				toast(r.ok ? r.note || ref + (ref.includes(" ") ? " are" : " is") + " in the prompt — add your words and press Enter" : r.note);
			});
			else expandRefs(ref).then((r) => {
				term.paste(r.text + " ");
				toast(r.note || "Put " + ref + " in the prompt — add your words and press Enter");
			});
			return;
		}
		if (!dtHasFiles(ev.dataTransfer)) return;
		ev.preventDefault();
		ev.stopPropagation();
		host.classList.remove("file-drop");
		pasteFilesAsPaths(ev.dataTransfer.files, term, session, canSend);
	};
	host.addEventListener("paste", onPaste, true);
	host.addEventListener("dragover", onDragOver);
	host.addEventListener("dragleave", onDragLeave);
	host.addEventListener("drop", onDrop);
	return () => {
		host.removeEventListener("paste", onPaste, true);
		host.removeEventListener("dragover", onDragOver);
		host.removeEventListener("dragleave", onDragLeave);
		host.removeEventListener("drop", onDrop);
		host.classList.remove("file-drop");
	};
}
function installGlobalDropGuards() {
	window.addEventListener("dragover", (ev) => {
		if (dtHasFiles(ev.dataTransfer)) ev.preventDefault();
	});
	window.addEventListener("drop", (ev) => {
		if (dtHasFiles(ev.dataTransfer)) ev.preventDefault();
	});
}
function fallbackCopy(text) {
	try {
		const ta = document.createElement("textarea");
		ta.value = text;
		ta.style.position = "fixed";
		ta.style.top = "-1000px";
		ta.style.opacity = "0";
		document.body.appendChild(ta);
		ta.focus();
		ta.select();
		const ok = document.execCommand("copy");
		document.body.removeChild(ta);
		return ok;
	} catch {
		return false;
	}
}
var GLYPHS = new Map(Array.from("<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"0\" height=\"0\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"1.6\" stroke-linecap=\"round\" stroke-linejoin=\"round\" aria-hidden=\"true\">\n<!-- MindFlock 1.0 icon set. Original, drawn for MindFlock, Apache-2.0 (ICONS.md has one row per glyph).\n     One style: a 24-unit grid, 1.6 stroke at every size, round caps and joins, currentColor;\n     no fills except small dots, the paused bars and the bird. icons/Icon.tsx draws them. -->\n<!-- Views -->\n<symbol id=\"v-terminals\" viewBox=\"0 0 24 24\"><rect x=\"3.5\" y=\"3.5\" width=\"7\" height=\"7\" rx=\"1.5\"/><rect x=\"13.5\" y=\"3.5\" width=\"7\" height=\"7\" rx=\"1.5\"/><rect x=\"3.5\" y=\"13.5\" width=\"7\" height=\"7\" rx=\"1.5\"/><rect x=\"13.5\" y=\"13.5\" width=\"7\" height=\"7\" rx=\"1.5\"/></symbol>\n<symbol id=\"route\" viewBox=\"0 0 24 24\"><circle cx=\"4.5\" cy=\"12\" r=\"2\"/><circle cx=\"12\" cy=\"12\" r=\"2\"/><circle cx=\"19.5\" cy=\"12\" r=\"2\"/><path d=\"M6.5 12h3.5M14 12h3.5\"/></symbol>\n<symbol id=\"sidebar\" viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"4.5\" width=\"18\" height=\"15\" rx=\"2.5\"/><path d=\"M9.5 4.5v15\"/></symbol>\n<symbol id=\"popout\" viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"4.5\" width=\"18\" height=\"15\" rx=\"2.5\"/><path d=\"M3 8.5h18M10 16.5l5-5M11.5 11.5H15V15\"/></symbol>\n<symbol id=\"bird\" viewBox=\"0 0 24 24\"><path fill=\"currentColor\" stroke=\"none\" d=\"M12 5.2c.9 0 1.6.7 1.6 1.6v.9c2.3-1.5 5.1-2.2 8.6-2-2.7 1.4-5 3.2-6.8 5.4l-1.5 1.8.8 5.9-2.7-2.9-2.7 2.9.8-5.9-1.5-1.8C6.8 8.9 4.5 7.1 1.8 5.7c3.5-.2 6.3.5 8.6 2v-.9c0-.9.7-1.6 1.6-1.6z\"/></symbol>\n<!-- States: shape and colour; the word goes in the tooltip and aria -->\n<symbol id=\"st-working\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"3\" fill=\"currentColor\" stroke=\"none\"/><circle class=\"i-turn\" cx=\"12\" cy=\"12\" r=\"8\" stroke-dasharray=\"2.6 3.68\"/></symbol>\n<symbol id=\"st-asks\" viewBox=\"0 0 24 24\"><path d=\"M6.5 4.5h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H11l-4.5 3.5v-3.5a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z\"/><path d=\"M12 7.6v3.6\"/><circle cx=\"12\" cy=\"13.8\" r=\"1\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"st-review\" viewBox=\"0 0 24 24\"><path d=\"M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12z\"/><circle cx=\"12\" cy=\"12\" r=\"2.6\"/></symbol>\n<symbol id=\"st-paused\" viewBox=\"0 0 24 24\"><rect x=\"7\" y=\"6\" width=\"3.6\" height=\"12\" rx=\"1.2\" fill=\"currentColor\" stroke=\"none\"/><rect x=\"13.4\" y=\"6\" width=\"3.6\" height=\"12\" rx=\"1.2\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"st-failed\" viewBox=\"0 0 24 24\"><path d=\"M12 3.8l8.8 15.4H3.2z\"/><path d=\"M12 9.6v4\"/><circle cx=\"12\" cy=\"16.4\" r=\"1\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"st-offline\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8\" stroke-dasharray=\"4.6 3.78\"/><path d=\"M6.6 17.4L17.4 6.6\"/></symbol>\n<symbol id=\"st-waiting\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M12 7.5V12l3 2\"/></symbol>\n<symbol id=\"st-idle\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"7.5\"/></symbol>\n<symbol id=\"st-landed\" viewBox=\"0 0 24 24\"><path d=\"M6.5 11l3.5 3.5L17.5 7M4 19h16\"/></symbol>\n<!-- Git and shipping -->\n<symbol id=\"branch\" viewBox=\"0 0 24 24\"><circle cx=\"6.5\" cy=\"5.5\" r=\"2\"/><circle cx=\"6.5\" cy=\"18.5\" r=\"2\"/><circle cx=\"17.5\" cy=\"7.5\" r=\"2\"/><path d=\"M6.5 7.5v9M17.5 9.5c0 4-5 3.5-9.6 7.6\"/></symbol>\n<symbol id=\"commit\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"3.5\"/><path d=\"M3 12h5.5M15.5 12H21\"/></symbol>\n<symbol id=\"push\" viewBox=\"0 0 24 24\"><path d=\"M12 15V4.5M7.5 9L12 4.5 16.5 9M5 19.5h14\"/></symbol>\n<symbol id=\"pr\" viewBox=\"0 0 24 24\"><circle cx=\"6.5\" cy=\"5.5\" r=\"2\"/><circle cx=\"6.5\" cy=\"18.5\" r=\"2\"/><circle cx=\"17.5\" cy=\"18.5\" r=\"2\"/><path d=\"M6.5 7.5v9M17.5 16.5v-7A2.5 2.5 0 0 0 15 7h-4M12.5 4.5L10 7l2.5 2.5\"/></symbol>\n<symbol id=\"merge\" viewBox=\"0 0 24 24\"><circle cx=\"6.5\" cy=\"5.5\" r=\"2\"/><circle cx=\"6.5\" cy=\"18.5\" r=\"2\"/><circle cx=\"17.5\" cy=\"13\" r=\"2\"/><path d=\"M6.5 7.5v9M6.5 8c0 3.5 4 5 9 5\"/></symbol>\n<symbol id=\"ci\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M8.3 12.3l2.5 2.5 4.9-5.3\"/></symbol>\n<symbol id=\"diff\" viewBox=\"0 0 24 24\"><rect x=\"4.5\" y=\"3.5\" width=\"15\" height=\"17\" rx=\"2.5\"/><path d=\"M12 7v6M9 10h6M9 16.5h6\"/></symbol>\n<!-- Places -->\n<symbol id=\"plus\" viewBox=\"0 0 24 24\"><path d=\"M12 5v14M5 12h14\"/></symbol>\n<symbol id=\"incoming\" viewBox=\"0 0 24 24\"><path d=\"M3.5 13.5l2.5-8h12l2.5 8v5a1.5 1.5 0 0 1-1.5 1.5H5a1.5 1.5 0 0 1-1.5-1.5z\"/><path d=\"M3.5 13.5H9l1 2h4l1-2h5.5\"/></symbol>\n<symbol id=\"send\" viewBox=\"0 0 24 24\"><path d=\"M4.5 11.8L19.5 4.5l-5.2 15-3.1-6.4zM11.2 13.1l8.3-8.6\"/></symbol>\n<symbol id=\"idea\" viewBox=\"0 0 24 24\"><path d=\"M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.4 1.1 2.2h5c0-.8.4-1.6 1.1-2.2A6 6 0 0 0 12 3z\"/></symbol>\n<symbol id=\"schedule\" viewBox=\"0 0 24 24\"><rect x=\"3.5\" y=\"5\" width=\"17\" height=\"15.5\" rx=\"2\"/><path d=\"M3.5 9.5h17M8 3v4M16 3v4M12 12.5v3l2 1.2\"/></symbol>\n<symbol id=\"shared\" viewBox=\"0 0 24 24\"><path d=\"M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z\"/><circle cx=\"9.5\" cy=\"13.5\" r=\"1.6\"/><circle cx=\"15\" cy=\"13.5\" r=\"1.6\"/><path d=\"M11.1 13.5h2.3\"/></symbol>\n<symbol id=\"gear\" viewBox=\"0 0 24 24\"><path d=\"M18.5 9.3l.3.9 2.3.2v3.2l-2.3.2-.3.9-.4.8 1.4 1.8-2.2 2.2-1.8-1.4-.8.4-.9.3-.2 2.3h-3.2l-.2-2.3-.9-.3-.8-.4-1.8 1.4-2.2-2.2 1.4-1.8-.4-.8-.3-.9-2.3-.2v-3.2l2.3-.2.3-.9.4-.8-1.4-1.8 2.2-2.2 1.8 1.4.8-.4.9-.3.2-2.3h3.2l.2 2.3.9.3.8.4 1.8-1.4 2.2 2.2-1.4 1.8z\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/></symbol>\n<symbol id=\"help\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M9.6 9.5a2.5 2.5 0 1 1 3.4 2.3c-.6.3-1 .8-1 1.5v.6\"/><circle cx=\"12\" cy=\"17\" r=\"1\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"bell\" viewBox=\"0 0 24 24\"><path d=\"M18 9.5a6 6 0 0 0-12 0c0 6.5-2.5 8-2.5 8h17s-2.5-1.5-2.5-8M10 20.5a2.2 2.2 0 0 0 4 0\"/></symbol>\n<symbol id=\"mic\" viewBox=\"0 0 24 24\"><rect x=\"9\" y=\"3.5\" width=\"6\" height=\"11\" rx=\"3\"/><path d=\"M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3\"/></symbol>\n<symbol id=\"folder\" viewBox=\"0 0 24 24\"><path d=\"M3.5 7A1.5 1.5 0 0 1 5 5.5h4l2 2h8A1.5 1.5 0 0 1 20.5 9v8.5A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z\"/></symbol>\n<!-- Actions -->\n<symbol id=\"agent\" viewBox=\"0 0 24 24\"><path d=\"M12 4l2.1 5.9L20 12l-5.9 2.1L12 20l-2.1-5.9L4 12l5.9-2.1z\"/></symbol>\n<symbol id=\"terminal\" viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"4.5\" width=\"18\" height=\"15\" rx=\"2.5\"/><path d=\"M7 9.5l3 2.5-3 2.5M12.5 15H17\"/></symbol>\n<symbol id=\"search\" viewBox=\"0 0 24 24\"><circle cx=\"11\" cy=\"11\" r=\"6.5\"/><path d=\"M16 16l4.5 4.5\"/></symbol>\n<symbol id=\"restart\" viewBox=\"0 0 24 24\"><path d=\"M4.5 12a7.5 7.5 0 1 0 2.2-5.3M4.5 4v4.5H9\"/></symbol>\n<symbol id=\"play\" viewBox=\"0 0 24 24\"><path d=\"M8 5.5v13l10-6.5z\"/></symbol>\n<symbol id=\"pause\" viewBox=\"0 0 24 24\"><path d=\"M9 6v12M15 6v12\"/></symbol>\n<symbol id=\"stop\" viewBox=\"0 0 24 24\"><rect x=\"6\" y=\"6\" width=\"12\" height=\"12\" rx=\"2\"/></symbol>\n<symbol id=\"copy\" viewBox=\"0 0 24 24\"><rect x=\"8.5\" y=\"8.5\" width=\"12\" height=\"12\" rx=\"2\"/><path d=\"M15.5 8.5v-3a2 2 0 0 0-2-2h-8a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h3\"/></symbol>\n<symbol id=\"edit\" viewBox=\"0 0 24 24\"><path d=\"M14.5 5.5l4 4L8 20H4v-4zM12.5 7.5l4 4\"/></symbol>\n<symbol id=\"trash\" viewBox=\"0 0 24 24\"><path d=\"M4.5 6.5h15M9.5 6.5v-2h5v2M6.5 6.5l1 13h9l1-13M10.5 10.5v5.5M13.5 10.5v5.5\"/></symbol>\n<symbol id=\"more\" viewBox=\"0 0 24 24\"><circle cx=\"5\" cy=\"12\" r=\"1.5\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"12\" cy=\"12\" r=\"1.5\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"19\" cy=\"12\" r=\"1.5\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"x\" viewBox=\"0 0 24 24\"><path d=\"M6.5 6.5l11 11M17.5 6.5l-11 11\"/></symbol>\n<symbol id=\"chev-l\" viewBox=\"0 0 24 24\"><path d=\"M14.5 6l-6 6 6 6\"/></symbol>\n<symbol id=\"chev-r\" viewBox=\"0 0 24 24\"><path d=\"M9.5 6l6 6-6 6\"/></symbol>\n<symbol id=\"chev-u\" viewBox=\"0 0 24 24\"><path d=\"M6 14.5l6-6 6 6\"/></symbol>\n<symbol id=\"chev-d\" viewBox=\"0 0 24 24\"><path d=\"M6 9.5l6 6 6-6\"/></symbol>\n<symbol id=\"check\" viewBox=\"0 0 24 24\"><path d=\"M5 12.5l4.5 4.5L19 7.5\"/></symbol>\n<symbol id=\"external\" viewBox=\"0 0 24 24\"><path d=\"M14 4.5h5.5V10M19.5 4.5L11 13M17 14v4a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 18V8.5A1.5 1.5 0 0 1 6 7h4\"/></symbol>\n<symbol id=\"pin\" viewBox=\"0 0 24 24\"><path d=\"M9 3.5h6M10 3.5V9l-3.5 4h11L14 9V3.5M12 13v7.5\"/></symbol>\n<symbol id=\"star\" viewBox=\"0 0 24 24\"><path d=\"M12 3.8l2.5 5.2 5.6.7-4.1 3.9 1 5.6-5-2.7-5 2.7 1-5.6-4.1-3.9 5.6-.7z\"/></symbol>\n<symbol id=\"filter\" viewBox=\"0 0 24 24\"><path d=\"M4 5.5h16l-6.2 7.3v5.7l-3.6 2v-7.7z\"/></symbol>\n<symbol id=\"sort\" viewBox=\"0 0 24 24\"><path d=\"M8 4.5v15M4.5 16L8 19.5l3.5-3.5M16 19.5v-15M12.5 8L16 4.5 19.5 8\"/></symbol>\n<symbol id=\"keyboard\" viewBox=\"0 0 24 24\"><rect x=\"2.5\" y=\"6\" width=\"19\" height=\"12\" rx=\"2\"/><path d=\"M6.5 10h.01M10 10h.01M13.5 10h.01M17 10h.01M7.5 14h9\"/></symbol>\n<symbol id=\"undo\" viewBox=\"0 0 24 24\"><path d=\"M9 7l-4.5 4.5L9 16M4.5 11.5H15a4.5 4.5 0 0 1 0 9h-2\"/></symbol>\n<symbol id=\"grip\" viewBox=\"0 0 24 24\"><circle cx=\"9\" cy=\"7.5\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"15\" cy=\"7.5\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"9\" cy=\"12\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"15\" cy=\"12\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"9\" cy=\"16.5\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"15\" cy=\"16.5\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"dot\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"3.2\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<!-- Bar pills and popovers -->\n<symbol id=\"device\" viewBox=\"0 0 24 24\"><rect x=\"4.5\" y=\"5\" width=\"15\" height=\"10\" rx=\"1.5\"/><path d=\"M2.5 18.5h19\"/></symbol>\n<symbol id=\"phone\" viewBox=\"0 0 24 24\"><rect x=\"7\" y=\"2.5\" width=\"10\" height=\"19\" rx=\"2.5\"/><path d=\"M11 18.5h2\"/></symbol>\n<symbol id=\"queue\" viewBox=\"0 0 24 24\"><path d=\"M4 6.5h16M4 12h16M4 17.5h9M17 15.5l3 2-3 2\"/></symbol>\n<symbol id=\"port\" viewBox=\"0 0 24 24\"><rect x=\"5.5\" y=\"7.5\" width=\"13\" height=\"5.5\" rx=\"1.5\"/><path d=\"M8 3.5v4M16 3.5v4M8.5 13v1.5a3.5 3.5 0 0 0 7 0V13M12 18v3\"/></symbol>\n<symbol id=\"memory\" viewBox=\"0 0 24 24\"><path d=\"M4 16a8 8 0 0 1 16 0M12 16l3.5-4.5M3 19.5h18\"/><circle cx=\"12\" cy=\"16\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"cpu\" viewBox=\"0 0 24 24\"><path d=\"M2.5 12.5h4l2.5-6 4 12 2.8-8 1.7 2h4\"/></symbol>\n<symbol id=\"update\" viewBox=\"0 0 24 24\"><path d=\"M12 3.5v11M7.5 10l4.5 4.5 4.5-4.5M4.5 15.5v3a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-3\"/></symbol>\n<symbol id=\"account\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"8.5\" r=\"3.5\"/><path d=\"M5 20c.8-3.7 3.6-5.5 7-5.5s6.2 1.8 7 5.5\"/></symbol>\n<symbol id=\"flock\" viewBox=\"0 0 24 24\"><path d=\"M2.5 13.5c1.7-1 3.2-.6 4.4 1 1.2-1.6 2.7-2 4.4-1M12.5 6.5c1.5-.9 2.8-.5 3.8.9 1-1.4 2.3-1.8 3.8-.9M13.5 17c1.2-.7 2.3-.4 3.1.7.8-1.1 1.9-1.4 3.1-.7\"/></symbol>\n<symbol id=\"cloud\" viewBox=\"0 0 24 24\"><path d=\"M7 18.5a4 4 0 0 1-.6-7.95A5.5 5.5 0 0 1 17 9.2a4.65 4.65 0 0 1 .5 9.3z\"/></symbol>\n<symbol id=\"moon\" viewBox=\"0 0 24 24\"><path d=\"M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z\"/></symbol>\n<!-- Decisions: the No that returns work, and the kind glyphs -->\n<symbol id=\"send-back\" viewBox=\"0 0 24 24\"><path d=\"M10 6l-5.5 5.5L10 17M5 11.5h9a5.5 5.5 0 0 1 5.5 5.5v1\"/></symbol>\n<symbol id=\"k-permission\" viewBox=\"0 0 24 24\"><path d=\"M12 3l7 3v5.5c0 4.2-3 7.6-7 9.5-4-1.9-7-5.3-7-9.5V6z\"/><circle cx=\"12\" cy=\"10.5\" r=\"1.6\"/><path d=\"M12 12.1v3.4\"/></symbol>\n<symbol id=\"k-review\" viewBox=\"0 0 24 24\"><path d=\"M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12z\"/><circle cx=\"12\" cy=\"12\" r=\"2.6\"/></symbol>\n<symbol id=\"k-stop\" viewBox=\"0 0 24 24\"><path d=\"M8 13V6.5a1.3 1.3 0 0 1 2.6 0V12M10.6 11V5a1.3 1.3 0 0 1 2.6 0v6M13.2 11V6a1.3 1.3 0 0 1 2.6 0v6.5M15.8 9.5a1.3 1.3 0 0 1 2.6 0V14c0 4-2.7 6.5-6.2 6.5-2.6 0-4.3-1.3-5.6-3.4L4.5 14c-.7-1.1.6-2.4 1.7-1.6L8 14\"/></symbol>\n<symbol id=\"k-failed\" viewBox=\"0 0 24 24\"><path d=\"M8.3 3h7.4L21 8.3v7.4L15.7 21H8.3L3 15.7V8.3z\"/><path d=\"M12 7.5V13\"/><circle cx=\"12\" cy=\"16.2\" r=\"1\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"k-paused\" viewBox=\"0 0 24 24\"><rect x=\"7\" y=\"6\" width=\"3.6\" height=\"12\" rx=\"1.2\"/><rect x=\"13.4\" y=\"6\" width=\"3.6\" height=\"12\" rx=\"1.2\"/></symbol>\n<symbol id=\"k-plan\" viewBox=\"0 0 24 24\"><path d=\"M3.5 6.5L9 4l6 2.5L20.5 4v13.5L15 20l-6-2.5-5.5 2.5zM9 4v13.5M15 6.5V20\"/></symbol>\n<symbol id=\"k-question\" viewBox=\"0 0 24 24\"><path d=\"M4 5.5h16v10H10l-4.5 4v-4H4z\"/><path d=\"M10 9a2 2 0 1 1 3 1.7c-.7.4-1 .8-1 1.5\"/><circle cx=\"12\" cy=\"13.9\" r=\".9\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"k-followup\" viewBox=\"0 0 24 24\"><circle cx=\"10.5\" cy=\"10.5\" r=\"6.5\"/><path d=\"M15.2 15.2l5.3 5.3M8 9.3h5M8 11.8h3.5\"/></symbol>\n<symbol id=\"k-ship\" viewBox=\"0 0 24 24\"><circle cx=\"6.5\" cy=\"5.5\" r=\"2\"/><circle cx=\"6.5\" cy=\"18.5\" r=\"2\"/><circle cx=\"17.5\" cy=\"18.5\" r=\"2\"/><path d=\"M6.5 7.5v9M17.5 16.5v-7A2.5 2.5 0 0 0 15 7h-4M12.5 4.5L10 7l2.5 2.5\"/></symbol>\n<symbol id=\"k-account\" viewBox=\"0 0 24 24\"><circle cx=\"9\" cy=\"8.5\" r=\"3\"/><circle cx=\"16.5\" cy=\"9.5\" r=\"2.5\"/><path d=\"M3.5 19c.5-3.3 2.7-5 5.5-5s5 1.7 5.5 5M16 14c2.6 0 4.2 1.5 4.6 4.5\"/></symbol>\n<symbol id=\"k-move\" viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"5\" width=\"11\" height=\"8\" rx=\"1.5\"/><path d=\"M6 17h5M15 15h6M18.5 12.5L21 15l-2.5 2.5\"/></symbol>\n<!-- Route stops: the route editor's stop kinds, redrawn at 1.6 on this grid -->\n<symbol id=\"stop-agent\" viewBox=\"0 0 24 24\"><path d=\"M12 4l2.1 5.9L20 12l-5.9 2.1L12 20l-2.1-5.9L4 12l5.9-2.1z\"/></symbol>\n<symbol id=\"stop-task\" viewBox=\"0 0 24 24\"><rect x=\"5\" y=\"5\" width=\"14\" height=\"16\" rx=\"2\"/><path d=\"M9 5V3.5h6V5M8.5 10.5h7M8.5 14.5h5\"/></symbol>\n<symbol id=\"stop-session\" viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"4\" width=\"18\" height=\"16\" rx=\"2.5\"/><path d=\"M7 10l3 3-3 3M12 16h4\"/></symbol>\n<symbol id=\"stop-ship\" viewBox=\"0 0 24 24\"><path d=\"M12 16V4M7 9l5-5 5 5M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3\"/></symbol>\n<symbol id=\"stop-verify\" viewBox=\"0 0 24 24\"><rect x=\"3.5\" y=\"3.5\" width=\"17\" height=\"17\" rx=\"3\"/><path d=\"M8 12.5l3 3L16.5 9\"/></symbol>\n<symbol id=\"stop-wait\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M12 7.5V12l3 2\"/></symbol>\n<symbol id=\"stop-reviews\" viewBox=\"0 0 24 24\"><path d=\"M20 14a2 2 0 0 1-2 2H8l-4 4V6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2zM8 9h8M8 12.5h5\"/></symbol>\n<symbol id=\"stop-checks\" viewBox=\"0 0 24 24\"><path d=\"M12 3l7.5 3v5.5c0 4.4-3.2 8.2-7.5 9.5-4.3-1.3-7.5-5.1-7.5-9.5V6zM8.5 12l2.5 2.5 4.5-4.5\"/></symbol>\n<symbol id=\"stop-command\" viewBox=\"0 0 24 24\"><path d=\"M4 17l6-6-6-6M12 19h8\"/></symbol>\n<symbol id=\"stop-ticket\" viewBox=\"0 0 24 24\"><path d=\"M3 8a2 2 0 0 1 0 4 2 2 0 0 1 0 4v2h18v-2a2 2 0 0 1 0-4 2 2 0 0 1 0-4V6H3z\"/><path d=\"M14 6v12\" stroke-dasharray=\"2 2\"/></symbol>\n<symbol id=\"stop-notify\" viewBox=\"0 0 24 24\"><path d=\"M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0\"/></symbol>\n<symbol id=\"stop-add\" viewBox=\"0 0 24 24\"><path d=\"M12 5v14M5 12h14\"/></symbol>\n<symbol id=\"stop-flown\" viewBox=\"0 0 24 24\"><path d=\"M2.5 12.5l4 4L14 8M10 15.5l1 1L21.5 6\"/></symbol>\n<symbol id=\"stop-split\" viewBox=\"0 0 24 24\"><path d=\"M4 12h5M9 12c3 0 4-6 8-6h3M9 12c3 0 4 6 8 6h3\"/></symbol>\n<symbol id=\"stop-join\" viewBox=\"0 0 24 24\"><path d=\"M4 6h3c4 0 5 6 8 6M4 18h3c4 0 5-6 8-6M15 12h5\"/></symbol>\n<symbol id=\"stop-test\" viewBox=\"0 0 24 24\"><path d=\"M9.5 3h5M10 3v6.2L5 18.5A1.8 1.8 0 0 0 6.6 21h10.8a1.8 1.8 0 0 0 1.6-2.5L14 9.2V3M7.5 15.5h9\"/></symbol>\n<symbol id=\"stop-sync\" viewBox=\"0 0 24 24\"><path d=\"M4 6h4c3 0 4 6 8 6h4M4 18h4c3 0 4-6 8-6M17 9l3 3-3 3\"/></symbol>\n<symbol id=\"stop-checkpoint\" viewBox=\"0 0 24 24\"><path d=\"M6 21V3.5M6 4.5h11.5l-2.5 4 2.5 4H6\"/></symbol>\n<symbol id=\"stop-land\" viewBox=\"0 0 24 24\"><path d=\"M3.5 9.5l3-1 4 3.5 6.5-2.3a1.6 1.6 0 0 1 1.1 3L8 16.5l-3.5-1M4 20h16\"/></symbol>\n<symbol id=\"stop-budget\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M14.5 9.3c-.5-.9-1.4-1.3-2.5-1.3-1.6 0-2.6.8-2.6 1.9 0 2.6 5.3 1.3 5.3 4 0 1.2-1.1 2.1-2.7 2.1-1.3 0-2.3-.5-2.8-1.5M12 6v12\"/></symbol>\n<symbol id=\"stop-review\" viewBox=\"0 0 24 24\"><path d=\"M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12z\"/><circle cx=\"12\" cy=\"12\" r=\"2.8\"/></symbol>\n<symbol id=\"stop-judge\" viewBox=\"0 0 24 24\"><path d=\"M12 4v16M8 20h8M5 7h14M2.5 13L5 7l2.5 6a2.5 2.5 0 0 1-5 0zM16.5 13L19 7l2.5 6a2.5 2.5 0 0 1-5 0z\"/></symbol>\n<symbol id=\"stop-call\" viewBox=\"0 0 24 24\"><path d=\"M7 8V4.5M11 8V4.5M4.5 8h9v3a4.5 4.5 0 0 1-9 0zM9 15.5V20M15 12h5.5M18 9.5l2.5 2.5-2.5 2.5\"/></symbol>\n<symbol id=\"stop-listen\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"9.5\" r=\"1.6\"/><path d=\"M12 11v10M8.5 6a5 5 0 0 0 0 7M15.5 6a5 5 0 0 1 0 7M5.5 3.5a9 9 0 0 0 0 12M18.5 3.5a9 9 0 0 1 0 12\"/></symbol>\n<symbol id=\"stop-someone\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"8\" r=\"3.6\"/><path d=\"M4.5 20.5c.8-4 3.9-6 7.5-6s6.7 2 7.5 6\"/></symbol>\n<symbol id=\"stop-preview\" viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"4\" width=\"18\" height=\"12\" rx=\"2\"/><circle cx=\"12\" cy=\"10\" r=\"3.6\"/><path d=\"M9 20h6M12 16v4M8.4 10h7.2M12 6.4c1.6 1.8 1.6 5.4 0 7.2M12 6.4c-1.6 1.8-1.6 5.4 0 7.2\"/></symbol>\n<symbol id=\"stop-loop\" viewBox=\"0 0 24 24\"><path d=\"M19.5 12a7.5 7.5 0 1 1-2.2-5.3M18.5 3v4.2h-4.2\"/></symbol>\n<symbol id=\"stop-screenshot\" viewBox=\"0 0 24 24\"><path d=\"M4 8.5h3l1.6-2.5h6.8L17 8.5h3a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5H4A1.5 1.5 0 0 1 2.5 18v-8A1.5 1.5 0 0 1 4 8.5z\"/><circle cx=\"12\" cy=\"13.5\" r=\"3.2\"/></symbol>\n<symbol id=\"stop-you\" viewBox=\"0 0 24 24\"><path d=\"M8 13V6.5a1.3 1.3 0 0 1 2.6 0V12M10.6 11V5a1.3 1.3 0 0 1 2.6 0v6M13.2 11V6a1.3 1.3 0 0 1 2.6 0v6.5M15.8 9.5a1.3 1.3 0 0 1 2.6 0V14c0 4-2.7 6.5-6.2 6.5-2.6 0-4.3-1.3-5.6-3.4L4.5 14c-.7-1.1.6-2.4 1.7-1.6L8 14\"/></symbol>\n<symbol id=\"stop-other\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"6\"/></symbol>\n</svg>\n".matchAll(/<symbol id="([^"]+)" viewBox="0 0 24 24">([\s\S]*?)<\/symbol>/g), (m) => [m[1], m[2]]));
function glyphMarkup(name) {
	return GLYPHS.get(name) ?? "";
}
//#endregion
//#region src/lib/errorPop.ts
var MAX_CARDS = 3;
function host() {
	let el = document.getElementById("cs-errors");
	if (!el) {
		el = document.createElement("div");
		el.id = "cs-errors";
		document.body.appendChild(el);
	}
	return el;
}
function errorPop(title, detail, actions) {
	pop("error", title, detail, actions);
}
function confirmPop(title, detail, actions, cancel = "Cancel") {
	pop("confirm", title, detail, cancel ? [...actions, {
		label: cancel,
		run: () => {},
		cancel: true
	}] : actions);
}
function pop(kind, title, detail, actions) {
	const box = host();
	const key = title + "\0" + detail;
	for (const existing of Array.from(box.children)) if (existing.dataset.key === key) return;
	const card = document.createElement("div");
	card.className = kind === "confirm" ? "cs-error cs-confirm" : "cs-error";
	card.dataset.key = key;
	card.dataset.kind = kind;
	const head = document.createElement("div");
	head.className = "cs-error-head";
	head.textContent = title;
	const close = document.createElement("button");
	close.type = "button";
	close.className = "cs-error-x";
	close.setAttribute("aria-label", "Dismiss");
	close.title = "Dismiss";
	close.innerHTML = "<svg class=\"mf-icon\" data-icon=\"x\" width=\"14\" height=\"14\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"1.6\" stroke-linecap=\"round\" stroke-linejoin=\"round\" aria-hidden=\"true\" focusable=\"false\">" + glyphMarkup("x") + "</svg>";
	close.onclick = () => card.remove();
	head.appendChild(close);
	const body = document.createElement("div");
	body.className = "cs-error-body";
	body.textContent = detail;
	card.appendChild(head);
	card.appendChild(body);
	if (actions && actions.length) {
		const row = document.createElement("div");
		row.className = "cs-error-actions";
		for (const a of actions) {
			const b = document.createElement("button");
			b.type = "button";
			b.className = actClass(a);
			b.textContent = a.label;
			if (a.title) b.title = a.title;
			b.onclick = () => {
				card.remove();
				a.run();
			};
			row.appendChild(b);
		}
		card.appendChild(row);
	}
	card.addEventListener("keydown", (e) => {
		if (e.key !== "Escape") return;
		e.preventDefault();
		e.stopPropagation();
		card.remove();
		const no = (actions || []).find((a) => a.cancel);
		if (no) no.run();
	});
	box.appendChild(card);
	while (box.children.length > MAX_CARDS) box.removeChild(box.children[0]);
	if (kind === "confirm") {
		const buttons = Array.from(card.querySelectorAll(".cs-error-act"));
		const at = focusIndex(actions || []);
		if (at >= 0) buttons[at]?.focus();
	}
}
function actClass(a) {
	return "cs-error-act" + (a.primary ? " primary" : "") + (a.danger ? " danger" : "") + (a.cancel ? " cancel" : "");
}
function focusIndex(actions) {
	const no = actions.findIndex((a) => a.cancel);
	if (no >= 0) return no;
	return actions.findIndex((a) => a.primary);
}
//#endregion
//#region src/lib/runs.ts
var RUN_DONE_STATES = /* @__PURE__ */ new Set([
	"done",
	"done_with_failures",
	"cancelled"
]);
var TOGETHER_DETAIL_S = 604800;
function needsRunDetail(r, nowS) {
	if (!RUN_DONE_STATES.has(r.state)) return true;
	return r.policy?.grouping === "together" && nowS - (Number(r.created_at) || 0) <= TOGETHER_DETAIL_S;
}
function splitRail(entries, runs, opts = {}) {
	const act = opts.act || ((i) => String(i.activity || "idle"));
	const byId = new Map(runs.map((r) => [r.id, r]));
	const members = /* @__PURE__ */ new Map();
	const firstAt = /* @__PURE__ */ new Map();
	const named = /* @__PURE__ */ new Map();
	entries.forEach((e, i) => {
		const run = e.inst && !e.inst.device ? e.inst.run : null;
		if (!run || !run.id) return;
		if (!members.has(run.id)) members.set(run.id, []);
		members.get(run.id).push(e);
		if (!firstAt.has(run.id)) firstAt.set(run.id, i);
		if (run.name && !named.has(run.id)) named.set(run.id, run.name);
	});
	const ids = [.../* @__PURE__ */ new Set([...members.keys(), ...runs.map((r) => r.id)])];
	const groups = [];
	for (const id of ids) {
		const info = byId.get(id) || null;
		const mine = members.get(id) || [];
		if (info?.policy?.grouping === "together" || info?.split || mine.some((e) => e.inst?.run?.role === "lead" || e.inst?.run?.grouping === "together")) continue;
		const tasks = info?.tasks || [];
		const done = !!info && RUN_DONE_STATES.has(info.state);
		const queued = done ? [] : tasks.filter((t) => t.state === "queued");
		if (!mine.length && !queued.length) continue;
		if (opts.filtering && !mine.length) continue;
		const total = Math.max(info?.counts?.total || 0, tasks.length, mine.length + queued.length);
		if (total < 2) continue;
		const taskOf = /* @__PURE__ */ new Map();
		for (const t of tasks) if (t.title) taskOf.set(t.title, t);
		const needsTitles = /* @__PURE__ */ new Set();
		let limited = false;
		for (const e of mine) {
			const a = act(e.inst);
			if (opts.needs ? opts.needs.has(e.inst.title) : a === "clarify") needsTitles.add(e.key);
			if (a === "limit") limited = true;
		}
		for (const t of tasks) if (t.state === "needs_you") needsTitles.add(t.title || t.id);
		const localShipped = mine.filter((e) => shipLine(e.inst, {
			act: act(e.inst),
			task: taskOf.get(e.key)
		})?.state === "shipped").length;
		const shipped = info?.counts ? Math.max(info.counts.shipped || 0, 0) : localShipped;
		const failed = info?.counts?.failed || tasks.filter((t) => t.state === "failed").length;
		const lane = info?.policy?.lane ? LANE_HEAD[info.policy.lane] || "→ " + info.policy.lane : "";
		groups.push({
			id,
			name: info?.name || named.get(id) || "Team run",
			lane,
			state: info?.state || "running",
			paused: !!info?.paused,
			pauseReason: info?.pause_reason || "",
			done,
			cancelled: info?.state === "cancelled",
			waitingUsage: limited || info?.pause_reason === "limit" || !!info?.waiting_for_usage,
			waitingMemory: !!info?.waiting_for_memory,
			collapsed: !!opts.collapsed?.has(id),
			entries: mine,
			queued,
			needs: needsTitles.size,
			shipped,
			failed,
			total,
			taskOf
		});
	}
	const at = (g) => firstAt.get(g.id) ?? Number.MAX_SAFE_INTEGER;
	const created = (g) => byId.get(g.id)?.created_at || 0;
	groups.sort((a, b) => at(a) - at(b) || created(a) - created(b));
	const grouped = new Set(groups.flatMap((g) => g.entries.map((e) => e.key)));
	const rest = entries.filter((e) => !grouped.has(e.key));
	const family = (e) => {
		const run = e.inst && !e.inst.device ? e.inst.run : null;
		return !!run && (run.role === "lead" || run.grouping === "together");
	};
	return {
		groups,
		families: rest.filter(family),
		own: rest.filter((e) => !family(e))
	};
}
function splitKeys(split) {
	const out = [];
	for (const g of split.groups) if (!g.collapsed) for (const e of g.entries) out.push(e.key);
	for (const e of split.families || []) out.push(e.key);
	for (const e of split.own) out.push(e.key);
	return out;
}
function queuedLine(i) {
	if (i <= 0) return "queued · next free slot";
	const n = i + 1;
	const suf = n % 10 === 2 && n % 100 !== 12 ? "nd" : n % 10 === 3 && n % 100 !== 13 ? "rd" : "th";
	return "queued · " + n + suf;
}
function queuedTitle(t) {
	const ref = String(t.ticket_id || "").trim();
	const text = String(t.text || "").trim();
	if (ref && text) return ref + " " + text;
	return ref || text || t.title || "queued line";
}
function shippedBadge(g) {
	return g.shipped + "/" + g.total + " done";
}
function laneDoneWord(lane) {
	return {
		commit: "committed",
		push: "pushed",
		pr: "PR opened",
		merge: "merged"
	}[lane] || "done";
}
function groupTitle(g, why = "memory") {
	const bits = [g.name + (g.lane ? " — each line goes " + g.lane.replace(/^→\s*/, "to ") : ""), shippedBadge(g) + (g.failed ? ", " + g.failed + " failed" : "")];
	if (g.needs) bits.push(g.needs + (g.needs === 1 ? " needs" : " need") + " you");
	if (g.queued.length) bits.push(g.queued.length + " queued — they start as slots free");
	if (g.cancelled) bits.push("cancelled — its sessions and branches were kept");
	else if (g.paused) bits.push(g.pauseReason === "budget" ? "paused: the budget is used up" : g.pauseReason === "limit" ? "paused: waiting for usage to come back" : "paused — nothing new starts and nothing ships");
	else if (g.waitingUsage) bits.push("waiting for usage to come back");
	else if (g.waitingMemory) bits.push(runWaitLine(why));
	bits.push("Click to fold");
	return bits.join("\n");
}
var LEAD_ASKS = {
	plan: "the lead proposed the workers — approve them",
	release: "one PR is ready to open",
	check_failed: "the check failed on the merged branch",
	lead_gone: "its lead is gone — nothing can merge or ship",
	stray: "changes no worker owns in the lead's folder — commit or discard them yourself"
};
var num$2 = (v) => Number(v) || 0;
var str$3 = (v) => v == null ? "" : String(v);
function runNote(event, data, info = {}) {
	const d = data || {};
	const run = str$3(d.run);
	const name = str$3(d.name) || info.name?.(run) || "A team run";
	const who = str$3(d.ref) || str$3(d.title) || str$3(d.task) || "a line";
	switch (event) {
		case "run.needs_you": {
			const reason = str$3(d.reason);
			if (reason === "prompt") return null;
			if (reason in LEAD_ASKS) {
				const lead = str$3(d.title) || str$3(d.session);
				return {
					text: name + ": " + (str$3(d.text) || LEAD_ASKS[reason]),
					cls: reason === "check_failed" || reason === "lead_gone" || reason === "stray" ? "n-warn" : "n-info",
					run,
					dedupe: d.key ? "needs:" + str$3(d.key) : [
						"needs",
						run,
						reason,
						str$3(d.round) || str$3(d.incarnation)
					].join(":"),
					rule: "run_needs_you",
					lead: reason === "check_failed" || reason === "lead_gone" ? void 0 : lead || void 0
				};
			}
			return {
				text: name + ": " + who + " " + (str$3(d.text) || escalationText(reason)),
				cls: "n-warn",
				run,
				dedupe: d.key ? "needs:" + str$3(d.key) : [
					"needs",
					run,
					str$3(d.task),
					reason,
					str$3(d.incarnation)
				].join(":"),
				rule: "run_needs_you"
			};
		}
		case "run.finished": {
			const shipped = num$2(d.shipped);
			const failed = num$2(d.failed);
			const lane = info.lane?.(run) || "";
			const word = lane === "pr" || lane === "merge" ? shipped === 1 ? " PR" : " PRs" : " " + laneDoneWord(lane);
			const what = str$3(d.outcome) || shipped + word;
			return {
				text: name + " finished — " + what + (failed ? ", " + failed + " failed" : ""),
				cls: failed ? "n-warn" : "n-done",
				run,
				dedupe: "finished:" + run,
				rule: "run_finished"
			};
		}
		case "run.task_shipped": {
			const m = str$3(d.pr_url).match(/\/pull\/(\d+)/);
			const lane = info.lane?.(run) || "";
			const did = m ? (lane === "merge" ? "merged" : "opened") + " PR #" + m[1] : laneDoneWord(lane);
			return {
				text: name + ": " + who + " " + did,
				cls: "n-done",
				run,
				dedupe: [
					"shipped",
					run,
					str$3(d.task)
				].join(":"),
				rule: ""
			};
		}
		default: return null;
	}
}
function groupLanding(runId, runs, rows) {
	if (!runId) return null;
	const live = (rows || []).filter((r) => !r.device);
	const has = (t) => !!t && live.some((r) => r.title === t);
	const lead = (runs || []).find((r) => r.id === runId)?.lead?.title || "";
	if (has(lead)) return { lead };
	const mine = live.filter((r) => r.run?.id === runId);
	const byRole = mine.find((r) => r.run?.role === "lead");
	if (byRole) return { lead: byRole.title };
	return mine.length ? { row: mine[0].title } : null;
}
//#endregion
//#region src/state/runs.ts
var RUNS_LIVE_MS = 5e3;
var RUNS_IDLE_MS = 3e4;
var ROUTE_MISSING_MS = 12e4;
var missing = (e) => e instanceof ApiError && (e.status === 404 || e.status === 405);
async function fetchRuns() {
	let list;
	try {
		list = (await api("/api/runs"))?.runs || [];
	} catch (e) {
		if (missing(e)) return null;
		throw e;
	}
	const nowS = Date.now() / 1e3;
	const live = list.filter((r) => needsRunDetail(r, nowS));
	const details = await Promise.all(live.map((r) => api("/api/runs/" + encodeURIComponent(r.id)).then((d) => d?.run || null, () => null)));
	const byId = new Map(details.filter((d) => !!d).map((d) => [d.id, d]));
	return list.map((r) => ({
		...r,
		...byId.get(r.id) || {}
	}));
}
function liveRuns(data) {
	return !!data && data.some((r) => !RUN_DONE_STATES.has(r.state));
}
function useRuns() {
	(0, import_react.useEffect)(bridgeRunEvents, []);
	return useQuery({
		queryKey: ["runs"],
		queryFn: fetchRuns,
		refetchInterval: (q) => q.state.data === null ? ROUTE_MISSING_MS : liveRuns(q.state.data) && !document.hidden ? RUNS_LIVE_MS : RUNS_IDLE_MS,
		refetchIntervalInBackground: true,
		placeholderData: (prev) => prev,
		retry: false
	});
}
function useRun(id) {
	(0, import_react.useEffect)(bridgeRunEvents, []);
	return useQuery({
		queryKey: ["run", id || ""],
		queryFn: async () => {
			try {
				return (await api("/api/runs/" + encodeURIComponent(String(id))))?.run || null;
			} catch (e) {
				if (missing(e)) return null;
				throw e;
			}
		},
		enabled: !!id,
		refetchInterval: (q) => q.state.data && RUN_DONE_STATES.has(q.state.data.state) ? RUNS_IDLE_MS : document.hidden ? RUNS_IDLE_MS : RUNS_LIVE_MS,
		refetchIntervalInBackground: true,
		placeholderData: (prev, prevQuery) => prevQuery?.queryKey[1] === (id || "") ? prev : void 0,
		retry: false
	});
}
async function fetchOutbox() {
	try {
		return await api("/api/outbox?group=all");
	} catch (e) {
		if (missing(e)) return null;
		throw e;
	}
}
function useOutbox() {
	(0, import_react.useEffect)(bridgeRunEvents, []);
	return useQuery({
		queryKey: ["outbox"],
		queryFn: fetchOutbox,
		refetchInterval: (q) => q.state.data === null ? ROUTE_MISSING_MS : document.hidden ? RUNS_IDLE_MS : RUNS_LIVE_MS,
		refetchIntervalInBackground: true,
		placeholderData: (prev) => prev,
		retry: false
	});
}
function useNotifyConfig() {
	return useQuery({
		queryKey: ["notify-config"],
		queryFn: () => api("/api/notify/config"),
		staleTime: 6e4,
		refetchInterval: 12e4,
		retry: false
	});
}
function ruleOn(id) {
	if (!id) return true;
	const rule = queryClient.getQueryData(["notify-config"])?.rules?.find((r) => r.id === id);
	return !rule || rule.enabled !== false;
}
var runLookups = {
	name: (id) => (queryClient.getQueryData(["runs"]) || []).find((r) => r.id === id)?.name || "",
	lane: (id) => (queryClient.getQueryData(["runs"]) || []).find((r) => r.id === id)?.policy?.lane || ""
};
function refreshRuns() {
	queryClient.invalidateQueries({ queryKey: ["runs"] });
	queryClient.invalidateQueries({ queryKey: ["run"] });
	return queryClient.invalidateQueries({ queryKey: ["outbox"] });
}
var runsBridged = false;
function bridgeRunEvents() {
	const ev = window.mindflock?.events;
	if (runsBridged || !ev) return;
	runsBridged = true;
	const bump = (_env) => void refreshRuns();
	for (const name of [
		"run.changed",
		"run.needs_you",
		"run.task_shipped",
		"run.finished",
		"session.autopilot_changed"
	]) ev.subscribe(name, bump);
	ev.subscribe("run.changed", (env) => {
		if (env.data?.state !== "dissolved") return;
		if (typeof ev.isReplay === "function" && ev.isReplay(env)) return;
		const lead = String(env.data?.lead || "");
		if (lead) toast(dissolvedText(lead, String(env.data?.why || "")), { duration: 7e3 });
	});
}
function dissolvedText(lead, why) {
	const reason = why.trim().replace(/\s+/g, " ");
	return `${lead} didn't split it — it's doing the task itself` + (reason ? `: ${reason.length > 120 ? reason.slice(0, 119) + "…" : reason}` : "");
}
//#endregion
//#region src/lib/runsApi.ts
var runPath = (id, rest = "") => "/api/runs/" + encodeURIComponent(id) + rest;
var taskPath = (id, task, verb) => runPath(id, "/tasks/" + encodeURIComponent(task) + "/" + verb);
async function runAction$1(what, path, body = {}, done = "") {
	try {
		await api(path, { json: body });
		if (done) toast(done);
		return true;
	} catch (err) {
		errorPop(what + " failed", errMsg(err));
		return false;
	} finally {
		refreshRuns();
		refreshInstances();
	}
}
function raiseBudget(runId, usd, name = "") {
	return runAction$1("Raise the budget", runPath(runId, "/resume"), { budget_usd: usd }, (name || "The team run") + " resumed with a $" + usd + " budget");
}
function cancelRun(runId, name = "") {
	return runAction$1("Cancel", runPath(runId, "/cancel"), {}, (name || "The team run") + " cancelled — its sessions and branches are kept");
}
function suggestedBudget(budget, spent) {
	const floor = Math.max(spent, budget) * 1.5;
	const step = floor < 10 ? 1 : floor < 100 ? 5 : 25;
	return Math.max(step, Math.ceil(floor / step) * step);
}
//#endregion
//#region src/lib/laneActions.ts
var ASK_FIRST_LABEL = "Ask me before it ships";
var ASK_FIRST_DESC = "Stop one step short and wait for your OK in the bell";
function laneChoice(inst) {
	const l = laneOf(inst);
	const lane = l ? normalizeLane(l.target) : "";
	if (!l || !lane) return {
		lane: "leave",
		askFirst: false,
		owner: ""
	};
	return {
		lane,
		askFirst: !!l.ask_first,
		owner: l.owner || ""
	};
}
function teamRunCaps(caps) {
	const t = caps?.team_runs;
	const max = Number(t?.max_pieces);
	return {
		split: t?.split === true,
		together: t?.together === true,
		maxPieces: Number.isFinite(max) && max >= 2 ? Math.floor(max) : 8
	};
}
var SERVER_NO_SPLIT = "this MindFlock server can't split a session into workers — update it";
var SERVER_NO_TOGETHER = "this MindFlock server can't make one PR for a team run — update it";
function askFirstApplies(lane) {
	return lane !== "leave";
}
function splitBlockReason(caps, inst) {
	if (!teamRunCaps(caps).split) return SERVER_NO_SPLIT.charAt(0).toUpperCase() + SERVER_NO_SPLIT.slice(1);
	const m = caps?.agent_mcp;
	if (m) {
		if (!m.enabled) return "MindFlock tools are switched off for new sessions — Settings → Agent orchestration";
		const provider = inst.provider || inst.program || "";
		if (!(m.providers || []).includes(provider)) return "This CLI doesn't get the MindFlock tools";
	}
	if (inst.mcp_attached === false) return "Restart this agent to give it the MindFlock tools";
	if (inst.activity === "clarify") return "Answer its prompt first";
	if (inst.activity === "limit") return "It's at its usage limit — split once it's back";
	return "";
}
function splitTaskOf(inst) {
	return String(inst.last_prompt_full || inst.last_prompt || inst.last_turn || "").trim();
}
function detachableGroup(inst) {
	const run = inst.run;
	if (!run || !run.id || !run.task || run.role === "lead") return null;
	return {
		id: run.id,
		task: run.task,
		name: run.name || "its team run"
	};
}
function laneLockReason(inst) {
	const run = inst.run;
	if (run && run.id) {
		const group = run.name || "its team run";
		if (run.role === "lead") return `It leads ${group} — the team run ships it once, through the team run's release`;
		if (run.grouping === "together") return `Its work merges into ${group}'s one PR — move it out of the team run to set how far it goes on its own`;
	}
	const owner = inst.lane?.owner;
	if (owner && inst.title && owner !== inst.title) return `${owner} drives this branch — set how far it goes from that session`;
	return "";
}
function fastTrackSaid(name, lane, askFirst) {
	if (lane === "leave") return `${name}: Just the agent — MindFlock won't commit anything`;
	return `${name}: on the ${ROUTE_LABEL[lane]} route${askFirstApplies(lane) && askFirst ? ", asks first" : ""}`;
}
async function setLane(title, lane, askFirst, opts = {}) {
	return instApi(title, "/lane", { json: {
		lane,
		ask_first: askFirstApplies(lane) && askFirst,
		...opts.message ? { message: opts.message } : {}
	} });
}
async function pickFastTrack(title, name, lane, askFirst, opts = {}) {
	const row = instances().find((r) => r.title === title);
	const before = {
		lane: row?.lane ?? null,
		autopilot: row?.autopilot ?? null
	};
	patchInstance(title, {
		lane: lane === "leave" ? null : {
			target: lane,
			ask_first: askFirstApplies(lane) && askFirst,
			owner: title,
			by: "user"
		},
		...lane === "leave" ? { autopilot: null } : {}
	});
	try {
		const r = await setLane(title, lane, askFirst, opts);
		patchInstance(title, {
			lane: r?.lane ?? null,
			...r && "autopilot" in r ? { autopilot: r.autopilot ?? null } : {}
		});
		if (!opts.quiet) toast(r?.held ? `${name}: its team run is paused — the ${ROUTE_LABEL[lane]} route starts when it resumes` : fastTrackSaid(name, lane, askFirst), { duration: 4500 });
		return true;
	} catch (err) {
		patchInstance(title, before);
		toast(`${name}: ${errMsg(err)}`, { duration: 6e3 });
		return false;
	}
}
async function moveOutOfGroup(runId, taskId) {
	await api(taskPath(runId, taskId, "skip"), { json: {} });
}
async function startSplitOf(inst, name, lane, askFirst) {
	return api("/api/runs", { json: {
		name,
		items: [{
			kind: "task",
			text: splitTaskOf(inst)
		}],
		policy: {
			lane,
			ask_first: askFirstApplies(lane) && askFirst,
			grouping: "together",
			release: "ask"
		},
		concurrency: 3,
		program: inst.provider || inst.program,
		split: true,
		lead: inst.title
	} });
}
async function splitSession(inst, name) {
	const cur = laneChoice(inst);
	await startSplitOf(inst, name, cur.lane === "leave" ? "pr" : cur.lane, cur.askFirst);
	useUi.getState().threadOpen(inst.title);
	return `${name} is proposing its workers — approve the split in its Team run tab`;
}
async function setLaneWhenReady(title, lane, askFirst, delays = [
	1500,
	3e3,
	5e3,
	8e3,
	12e3,
	2e4
]) {
	if (lane === "leave") return true;
	for (let i = 0;; i++) try {
		await setLane(title, lane, askFirst);
		return true;
	} catch (err) {
		if (!(err instanceof ApiError && err.status === 409 && i < delays.length)) {
			toast(`Couldn't put ${title} on the route “${ROUTE_LABEL[lane]}”: ${errMsg(err)}`, { duration: 7e3 });
			return false;
		}
		await new Promise((r) => setTimeout(r, delays[i]));
	}
}
function openRouteTab(title) {
	const inst = instances().find((r) => r.title === title);
	if (!inst || inst.pending) {
		toast("That session isn't ready yet");
		return;
	}
	selectSession(title, { noKeyboard: true });
	useUi.getState().setLastTab(title, "flight");
}
//#endregion
//#region src/components/dialogs/verify.ts
function planName(plan) {
	return plan.title || plan.id;
}
function isFinal(result) {
	return result === "pass" || result === "fail";
}
function isYourAnswer(result, by = "") {
	return isFinal(result) || result === "blocked" && by === "human";
}
function answeredByYou(entry) {
	return isYourAnswer(entry?.result, entry?.by);
}
function handedBack(entry) {
	return entry?.result === "blocked" && entry?.by !== "human";
}
function isProvisional(plan, run, entry) {
	if (!entry?.progress || !handedBack(entry)) return false;
	return !(plan.state === "running" && (run?.session || "") === (plan.run_session || ""));
}
function stepIsYours(plan, step) {
	if (step.actor === "human") return true;
	const run = latestRun(plan);
	const entry = run?.results?.[step.id] ?? null;
	return handedBack(entry) && !isProvisional(plan, run, entry);
}
function isPhantomRun(run) {
	if (run.session) return false;
	const results = run.results || {};
	return !Object.keys(results).some((id) => !!results[id]?.result);
}
function latestRun(plan) {
	const runs = plan.runs || [];
	let best = null;
	const shipped = !!plan.live_at;
	for (const run of runs) {
		if (!run || isPhantomRun(run)) continue;
		if (shipped && isBeforeMerge(run)) continue;
		if (!best || (run.at || 0) >= (best.at || 0)) best = run;
	}
	return best;
}
function isBeforeMerge(run) {
	return !!run?.prelive;
}
function beforeMergeRun(plan) {
	if (!plan.live_at) return null;
	let best = null;
	for (const run of plan.runs || []) {
		if (!run || isPhantomRun(run) || !isBeforeMerge(run)) continue;
		if (!best || (run.at || 0) >= (best.at || 0)) best = run;
	}
	return best;
}
function beforeMergeSummary(plan, run) {
	const results = run.results || {};
	const ids = (plan.steps || []).map((s) => s.id);
	const failed = ids.filter((id) => results[id]?.result === "fail").length;
	if (failed) return failed + (failed === 1 ? " step failed" : " steps failed");
	const open = ids.filter((id) => !isFinal(results[id]?.result)).length;
	if (!open) return "every step passed";
	return ids.length - open + " of " + ids.length + " passed";
}
function stepResult(plan, stepId) {
	const run = latestRun(plan);
	if (!run) return null;
	return run.results?.[stepId] ?? null;
}
function verdictOf(plan) {
	const run = latestRun(plan);
	if (!run) return "none";
	const results = run.results || {};
	const ids = answerableIds(plan, run);
	if (!ids.length) return "partial";
	let unsettled = false;
	for (const id of ids) {
		const result = results[id]?.result;
		if (result === "fail") return "fail";
		if (!isFinal(result)) unsettled = true;
	}
	return unsettled ? "partial" : "pass";
}
function answerableIds(plan, run) {
	const steps = plan.steps || [];
	return steps.length ? steps.map((s) => s.id) : Object.keys(run.results || {});
}
function openHumanSteps(plan) {
	const run = latestRun(plan);
	if (!run) return [];
	const results = run.results || {};
	return (plan.steps || []).filter((step) => stepIsYours(plan, step) && !answeredByYou(results[step.id]));
}
function needsConfirmation(plan) {
	return openHumanSteps(plan).length > 0;
}
function failCount(plan) {
	const run = latestRun(plan);
	if (!run) return 0;
	const results = run.results || {};
	return answerableIds(plan, run).filter((id) => results[id]?.result === "fail").length;
}
function unansweredCount(plan) {
	const run = latestRun(plan);
	if (!run) return 0;
	const results = run.results || {};
	return answerableIds(plan, run).filter((id) => !isFinal(results[id]?.result)).length;
}
function cantCheckCount(plan) {
	const run = latestRun(plan);
	if (!run) return 0;
	const results = run.results || {};
	return answerableIds(plan, run).filter((id) => {
		const entry = results[id];
		return entry?.result === "blocked" && entry.by === "human";
	}).length;
}
function isWaitingOnYou(plan) {
	if (plan.state === "running" || plan.state === "generating") return false;
	if (isConfigBlocked(plan)) return true;
	return plan.state === "due" || needsConfirmation(plan);
}
function isConfigBlocked(plan) {
	return !!plan.live_problem && plan.state === "generated" && !plan.live_at && !plan.merged_at && (plan.steps || []).length > 0 && !latestRun(plan);
}
function isSelfRun(run) {
	return !!run?.self;
}
function isSelfBlocked(plan) {
	if (plan.state === "running" || plan.state === "generating") return false;
	return !(plan.steps || []).length && isSelfRun(latestRun(plan));
}
function isEmptyByChoice(plan) {
	return plan.origin === "manual" && !(plan.steps || []).length && plan.state !== "generating" && plan.state !== "failed" && !isSelfBlocked(plan) && !(plan.state === "running" && isSelfRun(latestRun(plan)));
}
function isFailing(plan) {
	if (plan.state === "running" || plan.state === "generating") return false;
	if (!(plan.steps || []).length) return false;
	return verdictOf(plan) === "fail";
}
function isNoCommits(plan) {
	const text = String(plan?.error || "").toLowerCase();
	return text.includes("this branch has no commits") || text.includes("this branch changed nothing");
}
function repoName(repoRoot) {
	const parts = (repoRoot || "").replace(/[/\\]+$/, "").split(/[/\\]/);
	return parts[parts.length - 1] || "";
}
var GENERATION_STALE_S = 300;
function isGenerationStalled(plan, now = Date.now() / 1e3) {
	if (!plan || plan.state !== "generating") return false;
	return now - (plan.gen_started || 0) >= GENERATION_STALE_S;
}
var GENERATION_SLOW_S = 180;
function isGenerationSlow(plan, now = Date.now() / 1e3) {
	if (!plan || plan.state !== "generating" || !plan.gen_started) return false;
	return now - plan.gen_started >= GENERATION_SLOW_S;
}
function agoText(epochSeconds, now = Date.now() / 1e3) {
	const mins = Math.max(0, Math.round((now - (epochSeconds || 0)) / 60));
	if (mins < 1) return "just now";
	if (mins < 60) return mins + "m ago";
	const h = Math.round(mins / 60);
	return h < 48 ? h + "h ago" : Math.round(h / 24) + "d ago";
}
var HEADLINE_MAX = 120;
function errorHeadline(plan) {
	const raw = String(plan?.error || "").trim();
	if (!raw) return "";
	const stop = raw.search(/[.!?](\s|$)/);
	let first = stop >= 0 ? raw.slice(0, stop + 1) : raw;
	if (first.length > HEADLINE_MAX) {
		const cut = first.slice(0, HEADLINE_MAX);
		const space = cut.lastIndexOf(" ");
		first = (space > 40 ? cut.slice(0, space) : cut).replace(/[,;:]$/, "") + "…";
	}
	const cased = first.charAt(0).toUpperCase() + first.slice(1);
	return /[.!?…]$/.test(cased) ? cased : cased + ".";
}
function passedBy(plan) {
	const results = latestRun(plan)?.results || {};
	let you = false;
	let agent = false;
	for (const step of plan.steps || []) {
		const entry = results[step.id];
		if (entry?.result !== "pass") continue;
		if (entry.by === "human") you = true;
		else agent = true;
	}
	return you && agent ? "you and the agent" : you ? "you" : agent ? "the agent" : "";
}
function planVerdict(plan) {
	const v = (key, label, tone, glyph, short = label) => ({
		key,
		label,
		short,
		tone,
		glyph
	});
	const steps = plan.steps || [];
	if (plan.state === "generating" && !isGenerationStalled(plan)) return v("writing", VERIFYING_LABEL, "busy", "…");
	if (plan.state === "running") return v("checking", VERIFYING_LABEL, "busy", "…");
	if (isSelfBlocked(plan)) return v("blocked", REASON_LABEL.verify_blocked + " — its agent wrote no steps", "bad", "!", REASON_LABEL.verify_blocked);
	if (!steps.length || isGenerationStalled(plan)) return v("unwritten", "No steps yet", "wait", "st-idle");
	const verdict = verdictOf(plan);
	if (verdict === "fail") return v("failed", REASON_LABEL.verify_failed, "bad", "st-failed");
	if (verdict === "pass") {
		const by = passedBy(plan);
		const who = by ? " · by " + by : "";
		return plan.live_at ? v("live", VERIFIED_LABEL + " live" + who, "ok", "check", VERIFIED_LABEL + " live") : v("branch", VERIFIED_LABEL + who, "ok", "check", VERIFIED_LABEL);
	}
	if (!latestRun(plan) && plan.merged_at && !plan.live_at) return v("shipping", "Waiting to ship", "wait", "◷");
	const t = checkTally(plan);
	return v("partial", t.passed + " of " + t.total + (t.total === 1 ? " step" : " steps") + " done", isWaitingOnYou(plan) ? "you" : latestRun(plan) ? "warn" : "wait", "◐", t.passed + "/" + t.total);
}
function planForSession$1(plans, inst) {
	const list = plans || [];
	const byTitle = list.find((p) => p.id === inst.title);
	if (byTitle) return byTitle;
	const branch = (inst.branch || "").trim();
	const repo = (inst.repo || "").trim();
	if (!branch || !repo) return null;
	return list.find((p) => p.branch === branch && repoName(p.repo_root) === repo) || null;
}
function checkTally(plan) {
	const steps = plan?.steps || [];
	const t = {
		passed: 0,
		failed: 0,
		yours: 0,
		cant: 0,
		pending: 0,
		total: steps.length
	};
	const key = {
		pass: "passed",
		fail: "failed",
		yours: "yours",
		cant: "cant",
		pending: "pending"
	};
	for (const step of steps) t[key[stepCheck(plan, step.id)]]++;
	return t;
}
function planShipped(plan) {
	return !!plan?.live_at || plan?.state === "due" || plan?.state === "running" || plan?.state === "done";
}
function asksHumanSteps(plan) {
	return planShipped(plan) || !!latestRun(plan);
}
function stepCheck(plan, stepId) {
	const entry = stepResult(plan, stepId);
	if (entry?.result === "pass") return "pass";
	if (entry?.result === "fail") return "fail";
	if (isYourAnswer(entry?.result || "", entry?.by || "")) return "cant";
	const step = (plan.steps || []).find((s) => s.id === stepId);
	if (step && stepIsYours(plan, step) && asksHumanSteps(plan)) return "yours";
	return "pending";
}
var CHECK_MARK = {
	pass: "check",
	fail: "st-failed",
	cant: "–",
	yours: "dot",
	pending: "st-idle"
};
//#endregion
//#region src/lib/behaviors.ts
function verifyStateLabel(state) {
	switch (state) {
		case "verifying": return VERIFYING_LABEL;
		case "needs_you": return REASON_LABEL.verify_confirm;
		case "passed": return VERIFIED_LABEL;
		case "failed": return REASON_LABEL.verify_failed;
		case "blocked": return REASON_LABEL.verify_blocked;
	}
	return VERIFYING_LABEL;
}
var VERIFY_GLYPH = {
	verifying: "…",
	needs_you: "dot",
	passed: "check",
	failed: "st-failed",
	blocked: "!"
};
function verifyWords(v) {
	const tone = v.state === "verifying" ? "busy" : v.state === "needs_you" ? "you" : v.state === "passed" ? "ok" : "bad";
	return {
		label: verifyStateLabel(v.state),
		glyph: VERIFY_GLYPH[v.state] || "",
		tone,
		line: verifyLine(v)
	};
}
function planProgress(plan) {
	const steps = plan.steps || [];
	const run = latestRun(plan);
	const human = steps.filter((s) => stepIsYours(plan, s)).length;
	const done = steps.filter((s) => !stepIsYours(plan, s) && !!run?.results?.[s.id]?.result).length;
	return verifyProgress({ steps: {
		total: steps.length,
		human,
		agent_done: done
	} });
}
function tallyLine$1(plan) {
	const t = checkTally(plan);
	return [
		t.passed ? t.passed + " passed" : "",
		t.failed ? t.failed + " failed" : "",
		t.cant ? t.cant + " blocked" : "",
		t.yours ? t.yours + (t.yours === 1 ? " needs" : " need") + " you" : "",
		t.pending ? t.pending + " not done" : ""
	].filter(Boolean).join(" · ");
}
var CHECK = {
	key: "check",
	label: "Verify"
};
var RERUN = {
	key: "rerun",
	label: "Verify again"
};
var FAILED = {
	key: "failed",
	label: "See what failed"
};
var WRITE = {
	key: "write",
	label: "Verify again"
};
var ANSWER = {
	key: "answer",
	label: "Confirm verified"
};
function stepsCount(n) {
	return n + (n === 1 ? " step" : " steps");
}
function clip$1(text, max = 70) {
	const t = String(text || "").trim().replace(/\s+/g, " ").replace(/[.]$/, "");
	if (t.length <= max) return t;
	const cut = t.slice(0, max);
	const space = cut.lastIndexOf(" ");
	return (space > max / 2 ? cut.slice(0, space) : cut).replace(/[,;:.]$/, "") + "…";
}
function timingLine(plan) {
	const run = latestRun(plan);
	if (run && isBeforeMerge(run) && !plan.live_at) return "Checked before merge · checks again once live";
	if (!run && plan.live_at) {
		const earlier = beforeMergeRun(plan);
		if (earlier) return "Checked before merge (" + beforeMergeSummary(plan, earlier) + ") · checks again once live";
	}
	return "";
}
function runAction(plan) {
	if (!(plan.steps || []).some((s) => s.actor !== "human")) return null;
	const run = latestRun(plan);
	return run && (run.session || run.by === "agent") ? RERUN : CHECK;
}
function said(plan) {
	const steps = plan.steps || [];
	const agentCan = steps.filter((s) => s.actor !== "human").length;
	if (plan.state === "generating") {
		if (isGenerationStalled(plan)) return {
			tone: "quiet",
			sentence: "Writing its steps stopped part-way — nothing for five minutes.",
			action: WRITE
		};
		return {
			tone: "busy",
			sentence: isGenerationSlow(plan) ? "Writing the steps — taking longer than usual…" : "Writing the steps from the diff — up to three minutes.",
			action: null
		};
	}
	if (plan.state === "failed" && !steps.length) {
		if (isNoCommits(plan)) return {
			tone: "quiet",
			sentence: "No steps yet — this branch has no commits. They're written once the session commits.",
			action: null
		};
		const why = errorHeadline(plan);
		return {
			tone: "quiet",
			sentence: why ? "The agent couldn't write steps — " + why.charAt(0).toLowerCase() + why.slice(1) : "The agent couldn't write steps for this.",
			action: WRITE
		};
	}
	if (isSelfBlocked(plan)) return {
		tone: "bad",
		status: REASON_LABEL.verify_blocked,
		sentence: "Its agent wrote no steps. Verify again to have it look once more.",
		action: RERUN
	};
	if (isEmptyByChoice(plan)) return {
		tone: "quiet",
		sentence: "No steps yet — Verify has its agent write them and work them.",
		action: CHECK
	};
	if (!steps.length && plan.state !== "running") return {
		tone: "quiet",
		sentence: "The agent came back with no steps.",
		action: WRITE
	};
	const kept = plan.state === "failed" ? "Rewriting didn't work — these steps are unchanged. " : "";
	if (plan.state === "running") {
		if (plan.run_session) {
			const mine = openHumanSteps(plan).length;
			return {
				tone: "busy",
				sentence: "Its agent is checking its work: " + planProgress(plan) + (mine ? " — " + stepsCount(mine) + (mine === 1 ? " needs" : " need") + " you after." : "."),
				action: null
			};
		}
		return {
			tone: "quiet",
			sentence: "The agent that was verifying this is gone — nothing is running now.",
			action: runAction(plan)
		};
	}
	const run = latestRun(plan);
	if (isFailing(plan) && run) {
		const failed = failCount(plan);
		const first = steps.find((s) => run.results?.[s.id]?.result === "fail");
		const open = openHumanSteps(plan).length;
		return {
			tone: "bad",
			sentence: kept + (first ? "Failed: “" + clip$1(first.text) + "”" : "A step failed") + (failed > 1 ? " (+" + (failed - 1) + " more)" : "") + "." + (open ? " " + stepsCount(open) + " still " + (open === 1 ? "needs" : "need") + " you." : ""),
			action: FAILED
		};
	}
	if (!run) {
		if (isConfigBlocked(plan)) return {
			tone: "you",
			sentence: kept + plan.live_problem,
			action: runAction(plan)
		};
		if (plan.live_at || plan.state === "due") {
			if (!agentCan) return {
				tone: "you",
				sentence: kept + (steps.length === 1 ? "Live — its one step is yours to do." : "Live — all " + steps.length + " steps are yours to do."),
				action: ANSWER
			};
			return {
				tone: "you",
				sentence: kept + "Live — nobody has verified it yet. " + (agentCan === steps.length ? "The agent can do " + (steps.length === 1 ? "its step." : "all " + steps.length + " steps.") : "The agent can do " + agentCan + " of " + steps.length + " steps; the rest are yours."),
				action: CHECK
			};
		}
		if (plan.merged_at) return {
			tone: "quiet",
			sentence: kept + "Merged " + agoText(plan.merged_at) + " — waiting for it to deploy.",
			action: null
		};
		if (plan.live_problem) return {
			tone: "quiet",
			sentence: kept + plan.live_problem,
			action: agentCan ? CHECK : null
		};
		return {
			tone: "quiet",
			sentence: kept + "Not merged yet — verify the branch now, or it's verified once it reaches " + (plan.live_branch || "the live branch") + ".",
			action: agentCan ? CHECK : null
		};
	}
	const open = openHumanSteps(plan).length;
	if (!open && isWaitingOnYou(plan)) return {
		tone: "you",
		sentence: kept + "Live — not verified since it shipped.",
		action: runAction(plan) || ANSWER
	};
	if (open) return {
		tone: "you",
		sentence: kept + (open === 1 ? "1 step needs you — an agent can't judge it." : stepsCount(open) + " need you — an agent can't judge them."),
		action: ANSWER
	};
	const missing = unansweredCount(plan);
	const cant = cantCheckCount(plan);
	if (missing) {
		const passed = steps.length - missing - failCount(plan);
		const blank = missing - cant;
		const line = [
			passed ? passed + " of " + steps.length + " steps passed" : "",
			cant ? cant + " blocked" : "",
			blank ? (run.session || run.by === "agent" ? "verifying stopped early — " : "") + blank + " with no answer" : ""
		].filter(Boolean).join(" · ");
		return {
			tone: "quiet",
			sentence: kept + line.charAt(0).toUpperCase() + line.slice(1) + ".",
			action: runAction(plan)
		};
	}
	const by = passedBy(plan);
	return {
		tone: "ok",
		sentence: kept + "Every step passed" + (by ? " — checked by " + by : "") + ".",
		action: null
	};
}
function behaviorSummary(plan) {
	const t = checkTally(plan);
	const s = said(plan);
	const status = s.status || (s.tone === "bad" ? REASON_LABEL.verify_failed : s.tone === "you" ? "Needs you" : s.tone === "ok" ? VERIFIED_LABEL + (plan.live_at ? " live" : "") : s.tone === "busy" ? VERIFYING_LABEL : "Not verified");
	const total = (plan.steps || []).length;
	const short = s.tone === "bad" ? t.failed ? REASON_LABEL.verify_failed + " · " + t.failed : status : s.tone === "you" ? t.yours ? "Needs you · " + t.yours : "Needs you" : s.tone === "busy" || s.tone === "ok" ? status : !total ? "No steps yet" : t.passed ? t.passed + " of " + total + (total === 1 ? " step" : " steps") + " done" : status;
	const timing = timingLine(plan);
	const headline = plan.state !== "failed" && plan.state !== "generating" && total ? errorHeadline(plan) : "";
	const sentence = [
		s.sentence,
		headline,
		timing ? timing + "." : ""
	].filter(Boolean).join(" ");
	return {
		tone: s.tone,
		status,
		short,
		sentence,
		action: s.action,
		total,
		verified: t.passed,
		failed: t.failed,
		yours: t.yours
	};
}
function planForSession(plans, row) {
	if (!row || isVerifySession(row)) return null;
	return planForSession$1([...plans || []], row);
}
function behaviorsOnARoute(plans, rows, titles) {
	if (!plans?.length) return false;
	const shown = new Set(titles);
	return rows.some((r) => shown.has(r.title) && !!planForSession(plans, r));
}
function orphanPlans(plans, rows) {
	const list = plans || [];
	const owned = /* @__PURE__ */ new Set();
	for (const r of rows || []) {
		const p = planForSession(list, r);
		if (p) owned.add(p.id);
	}
	return list.filter((p) => !owned.has(p.id));
}
function nextNeedingYou(plans) {
	const list = plans || [];
	return list.find((p) => isWaitingOnYou(p) && !isFailing(p)) || list.find((p) => isFailing(p)) || null;
}
function verifyStopFace(short, stopState) {
	return stopState === "halted" ? short + " — halted" : short;
}
//#endregion
//#region src/lib/stage.ts
var STAGE_META = {
	provisioning: { label: "Provisioning" },
	agent: { label: "Agent" },
	precommit: { label: "Pre-commit" },
	interrupt: { label: "Pre-commit failed" },
	committed: { label: "Committed" },
	pushed: { label: "Pushed" },
	pr: { label: "PR open" },
	merged: { label: "Complete" }
};
function stageMeta(stage) {
	return STAGE_META[stage] || STAGE_META.agent;
}
var echo = /* @__PURE__ */ new Map();
var ECHO_TTL_MS = 2e4;
function echoing(title) {
	if (!title) return false;
	const at = echo.get(title);
	if (at === void 0) return false;
	if (Date.now() - at > ECHO_TTL_MS) {
		echo.delete(title);
		return false;
	}
	return true;
}
function markLoopReset(title) {
	if (title) echo.set(title, Date.now());
}
function clearLoopReset(title) {
	echo.delete(title);
}
function reconcileLoopReset(inst) {
	if (!inst.title) return;
	if (inst.stage_reset) echo.delete(inst.title);
	else echoing(inst.title);
}
function isStageReset(inst) {
	return !!inst.stage_reset || echoing(inst.title);
}
function guidedStage(inst) {
	if (isStageReset(inst)) return "agent";
	return inst.stage || "agent";
}
var RESETTABLE = /* @__PURE__ */ new Set([
	"committed",
	"pushed",
	"pr"
]);
var RESET_ASK = {
	committed: "push",
	pushed: "open a PR",
	pr: "merge"
};
function resetStep(inst) {
	const title = inst.title;
	const caps = queryClient.getQueryData(["config"])?.caps;
	if (caps && !caps.git) return null;
	if (inst.general) return null;
	if (!title || inst.status === "loading" || inst.status === "paused") return null;
	if (inst.workspace_missing) return null;
	if (isStageReset(inst)) return null;
	const stage = inst.stage || "agent";
	if (!RESETTABLE.has(stage)) return null;
	return {
		label: "↺",
		title: "Back to idle — restart the guided cycle on this branch.\nNothing is undone: the commits stay, an open PR stays open. The header\njust stops asking you to " + (RESET_ASK[stage] || "finish up") + " so you can keep working here.\nIt clears itself the moment you commit again.",
		run: () => resetStage(title)
	};
}
var STATE_CLS = {
	starting: "s-provisioning",
	working: "s-running",
	needs_you: "s-clarify",
	idle: "s-idle",
	limit: "s-limit",
	offline: "s-offline"
};
function stateChip(ss) {
	let cls = STATE_CLS[ss.state];
	if (ss.label === "Paused") cls = "s-paused";
	else if (ss.label === SLEEPING_LABEL) cls = "s-sleeping";
	else if (ss.label === "Missing") cls = "s-missing";
	if (ss.reason === "flight_you" || ss.reason === "flight_paused" || isPausedRouteChip(ss)) cls += " chip-flight";
	if (ss.end) cls += " chip-end-" + ss.end;
	return {
		label: ss.glyph ? ss.glyph + " " + ss.label : ss.label,
		cls: cls + " tone-" + ss.tone,
		title: ss.hint || ss.label
	};
}
function activityChip(act) {
	return stateChip(deriveSessionState({
		title: "",
		activity: act
	}, { activity: act }));
}
function chipState(inst, ss = deriveSessionState(inst)) {
	if (ss.state !== "idle" || ss.label !== STATE_LABEL.idle) return stateChip(ss);
	const stage = guidedStage(inst);
	if (stage === "agent" || stage === "interrupt") return stateChip(ss);
	const m = stageMeta(stage);
	if (stage === "committed") {
		const c = stateChip(ss);
		return {
			...c,
			title: m.label + " — " + c.title
		};
	}
	return {
		label: m.label,
		cls: "s-" + stage,
		title: ss.uncommitted && ss.hint ? ss.hint : m.label
	};
}
function checkChip(inst) {
	const c = inst.check;
	if (!c || !c.state) return null;
	const cmd = String(c.command || "");
	if (c.state === "running") return {
		label: "Checks…",
		cls: "s-provisioning",
		title: "Checks running: " + cmd
	};
	if (c.state === "approval") return {
		label: "Checks: approve?",
		cls: "s-idle",
		title: "Not run yet: approve the repository's check command first (" + cmd + ")"
	};
	if (c.state === "failed" && c.declined) return {
		label: "Checks declined",
		cls: "s-idle",
		title: "You declined the repository's check command (" + cmd + ") — push is gated (or push anyway)"
	};
	if (c.state === "failed") {
		const rc = c.rc;
		return {
			label: "Checks failed",
			cls: "s-interrupt",
			title: "Checks failed (exit " + (rc == null ? "?" : rc) + ") — push is gated until they pass (or push anyway)"
		};
	}
	if (c.state === "ok") return c.stale ? {
		label: "Checks stale",
		cls: "s-idle",
		title: "Checks passed for an older commit — a fresh run starts after the next commit"
	} : {
		label: "Checks pass",
		cls: "s-committed",
		title: "Checks passed for this commit"
	};
	return null;
}
var NO_ORIGIN_CMD = "git remote add origin git@github.com:owner/repo.git";
var NO_ORIGIN_ALT = "git remote add origin https://github.com/owner/repo.git";
var inflight = /* @__PURE__ */ new Map();
var INFLIGHT_TTL_MS = 12e4;
var PUSH_TTL_MS = PUSH_WAIT_MS;
var noWord = /* @__PURE__ */ new Set();
function takePushNoWord() {
	const out = [...noWord];
	noWord.clear();
	return out;
}
function stepInFlight(title) {
	return inflight.get(title)?.verb || null;
}
function sweepSteps(now = Date.now()) {
	for (const [title, rec] of inflight) {
		if (now - rec.at <= (rec.verb === "push" ? PUSH_TTL_MS : INFLIGHT_TTL_MS)) continue;
		inflight.delete(title);
		if (rec.verb === "push") noWord.add(title);
	}
}
function markStep(title, verb) {
	if (title) inflight.set(title, {
		verb,
		at: Date.now()
	});
}
function clearStep(title) {
	inflight.delete(title);
}
function inflightVerb(inst) {
	const title = inst.title;
	if (!title) return null;
	const rec = inflight.get(title);
	if (!rec) return null;
	if (Date.now() - rec.at > (rec.verb === "push" ? PUSH_TTL_MS : INFLIGHT_TTL_MS)) {
		inflight.delete(title);
		if (rec.verb === "push") noWord.add(title);
		return null;
	}
	const stage = inst.stage || "";
	if (rec.verb === "push" && (stage === "pushed" || stage === "pr") || rec.verb === "pr" && stage === "pr" || rec.verb === "merge" && stage !== "pr") {
		inflight.delete(title);
		return null;
	}
	return rec.verb;
}
function liveStep(inst) {
	const stage = guidedStage(inst);
	if (inst.workspace_missing) return {
		label: "workspace gone",
		tone: "blocked",
		title: "The workspace directory no longer exists."
	};
	if (inst.status === "paused") return {
		label: "paused",
		tone: "quiet",
		title: "Session paused — resume it to continue."
	};
	const setup = inst.setup;
	if (setup?.state === "approval") return {
		label: "needs your approval",
		tone: "blocked",
		title: (setup.approval?.repo || "This repository") + " asks MindFlock to run new or changed setup commands. Nothing of them has run; queued prompts wait until you approve or decline them on the session."
	};
	if (setup?.state === "declined") return {
		label: "setup not run",
		tone: "quiet",
		title: "You declined the repository's setup commands, so they didn't run. Prompts are not held."
	};
	if (setup && setup.hold === false) {
		if (setup.state === "running") return {
			label: "preparing",
			tone: "work",
			title: "Preparing the worktree in the background (dependencies, pin files). The agent can already read code; tests and builds wait for it."
		};
		if (setup.state === "failed") return {
			label: "setup didn't finish",
			tone: "blocked",
			title: "Setup didn't finish" + (setup.error ? ": " + setup.error : "") + " · see the log (" + (setup.log || ".mindflock_setup.log") + ", or Setup log in the session menu). Prompts are not held."
		};
	}
	if (setup?.state === "running") return {
		label: "setting up",
		tone: "work",
		title: "Running the workspace setup commands."
	};
	if (setup?.state === "failed") return {
		label: "setup failed",
		tone: "blocked",
		title: "Workspace setup failed" + (setup.failed_step ? " at " + setup.failed_step : "") + ". Queued prompts are held until it succeeds."
	};
	if (stage === "provisioning") return {
		label: "provisioning",
		tone: "work",
		title: "Creating the workspace."
	};
	if (stage === "precommit") return {
		label: "pre-commit",
		tone: "work",
		title: "Running the pre-commit hooks."
	};
	if (stage === "interrupt") return {
		label: "pre-commit failed",
		tone: "blocked",
		title: "A pre-commit hook blocked the commit" + (inst.failed_step ? " at " + inst.failed_step : "") + "."
	};
	const verb = inflightVerb(inst);
	if (verb === "push") return {
		label: "pushing",
		tone: "work",
		title: "Pushing the branch to origin."
	};
	if (verb === "pr") return {
		label: "opening PR",
		tone: "work",
		title: "Opening the pull request."
	};
	if (verb === "merge") return {
		label: "merging",
		tone: "work",
		title: "Merging the pull request."
	};
	const check = inst.check;
	if (check?.state === "running") return {
		label: "checks",
		tone: "work",
		title: "Running the verification check."
	};
	if (check?.state === "approval") return {
		label: "checks need approval",
		tone: "blocked",
		title: "The repository's check command is new or changed and hasn't run: approve or decline it on the session. Push stays gated until it passes."
	};
	if (check?.state === "failed" && check.declined) return {
		label: "checks declined",
		tone: "quiet",
		title: "You declined the repository's check command, so it didn't run. Push stays gated (or push anyway)."
	};
	if (check?.state === "failed") return {
		label: "checks failed",
		tone: "blocked",
		title: "The verification check failed" + (check.failed_step ? " at " + check.failed_step : "") + "."
	};
	const run = inst.autopilot;
	if (run && run.depth && run.state === "running" && run.note) return {
		label: run.note,
		tone: "work",
		title: autopilotChipTitle(run)
	};
	if (stage === "pr") {
		const ms = inst.merge_state;
		if (ms && !ms.can_merge) return {
			label: mergeBlockerLabel(ms),
			tone: "blocked",
			title: "This PR cannot be merged yet:\n" + (ms.blockers || []).map((b) => "• " + b).join("\n"),
			href: inst.pr_url || ms.url || void 0
		};
		return {
			label: "PR open",
			tone: "ok",
			title: inst.pr_url ? "Open the pull request" : "A pull request is open for this branch.",
			href: inst.pr_url || void 0
		};
	}
	return null;
}
var followed = /* @__PURE__ */ new Map();
function followAutopilot(inst, opts) {
	const title = inst.title;
	const run = inst.autopilot;
	if (!title) return null;
	if (!run || !run.depth || run.state !== "running") {
		followed.delete(title);
		return null;
	}
	const step = String(run.step || "");
	const seen = followed.get(title);
	if (seen === step) return null;
	const first = seen === void 0;
	followed.set(title, step);
	if (step === "commit") {
		try {
			useUi.getState().setLastTab(title, "shell");
		} catch {}
		return "commit";
	}
	if (step === "pr") {
		if (first && !opts?.live) return null;
		const url = String(run.url || "") || inst.pr_url || "";
		if (url) try {
			offerUrl(url, "PR opened for " + title);
		} catch {}
		return "pr";
	}
	return null;
}
function fastTrackStep(inst) {
	const title = inst.title;
	const caps = queryClient.getQueryData(["config"])?.caps;
	if (caps && !caps.git) return null;
	if (!title || inst.workspace_missing) return null;
	if (inst.peer_share) return null;
	if (inst.general) return null;
	const { lane, askFirst } = laneChoice(inst);
	const run = inst.autopilot;
	const running = !!(run && run.depth && run.state === "running");
	const halted = !!(run && run.depth && run.state === "halted");
	if (!running && !halted) {
		if (inst.status === "loading") return null;
		if (lane === "leave" && guidedStage(inst) === "provisioning") return null;
	}
	const ask = askFirstApplies(lane) && askFirst;
	const where = ROUTE_LABEL[lane] + (ask ? ", asks first" : "");
	const change = "\n\nPick another route in its Route tab (Ctrl+K F).";
	let tip;
	if (running && run) {
		const doing = run.note ? " — " + run.note : run.step ? " (last step: " + run.step + ")" : " (waits for the agent to finish)";
		const skipped = run.skipped?.length ? "\nSkipped hooks: " + run.skipped.join(", ") : "";
		tip = "Route: " + where + doing + skipped + change;
	} else if (halted && run) tip = "Shipping halted: " + (run.reason || "unknown reason") + "\n\nPick its route again in its Route tab (Ctrl+K F).";
	else if (lane === "leave") tip = "Just the agent. Pick a route in its Route tab for what MindFlock does once its agent is done — commit, push, open a PR, or merge when green (Ctrl+K F).";
	else tip = "Route: " + where + ": " + LANE_DESC[lane] + ".\n\nPick another route in its Route tab (Ctrl+K F).";
	return {
		lane,
		askFirst: ask,
		label: LANE_SHORT[lane],
		active: running,
		halted,
		title: tip
	};
}
function nextStep(inst) {
	const title = inst.title;
	const caps = queryClient.getQueryData(["config"])?.caps;
	if (caps && !caps.git) return null;
	if (!title || inst.status === "loading" || inst.status === "paused") return null;
	if (inst.workspace_missing) return null;
	if (inst.peer_share) return null;
	if (inst.general) return null;
	switch (guidedStage(inst)) {
		case "agent": return {
			label: "Commit…",
			title: "Commit this session's changes — you check the message first. Next: Push, then Open PR",
			run: () => commitSession(title)
		};
		case "interrupt": return {
			label: "Re-commit",
			run: () => commitSession(title)
		};
		case "committed":
			if (inst.has_origin === false) return {
				label: "No remote — add origin…",
				hint: true,
				title: "This repo has no origin remote, so there is nowhere to push.\nRun this in the workspace (click to copy):\n" + NO_ORIGIN_CMD + "\nHTTPS works just as well:\n" + NO_ORIGIN_ALT,
				run: () => copyText(NO_ORIGIN_CMD).then((ok) => {
					toast(ok ? "command copied" : "copy failed — " + NO_ORIGIN_CMD);
				})
			};
			return {
				label: "Push",
				run: () => pushSession(title)
			};
		case "pushed": return hasPrSupport(caps) ? {
			label: "Open PR",
			run: () => makePrSession(title)
		} : {
			label: "Open PR",
			external: true,
			hint: true,
			title: PR_FALLBACK_HINT,
			run: () => makePrSession(title)
		};
		case "pr":
			if (!hasPrSupport(caps)) return inst.pr_url ? {
				label: "Merge on GitHub",
				external: true,
				hint: true,
				title: PR_FALLBACK_HINT,
				run: () => window.open(inst.pr_url, "_blank")
			} : {
				label: "Merge",
				external: true,
				hint: true,
				title: PR_FALLBACK_HINT,
				run: () => mergeSession(title)
			};
			{
				const ms = inst.merge_state;
				if (ms && !ms.can_merge) {
					const why = "This PR cannot be merged yet:\n" + (ms.blockers || []).map((b) => "• " + b).join("\n");
					return inst.pr_url ? {
						label: "Merge blocked",
						external: true,
						hint: true,
						title: why + "\n\nOpens the PR to resolve it.",
						run: () => window.open(inst.pr_url, "_blank")
					} : {
						label: "Merge blocked",
						disabled: true,
						title: why,
						run: () => {}
					};
				}
			}
			return {
				label: "Merge",
				run: () => mergeSession(title)
			};
		case "merged": return inst.pr_url ? {
			label: "View PR",
			external: true,
			run: () => window.open(inst.pr_url, "_blank")
		} : null;
		default: return null;
	}
}
function verdictNote(plan, verify = null) {
	if (verify) return "Verify: " + verifyWords(verify).label;
	if (!plan) return "";
	return "Verify: " + planVerdict(plan).short;
}
function prVerdictConfirm(plan, verify = null) {
	return (verify ? verify.state === "failed" : !!plan && planVerdict(plan).key === "failed") ? REASON_LABEL.verify_failed + " — open the PR anyway?" : "";
}
function cachedPlanFor(inst) {
	const data = queryClient.getQueryData(["test-plans"]);
	if (!inst.title) return null;
	return planForSession$1(data?.plans || [], {
		title: inst.title,
		branch: inst.branch,
		repo: inst.repo
	});
}
function withVerifyVerdict(menu, inst, plan = cachedPlanFor(inst)) {
	const verify = verifyOf(inst);
	const note = verdictNote(plan, verify);
	const confirm = prVerdictConfirm(plan, verify);
	const show = () => openBehaviors({
		planId: verify?.plan || plan?.id,
		title: inst.title,
		branch: plan?.branch || inst.branch || ""
	});
	const exists = !!plan || !!verify;
	return {
		...menu,
		groups: menu.groups.map((g) => g.id !== "ship" ? g : {
			...g,
			items: g.items.flatMap((item) => {
				if (item.key === "checklist") return exists ? [{
					...item,
					key: "verify",
					label: "Verify",
					note: note.replace(/^Verify: /, ""),
					title: "See the steps its agent checked, and where they stand — on its route in the Overview",
					run: show
				}] : [];
				if ((item.key === "pr" || item.key === "merge") && !item.disabled && note) return [{
					...item,
					note: item.note ? item.note + " · " + note : note,
					run: confirm ? () => confirmPop(confirm, "A step on this branch failed — see which, or go ahead.", [{
						label: "Show the steps",
						run: show
					}, {
						label: item.label.replace(/…$/, "") + " anyway",
						primary: true,
						run: () => void item.run()
					}]) : item.run
				}];
				return [item];
			})
		})
	};
}
//#endregion
//#region \0vite/preload-helper.js
var scriptRel = "modulepreload";
var assetsURL = function(dep) {
	return "/" + dep;
};
var seen = {};
var isCssPreloadUrl = function isCssPreloadUrl(url) {
	return url.pathname.endsWith(".css");
};
var preloadOnce = function preloadOnce(seen, href, preload) {
	if (href in seen) return seen[href];
	const promise = preload();
	if (!promise) {
		seen[href] = void 0;
		return;
	}
	const preloadPromise = promise.then(() => {
		seen[href] = void 0;
	}, (err) => {
		seen[href] = void 0;
		throw err;
	});
	seen[href] = preloadPromise;
	return preloadPromise;
};
var __vitePreload = function preload(baseModule, deps, importerUrl) {
	let promise = Promise.resolve();
	if (deps && deps.length > 0) {
		let preloadedHrefs;
		const cspNonceMeta = document.querySelector("meta[property=csp-nonce]");
		const cspNonce = cspNonceMeta?.nonce || cspNonceMeta?.getAttribute("nonce");
		function allSettled(promises) {
			return Promise.all(promises.map((p) => Promise.resolve(p).then((value) => ({
				status: "fulfilled",
				value
			}), (reason) => ({
				status: "rejected",
				reason
			}))));
		}
		function importMetaResolve(specifier) {
			if (import.meta.resolve) return new URL(import.meta.resolve(specifier));
			return new URL(specifier, import.meta.url);
		}
		promise = allSettled(deps.map((depString) => {
			depString = assetsURL(depString, importerUrl);
			const dep = importMetaResolve(depString);
			const isCss = isCssPreloadUrl(dep);
			return preloadOnce(seen, dep.href, () => {
				if (preloadedHrefs === void 0) {
					preloadedHrefs = {
						all: /* @__PURE__ */ new Set(),
						styles: /* @__PURE__ */ new Set()
					};
					const links = document.getElementsByTagName("link");
					for (let i = links.length - 1; i >= 0; i--) {
						const link = links[i];
						preloadedHrefs.all.add(link.href);
						if (link.rel === "stylesheet") preloadedHrefs.styles.add(link.href);
					}
				}
				if ((isCss ? preloadedHrefs.styles : preloadedHrefs.all).has(dep.href)) return;
				const link = document.createElement("link");
				link.rel = isCss ? "stylesheet" : scriptRel;
				if (!isCss) link.as = "script";
				link.crossOrigin = "";
				link.href = dep.href;
				if (cspNonce) link.setAttribute("nonce", cspNonce);
				document.head.appendChild(link);
				if (isCss) return new Promise((res, rej) => {
					const handleSettle = (e) => {
						link.removeEventListener("load", handleSettle);
						link.removeEventListener("error", handleSettle);
						if (e.type === "error") rej(/* @__PURE__ */ new Error(`Unable to preload CSS for ${dep}`));
						else res(e);
					};
					link.addEventListener("load", handleSettle);
					link.addEventListener("error", handleSettle);
				});
			});
		}).filter((p) => p !== void 0));
	}
	function handlePreloadError(err) {
		const e = new Event("vite:preloadError", { cancelable: true });
		e.payload = err;
		window.dispatchEvent(e);
		if (!e.defaultPrevented) throw err;
	}
	return promise.then((res) => {
		for (const item of res || []) {
			if (item.status !== "rejected") continue;
			handlePreloadError(item.reason);
		}
		return baseModule().catch(handlePreloadError);
	});
};
//#endregion
//#region src/lib/hub.ts
var UNDO_MS = 1e4;
function useHub(enabled = true) {
	(0, import_react.useEffect)(bridgeHubEvents, []);
	return useQuery({
		queryKey: ["hub"],
		queryFn: () => api("/api/hub"),
		enabled,
		staleTime: 1e4,
		refetchInterval: 6e4
	});
}
function refreshHub() {
	queryClient.invalidateQueries({ queryKey: ["hub"] });
	queryClient.invalidateQueries({ queryKey: ["hub-devices"] });
}
function useHubDevices(enabled = true) {
	return useQuery({
		queryKey: ["hub-devices"],
		queryFn: async () => {
			try {
				return await api("/api/hub/devices");
			} catch (err) {
				if (err?.status === 404) return {
					self: "",
					devices: []
				};
				throw err;
			}
		},
		enabled,
		staleTime: 15e3,
		refetchInterval: 3e4,
		retry: false
	});
}
function deviceCode(device, id) {
	return "file@" + device + ":" + id;
}
function remoteItems(d) {
	const out = [];
	for (const dev of d?.devices || []) {
		if (dev.state !== "ok") continue;
		for (const r of dev.items) {
			if (r.copy) continue;
			out.push({
				id: deviceCode(dev.device, r.id),
				ref: r.ref,
				name: r.name,
				kind: r.kind,
				mime: r.mime,
				size: r.size,
				sha256: r.sha256,
				by: r.by,
				by_name: r.by_name,
				added: r.added,
				used: r.added,
				note: r.note,
				pinned: false,
				textual: r.textual,
				preview: r.preview,
				path: "",
				expires: null,
				remote: {
					device: dev.device,
					deviceName: dev.name,
					id: r.id,
					tooBig: r.too_big,
					secret: r.secret
				}
			});
		}
	}
	return out;
}
function findByRef(ref, local, remote) {
	const m = /^(?:file|hub)(?:@([A-Za-z0-9-]+))?:([A-Za-z0-9]{4,8})$/i.exec(ref.trim());
	if (!m) return void 0;
	const dev = (m[1] || "").toLowerCase();
	const id = m[2].toLowerCase();
	if (dev) return local.find((i) => i.origin?.device === dev && i.origin.id === id) || remote.find((i) => i.remote?.device === dev && i.remote.id === id);
	const own = local.find((i) => i.id === id);
	if (own) return own;
	const copies = local.filter((i) => i.origin?.id === id);
	if (copies.length) return new Set(copies.map((i) => i.origin.device)).size === 1 ? copies[0] : void 0;
	const there = remote.filter((i) => i.remote?.id === id);
	return there.length === 1 ? there[0] : void 0;
}
function deviceNotes(d) {
	return (d?.devices || []).filter((x) => x.state !== "ok").map((x) => ({
		device: x.device,
		name: x.name,
		state: x.state,
		note: x.note
	}));
}
var REMOTE_THUMB_MAX = 524288;
function hasThumb(it) {
	return it.kind === "image" && (!it.remote || it.size <= REMOTE_THUMB_MAX);
}
async function bringHere(items, opts = {}) {
	const rem = items.filter((i) => i.remote);
	if (!rem.length) return items;
	const from = [...new Set(rem.map((i) => i.remote.deviceName))].join(" and ");
	say((rem.length === 1 ? "Fetching " + rem[0].name : "Fetching " + rem.length + " items") + " from " + from + "…", { ms: 6e4 });
	const got = /* @__PURE__ */ new Map();
	try {
		if (opts.secretOk) for (const it of rem) {
			const rec = await api("/api/hub/devices/fetch", { json: {
				id: it.id,
				secret_ok: true
			} });
			got.set(it.id, rec);
		}
		else {
			const r = await api("/api/hub/batch", { json: {
				action: "fetch",
				ids: rem.map((i) => i.id)
			} });
			for (const row of r.results) {
				const it = rem.find((i) => i.id === row.id);
				if (!it) continue;
				if (row.ok && row.item) got.set(it.id, row.item);
				else if (row.code === "secret") addProblem(it.name + " on " + it.remote.deviceName + " looks like a secret (an env file, key or credential) — it wasn't brought here. Every session here can read Shared files.", void 0, {
					label: "Bring it anyway",
					run: () => void bringHere([it], { secretOk: true }).then((l) => l.length && say("Brought " + it.name + " here as " + l[0].ref))
				});
				else addProblem("Couldn't fetch " + it.name + " from " + it.remote.deviceName + ": " + (row.error || "error"));
			}
		}
	} catch (err) {
		say("Couldn't fetch from " + from + ": " + errMsg(err), { error: true });
		refreshHub();
		return [];
	}
	refreshHub();
	if (got.size === rem.length) hush();
	else if (!got.size) say("Couldn't fetch " + (rem.length === 1 ? rem[0].name : rem.length + " items") + " from " + from + " — why is in Shared files", { error: true });
	else say("Fetched " + got.size + " of " + rem.length + " from " + from + " — why " + (rem.length - got.size) + " couldn't be is in Shared files");
	const out = [];
	for (const i of items) if (!i.remote) out.push(i);
	else if (got.has(i.id)) out.push(got.get(i.id));
	return out;
}
async function saveHere(items) {
	const rem = items.filter((i) => i.remote);
	if (!rem.length) return;
	const got = await bringHere(rem);
	if (got.length) say(got.length === 1 ? "Saved " + got[0].name + " on this device as " + got[0].ref : batchLine(got.length, rem.length, "Saved") + " on this device");
}
var bridged = false;
function bridgeHubEvents() {
	if (bridged) return;
	const ev = typeof window !== "undefined" ? window.mindflock?.events : void 0;
	if (!ev) return;
	bridged = true;
	ev.subscribe("hub.changed", () => refreshHub());
}
var _n = 0;
var useHubUi = create((set, get) => ({
	notice: null,
	problems: [],
	open: false,
	setOpen: (v) => {
		if (v) markHubSeen();
		set(v ? { open: true } : {
			open: false,
			sending: null,
			selected: [],
			wantAdd: false
		});
	},
	toggle: () => get().setOpen(!get().open),
	wantAdd: false,
	openAdd: () => {
		if (!get().open) markHubSeen();
		set({
			open: true,
			sending: null,
			wantAdd: true
		});
	},
	sending: null,
	openSend: (items) => {
		const list = items ? Array.isArray(items) ? items : [items] : [];
		if (!list.length) return set({ sending: null });
		if (!get().open) markHubSeen();
		set({
			sending: list,
			notice: null,
			open: true
		});
	},
	selected: [],
	setSelected: (ids) => set({ selected: ids }),
	insert: null,
	insertInto: (title, text) => set({ insert: {
		title,
		text,
		n: ++_n
	} })
}));
function say(text, opts = {}) {
	const ms = opts.ms ?? (opts.actions?.length ? 9e3 : Math.max(2500, Math.min(7e3, 1200 + text.length * 45)));
	useHubUi.setState({ notice: {
		text,
		error: !!opts.error,
		actions: opts.actions,
		n: ++_n,
		ms
	} });
}
function hush() {
	useHubUi.setState({ notice: null });
}
var _p = 0;
function addProblem(text, raiseTo, confirm) {
	useHubUi.setState((s) => ({ problems: [...s.problems.slice(-3), {
		id: ++_p,
		text,
		raiseTo,
		confirm
	}] }));
}
function dropProblem(id) {
	useHubUi.setState((s) => ({ problems: s.problems.filter((p) => p.id !== id) }));
}
function flashTarget(title) {
	if (typeof document === "undefined") return;
	const sel = "[data-title=\"" + (typeof CSS !== "undefined" && CSS.escape ? CSS.escape(title) : title.replace(/["\\]/g, "\\$&")) + "\"]";
	for (const el of Array.from(document.querySelectorAll(sel))) {
		el.classList.remove("hub-flash");
		el.offsetWidth;
		el.classList.add("hub-flash");
		setTimeout(() => el.classList.remove("hub-flash"), 1800);
	}
}
var SEEN_KEY = "mf_hub_seen";
function hubSeen() {
	try {
		return Number(localStorage.getItem(SEEN_KEY) || 0) || 0;
	} catch {
		return 0;
	}
}
function markHubSeen(now = Date.now() / 1e3) {
	try {
		localStorage.setItem(SEEN_KEY, String(now));
	} catch {}
}
function newCount(items, seen = hubSeen()) {
	return items.filter((i) => i.by !== "you" && i.added > seen).length;
}
function stateWord(activity) {
	const a = String(activity || "");
	if (a === "working") return STATE_WORDS.working.label;
	if (a === "clarify" || a === "ask" || a === "question") return STATE_WORDS.question.label;
	if (a === "limit") return "Waiting on limit";
	if (a === "offline") return STATE_WORDS.offline.label;
	if (a === "starting" || a === "loading") return "Starting";
	return STATE_WORDS.idle.label;
}
function humanSize(n) {
	if (!(n > 0)) return "0 bytes";
	if (n < 1024) return n + (n === 1 ? " byte" : " bytes");
	if (n < 1048576) return (n / 1024).toFixed(n < 10240 ? 1 : 0) + " KB";
	if (n < 1024 ** 3) return (n / 1024 ** 2).toFixed(1) + " MB";
	return (n / 1024 ** 3).toFixed(1) + " GB";
}
function whoLabel(it) {
	if (it.origin) return "from " + (it.origin.name || it.origin.device);
	if (it.by === "session" && it.remote) return "session " + (it.by_name || "?");
	if (it.by === "session") return "session " + displayName(it.by_name || "?");
	if (it.by === "device") return "device " + (it.by_name || "?");
	if (it.by === "phone") return "your phone";
	return "you";
}
function kindLabel(it) {
	if (it.kind === "image") return "Picture";
	if (it.kind === "text") return "Snippet";
	const ext = (it.name.match(/\.([A-Za-z0-9]{1,6})$/) || [])[1];
	return ext ? ext.toUpperCase() + " file" : "File";
}
function expiryLabel(it, now = Date.now() / 1e3) {
	if (it.pinned || !it.expires) return "Pinned — kept until you remove it";
	const d = Math.max(0, (it.expires - now) / 86400);
	if (d < 1) return "Deleted automatically today unless used — Pin to keep";
	return "Deleted automatically in " + Math.ceil(d) + (Math.ceil(d) === 1 ? " day" : " days") + " unless used — Pin to keep";
}
function rawUrl(it, download = false) {
	if (it.remote) return "/api/hub/devices/" + encodeURIComponent(it.remote.device) + "/items/" + encodeURIComponent(it.remote.id) + "/thumb";
	return "/api/hub/items/" + encodeURIComponent(it.id) + "/raw" + (download ? "?download=1" : "");
}
function usageLine(l) {
	return l.count + (l.count === 1 ? " item" : " items") + " · " + humanSize(l.used) + " of " + humanSize(l.quota);
}
function refTokenAt(text, caret) {
	const m = text.slice(0, caret).match(/(^|[\s([{"'`])(file:|hub:)((?:[A-Za-z0-9._-][A-Za-z0-9._ -]{0,39})?)$/i);
	if (!m) return null;
	const prefix = m[2];
	const query = m[3];
	if (/\s\s/.test(query) || query.length > 40) return null;
	return {
		start: caret - query.length - prefix.length,
		prefix,
		query
	};
}
function matchItems(items, query, most = 8) {
	const q = query.trim().toLowerCase();
	if (!q) return items.slice(0, most);
	const byId = items.filter((i) => i.id.startsWith(q));
	const byName = items.filter((i) => !byId.includes(i) && i.name.toLowerCase().includes(q));
	return [...byId, ...byName].slice(0, most);
}
async function addFile(file, opts = {}) {
	const q = new URLSearchParams({
		name: file.name || "pasted",
		source: opts.source || "you"
	});
	if (opts.secretOk) q.set("secret_ok", "1");
	if (opts.note) q.set("note", opts.note);
	const r = await apiRaw("/api/hub/items?" + q.toString(), {
		method: "POST",
		headers: { "Content-Type": "application/octet-stream" },
		body: file
	});
	const body = await r.json().catch(() => null);
	if (!r.ok) throw new ApiError(r.status, body && body.error || "Couldn't add " + file.name, body);
	return body;
}
async function addFiles(files, opts = {}) {
	const out = {
		added: [],
		refused: []
	};
	for (const raw of files) {
		const f = renamePasted(raw);
		try {
			out.added.push(await addFile(f, opts));
		} catch (err) {
			const body = err?.body;
			const raiseTo = body?.code === "too_large" && f.size > 0 ? Math.min(65536, Math.ceil(f.size / 1048576 / 50) * 50 + 50) : void 0;
			out.refused.push({
				file: f,
				error: errMsg(err),
				secret: body?.code === "secret",
				raiseTo
			});
		}
	}
	if (out.added.length) refreshHub();
	return out;
}
function renamePasted(f, now = /* @__PURE__ */ new Date()) {
	if (!/^image\.(png|jpe?g|gif|webp)$/i.test(f.name || "") && f.name) return f;
	const ext = (f.type.split("/")[1] || "png").replace("jpeg", "jpg");
	const hh = (n) => String(n).padStart(2, "0");
	const name = "screenshot-" + hh(now.getHours()) + "-" + hh(now.getMinutes()) + "-" + hh(now.getSeconds()) + "." + ext;
	try {
		return new File([f], name, { type: f.type });
	} catch {
		return f;
	}
}
async function addText(text, name = "") {
	const it = await api("/api/hub/text", { json: {
		text,
		name
	} });
	refreshHub();
	return it;
}
function addedToast(r) {
	if (r.added.length === 1) {
		const it = r.added[0];
		copyText(it.ref);
		const focused = useUi.getState().focused;
		const here = focused && !focused.includes("::") ? focused : "";
		say("Added " + it.name + " — code " + it.ref + " copied to clipboard", here ? { actions: [{
			label: "Put in " + displayName(here) + "'s prompt",
			run: () => void putInPrompt(here, it, "", { focus: true })
		}] } : {});
	} else if (r.added.length > 1) say("Added " + r.added.length + " items to Shared files");
	for (const x of r.refused.filter((x) => !x.secret)) addProblem("Couldn't add " + x.file.name + ": " + x.error, x.raiseTo);
}
async function raiseItemLimit(mb) {
	try {
		await api("/api/settings", { json: { hub: { item_mb: mb } } });
		refreshHub();
		say("Each item can now be up to " + mb + " MB — add the file again");
		return true;
	} catch (err) {
		say("Couldn't raise the limit: " + errMsg(err), { error: true });
		return false;
	}
}
async function rebuildHub() {
	try {
		const r = await api("/api/hub/rebuild", { method: "POST" });
		refreshHub();
		say("Rebuilt the list: " + r.items + (r.items === 1 ? " item" : " items") + " — nothing was lost" + (r.read_again ? ". " + r.read_again + " read again " + (r.read_again === 1 ? "is" : "are") + " kept on this device only — More → Show on my other devices to share one again" : ""));
	} catch (err) {
		say("Couldn't rebuild the list: " + errMsg(err), { error: true });
	}
}
async function copyRef(it) {
	const ok = await copyText(it.ref);
	say(ok ? "Code copied to clipboard — paste " + it.ref + " into any prompt or terminal" : "Couldn't copy — the code is " + it.ref, { error: !ok });
}
async function copyPath(it) {
	const ok = await copyText(it.path);
	say(ok ? "Path of " + it.name + " copied to clipboard" : "Couldn't copy — the path is " + it.path, { error: !ok });
}
async function copyItemText(it) {
	try {
		const r = await api("/api/hub/items/" + encodeURIComponent(it.id) + "/text");
		const ok = await copyText(r.text);
		say(ok ? (r.truncated ? "The first 1 MB of " : "The text of ") + it.name + " copied to clipboard" : "Couldn't copy the text", { error: !ok });
	} catch (err) {
		say("Couldn't copy the text: " + errMsg(err), { error: true });
	}
}
function canCopyImage() {
	return typeof navigator !== "undefined" && !!navigator.clipboard?.write && typeof globalThis.ClipboardItem === "function";
}
async function copyImage(it) {
	try {
		const r = await apiRaw(rawUrl(it));
		if (!r.ok) throw new Error("the image could not be read");
		let blob = await r.blob();
		if (blob.type !== "image/png") blob = await toPng(blob);
		const Item = globalThis.ClipboardItem;
		await navigator.clipboard.write([new Item({ "image/png": blob })]);
		say("The image " + it.name + " copied to clipboard");
	} catch (err) {
		say("Couldn't copy the image here (" + errMsg(err) + ") — use Download, or Copy code", { error: true });
	}
}
async function toPng(blob) {
	const bmp = await createImageBitmap(blob);
	const c = document.createElement("canvas");
	c.width = bmp.width;
	c.height = bmp.height;
	c.getContext("2d").drawImage(bmp, 0, 0);
	return await new Promise((res, rej) => c.toBlob((b) => b ? res(b) : rej(/* @__PURE__ */ new Error("no PNG")), "image/png"));
}
function download(it) {
	const a = document.createElement("a");
	a.href = rawUrl(it, true);
	a.download = it.name;
	a.rel = "noopener";
	document.body.appendChild(a);
	a.click();
	a.remove();
}
async function openQueue(title) {
	useUi.getState().setLastTab(title, "queue");
	const { selectSession } = await __vitePreload(async () => {
		const { selectSession } = await Promise.resolve().then(() => sessionActions_exports);
		return { selectSession };
	}, void 0);
	selectSession(title);
}
function codesOf(items) {
	return items.map((i) => i.ref).join(" ");
}
function itemsWord(items) {
	return items.length === 1 ? items[0].name : items.length + " items";
}
async function putInPrompt(title, its, message = "", opts = {}) {
	const list = Array.isArray(its) ? its : [its];
	if (!list.length) return false;
	const codes = codesOf(list);
	const msg = message.trim();
	const text = msg ? msg + " " + codes : codes + " ";
	const name = displayName(title);
	const what = list.length === 1 ? list[0].ref : list.length + " codes";
	try {
		const r = await instApi(title, "/send", { json: msg ? {
			text,
			dialog_safe: true
		} : {
			text,
			submit: false,
			dialog_safe: true
		} });
		const note = r?.hub_note ? " (" + r.hub_note + ")" : "";
		if (msg && r?.queued) say(name + " is busy — your message with " + what + " is queued; it gets it when it's free" + note, { actions: [{
			label: "Open queue",
			run: () => void openQueue(title)
		}] });
		else if (msg) say("Sent to " + name + " with " + what + note);
		else say(what + (list.length === 1 ? " is" : " are") + " in " + name + "'s prompt — add your words there and press Enter" + note);
		if (opts.focus) {
			useHubUi.getState().setOpen(false);
			const { selectSession } = await __vitePreload(async () => {
				const { selectSession } = await Promise.resolve().then(() => sessionActions_exports);
				return { selectSession };
			}, void 0);
			selectSession(title);
		}
		flashTarget(title);
		return true;
	} catch (err) {
		if (err?.status === 409) {
			useHubUi.getState().insertInto(title, text);
			openQueue(title);
			if (opts.focus) useHubUi.getState().setOpen(false);
			flashTarget(title);
			say(name + " is answering a question — " + what + (list.length === 1 ? " is" : " are") + " in its Queue box; send it from there");
			return true;
		}
		say("Couldn't send " + what + " to " + name + ": " + errMsg(err), { error: true });
		return false;
	}
}
async function copyInto(title, it, path, replace, tell = false) {
	const r = await api("/api/hub/items/" + encodeURIComponent(it.id) + "/copy-to", { json: {
		session: title,
		path,
		replace
	} });
	const name = displayName(title);
	let told = false;
	if (tell) try {
		await instApi(title, "/send", { json: {
			text: "I saved " + it.name + " in your project folder at " + r.path + " (from MindFlock's Shared files; you can read it there).",
			dialog_safe: true
		} });
		told = true;
	} catch {
		told = false;
	}
	flashTarget(title);
	say((r.replaced ? "Replaced " + r.path + " in " + name + "'s folder" : "Saved a copy at " + r.path + " in " + name + "'s folder") + (tell ? told ? " — and told " + name : " — couldn't tell " + name + " (it may be offline)" : ""));
	return r;
}
async function freePath(title, it, path = "") {
	return api("/api/hub/items/" + encodeURIComponent(it.id) + "/free?session=" + encodeURIComponent(title) + (path ? "&path=" + encodeURIComponent(path) : ""));
}
async function updateItem(it, patch) {
	try {
		const r = await api("/api/hub/items/" + encodeURIComponent(it.id), {
			method: "PATCH",
			json: patch
		});
		refreshHub();
		return r;
	} catch (err) {
		say("Couldn't change " + it.name + ": " + errMsg(err), { error: true });
		return null;
	}
}
async function removeItem(it) {
	try {
		await api("/api/hub/items/" + encodeURIComponent(it.id), { method: "DELETE" });
	} catch (err) {
		say("Couldn't remove " + it.name + ": " + errMsg(err), { error: true });
		return;
	}
	refreshHub();
	say("Removed " + it.name + " from Shared files", {
		actions: [{
			label: "Undo",
			run: () => {
				api("/api/hub/items/" + encodeURIComponent(it.id) + "/restore", { method: "POST" }).then(() => {
					refreshHub();
					say("Put " + it.name + " back");
				}).catch((err) => say("Couldn't put it back: " + errMsg(err), { error: true }));
			}
		}],
		ms: UNDO_MS
	});
}
async function batch(action, items, session) {
	const r = await api("/api/hub/batch", { json: {
		action,
		ids: items.map((i) => i.id),
		...session ? { session } : {}
	} });
	refreshHub();
	return r;
}
function batchProblems(r, items, verb) {
	const out = [];
	for (const row of r.results.filter((x) => !x.ok)) {
		const it = items.find((i) => i.id === row.id);
		const line = "Couldn't " + verb + " " + (it ? it.name : row.ref || row.id) + ": " + (row.error || "error");
		out.push(line);
		addProblem(line);
	}
	return out;
}
function batchLine(done, asked, past) {
	if (done === asked) return past + " " + (asked === 1 ? "1 item" : asked + " items");
	return past + " " + done + " of " + asked + " — why " + (asked - done) + " couldn't be is in Shared files";
}
async function pinItems(items, pinned) {
	if (!items.length) return null;
	try {
		const r = await batch(pinned ? "pin" : "unpin", items);
		batchProblems(r, items, pinned ? "pin" : "unpin");
		say(batchLine(r.done, items.length, pinned ? "Pinned" : "Unpinned"), { error: r.failed > 0 && r.done === 0 });
		return r;
	} catch (err) {
		say("Couldn't " + (pinned ? "pin" : "unpin") + " them: " + errMsg(err), { error: true });
		return null;
	}
}
async function removeItems(items) {
	if (!items.length) return null;
	let r;
	try {
		r = await batch("remove", items);
	} catch (err) {
		say("Couldn't remove them: " + errMsg(err), { error: true });
		return null;
	}
	batchProblems(r, items, "remove");
	const gone = items.filter((i) => r.results.some((x) => x.id === i.id && x.ok));
	if (!gone.length) {
		say("Nothing was removed", { error: true });
		return r;
	}
	say(batchLine(gone.length, items.length, "Removed") + " from Shared files", {
		actions: [{
			label: "Undo",
			run: () => {
				batch("restore", gone).then((back) => {
					batchProblems(back, gone, "put back");
					say(batchLine(back.done, gone.length, "Put back"), { error: back.done === 0 });
				}).catch((err) => say("Couldn't put them back: " + errMsg(err), { error: true }));
			}
		}],
		ms: UNDO_MS
	});
	return r;
}
async function copyRefs(items) {
	if (items.length === 1) return copyRef(items[0]);
	const codes = codesOf(items);
	const ok = await copyText(codes);
	say(ok ? items.length + " codes copied to clipboard — paste them into any prompt or terminal" : "Couldn't copy — the codes are " + codes, { error: !ok });
}
async function copyIntoMany(title, items, tell) {
	const r = await batch("copy", items, title);
	const name = displayName(title);
	batchProblems(r, items, "copy");
	const saved = r.results.filter((x) => x.ok && x.path);
	let told = false;
	if (tell && saved.length) {
		const where = saved.map((x) => {
			const it = items.find((i) => i.id === x.id);
			return (it ? it.name + " at " : "") + x.path;
		}).join(", ");
		try {
			await instApi(title, "/send", { json: {
				text: "I saved " + (saved.length === 1 ? "a file" : saved.length + " files") + " in your project folder: " + where + " (from MindFlock's Shared files; you can read them there).",
				dialog_safe: true
			} });
			told = true;
		} catch {
			told = false;
		}
	}
	if (saved.length) flashTarget(title);
	say(batchLine(saved.length, items.length, "Saved copies of") + " in " + name + "'s folder" + (tell && saved.length ? told ? " — and told " + name : " — couldn't tell " + name + " (it may be offline)" : ""), { error: !saved.length });
	return r;
}
function dragSet(it, all, selected) {
	if (!selected.includes(it.id)) return [it];
	const sel = all.filter((i) => selected.includes(i.id));
	return sel.length ? sel : [it];
}
function startDrag(dt, items) {
	setDragItems(dt, items);
}
//#endregion
//#region src/lib/typedPrompt.ts
var EMPTY_LINE = {
	text: false,
	slash: false
};
function typedStep(line, data) {
	let { text, slash } = line;
	let sent = false;
	if (data === "\x1B") return {
		line: EMPTY_LINE,
		sent: false
	};
	const plain = data.replace(/\x1b\[[0-9;?]*[ -/]*[@-~]|\x1bO.|\x1b./g, "");
	for (const ch of plain) if (ch === "\r" || ch === "\n") {
		if (plain.length === 1) {
			if (text && !slash) sent = true;
			text = false;
			slash = false;
		}
	} else if (ch === "" || ch === "") {
		text = false;
		slash = false;
	} else if (ch >= " " && ch !== "") {
		if (!text) slash = ch === "/";
		text = true;
	}
	return {
		line: {
			text,
			slash
		},
		sent
	};
}
var lines = /* @__PURE__ */ new Map();
function noteTyped(title, data) {
	const r = typedStep(lines.get(title) || EMPTY_LINE, data);
	if (r.line.text) lines.set(title, r.line);
	else lines.delete(title);
	if (r.sent) holdWorking(title);
}
//#endregion
//#region src/lib/claudeCopy.ts
var BULLET = /^(\s*)(?:[-*•]|\d{1,3}[.)])\s+/;
var MESSAGE = /^\s*[⏺●❯](?:\s|$)/;
var MARKER = /^\s*[⏺●❯⎿](?:\s|$)/;
var CHROME = /^\s*[─-▟⏵]/;
var QUOTE = /^(\s*)▎(?: |$)/;
var DIFF_LINE = /^\s*\d+\s+[-+ ]\s/;
var CODE_END = /(?:[;{}[(\\]|=>)$/;
var CODE_START = /^(?:[)}\]]|\/\/|#|\.\w)/;
function cpWidth(cp) {
	if (cp >= 4352 && cp <= 4447 || cp >= 11904 && cp <= 42191 && cp !== 12351 || cp >= 44032 && cp <= 55203 || cp >= 63744 && cp <= 64255 || cp >= 65072 && cp <= 65103 || cp >= 65280 && cp <= 65376 || cp >= 65504 && cp <= 65510 || cp >= 127744 && cp <= 129791 || cp >= 131072 && cp <= 262141) return 2;
	return 1;
}
function displayWidth(s) {
	let w = 0;
	for (const ch of s) w += cpWidth(ch.codePointAt(0) || 0);
	return w;
}
function indentOf(row) {
	return row.length - row.trimStart().length;
}
function textIndent(row) {
	const m = BULLET.exec(row);
	return m ? m[0].length : indentOf(row);
}
function unmark(row) {
	return row.replace(/^(\s*)[⏺●❯⎿](?:\s|$)/, (_m, lead) => lead + "  ");
}
function quoteBarCol(row) {
	const m = QUOTE.exec(unmark(row.replace(/\s+$/, "")));
	return m ? m[1].length : -1;
}
function cleanClaudeSelection(text, cols, startCol = 0) {
	if (!text || cols <= 0) return text;
	const raw = text.replace(/\r/g, "").split("\n").map((r) => r.replace(/\s+$/, ""));
	const bars = raw.map(quoteBarCol);
	const quoted = bars.map((b) => b >= 0);
	if (startCol > 0 && !quoted[0] && raw.length > 1 && bars[1] >= 0 && bars[1] < startCol) quoted[0] = true;
	const rows = raw.map(unmark).map((r, i) => bars[i] >= 0 ? r.slice(0, bars[i]) + " " + r.slice(bars[i] + 1) : r);
	const widths = rows.map((r, i) => displayWidth(r) + (i === 0 ? startCol : 0));
	const usable = Math.max(cols, ...widths) - 1;
	const lines = [];
	const lineBars = [];
	const flush = /* @__PURE__ */ new Set();
	let cur = "";
	let curRow = 0;
	let contIndent = 0;
	const joins = (i) => {
		const prev = rows[curRow];
		const row = rows[i];
		if (!cur.trim() || !row.trim()) return false;
		if (quoted[i] !== quoted[curRow]) return false;
		if (MARKER.test(raw[i]) || BULLET.test(row) || DIFF_LINE.test(row)) return false;
		if (CHROME.test(row) || CHROME.test(prev)) return false;
		if (cur.endsWith("…")) return false;
		const ind = indentOf(row);
		if (ind !== contIndent && ind !== 0) return false;
		const next = row.trim();
		const fw = displayWidth(next.split(/\s+/, 1)[0]);
		if (fw >= usable - contIndent) return false;
		if (CODE_END.test(prev) || CODE_START.test(next)) return false;
		const last = [...prev].pop() || "";
		const full = widths[curRow] >= usable || widths[curRow] === usable - 1 && displayWidth(last) === 2;
		if (!prev.trim().includes(" ") && !full) return false;
		return widths[curRow] + 1 + fw > usable;
	};
	rows.forEach((row, i) => {
		if (i > 0 && joins(i)) {
			const next = row.trim();
			const firstWord = next.split(/\s+/, 1)[0];
			const midToken = displayWidth(cur.slice(cur.lastIndexOf(" ") + 1).trimStart()) + displayWidth(firstWord) > usable - contIndent;
			cur += (midToken ? "" : " ") + next;
			curRow = i;
			return;
		}
		if (i > 0) lines.push(cur);
		if (MESSAGE.test(raw[i])) flush.add(lines.length);
		lineBars[lines.length] = bars[i];
		cur = row;
		curRow = i;
		contIndent = i === 0 && startCol > 0 && rows.length > 1 ? indentOf(rows[1]) : textIndent(row);
	});
	lines.push(cur);
	lines.forEach((l, i) => {
		const b = lineBars[i];
		if (b >= 0) lines[i] = l.slice(0, b) + l.slice(b + 2);
	});
	const indents = (startCol > 0 ? lines.slice(1) : lines).filter((l) => l.trim() && !CHROME.test(l)).map(indentOf);
	const common = indents.length ? Math.min(...indents) : 0;
	return lines.map((l, i) => {
		if (!l.trim()) return "";
		if (flush.has(i) || i === 0 && startCol > 0) return l.trimStart();
		return l.slice(Math.min(common, indentOf(l)));
	}).join("\n");
}
//#endregion
//#region src/lib/agentCopy.ts
function runsClaudeCode(session) {
	if (!session) return false;
	try {
		const inst = (queryClient.getQueryData(["instances"]) || []).find((i) => i.title === session);
		return `${inst?.provider || ""} ${inst?.program || ""}`.toLowerCase().includes("claude");
	} catch {
		return false;
	}
}
function agentCopyText(text, session, cols, startCol = 0) {
	return text && runsClaudeCode(session) ? cleanClaudeSelection(text, cols, startCol) : text;
}
//#endregion
//#region src/lib/quoteBlock.ts
function findQuoteBlock(getLine, length, y) {
	const text = (i) => i >= 0 && i < length ? getLine(i) ?? "" : "";
	const bar = quoteBarCol(text(y));
	if (bar < 0) return null;
	const inside = (i) => i >= 0 && i < length && quoteBarCol(text(i)) === bar;
	const step = (from, dir) => {
		let at = from;
		for (;;) if (inside(at + dir)) at += dir;
		else if (!text(at + dir).trim() && inside(at + 2 * dir)) at += 2 * dir;
		else return at;
	};
	const start = step(y, -1);
	const end = step(y, 1);
	const rows = [];
	for (let i = start; i <= end; i++) rows.push(text(i));
	return {
		start,
		end,
		rows,
		cut: start === 0 || end === length - 1
	};
}
function quoteBlockText(block, cols) {
	return cleanClaudeSelection(block.rows.join("\n"), cols).replace(/\n{3,}/g, "\n\n").trim();
}
function loose(s) {
	return s.replace(/[*_`]/g, "").replace(/\s+/g, " ").trim();
}
function quoteProse(lines) {
	const out = [];
	let para = "";
	const flush = () => {
		if (para) out.push(para);
		para = "";
	};
	for (const raw of lines) {
		const line = raw.replace(/\*\*|__|`/g, "").replace(/\s+$/, "");
		if (!line.trim()) {
			flush();
			if (out.length && out[out.length - 1] !== "") out.push("");
			continue;
		}
		if (/^\s*(?:[-*+•]|\d{1,3}[.)])\s+/.test(line)) {
			flush();
			para = line.trimStart();
		} else para = para ? para + " " + line.trim() : line.trim();
	}
	flush();
	return out.join("\n").trim();
}
function quoteFromTranscript(transcript, visible) {
	const want = loose(visible);
	if (!want) return null;
	const quotes = [];
	let cur = null;
	for (const line of transcript.replace(/\r/g, "").split("\n")) {
		const m = /^\s{0,3}>\s?(.*)$/.exec(line);
		if (m) (cur ||= []).push(m[1]);
		else if (cur) {
			quotes.push(cur);
			cur = null;
		}
	}
	if (cur) quotes.push(cur);
	for (let i = quotes.length - 1; i >= 0; i--) if (loose(quotes[i].join(" ")).includes(want)) return quoteProse(quotes[i]);
	return null;
}
//#endregion
//#region src/lib/terminalFont.ts
var TERM_FONT_SIZE_DEFAULT = 13;
var TERM_FONT_SIZE_MIN = 9;
var TERM_FONT_SIZE_MAX = 24;
var TERM_FONT_FAMILY = "\"JetBrains Mono\", ui-monospace, \"Cascadia Code\", Menlo, Consolas, monospace";
var KEY = "cs_term_font_size";
function clampTermFontSize(v) {
	if (v === null || v === void 0 || v === "") return TERM_FONT_SIZE_DEFAULT;
	const n = Math.round(Number(v));
	if (!Number.isFinite(n)) return TERM_FONT_SIZE_DEFAULT;
	return Math.min(TERM_FONT_SIZE_MAX, Math.max(TERM_FONT_SIZE_MIN, n));
}
function readStored() {
	try {
		return clampTermFontSize(localStorage.getItem(KEY));
	} catch {
		return TERM_FONT_SIZE_DEFAULT;
	}
}
var size = readStored();
var listeners = /* @__PURE__ */ new Set();
function termFontSize() {
	return size;
}
function setTermFontSize(v) {
	const next = clampTermFontSize(v);
	if (next === size) return size;
	size = next;
	try {
		localStorage.setItem(KEY, String(next));
	} catch {}
	notify("size");
	return size;
}
function onTermFontChange(cb) {
	listeners.add(cb);
	return () => {
		listeners.delete(cb);
	};
}
function notify(why) {
	for (const cb of [...listeners]) try {
		cb(why);
	} catch {}
}
function restyleTerm(term, why = null) {
	term.options.fontSize = size;
	if (why === "face") {
		term.options.fontFamily = "monospace";
		term.options.fontFamily = TERM_FONT_FAMILY;
	}
}
if (typeof window !== "undefined" && typeof window.addEventListener === "function") window.addEventListener("storage", (e) => {
	if (e.key === KEY) setTermFontSize(e.newValue);
});
if (typeof document !== "undefined" && document.fonts && typeof document.fonts.load === "function") document.fonts.load(`${size}px "JetBrains Mono"`).then((faces) => {
	if (faces.length) notify("face");
}).catch(() => {});
//#endregion
//#region src/lib/wsTerm.ts
var NOT_YET = 4404;
var NOT_READY = 4409;
var PAUSED_CLOSE = 4423;
var HELD_CLOSE = 4424;
var RETRY_MS = [
	700,
	1500,
	3e3
];
var RETRY_MAX_MS = 3e3;
var RETRY_LIMIT = 100;
function retryAfter(code, attempts, reconnect) {
	if (!reconnect || attempts >= RETRY_LIMIT || code === PAUSED_CLOSE || code === HELD_CLOSE) return null;
	if (code === NOT_YET || code === NOT_READY) return RETRY_MS[attempts] ?? RETRY_MAX_MS;
	if (code === 1006 || code === 1001 || attempts === 0) return RETRY_MS[attempts] ?? RETRY_MAX_MS;
	return null;
}
function isStarting(code) {
	return code === NOT_YET || code === NOT_READY;
}
var NOTICE_MS = 3e3;
function showTermNotice(host, text) {
	let el = host.querySelector(":scope > .term-notice");
	if (!el) {
		el = document.createElement("div");
		el.className = "term-notice";
		el.setAttribute("role", "status");
		if (getComputedStyle(host).position === "static") host.style.position = "relative";
		host.appendChild(el);
	}
	el.textContent = text;
	el.classList.remove("gone");
	const prev = el._t;
	if (prev) clearTimeout(prev);
	el._t = setTimeout(() => el.classList.add("gone"), NOTICE_MS);
}
function stallNotice(frame) {
	if (!frame || typeof frame !== "object") return null;
	const j = frame;
	if (j.type !== "stalled") return null;
	if (j.stalled !== true) return "";
	return typeof j.message === "string" && j.message ? j.message : "This agent is stalled on memory";
}
function setTermStall(host, text) {
	let el = host.querySelector(":scope > .term-stall");
	if (!text) {
		el?.remove();
		return;
	}
	if (!el) {
		el = document.createElement("div");
		el.className = "term-stall";
		el.setAttribute("role", "status");
		if (getComputedStyle(host).position === "static") host.style.position = "relative";
		host.appendChild(el);
	}
	el.textContent = text;
}
function controlNotice(frame) {
	if (!frame || typeof frame !== "object") return null;
	const j = frame;
	if (j.type === "readonly") return { notice: typeof j.message === "string" ? j.message : "" };
	if (j.type === "driver") return { notice: null };
	return null;
}
function repaintTerm(term, fit) {
	if (!term) return false;
	try {
		fit?.();
	} catch {}
	try {
		const rows = term.rows;
		if (!(rows > 0)) return false;
		term.refresh(0, rows - 1);
		return true;
	} catch {
		return false;
	}
}
function isShown(el) {
	return !!el && el.clientWidth > 0 && el.clientHeight > 0 && el.offsetParent !== null;
}
var tracked = /* @__PURE__ */ new Set();
function trackRepaint(r) {
	tracked.add(r);
	return () => {
		tracked.delete(r);
	};
}
function repaintShown(items = tracked) {
	let n = 0;
	for (const r of items) try {
		if (!r.shown()) continue;
		r.repaint();
		n++;
	} catch {}
	return n;
}
var REPAINT_EVENT = "mindflock:repaint";
var REPAINT_SETTLE_MS = 300;
function installRepaintTriggers(win, doc, run = () => {
	repaintShown();
}, schedule = {
	frame: (fn) => requestAnimationFrame(() => fn()),
	later: (fn, ms) => setTimeout(fn, ms),
	cancel: (t) => clearTimeout(t)
}) {
	let queued = false;
	let settle;
	const trigger = () => {
		if (doc.hidden) return;
		if (!queued) {
			queued = true;
			schedule.frame(() => {
				queued = false;
				run();
			});
		}
		if (settle !== void 0) schedule.cancel(settle);
		settle = schedule.later(() => {
			settle = void 0;
			run();
		}, REPAINT_SETTLE_MS);
	};
	const winEvents = [
		"focus",
		"pageshow",
		REPAINT_EVENT
	];
	for (const e of winEvents) win.addEventListener(e, trigger);
	doc.addEventListener("visibilitychange", trigger);
	return () => {
		for (const e of winEvents) win.removeEventListener(e, trigger);
		doc.removeEventListener("visibilitychange", trigger);
		if (settle !== void 0) schedule.cancel(settle);
	};
}
function useWsTerm(hostRef, wsPath, interactive, reconnect = false) {
	const [state, setState] = (0, import_react.useState)("connecting");
	(0, import_react.useEffect)(() => {
		const host = hostRef.current;
		if (!host) return;
		const term = new Dl({
			cursorBlink: interactive,
			fontSize: termFontSize(),
			theme: termTheme(),
			disableStdin: !interactive,
			fontFamily: TERM_FONT_FAMILY,
			scrollback: 2e4,
			macOptionClickForcesSelection: true
		});
		const fit = new o();
		term.loadAddon(fit);
		term.open(host);
		const detachFiles = interactive ? attachFileDrop(host, term) : void 0;
		if (interactive) host.title = "Drop or paste a file to hand over its path";
		let ws = null;
		let timer;
		let dead = false;
		let attempts = 0;
		let said = false;
		const doFit = (sendResize) => {
			try {
				fit.fit();
			} catch {
				return;
			}
			if (!sendResize || !ws || ws.readyState !== WebSocket.OPEN) return;
			const size = term.cols + "x" + term.rows;
			if (sentSize === size) return;
			sentSize = size;
			ws.send(JSON.stringify({
				type: "resize",
				cols: term.cols,
				rows: term.rows
			}));
		};
		let sentSize = "";
		const connect = () => {
			if (dead) return;
			const proto = location.protocol === "https:" ? "wss" : "ws";
			const sock = new WebSocket(proto + "://" + location.host + wsPath);
			ws = sock;
			sentSize = "";
			sock.binaryType = "arraybuffer";
			sock.onopen = () => {
				if (dead) return;
				attempts = 0;
				setState("streaming");
				doFit(true);
			};
			sock.onmessage = (ev) => {
				if (typeof ev.data === "string") try {
					const j = JSON.parse(ev.data);
					if (j.type === "error") {
						term.write("\r\n[error] " + j.message + "\r\n");
						return;
					}
					const ctl = controlNotice(j);
					if (ctl) {
						if (ctl.notice) showTermNotice(host, ctl.notice);
						return;
					}
				} catch {
					term.write(ev.data);
				}
				else term.write(new Uint8Array(ev.data));
			};
			sock.onclose = (ev) => {
				if (dead) return;
				const wait = retryAfter(ev.code, attempts, reconnect);
				if (wait === null) {
					setState(ev.code === PAUSED_CLOSE ? "paused" : ev.code === HELD_CLOSE ? "held" : "disconnected");
					return;
				}
				const transient = isStarting(ev.code);
				if (!said) {
					said = true;
					term.write("\r\n\x1B[2mWaiting for the session to start — this takes a moment the first time in a repository.\x1B[0m\r\n");
				}
				setState(transient ? "starting" : "reconnecting");
				timer = setTimeout(connect, wait);
				attempts++;
			};
			sock.onerror = () => {};
		};
		if (interactive) term.onData((d) => {
			if (ws && ws.readyState === WebSocket.OPEN) ws.send(d);
		});
		const obs = new ResizeObserver(() => {
			doFit(true);
			repaintTerm(term);
		});
		obs.observe(host);
		const t = setTimeout(() => doFit(true), 50);
		const unfont = onTermFontChange((why) => {
			restyleTerm(term, why);
			doFit(true);
		});
		const untrack = trackRepaint({
			shown: () => isShown(host),
			repaint: () => repaintTerm(term)
		});
		connect();
		return () => {
			dead = true;
			unfont();
			untrack();
			clearTimeout(t);
			if (timer) clearTimeout(timer);
			obs.disconnect();
			detachFiles?.();
			try {
				ws?.close();
			} catch {}
			term.dispose();
		};
	}, [
		hostRef,
		wsPath,
		interactive,
		reconnect
	]);
	return state;
}
//#endregion
//#region src/lib/termPalette.ts
var ANSI_DARK = {
	black: "#484f58",
	red: "#ff7b72",
	green: "#56d364",
	yellow: "#e3b341",
	blue: "#58a6ff",
	magenta: "#d2a8ff",
	cyan: "#39c5cf",
	white: "#c9d1d9",
	brightBlack: "#8b949e",
	brightRed: "#ffa198",
	brightGreen: "#7ee787",
	brightYellow: "#f2cc60",
	brightBlue: "#a5d6ff",
	brightMagenta: "#e2c5ff",
	brightCyan: "#7fe3eb",
	brightWhite: "#f0f6fc"
};
var ANSI_LIGHT = {
	black: "#24292f",
	red: "#c3212c",
	green: "#116329",
	yellow: "#6f4b00",
	blue: "#0a5fcc",
	magenta: "#7340c8",
	cyan: "#136b72",
	white: "#59616b",
	brightBlack: "#57606a",
	brightRed: "#a40e26",
	brightGreen: "#1a7136",
	brightYellow: "#633c01",
	brightBlue: "#0550ae",
	brightMagenta: "#6639ba",
	brightCyan: "#0f5b61",
	brightWhite: "#424a53"
};
var SELECTION_DARK = "#3a415466";
var SELECTION_LIGHT = "#b9c0d466";
function ansiPalette(light) {
	return light ? ANSI_LIGHT : ANSI_DARK;
}
//#endregion
//#region src/lib/terminals.ts
function cssVar(name, fallback) {
	try {
		return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
	} catch {
		return fallback;
	}
}
function termTheme() {
	const light = document.documentElement.classList.contains("light");
	return {
		background: cssVar("--term-bg", light ? "#ffffff" : "#0f1117"),
		foreground: cssVar("--term-fg", light ? "#1f2430" : "#d7dae3"),
		cursor: cssVar("--accent", "#7d56f4"),
		selectionBackground: light ? SELECTION_LIGHT : SELECTION_DARK,
		...ansiPalette(light)
	};
}
function rethemeAll() {
	const theme = termTheme();
	for (const entry of registry.values()) for (const h of [entry.agent, entry.shell]) if (h) h.term.options.theme = theme;
}
var MOUSE_MODES = [
	1e3,
	1001,
	1002,
	1003,
	1004,
	1005,
	1006,
	1015,
	1016
];
function disableAppMouseReporting(term) {
	try {
		const parser = term.parser;
		if (!parser?.registerCsiHandler) return;
		const swallow = (params) => {
			if (!params || !params.length) return false;
			for (const raw of params) {
				const p = typeof raw === "number" ? raw : raw[0];
				if (MOUSE_MODES.indexOf(p) === -1) return false;
			}
			return true;
		};
		parser.registerCsiHandler({
			prefix: "?",
			final: "h"
		}, swallow);
		parser.registerCsiHandler({
			prefix: "?",
			final: "l"
		}, swallow);
	} catch {}
}
var QUOTE_TIP = "Click the bar to copy this whole quote";
function attachQuoteCopy(host, term, session) {
	let saved = null;
	try {
		term.registerLinkProvider({ provideLinks(y, callback) {
			const buf = term.buffer.active;
			const bar = runsClaudeCode(session) ? quoteBarCol(buf.getLine(y - 1)?.translateToString(true) ?? "") : -1;
			if (bar < 0) return callback(void 0);
			callback([{
				range: {
					start: {
						x: bar + 1,
						y
					},
					end: {
						x: bar + 2,
						y
					}
				},
				text: "▎",
				decorations: {
					pointerCursor: true,
					underline: false
				},
				hover: () => {
					if (saved === null) saved = host.title;
					host.title = QUOTE_TIP;
				},
				leave: () => {
					if (saved !== null) host.title = saved;
					saved = null;
				},
				activate: () => {
					const b = term.buffer.active;
					const top = b.viewportY;
					const block = findQuoteBlock((i) => b.getLine(top + i)?.translateToString(true), term.rows, y - 1 - top);
					const shown = block ? quoteBlockText(block, term.cols) : "";
					if (!block || !shown) return;
					term.clearSelection();
					(block.cut && session ? apiText(`/api/instances/${encodeURIComponent(session)}/history?pane=agent`).then((md) => quoteFromTranscript(md, shown), () => null) : Promise.resolve(shown)).then((text) => copyText(text || shown).then((ok) => {
						if (!ok) toast("Couldn't copy the quote");
						else if (text) toast("Copied quote");
						else toast("Copied the part of the quote on screen");
					}));
				}
			}]);
		} });
	} catch {}
}
function attachCopyOnSelect(host, term, opts) {
	disableAppMouseReporting(term);
	try {
		term.loadAddon(new L((_ev, uri) => window.open(uri, "_blank")));
	} catch {}
	host.title = "Drag to select · release to copy · Ctrl+V / right-click pastes (text or image) · wheel scrolls · Ctrl+Shift+C";
	const interactive = !term.options.disableStdin;
	const session = opts.session;
	if (interactive) {
		host.title += " · drop / paste files to upload";
		attachFileDrop(host, term, session, opts.canSend);
	}
	let captured = "";
	let capturedCol = 0;
	const startCol = () => term.getSelectionPosition()?.start.x ?? 0;
	term.onSelectionChange(() => {
		const s = term.getSelection();
		if (s && s.trim()) {
			captured = s;
			capturedCol = startCol();
		}
	});
	if (opts.agent) attachQuoteCopy(host, term, session);
	const forClipboard = (text, col) => opts.agent ? agentCopyText(text, session, term.cols, col) : text;
	host.addEventListener("copy", (ev) => {
		const live = term.getSelection();
		if (!opts.agent || !live || !live.trim() || !ev.clipboardData) return;
		ev.clipboardData.setData("text/plain", forClipboard(live, startCol()));
		ev.preventDefault();
		ev.stopPropagation();
	}, true);
	function doCopy() {
		const live = term.getSelection();
		const isLive = !!(live && live.trim());
		const sel = forClipboard(isLive ? live : captured, isLive ? startCol() : capturedCol);
		if (sel && sel.trim()) {
			copyText(sel).then((ok) => {
				if (!ok) return;
				if (useHubUi.getState().open) toast("Copied " + sel.length + " chars", { action: {
					label: "Add to Shared files",
					ariaLabel: "Add the selected text to Shared files as a snippet",
					onClick: () => void addText(sel).then((it) => toast("Added a snippet to Shared files — " + it.ref)).catch((err) => toast("Couldn't add it to Shared files: " + errMsg(err)))
				} });
				else toast("Copied " + sel.length + " chars");
			});
			return true;
		}
		return false;
	}
	host.addEventListener("mousedown", (e) => {
		if (e.button === 0) captured = "";
	});
	host.addEventListener("mouseup", (e) => {
		if (e.button === 0) setTimeout(doCopy, 0);
	});
	host.addEventListener("contextmenu", (e) => {
		if (term.options.disableStdin) {
			if (doCopy()) e.preventDefault();
			return;
		}
		e.preventDefault();
		pasteClipboard(term, session, opts.canSend);
	});
	term.attachCustomKeyEventHandler((ev) => {
		const mod = ev.ctrlKey || ev.metaKey;
		if (ev.type === "keydown" && mod && ev.shiftKey && (ev.key === "C" || ev.key === "c")) {
			if (doCopy()) {
				ev.preventDefault();
				return false;
			}
		}
		if (ev.type === "keydown" && mod && !ev.shiftKey && !ev.altKey && (ev.key === "v" || ev.key === "V") && !term.options.disableStdin) return false;
		if (mod && !ev.altKey) {
			const c = ev.code;
			if (c === "Equal" || c === "Minus" || c === "Digit0" || c === "NumpadAdd" || c === "NumpadSubtract" || c === "Numpad0") return false;
		}
		return true;
	});
}
var wheelDamping = 1;
function setWheelDamping(speed) {
	wheelDamping = speed / Math.max(1, Math.round(speed));
}
function attachWheelScroll(host, term, getWs) {
	function cellHeight() {
		return host.getBoundingClientRect().height / (term.rows || 24) || 16;
	}
	function sendWheel(clientX, clientY, up, count) {
		const ws = getWs();
		if (!ws || ws.readyState !== WebSocket.OPEN) return false;
		const rect = host.getBoundingClientRect();
		const cols = term.cols || 80, rows = term.rows || 24;
		const cellW = rect.width / cols || 8, cellH = rect.height / rows || 16;
		const col = Math.max(1, Math.min(cols, Math.floor((clientX - rect.left) / cellW) + 1));
		const row = Math.max(1, Math.min(rows, Math.floor((clientY - rect.top) / cellH) + 1));
		const btn = up ? 64 : 65;
		let seq = "";
		for (let i = 0; i < count; i++) seq += "\x1B[<" + btn + ";" + col + ";" + row + "M";
		ws.send(seq);
		return true;
	}
	let wheelAcc = 0, wheelAt = 0;
	host.addEventListener("wheel", (ev) => {
		if (!ev.deltaY) return;
		const ws = getWs();
		if (!ws || ws.readyState !== WebSocket.OPEN) return;
		const raw = ev.deltaMode === 1 ? ev.deltaY : ev.deltaY / cellHeight();
		const now = ev.timeStamp || performance.now();
		if (now - wheelAt > 250 || wheelAcc && Math.sign(wheelAcc) !== Math.sign(raw)) wheelAcc = 0;
		wheelAt = now;
		wheelAcc += raw * wheelDamping;
		const lines = Math.min(8, Math.floor(Math.abs(wheelAcc)));
		if (lines) {
			const up = wheelAcc < 0;
			wheelAcc += up ? lines : -lines;
			sendWheel(ev.clientX, ev.clientY, up, lines);
		}
		ev.preventDefault();
		ev.stopPropagation();
	}, {
		capture: true,
		passive: false
	});
	host.style.touchAction = "none";
	let touchLast = null;
	let touchScrolling = false;
	host.addEventListener("touchstart", (ev) => {
		if (ev.touches.length !== 1) {
			touchLast = null;
			return;
		}
		touchLast = {
			x: ev.touches[0].clientX,
			y: ev.touches[0].clientY
		};
		touchScrolling = false;
	}, {
		capture: true,
		passive: true
	});
	host.addEventListener("touchmove", (ev) => {
		if (!touchLast || ev.touches.length !== 1) return;
		const t = ev.touches[0];
		const dy = t.clientY - touchLast.y, dx = t.clientX - touchLast.x;
		if (!touchScrolling) {
			if (Math.abs(dy) < 8 || Math.abs(dy) <= Math.abs(dx)) return;
			touchScrolling = true;
		}
		const lines = Math.floor(Math.abs(dy) * 3 / cellHeight());
		if (lines > 0) {
			if (!sendWheel(t.clientX, t.clientY, dy > 0, Math.min(24, lines))) return;
			touchLast = {
				x: t.clientX,
				y: t.clientY
			};
		}
		ev.preventDefault();
		ev.stopPropagation();
	}, {
		capture: true,
		passive: false
	});
	host.addEventListener("touchend", () => {
		touchLast = null;
		touchScrolling = false;
	}, {
		capture: true,
		passive: true
	});
}
var DRAG_EDGE_ZONE = 18;
function dragEdgeAt(y, r, zone = DRAG_EDGE_ZONE) {
	if (y < r.top + zone) return "top";
	if (y > r.bottom - zone) return "bottom";
	return null;
}
function attachDragHistoryGesture(host, fire) {
	const HOLD_MS = 220;
	host.addEventListener("mousedown", (down) => {
		if (down.button !== 0) return;
		let timer;
		const onMove = (ev) => {
			const edge = dragEdgeAt(ev.clientY, host.getBoundingClientRect());
			if (edge && timer === void 0) timer = setTimeout(() => {
				cleanup();
				fire(edge);
			}, HOLD_MS);
			else if (!edge && timer !== void 0) {
				clearTimeout(timer);
				timer = void 0;
			}
		};
		const cleanup = () => {
			if (timer !== void 0) clearTimeout(timer);
			window.removeEventListener("mousemove", onMove, true);
			window.removeEventListener("mouseup", cleanup, true);
		};
		window.addEventListener("mousemove", onMove, true);
		window.addEventListener("mouseup", cleanup, true);
	});
}
var typedAt = /* @__PURE__ */ new Map();
function lastTypedAt(title) {
	return typedAt.get(title) || 0;
}
var KEEPSAKE_MAX = 6;
var KEEPSAKE_MS = 3e3;
var keepsakes = /* @__PURE__ */ new Map();
var keepsakeKey = (title, wsPath) => title + "\0" + wsPath;
function keepsakePlan(order, key, max = KEEPSAKE_MAX) {
	const next = order.filter((k) => k !== key).concat(key);
	const over = Math.max(0, next.length - Math.max(0, max));
	return {
		order: next.slice(over),
		drop: next.slice(0, over)
	};
}
function keepScreen(title, wsPath, el) {
	if (!el) return;
	let snap;
	try {
		snap = el.cloneNode(true);
	} catch {
		return;
	}
	snap.querySelectorAll("textarea").forEach((t) => t.remove());
	snap.setAttribute("aria-hidden", "true");
	snap.classList.add("term-keepsake");
	const key = keepsakeKey(title, wsPath);
	const { drop } = keepsakePlan([...keepsakes.keys()], key);
	keepsakes.delete(key);
	keepsakes.set(key, snap);
	for (const k of drop) keepsakes.delete(k);
}
function forgetScreens(title) {
	for (const k of [...keepsakes.keys()]) if (k.startsWith(title + "\0")) keepsakes.delete(k);
}
function makeTerm(title, wsPath, interactive) {
	const container = document.createElement("div");
	container.className = "term-container";
	const term = new Dl({
		cursorBlink: interactive,
		fontSize: termFontSize(),
		theme: termTheme(),
		disableStdin: !interactive,
		fontFamily: TERM_FONT_FAMILY,
		scrollback: 2e3,
		macOptionClickForcesSelection: true
	});
	const fit = new o();
	term.loadAddon(fit);
	term.open(container);
	const keptScreen = keepsakes.get(keepsakeKey(title, wsPath)) || null;
	let keepsake = null;
	if (keptScreen) {
		keepsake = document.createElement("div");
		keepsake.className = "term-keepsake-box";
		keepsake.appendChild(keptScreen);
	}
	let keepsakeTimer;
	const dropKeepsake = () => {
		if (keepsakeTimer) clearTimeout(keepsakeTimer);
		keepsakeTimer = void 0;
		keepsake?.remove();
		keepsake = null;
	};
	if (keepsake) {
		keepsakes.delete(keepsakeKey(title, wsPath));
		container.insertBefore(keepsake, container.firstChild);
		keepsakeTimer = setTimeout(dropKeepsake, KEEPSAKE_MS);
	}
	attachCopyOnSelect(container, term, {
		session: title,
		agent: wsPath === "/terminal",
		canSend: () => canSend()
	});
	container.addEventListener("focusin", () => handle.resync());
	attachDragHistoryGesture(container, (edge) => {
		let ctx;
		try {
			const buf = term.buffer.active;
			const rows = term.rows || 24;
			const screen = [];
			for (let r = 0; r < rows; r++) screen.push(buf.getLine(buf.viewportY + r)?.translateToString(true) ?? "");
			const p = term.getSelectionPosition();
			const side = edge === "bottom" ? p?.start : p?.end;
			ctx = {
				screen,
				rows,
				row: side ? Math.max(0, Math.min(rows - 1, side.y - buf.viewportY)) : edge === "bottom" ? 0 : rows - 1,
				col: side?.x ?? 0
			};
		} catch {}
		handle.onHistoryDrag?.(term.getSelection() || "", edge, ctx);
	});
	let topRowAt = 0;
	let topRowTimer;
	const emitTopRow = () => {
		if (!handle.onTopRow) return;
		try {
			const buf = term.buffer.active;
			handle.onTopRow(buf.getLine(buf.viewportY)?.translateToString(true) ?? "");
		} catch {}
	};
	const agent = wsPath === "/terminal";
	term.onRender(() => {
		if (agent) try {
			const buf = term.buffer.active;
			const top = buf.getLine(buf.viewportY)?.translateToString(true) ?? "";
			container.classList.toggle("tui-pinned-row", /^\s*[❯>]\s+\S/.test(top));
		} catch {}
		const now = performance.now();
		clearTimeout(topRowTimer);
		if (now - topRowAt > 150) {
			topRowAt = now;
			emitTopRow();
		} else topRowTimer = setTimeout(() => {
			topRowAt = performance.now();
			emitTopRow();
		}, 160);
	});
	let ws = null;
	let sentSize = "";
	let closed = false;
	let booted = false;
	let disposed = false;
	let reconnectAttempt = 0;
	let reconnectTimer;
	let state = "connecting";
	let errorRuns = 0;
	let lastError = "";
	let waitingFor = "";
	let downSince = Date.now();
	let notSentAt = 0;
	const canSend = () => {
		if (ws && ws.readyState === WebSocket.OPEN) return true;
		const now = Date.now();
		if (now - notSentAt > NOT_SENT_THROTTLE_MS) {
			notSentAt = now;
			showTermNotice(container, notSentLine(state, waitingFor));
		}
		return false;
	};
	const handle = {
		term,
		container,
		get state() {
			return state;
		},
		get booted() {
			return booted;
		},
		get error() {
			return lastError;
		},
		get waitingFor() {
			return waitingFor;
		},
		get downSince() {
			return downSince;
		},
		_setState(s) {
			state = s;
			handle.onState?.(s);
			notifyTermStates();
		},
		send(data) {
			if (ws && ws.readyState === WebSocket.OPEN) {
				ws.send(data);
				return true;
			}
			return false;
		},
		resync() {
			sentSize = "";
			handle.doFit();
		},
		doFit() {
			if (!container.clientWidth || !container.clientHeight || container.offsetParent === null) return;
			try {
				fit.fit();
			} catch {
				return;
			}
			if (!ws || ws.readyState !== WebSocket.OPEN) return;
			const size = term.cols + "x" + term.rows;
			if (sentSize === size) return;
			sentSize = size;
			ws.send(JSON.stringify({
				type: "resize",
				cols: term.cols,
				rows: term.rows
			}));
		},
		connect() {
			const proto = location.protocol === "https:" ? "wss" : "ws";
			const path = "/api/instances/" + encodeURIComponent(title) + wsPath + sizeQuery(fit);
			const sock = new WebSocket(proto + "://" + location.host + path);
			sock.binaryType = "arraybuffer";
			ws = sock;
			sentSize = "";
			let attached = false;
			let errorHere = "";
			let memoryHere = false;
			const markAttached = () => {
				if (attached) return;
				attached = true;
				waitingFor = "";
				reconnectAttempt = 0;
				errorRuns = 0;
				lastError = "";
				handle._setState("connected");
			};
			sock.onopen = () => {
				downSince = 0;
				handle.doFit();
			};
			sock.onmessage = (ev) => {
				let control = false;
				if (typeof ev.data === "string") try {
					const t = JSON.parse(ev.data)?.type;
					control = t === "driver" || t === "readonly" || t === "stalled";
				} catch {
					control = false;
				}
				if (!booted && !control) {
					booted = true;
					handle.onBoot?.();
				}
				if (typeof ev.data === "string") try {
					const j = JSON.parse(ev.data);
					if (j.type === "error") {
						errorHere = String(j.message ?? "");
						memoryHere = j.waiting_for_memory === true;
						return;
					}
					const stall = stallNotice(j);
					if (stall !== null) {
						setTermStall(container, stall);
						return;
					}
					const ctl = controlNotice(j);
					if (ctl) {
						if (ctl.notice) showTermNotice(container, ctl.notice);
						return;
					}
				} catch {
					markAttached();
					term.write(ev.data);
				}
				else {
					markAttached();
					term.write(new Uint8Array(ev.data));
				}
				if (keepsake && attached) {
					const mine = keepsake;
					term.write("", () => requestAnimationFrame(() => {
						if (keepsake === mine) dropKeepsake();
					}));
				}
			};
			sock.onclose = (ev) => {
				setTermStall(container, "");
				if (!downSince) downSince = Date.now();
				const code = closed ? void 0 : ev?.code;
				if (closeAction(code) !== "waiting") handle._setState("disconnected");
				if (closed) return;
				if (closeAction(code) === "waiting") {
					dropKeepsake();
					waitingFor = memoryHere ? "memory" : "turn";
					handle._setState("waiting");
					reconnectTimer = setTimeout(() => {
						if (!closed) handle.connect();
					}, WAITING_RETRY_MS);
					return;
				}
				if (errorHere && errorHere !== lastError) term.write("\r\n[error] " + errorHere + "\r\n");
				if (errorHere) lastError = errorHere;
				const action = closeAction(ev?.code);
				if (action !== "retry") {
					dropKeepsake();
					closed = true;
					handle._setState(action);
					if (!booted) {
						booted = true;
						handle.onBoot?.();
					}
					return;
				}
				if (errorHere && !attached) {
					errorRuns += 1;
					if (errorRuns >= ERROR_RETRY_LIMIT) {
						closed = true;
						handle._setState("failed");
						return;
					}
				}
				const n = reconnectAttempt += 1;
				const delay = Math.min(2500, 400 * Math.pow(2, n - 1));
				reconnectTimer = setTimeout(() => {
					if (!closed) handle.connect();
				}, delay);
			};
			sock.onerror = () => handle._setState("error");
		},
		retry() {
			if (disposed) return;
			if (reconnectTimer) clearTimeout(reconnectTimer);
			closed = false;
			errorRuns = 0;
			lastError = "";
			reconnectAttempt = 0;
			if (ws && (ws.readyState === WebSocket.CONNECTING || ws.readyState === WebSocket.OPEN)) return;
			if (state === "failed") {
				downSince = Date.now();
				handle._setState("disconnected");
			}
			handle.connect();
		},
		dispose(keep = false) {
			disposed = true;
			closed = true;
			if (reconnectTimer) clearTimeout(reconnectTimer);
			const hadKeepsake = !!keepsake;
			dropKeepsake();
			if (keep && booted && !hadKeepsake && state === "connected") keepScreen(title, wsPath, term.element);
			try {
				ws?.close();
			} catch {}
			try {
				term.dispose();
			} catch {}
			container.remove();
		}
	};
	if (interactive) {
		term.onData((data) => {
			typedAt.set(title, Date.now());
			if (canSend()) ws.send(data);
			else return;
			if (wsPath === "/terminal") noteTyped(title, data);
		});
		attachWheelScroll(container, term, () => ws);
	}
	return handle;
}
var WAITING_CLOSE = 4410;
var WAITING_RETRY_MS = 5e3;
var ERROR_RETRY_LIMIT = 5;
var UNREACHABLE_MS = 1e4;
var NOT_SENT_THROTTLE_MS = 1500;
function notSentLine(state, waitingFor = "") {
	if (state === "waiting") return (waitingFor === "memory" ? "Waiting to start" : "Waiting its turn") + " — that wasn't sent";
	if (state === "failed" || state === "gone") return "Not connected — that wasn't sent";
	return "Reconnecting — that wasn't sent";
}
function termCover(state, booted, downFor) {
	if (state === "waiting") return "waiting";
	if (state === "failed") return "failed";
	if (state === "connected") return booted ? "none" : "loading";
	if (state === "connecting" || state === "disconnected" || state === "error") {
		if (downFor >= UNREACHABLE_MS) return "unreachable";
		return booted ? "reconnecting" : "loading";
	}
	return "none";
}
function closeAction(code) {
	if (code === 4404 || code === 4409) return "gone";
	if (code === WAITING_CLOSE) return "waiting";
	if (code === PAUSED_CLOSE) return "paused";
	if (code === HELD_CLOSE) return "held";
	return "retry";
}
var registry = /* @__PURE__ */ new Map();
var termStateListeners = /* @__PURE__ */ new Set();
function subscribeTermStates(cb) {
	termStateListeners.add(cb);
	return () => {
		termStateListeners.delete(cb);
	};
}
function notifyTermStates() {
	for (const cb of termStateListeners) cb();
}
function getTerm(title, kind) {
	let entry = registry.get(title);
	if (!entry) {
		entry = {};
		registry.set(title, entry);
	}
	unpark(title);
	let h = entry[kind];
	if (h && (h.state === "paused" || h.state === "held")) {
		h.dispose();
		h = void 0;
	}
	if (!h) {
		h = makeTerm(title, kind === "agent" ? "/terminal" : "/shell", true);
		h.connect();
		entry[kind] = h;
	}
	return h;
}
function sizeQuery(fit) {
	let d;
	try {
		d = fit.proposeDimensions();
	} catch {
		d = void 0;
	}
	if (!d || !Number.isFinite(d.rows) || !Number.isFinite(d.cols) || d.rows < 4 || d.cols < 10) return "";
	return "?rows=" + Math.floor(d.rows) + "&cols=" + Math.floor(d.cols);
}
function peekTerm(title, kind) {
	return registry.get(title)?.[kind];
}
function releaseTerm(title, kind) {
	const entry = registry.get(title);
	const h = entry?.[kind];
	if (!entry || !h) return;
	h.onState = void 0;
	h.onBoot = void 0;
	h.dispose();
	delete entry[kind];
	if (!entry.agent && !entry.shell) registry.delete(title);
	notifyTermStates();
}
function releaseTerms(title, keepScreens = false) {
	unpark(title);
	const h = handoffs.get(title);
	if (h) {
		clearTimeout(h);
		handoffs.delete(title);
	}
	if (!keepScreens) forgetScreens(title);
	const entry = registry.get(title);
	if (!entry) return;
	entry.agent?.dispose(keepScreens);
	entry.shell?.dispose(keepScreens);
	registry.delete(title);
	notifyTermStates();
}
var PARKED_MAX = 3;
var parked = [];
function parkPlan(order, title, max = PARKED_MAX) {
	const next = order.filter((t) => t !== title).concat(title);
	const over = Math.max(0, next.length - Math.max(0, max));
	return {
		order: next.slice(over),
		evict: next.slice(0, over)
	};
}
function leaveGridAction(title, s) {
	if (!s.live.has(title) || s.hidden.has(title)) return "release";
	if (s.popped.has(title)) return "handoff";
	return "park";
}
var HANDOFF_MS = 8e3;
var handoffs = /* @__PURE__ */ new Map();
function handOffTerms(title, stillAway, ms = HANDOFF_MS) {
	if (!registry.has(title) || handoffs.has(title)) return;
	unpark(title);
	handoffs.set(title, setTimeout(() => {
		handoffs.delete(title);
		if (stillAway()) releaseTerms(title);
	}, ms));
}
var LEASE_GRACE_MS = 1500;
var leases = /* @__PURE__ */ new Map();
var leaseTimers = /* @__PURE__ */ new Map();
function leaseTerms(title, graceMs = LEASE_GRACE_MS) {
	leases.set(title, (leases.get(title) || 0) + 1);
	const pending = leaseTimers.get(title);
	if (pending) {
		clearTimeout(pending);
		leaseTimers.delete(title);
	}
	let done = false;
	return () => {
		if (done) return;
		done = true;
		const n = (leases.get(title) || 1) - 1;
		if (n > 0) {
			leases.set(title, n);
			return;
		}
		leases.delete(title);
		leaseTimers.set(title, setTimeout(() => {
			leaseTimers.delete(title);
			if (!leases.has(title)) releaseTerms(title);
		}, graceMs));
	};
}
function unpark(title) {
	const i = parked.indexOf(title);
	if (i >= 0) parked.splice(i, 1);
}
function parkTerms(title) {
	if (!registry.has(title)) return;
	const { order, evict } = parkPlan(parked, title);
	parked.splice(0, parked.length, ...order);
	for (const t of evict) releaseTerms(t, true);
}
function parkedTitles() {
	return parked.slice();
}
onTermFontChange((why) => {
	for (const entry of registry.values()) for (const h of [entry.agent, entry.shell]) {
		if (!h) continue;
		restyleTerm(h.term, why);
		h.doFit();
	}
});
function resyncAll() {
	for (const entry of registry.values()) {
		entry.agent?.resync();
		entry.shell?.resync();
	}
}
if (typeof document !== "undefined") document.addEventListener("visibilitychange", () => {
	if (!document.hidden) resyncAll();
});
function freezeTerm(title, kind) {
	const h = peekTerm(title, kind);
	const el = h?.term.element;
	const host = h?.container.parentElement;
	if (!h || !el || !host) return () => {};
	const snap = el.cloneNode(true);
	const er = el.getBoundingClientRect();
	const hr = host.getBoundingClientRect();
	Object.assign(snap.style, {
		position: "absolute",
		left: `${er.left - hr.left}px`,
		top: `${er.top - hr.top}px`,
		width: `${er.width}px`,
		height: `${er.height}px`,
		zIndex: "3",
		pointerEvents: "none"
	});
	snap.setAttribute("aria-hidden", "true");
	snap.querySelectorAll("textarea").forEach((t) => t.remove());
	if (h.container.classList.contains("tui-pinned-row")) {
		const first = snap.querySelector(".xterm-rows > div");
		if (first) first.style.visibility = "hidden";
	}
	host.appendChild(snap);
	return () => {
		h.term.write("", () => requestAnimationFrame(() => snap.remove()));
	};
}
function focusTerm(title, kind = "agent") {
	peekTerm(title, kind)?.term.focus();
}
function jumpFocusStep(at) {
	if (at.inTarget) return "done";
	if (at.editingElsewhere) return "stop";
	if (at.inOtherTerm) return "blur";
	return at.targetShown ? "done" : "retry";
}
var JUMP_FOCUS_MS = 2e3;
var jumpSeq = 0;
function focusTermAfterJump(title, kind = "agent") {
	if (typeof document === "undefined") return;
	const seq = ++jumpSeq;
	const started = Date.now();
	const step = (first) => {
		if (seq !== jumpSeq) return;
		const el = peekTerm(title, kind)?.term.element || null;
		const active = document.activeElement;
		const inTerm = !!active?.closest?.(".xterm");
		const inTarget = !!(el && active && el.contains(active));
		const tag = active?.tagName || "";
		const editingElsewhere = !first && !inTerm && (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || !!active?.isContentEditable);
		const targetShown = !!(el && el.isConnected && el.getClientRects().length);
		const next = jumpFocusStep({
			inTarget,
			inOtherTerm: inTerm && !inTarget,
			editingElsewhere,
			targetShown
		});
		if (next === "stop") return;
		if (next === "blur") active?.blur();
		if (first || targetShown) peekTerm(title, kind)?.term.focus();
		if (targetShown || inTarget) return;
		if (Date.now() - started < JUMP_FOCUS_MS) setTimeout(() => step(false), 80);
	};
	step(true);
}
//#endregion
//#region src/lib/sessionLabel.ts
function escapeRe(s) {
	return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
function featureBranchName(branch, slug) {
	const m = new RegExp(`^feature/${escapeRe(slug)}/(.+)$`).exec(branch);
	return m ? m[1] : "";
}
function branchTail(branch) {
	const parts = branch.split("/").filter(Boolean);
	return parts.length ? parts[parts.length - 1] : "";
}
var TEMPLATE_RUN_RE = /-(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\d{1,2}(?:-\d{4})?(?:-\d+)?$/;
var PIPELINE_SLUG_RE = /^(?:.+-\d+|\d+-c-\d+)$/;
function splitKind(title) {
	if (TEMPLATE_RUN_RE.test(title)) return null;
	const m = /^(pr|issue)-(.+)$/.exec(title);
	if (!m || !PIPELINE_SLUG_RE.test(m[2])) return null;
	return {
		kind: m[1] === "pr" ? "pr" : "iss",
		slug: m[2]
	};
}
function sessionLabel(title, branch) {
	const plain = {
		text: title,
		kind: "",
		name: "",
		slug: title
	};
	if (!title) return plain;
	const split = splitKind(title);
	const ticketName = split ? "" : featureBranchName(branch, title);
	if (!split && !ticketName) return plain;
	const kind = split ? split.kind : "tix";
	const slug = split ? split.slug : title;
	if (!slug) return plain;
	const name = split ? featureBranchName(branch, title) || branchTail(branch) : ticketName;
	const useName = name && name !== slug && name !== title ? name : "";
	return {
		text: useName ? `(${kind}) ${useName}/${slug}` : `(${kind}) ${slug}`,
		kind,
		name: useName,
		slug
	};
}
//#endregion
//#region src/lib/windowName.ts
function snapshot() {
	const w = globalThis;
	try {
		const list = w.mindflock?.sessions?.();
		return Array.isArray(list) ? list : [];
	} catch {
		return [];
	}
}
function windowName(title) {
	const raw = String(title || "");
	if (!raw) return "";
	const alias = useUi.getState().aliases[raw];
	if (alias) return alias;
	const inst = snapshot().find((i) => i && (i.title === raw || i.display_title === raw));
	if (!inst) return raw;
	return sessionLabel(inst.display_title || inst.title || raw, inst.branch || "").text || raw;
}
function slotNumber(title) {
	const raw = String(title || "");
	if (!raw) return "";
	try {
		const ui = useUi.getState();
		const rail = ui.railOrder;
		if (rail.length) {
			let idx = rail.indexOf(raw);
			if (idx < 0) {
				const inst = snapshot().find((i) => i && i.display_title === raw);
				if (inst) idx = rail.indexOf(inst.title);
			}
			return idx >= 0 && idx < 9 ? String(idx + 1) : "";
		}
		const { rows } = orderedInstances(snapshot().filter((i) => i && !isVerifySession(i) && !i.quiet), ui.order);
		const local = rows.filter((i) => !i.device);
		const remote = rows.filter((i) => i.device);
		const idx = [...local, ...remote].findIndex((i) => i.title === raw || i.display_title === raw);
		return idx >= 0 && idx < 9 ? String(idx + 1) : "";
	} catch {
		return "";
	}
}
function nameTakenBy(title, name) {
	const n = String(name || "").trim();
	if (!n) return "";
	for (const i of snapshot()) {
		const t = i?.title;
		if (!t || t === title || i.device) continue;
		if (n === t || n === windowName(t)) return t;
	}
	return "";
}
function publishWindowName() {
	const w = globalThis;
	w.mindflock = w.mindflock || {};
	w.mindflock.displayName = windowName;
	w.mindflock.slotNumber = slotNumber;
	w.mindflock.openSession = openSession;
}
function openSession(title) {
	if (!title) return;
	selectSession(title, { noKeyboard: true });
}
//#endregion
//#region src/lib/sessionActions.ts
var sessionActions_exports = /* @__PURE__ */ __exportAll({
	CLOSED_UNDO_HINT: () => CLOSED_UNDO_HINT,
	MAX_TITLE_LEN: () => MAX_TITLE_LEN,
	MOVE_MID_TURN: () => MOVE_MID_TURN,
	PR_FALLBACK_HINT: () => PR_FALLBACK_HINT,
	PR_REMEDY: () => PR_REMEDY,
	addPendingSession: () => addPendingSession,
	beginEnd: () => beginEnd,
	branchSession: () => branchSession,
	cleanupMissing: () => cleanupMissing,
	clearStaleAlias: () => clearStaleAlias,
	closeFailedText: () => closeFailedText,
	closeSession: () => closeSession,
	closedToastText: () => closedToastText,
	commitLaneHint: () => commitLaneHint,
	commitNow: () => commitNow,
	commitSession: () => commitSession,
	copySession: () => copySession,
	copyTitle: () => copyTitle,
	deleteConfirmText: () => deleteConfirmText,
	deleteManyConfirmText: () => deleteManyConfirmText,
	deleteMenuTitle: () => deleteMenuTitle,
	deleteSession: () => deleteSession,
	deletedToastText: () => deletedToastText,
	divergedPush: () => divergedPush,
	dockSession: () => dockSession,
	dockView: () => dockView,
	endMany: () => endMany,
	endRefused: () => endRefused,
	endsSettled: () => endsSettled,
	failPendingSession: () => failPendingSession,
	folderInUse: () => folderInUse,
	folderInUseText: () => folderInUseText,
	forgetClosed: () => forgetClosed,
	hasPrSupport: () => hasPrSupport,
	hideSession: () => hideSession,
	ideSession: () => ideSession,
	instances: () => instances,
	keptRunningText: () => keptRunningText,
	landPendingSession: () => landPendingSession,
	makePrSession: () => makePrSession,
	mergeSession: () => mergeSession,
	mergedText: () => mergedText,
	moveErrorText: () => moveErrorText,
	moveRefusal: () => moveRefusal,
	moveSession: () => moveSession,
	moveToRepoSession: () => moveToRepoSession,
	newestEntries: () => newestEntries,
	offerRedZoneOverride: () => offerRedZoneOverride,
	offerUrl: () => offerUrl,
	openMoveSession: () => openMoveSession,
	pauseSession: () => pauseSession,
	popOutCurrent: () => popOutCurrent,
	popOutSession: () => popOutSession,
	popOutView: () => popOutView,
	pushSession: () => pushSession,
	rebaseRemoteAndPush: () => rebaseRemoteAndPush,
	redZoneBreaches: () => redZoneBreaches,
	rememberClosed: () => rememberClosed,
	reopenClosed: () => reopenClosed,
	reopenFromList: () => reopenFromList,
	reopenedManyText: () => reopenedManyText,
	reopenedText: () => reopenedText,
	requireGit: () => requireGit,
	rerunSetup: () => rerunSetup,
	resetStage: () => resetStage,
	resumeSession: () => resumeSession,
	selectRailKey: () => selectRailKey,
	selectSession: () => selectSession,
	selectWindow: () => selectWindow,
	sessionsWord: () => sessionsWord,
	showSetupLog: () => showSetupLog,
	startPendingCreate: () => startPendingCreate,
	submitMakePr: () => submitMakePr,
	trackEnd: () => trackEnd,
	undoLastClose: () => undoLastClose,
	whileEnding: () => whileEnding
});
function caps() {
	return queryClient.getQueryData(["config"])?.caps ?? {
		git: true,
		tailscale: true,
		ticketing: true,
		github: true
	};
}
function ideName() {
	return queryClient.getQueryData(["config"])?.ide_name || "Cursor";
}
function instances() {
	return queryClient.getQueryData(["instances"]) || [];
}
function selectSession(title, opts) {
	const ui = useUi.getState();
	if (title === null) {
		ui.setFocused(null);
		return;
	}
	if (ui.view === "decisions" && !isPopoutWindow() && !opts?.stay) {
		if (!opts?.open && !opts?.voice && pickInDecisions(title) === "shown") return;
		ui.setView("grid");
	} else if (!opts?.stay && isViewPoppedOut("todo") && !isPopoutWindow()) postLink({
		t: "todo",
		target: title,
		pick: true
	});
	if (popoutView() === "todo") {
		postLink({
			t: "select",
			title
		});
		focusMainWindow();
		return;
	}
	if (isPoppedOut(title)) {
		focusPopout(title);
		if (opts?.voice) ui.pulseRail(title);
		return;
	}
	ui.setHidden(title, false);
	const windowKeys = [
		...ui.specialOpen.map((k) => windowKey(k)),
		...ui.verifyPanes.map((t) => windowKey("verify", t)),
		...ui.extPanes.map((p) => windowKey("ext", p.key))
	];
	const visible = computeVisibleSlots(instances().filter((i) => !i.quiet), windowKeys, {
		hidden: ui.hidden,
		viewMode: effectiveViewMode(ui),
		mru: ui.mru,
		order: ui.order,
		poppedOut: poppedOut()
	});
	const focused = ui.focused;
	if (!visible.includes(title) && focused && focused !== title && visible.includes(focused)) {
		const keep = visible.filter((t) => t !== focused);
		const keepMru = ui.mru.filter((t) => keep.includes(t));
		const keepRest = keep.filter((t) => !keepMru.includes(t));
		ui.setOrderlessMru(keepMru.concat(keepRest, [focused], ui.mru.filter((t) => t !== focused && !keep.includes(t))));
	}
	ui.touchMru(title);
	ui.setFocused(title);
	if (opts?.voice) ui.pulseRail(title);
	if (!opts?.noKeyboard) focusTermAfterJump(title);
}
setSessionSelector(selectSession);
function popOutSession(title, at) {
	if (!title || isPoppedOut(title)) {
		if (title) focusPopout(title);
		return;
	}
	const place = at ?? paneScreenRect(title);
	openPopout(title, place).then((ok) => {
		if (ok || !popoutSupported()) return;
		toast("Your browser blocked the new window", {
			duration: 8e3,
			action: {
				label: "Open in new window",
				ariaLabel: "Open " + displayName(title) + " in a new window",
				onClick: () => void openPopout(title, place).then((again) => {
					if (!again) errorPop("Couldn’t open a new window", "Allow pop-ups for this site, then try again.");
				})
			}
		});
	});
}
function popOutView(v, at) {
	if (isViewPoppedOut(v)) {
		focusViewPopout(v);
		return;
	}
	if (!viewPopoutSupported()) return;
	const place = at ?? viewScreenRect(v);
	const after = () => {
		const ui = useUi.getState();
		if (v === "sky" && ui.view === "sky") ui.setView("grid");
		if (v === "todo" && ui.openDialog === "todo") ui.closeDialog();
		if (v === "todo" && ui.view === "decisions") ui.setView("grid");
	};
	openViewPopout(v, place).then((ok) => {
		if (ok) {
			after();
			return;
		}
		toast("Your browser blocked the new window", {
			duration: 8e3,
			action: {
				label: "Open in new window",
				ariaLabel: "Open " + VIEW_LABEL[v] + " in a new window",
				onClick: () => void openViewPopout(v, place).then((again) => {
					if (again) after();
					else errorPop("Couldn’t open a new window", "Allow pop-ups for this site, then try again.");
				})
			}
		});
	});
}
function dockView(v) {
	closeViewPopout(v);
	focusMainWindow();
	const ui = useUi.getState();
	if (v === "sky") ui.setView("sky");
	else ui.openDecisions();
}
function popOutCurrent() {
	const ui = useUi.getState();
	if (ui.openDialog) return;
	if (ui.view === "sky") return popOutView("sky");
	if (ui.view === "decisions") return popOutView("todo");
	if (ui.focused) popOutSession(ui.focused);
}
function viewScreenRect(v) {
	if (typeof document === "undefined") return {};
	const el = document.querySelector(v === "todo" ? "#decisions-view" : "#sky-view");
	return el ? screenRectOf(el) : {};
}
function screenRectOf(el) {
	const r = el.getBoundingClientRect();
	if (!r.width || !r.height) return {};
	const chromeY = Math.max(0, window.outerHeight - window.innerHeight);
	return {
		x: window.screenX + r.left,
		y: window.screenY + chromeY + r.top,
		width: r.width,
		height: r.height
	};
}
function paneScreenRect(title) {
	if (typeof document === "undefined") return {};
	const pane = [...document.querySelectorAll("#grid .pane[data-title]")].find((el) => el.dataset.title === title);
	if (!pane) return {};
	const r = pane.getBoundingClientRect();
	const chromeY = Math.max(0, window.outerHeight - window.innerHeight);
	return {
		x: window.screenX + r.left,
		y: window.screenY + chromeY + r.top,
		width: r.width,
		height: r.height
	};
}
function dockSession(title, place) {
	if (!title) return;
	closePopout(title);
	if (isPoppedOut(title)) usePopouts.getState().drop(title);
	const ui = useUi.getState();
	if (place?.target && place.target !== title) ui.setGridRows(placeInGrid(ui.gridRows, title, place.target, place.side));
	focusMainWindow();
	selectSession(title);
}
function selectWindow(sent) {
	useUi.getState().touchMru(sent);
	requestAnimationFrame(() => {
		for (const pane of document.querySelectorAll(".pane")) if (pane.getAttribute("data-title") === sent) {
			pane.scrollIntoView({
				block: "nearest",
				behavior: "smooth"
			});
			return;
		}
	});
}
function selectRailKey(key) {
	if (key.startsWith("\0")) selectWindow(key);
	else selectSession(key);
}
function requireGit() {
	if (caps().git) return true;
	toast("git is not installed — install git to use diffs, commits and PRs");
	return false;
}
var PR_REMEDY = "add a GitHub token in Settings → Connections → GitHub → Connect, or install the GitHub CLI";
var PR_FALLBACK_HINT = "MindFlock can’t open or merge the PR for you yet — " + PR_REMEDY + ".\nThis still works: it opens GitHub’s prefilled page in your browser instead.";
function mergedText(name, base) {
	return "Merged " + name + (base ? " into " + base : "");
}
function hasPrSupport(c) {
	return (c ?? caps()).github !== false;
}
function offerUrl(url, msg) {
	if (window.open(url, "_blank")) {
		toast(msg, { duration: 6e3 });
		return;
	}
	toast(msg + " — click to open", {
		onClick: () => window.open(url, "_blank"),
		duration: 9e3
	});
}
var closeUndo = [];
function folderInUse(err) {
	if (!(err instanceof ApiError) || err.status !== 409) return null;
	const body = err.body;
	if (!body || body.error !== "folder in use") return null;
	return Array.isArray(body.sessions) ? body.sessions.map(String) : [];
}
function folderInUseText(titles) {
	const names = titles.map((t) => displayName(t));
	return "Folder in use by " + (names.length ? names.join(", ") : "another session") + ". Close those first.";
}
function keptRunningText(result) {
	const n = result?.children?.length || 0;
	if (!n) return null;
	return n === 1 ? "1 worker session kept running" : `${n} worker sessions kept running`;
}
function beginEnd(titles) {
	const ui = useUi.getState();
	const before = titles.map((title) => ({
		title,
		hidden: ui.hidden.has(title),
		focused: ui.focused === title
	}));
	markEnding(titles);
	for (const title of titles) {
		ui.setHidden(title, false);
		if (useUi.getState().focused === title) ui.setFocused(null);
		releaseTerms(title);
	}
	return before;
}
async function endRefused(before) {
	if (!before.length) return;
	await endFailed(before.map((b) => b.title));
	const ui = useUi.getState();
	const live = new Set(instances().map((i) => i.title));
	for (const b of before) {
		if (!live.has(b.title)) continue;
		if (b.hidden) ui.setHidden(b.title, true);
		if (b.focused && !useUi.getState().focused) ui.setFocused(b.title);
	}
}
var endsInFlight = /* @__PURE__ */ new Set();
function trackEnd(request) {
	const done = request.then(() => void 0, () => void 0);
	endsInFlight.add(done);
	done.then(() => endsInFlight.delete(done));
	return request;
}
function endsSettled() {
	return Promise.all([...endsInFlight]).then(() => void 0);
}
var MAX_TITLE_LEN = 120;
async function whileEnding(title, kind, work) {
	const ui = useUi.getState();
	if (ui.ending[title]) return void 0;
	ui.setEnding(title, kind);
	try {
		return await work();
	} finally {
		useUi.getState().setEnding(title, null);
	}
}
async function closeSession(title) {
	if (!title) return;
	await whileEnding(title, "closing", () => closeNow(title));
}
async function closeNow(title) {
	const name = displayName(title);
	const before = beginEnd([title]);
	rememberClosed(title);
	const request = trackEnd(instApi(title, "/close", { method: "POST" }));
	const said = closedToastText(name);
	toast(said, {
		action: {
			label: "Undo",
			onClick: () => void undoLastClose(),
			ariaLabel: "Undo closing “" + name + "”"
		},
		title: CLOSED_UNDO_HINT,
		duration: 7e3
	});
	let r = null;
	try {
		r = await request;
	} catch (err) {
		forgetClosed(title);
		retractToast(said);
		await endRefused(before);
		errorPop("Close failed", closeFailedText(err, name));
		return;
	}
	const kept = keptRunningText(r);
	if (kept) toast(kept, { duration: 5e3 });
	refreshRecentlyClosed();
	await endSettled([title]);
}
function closeFailedText(err, name) {
	if (err instanceof ApiError && err.status === 404) return errMsg(err);
	return "“" + name + "” is still open: " + errMsg(err);
}
async function endOne(kind, title, out) {
	try {
		const r = kind === "close" ? await instApi(title, "/close", { method: "POST" }) : kind === "delete" ? await instApi(title, "/cleanup", { method: "POST" }) : await instApi(title, "", { method: "DELETE" });
		out.done.push(title);
		out.kept += r?.children?.length || 0;
	} catch (err) {
		const held = folderInUse(err);
		if (held) out.inUse.push(...held.filter((x) => !out.inUse.includes(x)));
		out.failed.push({
			title,
			why: held ? folderInUseText(held) : errMsg(err)
		});
	}
}
async function endMany(kind, titles) {
	const out = {
		done: [],
		kept: 0,
		inUse: [],
		failed: []
	};
	const local = titles.filter((t) => !t.includes("::"));
	const work = titles.filter((t) => t.includes("::")).map((t) => endOne(kind, t, out));
	if (local.length) work.push((async () => {
		let r;
		try {
			r = await api("/api/instances/end", { json: {
				titles: local,
				wipe: kind !== "close",
				scrub: kind === "delete"
			} });
		} catch (err) {
			if (err instanceof ApiError && (err.status === 404 || err.status === 405)) {
				await Promise.all(local.map((t) => endOne(kind, t, out)));
				return;
			}
			for (const t of local) out.failed.push({
				title: t,
				why: errMsg(err)
			});
			return;
		}
		for (const e of r?.ended || []) {
			if (!e?.title) continue;
			out.done.push(e.title);
			out.kept += e.children?.length || 0;
		}
		for (const [t, held] of Object.entries(r?.in_use || {})) {
			out.inUse.push(...held.filter((x) => !out.inUse.includes(x)));
			out.failed.push({
				title: t,
				why: folderInUseText(held)
			});
		}
		for (const [t, why] of Object.entries(r?.failed || {})) out.failed.push({
			title: t,
			why: String(why)
		});
		const said = /* @__PURE__ */ new Set([...out.done, ...out.failed.map((f) => f.title)]);
		for (const t of local) if (!said.has(t)) out.failed.push({
			title: t,
			why: "no answer"
		});
	})());
	await trackEnd(Promise.all(work));
	return out;
}
function rememberClosed(title) {
	if (title) closeUndo.push(title);
}
function forgetClosed(title) {
	const at = closeUndo.lastIndexOf(title);
	if (at >= 0) closeUndo.splice(at, 1);
}
function closedToastText(name, kept) {
	return "Closed “" + name + "”" + (kept ? " · " + kept : "");
}
var CLOSED_UNDO_HINT = "Reopen it — click to Undo (Ctrl+Shift+T)";
function deleteConfirmText(inst) {
	if (inst?.in_place) return "Removes this session. Its folder and branch stay as they are; Close keeps the session to reopen.";
	return "Deletes the folder and branch" + (inst?.branch ? " “" + inst.branch + "”" : "") + ", including uncommitted changes. This can't be undone — use Close to keep it.";
}
function deleteMenuTitle(inst) {
	return inst?.in_place ? "Removes it from MindFlock; its folder and branch stay (asks first)" : "Deletes its folder and branch, uncommitted changes included (asks first)";
}
function deleteManyConfirmText(insts) {
	if (insts.length <= 1) return deleteConfirmText(insts[0]);
	const inPlace = insts.filter((i) => i.in_place).length;
	if (inPlace === insts.length) return "Removes these sessions. Their folders and branches stay as they are; Close keeps them to reopen.";
	return "Deletes their folders and branches, including uncommitted changes" + (inPlace ? " (the " + inPlace + " working in place keep theirs)" : "") + ". This can't be undone — use Close to keep them.";
}
async function deleteSession(title, confirmed = false) {
	if (!title) return null;
	if (!confirmed) {
		confirmPop("Delete " + displayName(title) + "?", deleteConfirmText(instances().find((i) => i.title === title)), [{
			label: "Delete",
			primary: true,
			danger: true,
			run: () => void deleteSession(title, true).then((r) => {
				if (r && r !== "done") errorPop("Can't delete " + displayName(title), folderInUseText(r.inUse));
			})
		}]);
		return null;
	}
	return await whileEnding(title, "deleting", () => deleteNow(title)) ?? null;
}
async function deleteNow(title) {
	const name = displayName(title);
	const inPlace = !!instances().find((i) => i.title === title)?.in_place;
	const before = beginEnd([title]);
	const said = deletedToastText(name, inPlace);
	toast(said);
	let r = null;
	try {
		r = await trackEnd(instApi(title, "/cleanup", { method: "POST" }));
	} catch (err) {
		retractToast(said);
		await endRefused(before);
		const held = folderInUse(err);
		if (held) return { inUse: held };
		errorPop("Delete failed", closeFailedText(err, name));
		return null;
	}
	const kept = keptRunningText(r);
	if (kept) toast(kept, { duration: 5e3 });
	await endSettled([title]);
	return "done";
}
function deletedToastText(name, inPlace, kept) {
	return "Deleted " + name + (inPlace ? " — its folder and branch were kept" : " — removing its worktree and branch") + (kept ? " · " + kept : "");
}
var closedWhen = (x) => {
	const n = typeof x.closed_at === "number" ? x.closed_at : Date.parse(x.closed_at);
	return isNaN(n) ? 0 : n;
};
var undoBusy = false;
function newestEntries(list, titles) {
	const out = [];
	for (const t of titles) {
		const ent = list.filter((e) => e.title === t).sort((a, b) => closedWhen(b) - closedWhen(a))[0];
		if (ent) out.push(ent);
	}
	return out;
}
function sessionsWord(n) {
	return n + (n === 1 ? " session" : " sessions");
}
function reopenedManyText(reopened, failed) {
	const head = reopened === 1 ? "Reopened 1 session" : "Reopened " + reopened + " sessions";
	return failed ? head + " · " + failed + " could not be reopened" : head;
}
async function reopenEntry(ent) {
	if (ent.title) clearEnding(ent.title);
	const guess = addPendingSession(ent.title || "session", "", true);
	try {
		const inst = await api("/api/recently-closed/" + encodeURIComponent(ent.id) + "/reopen", { method: "POST" });
		landPendingSession(guess, inst);
		return inst;
	} catch (err) {
		failPendingSession(guess);
		throw err;
	}
}
function reopenedText(title) {
	return "Reopened " + (title ? displayName(title) : "session");
}
async function reopenFromList(ent, onFail) {
	try {
		const inst = await reopenEntry({
			id: ent.id,
			title: ent.title || ""
		});
		refreshRecentlyClosed();
		refreshInstances();
		if (inst?.title) selectSession(inst.title);
		toast(reopenedText(inst?.title || ent.title || ""));
		return inst;
	} catch (err) {
		refreshInstances();
		errorPop("Reopen failed", errMsg(err));
		onFail?.();
		return null;
	}
}
async function reopenClosed(titles) {
	if (!titles.length || undoBusy) return;
	undoBusy = true;
	try {
		await endsSettled();
		let list;
		try {
			const data = await api("/api/recently-closed");
			list = Array.isArray(data) ? data : [];
		} catch (err) {
			errorPop("Reopen failed", errMsg(err));
			return;
		}
		const ents = newestEntries(list, titles);
		for (const t of titles) {
			const at = closeUndo.lastIndexOf(t);
			if (at >= 0) closeUndo.splice(at, 1);
		}
		let ok = 0;
		let failed = titles.length - ents.length;
		const errs = [];
		await Promise.all(ents.map(async (ent) => {
			if (!ent.exists) {
				failed++;
				errs.push(displayName(ent.title) + " — its worktree is gone");
				return;
			}
			try {
				await reopenEntry(ent);
				ok++;
			} catch (err) {
				failed++;
				errs.push(displayName(ent.title) + " — " + errMsg(err));
			}
		}));
		refreshRecentlyClosed();
		await refreshInstances();
		toast(reopenedManyText(ok, failed), failed ? { duration: 5e3 } : void 0);
		if (errs.length) errorPop("Reopen failed for " + sessionsWord(errs.length), errs.join("; "));
	} finally {
		undoBusy = false;
	}
}
async function undoLastClose() {
	if (undoBusy) return;
	undoBusy = true;
	try {
		await endsSettled();
		let list;
		try {
			const data = await api("/api/recently-closed");
			list = Array.isArray(data) ? data : [];
		} catch {
			return;
		}
		if (!list.length) {
			toast("Nothing to reopen");
			return;
		}
		let ent = null;
		while (closeUndo.length && !ent) {
			const t = closeUndo.pop();
			const matches = list.filter((e) => e.title === t).sort((a, b) => closedWhen(b) - closedWhen(a));
			if (matches.length) ent = matches[0];
		}
		if (!ent) ent = [...list].sort((a, b) => closedWhen(b) - closedWhen(a))[0];
		if (!ent) {
			toast("Nothing to reopen");
			return;
		}
		if (!ent.exists) {
			toast("Can’t reopen “" + (ent.title ? displayName(ent.title) : "session") + "” — its worktree is gone", { duration: 5e3 });
			return;
		}
		try {
			const inst = await reopenEntry(ent);
			refreshRecentlyClosed();
			await refreshInstances();
			if (inst?.title) selectSession(inst.title);
			toast("Reopened " + (ent.title ? displayName(ent.title) : "session"));
		} catch (err) {
			errorPop("Reopen failed", errMsg(err));
		}
	} finally {
		undoBusy = false;
	}
}
async function cleanupMissing(title, confirmed = false) {
	if (!title) return;
	if (!confirmed) {
		confirmPop("Delete “" + displayName(title) + "”?", "Its workspace folder no longer exists — this removes the dead session.", [{
			label: "Delete",
			primary: true,
			danger: true,
			run: () => void cleanupMissing(title, true)
		}]);
		return;
	}
	const before = beginEnd([title]);
	let r = null;
	try {
		r = await trackEnd(instApi(title, "", { method: "DELETE" }));
	} catch (err) {
		await endRefused(before);
		const held = folderInUse(err);
		if (held) errorPop("Can't delete " + displayName(title), folderInUseText(held));
		else errorPop("Delete failed", closeFailedText(err, displayName(title)));
		return;
	}
	const kept = keptRunningText(r);
	toast("Session removed" + (kept ? " · " + kept : ""), kept ? { duration: 5e3 } : void 0);
	await endSettled([title]);
}
function clearStaleAlias(title) {
	const ui = useUi.getState();
	if (title && ui.aliases[title]) ui.setAlias(title, "");
}
function addPendingSession(bare, device = "", keepAlias = false) {
	const base = device ? device + "::" + bare : bare;
	const taken = new Set(instances().map((i) => i.title));
	let title = base;
	if (taken.has(base)) {
		let i = 2;
		while (taken.has(base + "-" + i)) i++;
		title = base + "-" + i;
	}
	if (!keepAlias) clearStaleAlias(title);
	const pending = {
		title,
		status: "loading",
		pending_create: true,
		pending_at: Date.now(),
		pending_base: base,
		...device ? {
			device,
			display_title: title.slice(device.length + 2)
		} : {}
	};
	queryClient.setQueryData(["instances"], (prev) => [...prev || [], pending]);
	return title;
}
function startPendingCreate(name, device = "") {
	const n = (name || "").trim();
	if (!n) {
		toast("Creating…");
		return "";
	}
	return addPendingSession(n, device);
}
function landPendingSession(guess, inst) {
	if (!inst?.title) return;
	if (guess.includes("::") && !inst.title.includes("::")) return;
	queryClient.setQueryData(["instances"], (prev) => landPendingRow(prev || [], guess, inst, Date.now()));
}
function failPendingSession(title) {
	queryClient.setQueryData(["instances"], (prev) => (prev || []).filter((i) => !(i.pending_create && i.title === title)));
	dropFromOrder(title);
}
function dropFromOrder(title) {
	const ui = useUi.getState();
	if (title && ui.order.includes(title)) ui.setOrder(ui.order.filter((t) => t !== title));
}
function placeAfter(title, after) {
	const ui = useUi.getState();
	const live = instances().map((i) => i.title);
	if (!live.includes(title) || !live.includes(after)) return;
	const seen = new Set(ui.order);
	const merged = ui.order.concat(live.filter((t) => !seen.has(t)));
	const next = orderWithAfter(merged, title, after);
	if (next !== merged) ui.setOrder(next);
}
function copyTitle(title, taken) {
	const m = /^(.+)-([2-9]|[1-9]\d)$/.exec(title);
	const base = m ? m[1] : title;
	let i = 2;
	while (taken.has(base + "-" + i)) i++;
	return base + "-" + i;
}
async function copySession(title) {
	if (!title) return;
	const titles = instances().map((i) => i.title);
	const guess = addPendingSession(copyTitle(displayName(title), /* @__PURE__ */ new Set([...titles, ...titles.map((t) => displayName(t))])));
	placeAfter(guess, title);
	try {
		const inst = await withMemoryConfirm("a duplicate of " + displayName(title), (anyway) => instApi(title, "/copy", anyway ? { json: { start_anyway: true } } : { method: "POST" }));
		if (inst?.title) clearStaleAlias(inst.title);
		landPendingSession(guess, inst);
		await refreshInstances();
		if (inst?.title) {
			if (inst.title !== guess) dropFromOrder(guess);
			placeAfter(inst.title, title);
			selectSession(inst.title);
		}
	} catch (err) {
		failPendingSession(guess);
		if (!isMemoryCancel(err)) errorPop("Duplicate failed", errMsg(err));
	}
}
async function branchSession(title) {
	if (!title) return;
	const guess = addPendingSession(title + "-branch");
	placeAfter(guess, title);
	try {
		const inst = await withMemoryConfirm("a branch of " + displayName(title), (anyway) => instApi(title, "/branch", anyway ? { json: { start_anyway: true } } : { method: "POST" }));
		if (inst?.title) clearStaleAlias(inst.title);
		landPendingSession(guess, inst);
		await refreshInstances();
		if (inst?.title) {
			if (inst.title !== guess) dropFromOrder(guess);
			placeAfter(inst.title, title);
			selectSession(inst.title);
			toast(`Branched ${displayName(title)} → ${inst.title}` + (inst.carried ? " with its uncommitted changes" : ""), { duration: 4e3 });
		}
	} catch (err) {
		failPendingSession(guess);
		if (!isMemoryCancel(err)) errorPop("Branch failed", errMsg(err));
	}
}
function openMoveSession(title) {
	if (title) useUi.getState().openDialogFor("move", title);
}
var MOVE_MID_TURN = "The agent is mid-turn — tick the box to move anyway";
var MOVE_REFUSALS = {
	working: "The agent is mid-turn — tick the box to move anyway.",
	exists: "Something is already at that path — pick a folder that doesn't exist yet.",
	in_flight: "Its route is running — pause it first, or tick the box to move anyway.",
	remote: "That session lives on another device — move it from there.",
	bad_dest: "Give a full path to a new folder outside the session's own.",
	unknown_session: "MindFlock couldn't find that session — it may have just been removed."
};
function moveRefusal(err) {
	if (!(err instanceof ApiError)) return "";
	const body = err.body;
	for (const v of [body?.error, body?.code]) if (typeof v === "string" && v in MOVE_REFUSALS) return v;
	return "";
}
function moveErrorText(err) {
	const code = moveRefusal(err);
	const msg = errMsg(err);
	return code && (!msg || msg === code) ? MOVE_REFUSALS[code] : msg;
}
async function moveSession(title, dest, force = false) {
	const name = windowName(title);
	let r = null;
	try {
		r = await instApi(title, "/move", {
			method: "POST",
			json: {
				dest,
				force
			}
		});
	} catch (err) {
		const refusal = moveRefusal(err);
		const message = moveErrorText(err);
		if (!(refusal === "working" && !force)) errorPop(`Moving “${name}” failed`, message);
		return {
			ok: false,
			refusal,
			message
		};
	}
	markMoving(title);
	toast(`Moving “${name}”…`);
	return {
		ok: true,
		to: r?.to || dest
	};
}
async function moveToRepoSession(title, repo, force = false) {
	const name = windowName(title);
	let r = null;
	try {
		r = await instApi(title, "/move-to-repo", {
			method: "POST",
			json: {
				repo_path: repo,
				force
			}
		});
	} catch (err) {
		const refusal = moveRefusal(err);
		const message = moveErrorText(err);
		if (!(refusal === "working" && !force)) errorPop(`Moving “${name}” into a repo failed`, message);
		return {
			ok: false,
			refusal,
			message
		};
	}
	markMoving(title);
	toast(`Moving “${name}” into ${repo.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || repo}…`);
	return {
		ok: true,
		to: r?.to || repo
	};
}
function commitSession(title) {
	if (!requireGit() || !title) return;
	useUi.getState().openDialogFor("commit", title);
}
async function commitNow(title, message, proceedAnyway = false) {
	await instApi(title, "/commit", { json: {
		message,
		...proceedAnyway ? { proceed_anyway: true } : {}
	} });
}
function redZoneBreaches(err) {
	if (!(err instanceof ApiError) || err.status !== 409) return null;
	const body = err.body;
	const list = body && Array.isArray(body.red_zone_breaches) ? body.red_zone_breaches : null;
	return list && list.length ? list : null;
}
function offerRedZoneOverride(title, verb, breaches, retry) {
	const n = breaches.length;
	const shown = breaches.slice(0, 5).map((b) => b.path + (b.pattern && b.pattern !== b.path ? " (" + b.pattern + ")" : "")).join(" · ");
	const green = breaches.every((b) => b.kind === "green");
	errorPop(green ? `${verb} blocked — changes outside the green zone` : `${verb} blocked — red zone changed`, `${displayName(title)} changed ${n} ${green ? "file" + (n === 1 ? "" : "s") + " outside its scope" : "protected file" + (n === 1 ? "" : "s")}: ${shown}` + (n > 5 ? ` · and ${n - 5} more` : "") + ". Revert them (the agent can: “revert your changes to …”), or override for this " + verb.toLowerCase() + " only.", [{
		label: "Open map",
		run: () => useUi.getState().openMap(title, {
			section: "breaches",
			path: breaches[0]?.path
		})
	}, {
		label: verb + " anyway",
		primary: true,
		title: "Override the zone gate for this one " + verb.toLowerCase(),
		run: retry
	}]);
}
function divergedPush(err) {
	if (!(err instanceof ApiError) || err.status !== 409) return null;
	const b = err.body;
	if (!b || typeof b !== "object" || b.diverged !== true) return null;
	return {
		error: String(b.error || err.message),
		remote: String(b.remote || "origin"),
		branch: String(b.branch || ""),
		behind: Number(b.behind) || 0,
		authors: Array.isArray(b.authors) ? b.authors.map(String) : []
	};
}
async function rebaseRemoteAndPush(title, remote, force = false, overrideRedZones = false) {
	try {
		const r = await instApi(title, "/rebase-remote", { json: { remote } });
		if (r?.row?.title) patchInstance(title, r.row);
	} catch (err) {
		errorPop("Rebase stopped — nothing changed", displayName(title) + ": " + errMsg(err));
		freshStage(title);
		return;
	}
	await pushSession(title, force, overrideRedZones);
}
var commitLaneHint = /* @__PURE__ */ new Map();
async function pushSession(title, force = false, overrideRedZones = false, leaveUncommitted = false) {
	if (!title || !requireGit()) return;
	const warn = leaveUncommitted ? null : pushWarning(instances().find((i) => i.title === title), displayName(title));
	if (warn) {
		confirmPop(warn.title, warn.detail, [{
			label: COMMIT_AND_PUSH,
			primary: true,
			title: "Write the commit message; it commits, then pushes",
			run: () => {
				commitLaneHint.set(title, "push");
				commitSession(title);
			}
		}, {
			label: PUSH_COMMITTED_ONLY,
			title: "Push the commits there are; the uncommitted changes stay here",
			run: () => void pushSession(title, force, overrideRedZones, true)
		}], "Cancel");
		return;
	}
	selectSession(title, { noKeyboard: true });
	markStep(title, "push");
	try {
		const body = {};
		if (force) body.force = true;
		if (overrideRedZones) body.override_red_zones = true;
		await instApi(title, "/push-branch", { json: body });
	} catch (err) {
		const rz = redZoneBreaches(err);
		const div = divergedPush(err);
		if (div) {
			clearStep(title);
			const where = div.remote + "/" + div.branch;
			confirmPop("Push blocked — " + where + " moved on", displayName(title) + ": " + div.error + ". Rebase its commits onto " + where + " and push?", [{
				label: "Rebase onto " + where + " and push",
				primary: true,
				title: "git pull --rebase " + div.remote + " " + div.branch + ", then push (never a force-push)",
				run: () => void rebaseRemoteAndPush(title, div.remote, force, overrideRedZones)
			}], "Cancel");
		} else if (rz) {
			clearStep(title);
			offerRedZoneOverride(title, "Push", rz, () => void pushSession(title, force, true, true));
		} else if (err.message === "checks haven't passed for this commit") {
			clearStep(title);
			errorPop("Push blocked — checks haven't passed", displayName(title) + "'s commit has no passing check run (see the Checks failed chip on its row). Override for this push only?", [{
				label: "Push anyway",
				primary: true,
				title: "Push " + displayName(title) + " past the check gate",
				run: () => void (overrideRedZones ? pushSession(title, true, true, true) : pushSession(title, true, false, true))
			}]);
			return;
		} else {
			clearStep(title);
			errorPop("Push failed", errMsg(err));
		}
	}
	freshStage(title);
}
async function resetStage(title, opts) {
	if (!title || !requireGit()) return;
	markLoopReset(title);
	try {
		const r = await instApi(title, "/reset-stage", { method: "POST" });
		if (r?.row?.title) patchInstance(title, r.row);
		const cleared = r?.cleared || [];
		if (!opts?.quiet) toast("Back to idle" + (cleared.length ? " — also cleared " + cleared.join(" + ") : ""));
	} catch (err) {
		clearLoopReset(title);
		toast("Could not reset this session: " + errMsg(err), { duration: 6e3 });
	}
}
async function ideSession(title, quiet = false) {
	if (!title) return;
	try {
		await instApi(title, "/ide", { method: "POST" });
	} catch (err) {
		if (quiet) toast(ideName() + ": " + errMsg(err), { duration: 7e3 });
		else errorPop(ideName() + " failed", errMsg(err));
	}
}
function makePrSession(title) {
	if (!title || !requireGit()) return;
	const block = prBlock(instances().find((i) => i.title === title), displayName(title));
	if (block) {
		errorPop(block.title, block.detail);
		return;
	}
	useUi.getState().openDialogFor("make-pr", title);
}
async function submitMakePr(title, base, overrideRedZones = false) {
	if (!title || !requireGit()) return;
	markStep(title, "pr");
	try {
		const body = {};
		if (base) body.base = base;
		if (overrideRedZones) body.override_red_zones = true;
		const r = await instApi(title, "/make-pr", { json: body });
		if (r && r.ok === false) {
			clearStep(title);
			const msg = r.message || PR_REMEDY;
			if (r.compare_url) offerUrl(r.compare_url, "Opened GitHub’s compare page — " + msg);
			else errorPop("Pull request not opened", displayName(title) + ": " + msg, [{
				label: "Open Settings › Connections",
				primary: true,
				run: () => openSettings("connections")
			}]);
		} else {
			const said = (r?.note ? "PR already open for " : "Opened PR for ") + displayName(title) + (r?.base_note ? ". " + r.base_note : "");
			if (r?.url) offerUrl(r.url, said);
			else toast(said);
			await resetStage(title, { quiet: true });
		}
	} catch (err) {
		clearStep(title);
		const rz = redZoneBreaches(err);
		if (rz) offerRedZoneOverride(title, "Open PR", rz, () => void submitMakePr(title, base, true));
		else errorPop("Open PR failed", errMsg(err));
	}
	await freshStage(title);
}
async function mergeSession(title, overrideRedZones = false, confirmed = false) {
	if (!title || !requireGit()) return;
	if (!overrideRedZones && !confirmed) {
		confirmPop("Merge this PR?", displayName(title) + "'s pull request merges on GitHub — this can't be undone from MindFlock.", [{
			label: "Merge PR",
			primary: true,
			run: () => void mergeSession(title, false, true)
		}]);
		return;
	}
	markStep(title, "merge");
	try {
		const r = await instApi(title, "/merge-pr", overrideRedZones ? { json: { override_red_zones: true } } : { method: "POST" });
		if (r && r.ok === false) {
			const msg = r.message || PR_REMEDY;
			if (r.pr_url) offerUrl(r.pr_url, "Opened the PR on GitHub to merge there — " + msg);
			else toast(msg, { duration: 9e3 });
		} else toast(mergedText(displayName(title), r?.base));
	} catch (err) {
		clearStep(title);
		const rz = redZoneBreaches(err);
		if (rz) offerRedZoneOverride(title, "Merge", rz, () => void mergeSession(title, true));
		else errorPop("Merge failed", errMsg(err));
	}
	await freshStage(title);
}
async function rerunSetup(title) {
	if (!title) return;
	try {
		await instApi(title, "/setup/rerun", { method: "POST" });
		toast("Worktree setup re-running — watch the setup chip");
	} catch (err) {
		errorPop("Setup re-run failed", errMsg(err));
	}
	await refreshInstances();
}
async function showSetupLog(title) {
	if (!title) return;
	try {
		const d = await instApi(title, "/setup?lines=40");
		const st = d.status || {};
		confirmPop("Worktree setup log", (st.state === "failed" ? "Setup didn't finish" + (st.error ? ": " + st.error : "") + "\n\n" : "") + ((d.log || "").trim() || "(the log is empty)"), [], "Close");
	} catch (err) {
		errorPop("Couldn't read the setup log", errMsg(err));
	}
}
function hideSession(title) {
	if (!title) return;
	const ui = useUi.getState();
	if (ui.hidden.has(title)) {
		ui.setHidden(title, false);
		return;
	}
	ui.setHidden(title, true);
	if (ui.focused === title) ui.setFocused(null);
	toast("Hid " + (ui.aliases[title] || title), {
		action: {
			label: "Undo",
			onClick: () => useUi.getState().setHidden(title, false),
			ariaLabel: "Undo hiding “" + (ui.aliases[title] || title) + "”"
		},
		duration: 5e3
	});
}
async function pauseSession(title) {
	if (!title) return;
	holdStatus(title, "paused");
	try {
		await instApi(title, "/pause", { method: "POST" });
	} catch (err) {
		releaseStatus(title);
		errorPop("Pause failed", errMsg(err));
	}
	await refreshInstances();
}
async function resumeSession(title) {
	if (!title) return;
	try {
		await withMemoryConfirm(displayName(title), (anyway) => {
			holdStatus(title, "loading", [
				"loading",
				"running",
				"ready"
			]);
			return instApi(title, "/resume", anyway ? { json: { start_anyway: true } } : { method: "POST" });
		});
	} catch (err) {
		releaseStatus(title);
		if (!isMemoryCancel(err)) errorPop("Resume failed", errMsg(err));
	}
	await refreshInstances();
}
//#endregion
//#region src/lib/order.ts
var obj$2 = (v) => v && typeof v === "object" ? v : {};
var str$2 = (v) => typeof v === "string" ? v : "";
var strs = (v) => Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
var num$1 = (v) => typeof v === "number" && Number.isFinite(v) ? v : null;
function normFence(v) {
	if (!v || typeof v !== "object") return null;
	const o = obj$2(v);
	const only = strs(o.only);
	const keep_out = strs(o.keep_out);
	if (!only.length && !keep_out.length) return null;
	return {
		only,
		keep_out,
		reason: str$2(o.reason),
		by: str$2(o.by)
	};
}
function normCard(v) {
	const o = obj$2(v);
	const title = str$2(o.title);
	if (!title) return null;
	const why = {};
	for (const [k, w] of Object.entries(obj$2(o.why))) if (typeof w === "string") why[k] = w;
	return {
		title,
		state: str$2(o.state) || "held",
		word: str$2(o.word),
		detail: str$2(o.detail),
		after: strs(o.after),
		why,
		fence: normFence(o.fence),
		released_at: num$1(o.released_at),
		ended_at: num$1(o.ended_at),
		planned: o.planned === true
	};
}
function normOrder(v) {
	if (!v || typeof v !== "object") return null;
	const o = obj$2(v);
	const steps = (Array.isArray(o.steps) ? o.steps : []).map((s, i) => {
		const so = obj$2(s);
		const workers = (Array.isArray(so.workers) ? so.workers : []).map(normCard).filter((c) => !!c);
		return {
			n: num$1(so.n) ?? i + 1,
			workers
		};
	}).filter((s) => s.workers.length > 0);
	if (!steps.length) return null;
	return {
		mode: str$2(o.mode) || "parallel",
		max_parallel: num$1(o.max_parallel) ?? 0,
		cap: num$1(o.cap) ?? 0,
		steps
	};
}
function modeLine(o) {
	const parts = [];
	if (o.mode === "serial") parts.push("One at a time");
	else if (o.cap > 0) parts.push("Up to " + o.cap + " at a time");
	if (o.steps.length > 1 && o.mode !== "serial") parts.push("in " + o.steps.length + " steps");
	if (!parts.length) parts.push("All at once");
	const s = parts.join(", ");
	return s.charAt(0).toUpperCase() + s.slice(1);
}
function cardTone(c) {
	if (c.state === "done") return "ok";
	if (c.state === "running") return "work";
	if (c.state === "stopped") return "bad";
	return "idle";
}
function overlapLines(c, nameOf = (t) => t) {
	const out = [];
	for (const [t, w] of Object.entries(c.why || {})) if (w.startsWith("overlap: ")) out.push("same files as " + nameOf(t) + " (" + w.slice(9) + ")");
	return out;
}
function fenceChips(f) {
	if (!f) return [];
	return [...f.only.map((p) => ({
		kind: "only",
		text: "only " + p
	})), ...f.keep_out.map((p) => ({
		kind: "out",
		text: "⛔ " + p
	}))];
}
function stepCaption(i, cards, o) {
	const base = "Step " + (i + 1);
	if (cards < 2) return base;
	if (o.cap > 0 && cards > o.cap) return base + " · " + o.cap + " at a time";
	return base + " · together";
}
function orderWorthShowing(o) {
	if (!o || !o.steps.length) return false;
	if (o.steps.length > 1 || o.cap > 0 || o.mode === "serial") return true;
	return o.steps.some((s) => s.workers.some((c) => !!c.fence || c.state === "held" || c.planned));
}
var TERMINAL_OK = /* @__PURE__ */ new Set(["shipped", "integrated"]);
var TERMINAL = /* @__PURE__ */ new Set([
	"shipped",
	"integrated",
	"failed",
	"cancelled",
	"skipped"
]);
function runStages(run) {
	const tasks = (run.tasks || []).filter((t) => t.state !== "cancelled" || !!t.title);
	const n = tasks.length;
	const sf = run.mode === "same_folder";
	const st = run.state;
	const planning = st === "planning" || st === "plan_ready";
	const out = [];
	if (run.split) {
		const pieces = run.plan?.pieces?.length || 0;
		out.push({
			key: "plan",
			label: "Plan",
			how: "the lead proposes, you approve",
			state: st === "planning" ? "now" : st === "plan_ready" ? "now" : "done",
			detail: st === "planning" ? "the lead is reading the code" : st === "plan_ready" ? pieces + " workers — needs you" : pieces ? pieces + " workers" : ""
		});
	}
	const working = tasks.filter((t) => !TERMINAL.has(t.state) && t.state !== "queued" && t.state !== "integrating").length;
	const queued = tasks.filter((t) => t.state === "queued").length;
	const finishedWork = tasks.filter((t) => TERMINAL.has(t.state) || t.state === "integrating").length;
	const failed = tasks.filter((t) => t.state === "failed").length;
	const cap = Number(run.concurrency) || 0;
	out.push({
		key: "pieces",
		label: run.split ? "Workers" : "Tasks",
		how: sf ? "together, in this folder" : cap && n > cap ? "together, " + cap + " at a time" : "together",
		state: planning ? "next" : failed ? "bad" : n && finishedWork === n ? "done" : n ? "now" : "next",
		detail: n ? [
			finishedWork + " of " + n + " done",
			working ? working + " working" : "",
			queued ? queued + " queued" : ""
		].filter(Boolean).join(" · ") : ""
	});
	const merged = tasks.filter((t) => TERMINAL_OK.has(t.state)).length;
	const merging = tasks.filter((t) => t.state === "integrating").length;
	out.push({
		key: "merge",
		label: sf ? "Commit each" : "Merge back",
		how: "one at a time",
		state: planning || !n ? "next" : merged === n ? "done" : merging || merged ? "now" : "next",
		detail: n && !planning ? merged + " of " + n + (sf ? " committed" : " merged") : ""
	});
	const check = run.check?.state || "none";
	out.push({
		key: "check",
		label: "Check",
		how: "the whole branch",
		state: check === "ok" || check === "skipped" ? "done" : check === "failed" ? "bad" : check === "running" || check === "pending" ? "now" : "next",
		detail: check === "ok" ? run.check?.summary || "passed" : check === "failed" ? run.check?.summary || "failed" : check === "skipped" ? "no check command" : ""
	});
	const rel = run.release?.state || "none";
	out.push({
		key: "release",
		label: "One PR",
		how: "you release it",
		state: rel === "done" || rel === "handoff" ? "done" : rel === "failed" ? "bad" : rel === "releasing" || st === "release_ready" ? "now" : "next",
		detail: rel === "done" ? run.release?.pr_url ? "opened" : "released" : st === "release_ready" ? "needs you" : ""
	});
	return out;
}
//#endregion
//#region src/lib/thread.ts
var obj$1 = (v) => v && typeof v === "object" && !Array.isArray(v) ? v : {};
var str$1 = (v, d = "") => typeof v === "string" ? v : v == null ? d : String(v);
var num = (v) => {
	const n = Number(v);
	return Number.isFinite(n) ? n : 0;
};
var strOrNull = (v) => {
	const s = typeof v === "string" ? v.trim() : "";
	return s ? s : null;
};
function normReport(v) {
	const o = obj$1(v);
	if (!Object.keys(o).length) return null;
	return {
		id: str$1(o.id),
		status: str$1(o.status),
		summary: str$1(o.summary),
		ts: num(o.ts)
	};
}
function normDiffStat(v) {
	if (!v || typeof v !== "object") return null;
	return v;
}
function normMember(v) {
	const o = obj$1(v);
	const title = str$1(o.title).trim();
	if (!title) return null;
	return {
		title,
		role: str$1(o.role, "child"),
		status: str$1(o.status),
		activity: str$1(o.activity, "idle"),
		activity_since: num(o.activity_since),
		branch: str$1(o.branch),
		diff_stat: normDiffStat(o.diff_stat),
		created_at: num(o.created_at),
		last_report: normReport(o.last_report),
		base_sha: strOrNull(o.base_sha)
	};
}
function normFinished(v) {
	const o = obj$1(v);
	const title = str$1(o.title).trim();
	if (!title) return null;
	return {
		title,
		branch: str$1(o.branch),
		created_at: num(o.created_at),
		ended_at: num(o.ended_at),
		how: str$1(o.how, "deleted"),
		stage: str$1(o.stage),
		pr_url: str$1(o.pr_url),
		diff_stat: normDiffStat(o.diff_stat),
		last_report: normReport(o.last_report)
	};
}
function normItem(v) {
	const o = obj$1(v);
	const id = str$1(o.id);
	const type = str$1(o.type);
	if (!id || !type) return null;
	return {
		type,
		id,
		ts: num(o.ts),
		from: str$1(o.from),
		to: str$1(o.to),
		text: str$1(o.text),
		status: strOrNull(o.status),
		state: strOrNull(o.state),
		base_sha: strOrNull(o.base_sha)
	};
}
function normThread(v, title = "") {
	const o = obj$1(v);
	const members = Array.isArray(o.members) ? o.members.map(normMember).filter((m) => !!m) : [];
	const items = Array.isArray(o.items) ? o.items.map(normItem).filter((i) => !!i) : [];
	const finished = Array.isArray(o.finished) ? o.finished.map(normFinished).filter((f) => !!f) : [];
	return {
		title: str$1(o.title, title) || title,
		parent: str$1(o.parent),
		members,
		finished,
		items,
		more: o.more === true,
		order: normOrder(o.order)
	};
}
function mergeOlder(older, current) {
	const seen = new Set(current.map((i) => i.id));
	return older.filter((i) => !seen.has(i.id)).concat(current);
}
function familyOf(title, rows) {
	const me = rows.find((r) => r.title === title && !r.device);
	const live = new Set(rows.filter((r) => !r.device).map((r) => r.title));
	const p = String(me?.parent || "");
	return {
		parent: p && p !== title && live.has(p) ? p : "",
		children: childrenOf(title, rows)
	};
}
var TEAM_RUN_LABEL = "Team run";
function leadsTeamRun(inst) {
	return inst?.run?.role === "lead";
}
function threadBadge(children, lastSeenMs, actOf) {
	let needs = 0;
	let fresh = 0;
	for (const c of children) {
		if (actOf(c) === "clarify") needs++;
		const r = c.last_report;
		if (r && String(r.status || "").trim() && Number(r.ts) * 1e3 > (lastSeenMs || 0)) fresh++;
	}
	return {
		count: needs + fresh,
		needs,
		fresh
	};
}
function newestReportTs(children) {
	let best = 0;
	for (const c of children) best = Math.max(best, Number(c.last_report?.ts) || 0);
	return best;
}
var RANK = {
	ask: 0,
	failed: 1,
	blocked: 1,
	done: 2,
	limit: 3,
	working: 4,
	waiting: 5,
	idle: 6
};
function workerRows(children, members, actOf) {
	const byTitle = new Map(members.map((m) => [m.title, m]));
	return children.map((c) => {
		const m = byTitle.get(c.title);
		const act = actOf(c);
		const merged = {
			...c,
			last_report: c.last_report !== void 0 ? c.last_report : m?.last_report ?? null,
			activity_since: c.activity_since ?? m?.activity_since
		};
		return {
			title: c.title,
			state: workerState(merged, act),
			activity: act,
			activitySince: Number(merged.activity_since) || 0,
			report: merged.last_report ?? null,
			diff: c.diff_stat ?? m?.diff_stat ?? null,
			baseSha: m?.base_sha ?? null,
			stage: c.stage || "",
			waitDetail: c.order?.state === "held" ? String(c.order.detail || "") : ""
		};
	}).map((r, i) => ({
		r,
		i
	})).sort((a, b) => RANK[a.r.state] - RANK[b.r.state] || a.i - b.i).map((x) => x.r);
}
var isReported = (s) => s === "done" || s === "blocked" || s === "failed";
function reportedCount(rows) {
	return rows.filter((r) => isReported(r.state)).length;
}
function forkPoint(rows) {
	const shas = new Set(rows.map((r) => r.baseSha).filter((s) => !!s));
	if (shas.size !== 1) return "";
	return [...shas][0].slice(0, 7);
}
var plural = (n, word) => n + " " + word + (n === 1 ? "" : "s");
function headerSummary(rows, finished = 0) {
	if (!rows.length) return finished ? [{
		text: "All " + plural(finished, "worker") + " finished",
		cls: "ok"
	}] : [];
	const n = (s) => rows.filter((r) => r.state === s).length;
	const sha = forkPoint(rows);
	const parts = [{
		text: plural(rows.length, "worker") + (sha ? " forked from " : ""),
		cls: ""
	}];
	if (sha) parts.push({
		text: sha,
		cls: "sha"
	});
	const ask = n("ask");
	if (ask) parts.push({
		text: ask + (ask === 1 ? " needs" : " need") + " you",
		cls: "needs"
	});
	const bad = n("failed") + n("blocked");
	if (n("failed")) parts.push({
		text: n("failed") + " failed",
		cls: "bad"
	});
	if (n("blocked")) parts.push({
		text: n("blocked") + " blocked",
		cls: "bad"
	});
	const done = n("done");
	if (done) parts.push({
		text: done + " reported",
		cls: bad ? "" : "ok"
	});
	if (n("limit")) parts.push({
		text: n("limit") + " at the usage limit",
		cls: ""
	});
	if (n("working")) parts.push({
		text: n("working") + " working",
		cls: ""
	});
	if (n("waiting")) parts.push({
		text: n("waiting") + " waiting their turn",
		cls: ""
	});
	if (n("idle")) parts.push({
		text: n("idle") + " idle without a report",
		cls: ""
	});
	if (finished) parts.push({
		text: finished + " finished",
		cls: "ok"
	});
	return parts;
}
function progressOf(rows, finished) {
	const n = (...states) => rows.filter((r) => states.includes(r.state)).length;
	const finBad = finished.filter((f) => f.last_report?.status === "failed" || f.last_report?.status === "blocked").length;
	const done = n("done") + finished.length - finBad;
	const total = rows.length + finished.length;
	return {
		total,
		done,
		segs: [
			{
				key: "done",
				n: done,
				label: "done"
			},
			{
				key: "bad",
				n: n("failed", "blocked") + finBad,
				label: "failed or blocked"
			},
			{
				key: "needs",
				n: n("ask"),
				label: "need you"
			},
			{
				key: "working",
				n: n("working", "limit"),
				label: "working"
			},
			{
				key: "idle",
				n: n("idle", "waiting"),
				label: "idle or waiting their turn"
			}
		].filter((s) => s.n > 0),
		text: total ? `${done} of ${total} done` : ""
	};
}
function finishedStatus(f) {
	const st = f.last_report?.status || "";
	if (st === "failed" || st === "blocked") return {
		word: "reported " + st,
		cls: "bad"
	};
	if (f.last_report) return {
		word: "reported " + (st || "done"),
		cls: "ok"
	};
	return {
		word: "no report",
		cls: ""
	};
}
var since = (ts, now) => relTime(ts, {
	suffix: "",
	now
});
function workerStatus(row, parentName, now = Date.now() / 1e3) {
	const t = row.activitySince;
	switch (row.state) {
		case "ask": return {
			word: "needs you · question",
			cls: "needs",
			detail: [t ? "asking for " + since(t, now) : "", parentName ? parentName + " is waiting on it" : ""].filter(Boolean).join(" · ")
		};
		case "done":
		case "blocked":
		case "failed": return {
			word: "reported " + row.state,
			cls: row.state === "done" ? "ok" : "bad",
			detail: row.report?.ts ? since(row.report.ts, now) + " ago" : ""
		};
		case "limit": return {
			word: "usage limit",
			cls: "bad",
			detail: "its queue resumes when the window resets"
		};
		case "working": return {
			word: "working",
			cls: "work",
			detail: [t ? since(t, now) : "", "no report yet"].filter(Boolean).join(" · ")
		};
		case "waiting": return {
			word: "waiting its turn",
			cls: "idle",
			detail: row.waitDetail || "MindFlock starts it when its turn comes"
		};
		default: return {
			word: "idle",
			cls: "idle",
			detail: "stopped without a report"
		};
	}
}
function diffText(ds) {
	if (!ds) return "";
	const f = ds.files || 0;
	const a = ds.additions || 0;
	const d = ds.deletions || 0;
	if (!f && !a && !d) return "";
	return `+${a} −${d} · ${f} file${f === 1 ? "" : "s"}`;
}
var SPAWN_GROUP_S = 120;
function logEntries(items, filter) {
	const out = [];
	for (const it of items) {
		if (filter === "reports" && it.type !== "result") continue;
		const kind = it.type === "spawn" ? "spawn" : it.type === "result" ? "result" : "message";
		const last = out[out.length - 1];
		if (kind === "spawn" && last && last.kind === "spawn" && last.from === it.from && it.ts - last.items[last.items.length - 1].ts <= SPAWN_GROUP_S) {
			last.items.push(it);
			last.to.push(it.to);
			continue;
		}
		out.push({
			key: it.id,
			kind,
			ts: it.ts,
			from: it.from,
			to: [it.to],
			items: [it]
		});
	}
	return out;
}
function deliveryText(state, to) {
	switch (state) {
		case "read": return "read by " + to;
		case "delivered": return "delivered to " + to;
		case "pending": return "waiting for " + to;
		case "held": return "held for " + to + " — it reads it when it checks its messages";
		default: return "";
	}
}
function clockTime(ts, now = /* @__PURE__ */ new Date()) {
	if (!ts) return "";
	const d = /* @__PURE__ */ new Date(ts * 1e3);
	const hm = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
	if (d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth() && d.getDate() === now.getDate()) return hm;
	return d.toLocaleString("en-US", { month: "short" }) + " " + d.getDate() + " " + hm;
}
function codeSpans(text) {
	const out = [];
	const re = /`([^`\n]+)`/g;
	let at = 0;
	let m;
	while (m = re.exec(text)) {
		if (m.index > at) out.push({
			code: false,
			text: text.slice(at, m.index)
		});
		out.push({
			code: true,
			text: m[1]
		});
		at = m.index + m[0].length;
	}
	if (at < text.length) out.push({
		code: false,
		text: text.slice(at)
	});
	return out;
}
var ALL_WORKERS = "*workers";
function composeChips(title, parent, workers, nameOf) {
	const chips = [{
		key: title,
		label: nameOf(title),
		titles: [title]
	}];
	if (parent) chips.push({
		key: parent,
		label: nameOf(parent),
		titles: [parent]
	});
	for (const w of workers) chips.push({
		key: w,
		label: nameOf(w),
		titles: [w]
	});
	if (workers.length > 1) chips.push({
		key: ALL_WORKERS,
		label: "all workers",
		titles: [...workers]
	});
	return chips;
}
function chipFor(chips, to) {
	return chips.find((c) => c.key === to) || chips[0];
}
var NOT_FREE = /* @__PURE__ */ new Set(["clarify", "limit"]);
function sendPlan(titles, actOf) {
	const now = [];
	const later = [];
	for (const t of titles) (NOT_FREE.has(actOf(t)) ? later : now).push(t);
	return {
		now,
		later,
		label: now.length ? "Send now" : "When it's free"
	};
}
var composeHandled = /* @__PURE__ */ new Map();
function claimComposeRequest(title, seq) {
	if (!seq || (composeHandled.get(title) ?? 0) >= seq) return false;
	composeHandled.set(title, seq);
	return true;
}
function composePlaceholder(chip) {
	if (chip.key === ALL_WORKERS) return `Message all ${chip.titles.length} workers — typed into each prompt as you`;
	return `Message ${chip.label} — typed into its prompt as you`;
}
function toolName(tool, provider) {
	return (provider || "").trim().toLowerCase() === "claude" ? "mcp__mindflock__" + tool : tool;
}
function oneLine(text, max) {
	const s = String(text || "").replace(/[\u0000-\u001f\u007f]+/g, " ").replace(/\s+/g, " ").trim();
	return s.length > max ? s.slice(0, max - 1).trimEnd() + "…" : s;
}
function quoteTitle(title) {
	let t = String(title || "").replace(/[\t\n]/g, " ").replace(/[\u0000-\u001f\u007f-\u009f]/g, "").replace(/"/g, "'");
	if (t.length > 120) t = t.slice(0, 119).trimEnd() + "…";
	return "\"" + t + "\"";
}
function decidePrompt(worker, dialog, provider) {
	const q = dialog ? oneLine([dialog.command, dialog.question].filter(Boolean).join(" — "), 160) : "";
	return `Your MindFlock worker ${quoteTitle(worker)} is waiting on a prompt` + (q ? `: “${q}”.` : ".") + ` Look at it with ${toolName("read_output", provider)} (view screen) and answer it with ${toolName("answer_prompt", provider)} if you are sure that is safe for this task; otherwise leave it and tell me why.`;
}
//#endregion
//#region src/lib/playbooks.ts
var NO_TOOLS_REASON = "This CLI doesn't get the MindFlock tools";
var RESTART_REASON = "Restart this agent to give it the MindFlock tools";
var ANSWER_FIRST_REASON = "Answer its prompt first — pasting now would answer the dialog";
function isRemote(inst) {
	return !!inst.device || String(inst.title || "").includes("::");
}
function forkBlockReason(inst) {
	if (inst.mcp_attached === false) return RESTART_REASON;
	if (inst.activity === "clarify" || inst.activity === "limit") return ANSWER_FIRST_REASON;
	return "";
}
function splitGate(caps, provider) {
	const m = caps?.agent_mcp;
	if (!m) return {
		ok: true,
		reason: ""
	};
	if (!m.enabled) return {
		ok: false,
		reason: "MindFlock tools are switched off for new sessions — Settings → Agent orchestration"
	};
	if (!(m.providers || []).includes(provider)) {
		const names = (m.providers || []).map((p) => p.charAt(0).toUpperCase() + p.slice(1));
		return {
			ok: false,
			reason: names.length ? `Needs a CLI that gets the MindFlock tools — ${names.join(" or ")}` : NO_TOOLS_REASON
		};
	}
	return {
		ok: true,
		reason: ""
	};
}
var LIST_RE = /\b([a-z][\w-]*)((?:\s*,\s*(?:the\s+)?[a-z][\w-]*)+),?\s+(?:and|&)\s+(?:the\s+|an?\s+)?([a-z][\w-]*)/i;
var CUE_RE = /\b(?:in parallel|split (?:it |this |the work )?(?:across|into|between)|fan(?:ning)? (?:it )?out|one (?:worker|session|agent) (?:per|for each)|across (?:\w+ )?workers)\b/i;
var NOT_A_PIECE = /* @__PURE__ */ new Set([
	"it",
	"them",
	"then",
	"also",
	"this",
	"that"
]);
function splitSuggestion(text) {
	const s = String(text || "");
	const m = LIST_RE.exec(s);
	if (m) {
		const middle = m[2].split(",").map((x) => x.trim().replace(/^the\s+/i, "")).filter(Boolean);
		const all = [
			m[1],
			...middle,
			m[3]
		].map((x) => x.toLowerCase());
		const pieces = all.filter((x, i) => !NOT_A_PIECE.has(x) && all.indexOf(x) === i);
		if (pieces.length >= 3) return { pieces: pieces.slice(0, 5) };
	}
	if (CUE_RE.test(s)) return { pieces: [] };
	return null;
}
function suggestionPill(sug) {
	return ["suggested", ...sug.pieces].join(" · ");
}
async function fetchPlaybooks(title) {
	return (await api("/api/playbooks" + (title ? "?title=" + encodeURIComponent(title) : "")))?.playbooks || [];
}
var pasting = /* @__PURE__ */ new Set();
async function pastePlaybook(title, pb, args = {}) {
	if (pasting.has(title)) return false;
	pasting.add(title);
	try {
		return await pasteNow(title, pb, args);
	} finally {
		pasting.delete(title);
	}
}
async function pasteNow(title, pb, args) {
	const name = displayName(title);
	try {
		const { text } = await api("/api/playbooks/" + encodeURIComponent(pb.id) + "/render", { json: {
			title,
			args
		} });
		if (!text) throw new Error("the server rendered an empty prompt");
		await api("/api/instances/" + encodeURIComponent(title) + "/send", { json: {
			text,
			submit: false,
			dialog_safe: true
		} });
		const ui = useUi.getState();
		if (ui.lastTab[title] !== "agent") ui.setLastTab(title, "agent");
		selectSession(title);
		setTimeout(() => focusTerm(title), 60);
		const label = pb.label.replace(/…$/, "");
		toast(/:\s*$/.test(text) ? `Typed “${label}” into ${name} — add the task, then press Enter` : `Typed “${label}” into ${name} — press Enter to run it`, { duration: 4e3 });
		return true;
	} catch (err) {
		if (isHeldRefusal(err)) {
			toast(heldQueuedText(name, heldWasQueued(err)), { duration: 5e3 });
			return true;
		}
		toast(`Couldn't type “${pb.label}” into ${name}: ${errMsg(err)}`, { duration: 6e3 });
		return false;
	}
}
async function runPlaybook(title, id, args = {}, label) {
	let list;
	try {
		list = await fetchPlaybooks(title);
	} catch (err) {
		toast("Couldn't load the playbooks: " + errMsg(err), { duration: 6e3 });
		return false;
	}
	const pb = list.find((p) => p.id === id);
	if (!pb) {
		toast(`That isn't available for ${displayName(title)} right now`);
		return false;
	}
	if (!pb.available) {
		toast(pb.disabled_reason || `That isn't available for ${displayName(title)} right now`, { duration: 5e3 });
		return false;
	}
	return pastePlaybook(title, label ? {
		id: pb.id,
		label
	} : pb, args);
}
function focusQueueInput(title) {
	selectSession(title, { noKeyboard: true });
	useUi.getState().setLastTab(title, "queue");
	let tries = 0;
	const tick = () => {
		const box = document.querySelector(`.pane[data-title="${CSS.escape(title)}"]`)?.querySelector(".pane-queue .queue-input");
		if (box) {
			box.focus();
			return;
		}
		if (++tries < 40) setTimeout(tick, 50);
	};
	setTimeout(tick, 0);
}
//#endregion
//#region src/lib/flockActions.ts
var obj = (v) => v && typeof v === "object" && !Array.isArray(v) ? v : {};
var str = (v, d = "") => typeof v === "string" ? v : v == null ? d : String(v);
function normOption(v) {
	const o = obj(v);
	const key = str(o.key).trim();
	if (!/^[1-9]$/.test(key)) return null;
	const keys = Array.isArray(o.keys) ? o.keys.map((k) => str(k).trim()).filter(Boolean) : [];
	const opt = {
		key,
		label: str(o.label).trim() || key,
		kind: str(o.kind, "other")
	};
	if (keys.length) opt.keys = keys;
	const desc = typeof o.desc === "string" ? o.desc.trim() : "";
	if (desc) opt.desc = desc;
	if (typeof o.checked === "boolean") opt.checked = o.checked;
	return opt;
}
var keyList = (v) => Array.isArray(v) ? v.map((k) => str(k).trim()).filter(Boolean) : [];
function normSelect(d, o) {
	d.multi = o.multi === true;
	d.steps = (Array.isArray(o.steps) ? o.steps : []).map((v) => {
		const s = obj(v);
		return s.submit === true ? {
			label: str(s.label).trim(),
			done: s.done === true,
			submit: true
		} : {
			label: str(s.label).trim(),
			done: s.done === true
		};
	});
	const step = Math.trunc(Number(o.step));
	d.step = Number.isFinite(step) && step >= 0 && step < d.steps.length ? step : 0;
	if (Array.isArray(o.review)) d.review = o.review.map((v) => ({
		question: str(obj(v).question).trim(),
		answer: str(obj(v).answer).trim()
	}));
	const nav = obj(o.nav);
	const or = (keys, dflt) => keys.length ? keys : [dflt];
	d.nav = {
		next: or(keyList(nav.next), "Right"),
		prev: or(keyList(nav.prev), "Left"),
		submit: or(keyList(nav.submit), "Enter")
	};
	const cursor = str(o.cursor).trim();
	d.cursor = /^[1-9]$/.test(cursor) ? cursor : null;
	d.button = str(o.button).trim() || null;
}
function normDialog(v) {
	const o = obj(v);
	const parsed = o.parsed === true;
	const command = o.command == null ? null : str(o.command).trim() || null;
	const options = parsed && Array.isArray(o.options) ? o.options.map(normOption).filter((x) => !!x) : [];
	const d = {
		id: str(o.id),
		parsed: parsed && options.length > 0,
		question: str(o.question).trim(),
		command,
		options
	};
	if (typeof o.seq === "number" && Number.isFinite(o.seq)) d.seq = o.seq;
	if (o.kind === "question" || o.kind === "dialog" || o.kind === "select") d.kind = o.kind;
	if (d.kind === "question") {
		d.parsed = false;
		d.options = [];
	}
	if (d.kind === "select") normSelect(d, o);
	const heading = str(o.heading).trim();
	if (heading) d.heading = heading;
	const source = str(o.source).trim();
	if (source) d.source = source;
	return d;
}
async function fetchDialog(title, signal) {
	try {
		const body = await instApi(title, "/dialog?quiet=1", { signal });
		return body == null ? null : normDialog(body);
	} catch (err) {
		if (err.status === 409) return null;
		throw err;
	}
}
var DIALOG_FRESH_MS = 3e3;
var LABEL_PREFIX = 24;
var squash = (s) => (s ?? "").replace(/\s+/g, "");
var labelKey = (label) => squash(label.split("…")[0]).slice(0, LABEL_PREFIX);
function sameDialogShape(a, b) {
	if (!a.parsed || !b.parsed || a.options.length !== b.options.length) return false;
	if (a.seq !== void 0 && b.seq !== void 0 && a.seq !== b.seq) return false;
	if (squash(a.command) !== squash(b.command)) return false;
	return a.options.every((o, i) => {
		const p = b.options[i];
		if (o.key !== p.key) return false;
		const x = labelKey(o.label);
		const y = labelKey(p.label);
		return !!x && !!y && (x.startsWith(y) || y.startsWith(x));
	});
}
var NOTHING_PRESSED = " Nothing was pressed.";
var short = (text, max = 60) => {
	const t = text.replace(/\s+/g, " ").trim();
	return t.length > max ? t.slice(0, max - 1).trimEnd() + "…" : t;
};
function whatChanged(was, now) {
	if (!now) return "That prompt is no longer on screen: it was answered somewhere else, or the agent moved on." + NOTHING_PRESSED;
	const wasCmd = squash(was.command);
	const nowCmd = squash(now.command);
	if (nowCmd && nowCmd !== wasCmd) return "It now asks about another command: " + short(now.command || "") + (wasCmd ? " (you answered " + short(was.command || "", 40) + ")." : ".") + NOTHING_PRESSED;
	if (squash(now.question) !== squash(was.question) && now.question) return "It now asks something else: “" + short(now.question) + "” Nothing was pressed.";
	if (sameDialogShape({
		...was,
		seq: void 0
	}, {
		...now,
		seq: void 0
	})) return "It asked the same thing again before your answer arrived." + NOTHING_PRESSED;
	return "Its answers changed before yours arrived." + NOTHING_PRESSED;
}
function sameKindOption(was, key, now) {
	const picked = was.options.find((o) => o.key === key);
	if (!picked || !now || !now.parsed || (was.kind || "dialog") !== (now.kind || "dialog")) return null;
	if (picked.kind === "yes" || picked.kind === "no" || picked.kind === "always") return now.options.find((o) => o.kind === picked.kind) || null;
	const same = now.options.find((o) => o.key === picked.key);
	return same && labelKey(same.label) === labelKey(picked.label) ? same : null;
}
async function answerFresh(title, key, shown, fetchedAt, now = Date.now()) {
	let target = shown;
	if (!shown.id && now - fetchedAt > DIALOG_FRESH_MS) {
		let fresh;
		try {
			fresh = await fetchDialog(title);
		} catch {
			fresh = void 0;
		}
		if (fresh === null) return {
			kind: "changed",
			dialog: null
		};
		if (fresh) {
			if (!sameDialogShape(shown, fresh)) return {
				kind: "changed",
				dialog: fresh
			};
			target = fresh;
		}
	}
	for (let attempt = 0;; attempt++) try {
		await answerDialog(title, key, target.id, target.options.find((o) => o.key === key)?.keys, target.seq);
		return {
			kind: "answered",
			dialog: target
		};
	} catch (err) {
		if (isDialogAnswered(err)) return { kind: "already" };
		if (!isDialogChanged(err)) return {
			kind: "failed",
			error: err
		};
		const fresh = await fetchDialog(title).catch(() => null);
		if (attempt > 0 || !fresh || !sameDialogShape(shown, fresh)) return {
			kind: "changed",
			dialog: fresh
		};
		target = fresh;
	}
}
function answerDialog(title, key, dialogId, keys, seq) {
	const json = {
		keys: keys?.length ? keys : [key],
		dialog_id: dialogId,
		by: "user"
	};
	if (seq !== void 0) json.seq = seq;
	return instApi(title, "/answer", {
		json,
		keepalive: true
	});
}
function isDialogAnswered(err) {
	const e = err;
	return e?.status === 409 && obj(e.body).dialog_answered === true;
}
function isDialogChanged(err) {
	const e = err;
	return e?.status === 409 && obj(e.body).dialog_changed === true;
}
var wrapping = /* @__PURE__ */ new Set();
async function pasteWrapup(title) {
	if (!title || wrapping.has(title)) return false;
	wrapping.add(title);
	try {
		return await pastePlaybook(title, {
			id: "wrapup",
			label: "Wrap up workers"
		});
	} finally {
		wrapping.delete(title);
	}
}
function openTeamRun(lead, composeTo) {
	if (leadsTeamRun(instances().find((r) => r.title === lead))) useUi.getState().threadOpen(lead, composeTo ? { composeTo } : void 0);
	else selectSession(composeTo || lead);
}
//#endregion
//#region src/lib/askPush.ts
function answersRow(row, data) {
	const a = row.asking;
	if (!a || a.kind !== "dialog") return false;
	if (typeof data.seq === "number" && typeof a.seq === "number") return data.seq === a.seq;
	if (data.dialog_id && a.dialog_id) return data.dialog_id === a.dialog_id;
	return true;
}
function rowsAnswered(rows, title, data) {
	const at = rows.findIndex((r) => r.title === title);
	if (at < 0 || !answersRow(rows[at], data)) return rows;
	const out = rows.slice();
	out[at] = {
		...rows[at],
		asking: null,
		activity: "working"
	};
	return out;
}
function rowsAsking(rows, title, asking, ts) {
	const a = asking && typeof asking === "object" ? asking : null;
	if (!a || a.kind !== "dialog") return rows;
	const at = rows.findIndex((r) => r.title === title);
	if (at < 0) return rows;
	const was = rows[at].asking;
	if (rows[at].activity === "clarify" && was && was.dialog_id === a.dialog_id && was.seq === a.seq && !!was.dialog === !!a.dialog) return rows;
	const out = rows.slice();
	out[at] = {
		...rows[at],
		asking: a,
		activity: "clarify",
		activity_since: a.ts || ts || rows[at].activity_since
	};
	return out;
}
function pushedDialog(asking) {
	const raw = asking?.dialog;
	if (!raw || typeof raw !== "object") return void 0;
	const d = normDialog(raw);
	if (!d.id || !d.parsed || d.kind === "select" || d.kind === "question") return void 0;
	return d;
}
//#endregion
//#region src/components/tidy/tidyModel.ts
function leftoverCount(list) {
	return (list?.count ?? 0) + (list?.teardowns?.length ?? 0);
}
function teardownHead(t, name = t.title) {
	return t.wipe ? `“${name}” was deleted, but not everything was removed` : `“${name}” was closed, but not everything was stopped`;
}
function teardownLeft(t) {
	const error = String(t.error || "");
	return (t.step === "agent" && t.folder && error.includes(t.folder) ? "Its folder is still on disk: " + t.folder + "." : t.step === "agent" ? "Its agent could not be stopped." : t.step === "shell" ? "Its terminal could not be stopped." : "Some of its saved state could not be cleared.") + (error ? " Reason: " + error : "");
}
var KIND_LABEL = {
	finished: "finished",
	ticket_done: "ticket done",
	unmerged: "unmerged commits",
	pushed_orphan: "pushed, parent gone",
	dirty: "uncommitted changes",
	job: "background job"
};
var ACTION_LABEL = {
	close: "Safe to close",
	close_keep_branch: "Close, keep branch",
	open: "Needs a look"
};
function groupByParent(items) {
	const by = /* @__PURE__ */ new Map();
	for (const it of items) {
		const key = (it.parent_gone ? "gone:" : "live:") + (it.parent || "");
		let g = by.get(key);
		if (!g) {
			g = {
				parent: it.parent || "",
				gone: !!it.parent_gone,
				items: []
			};
			by.set(key, g);
		}
		g.items.push(it);
	}
	const groups = Array.from(by.values());
	for (const g of groups) g.items.sort((a, b) => a.since - b.since || a.title.localeCompare(b.title));
	const oldest = (g) => Math.min(...g.items.map((i) => i.since));
	groups.sort((a, b) => Number(a.gone) - Number(b.gone) || oldest(a) - oldest(b) || a.parent.localeCompare(b.parent));
	return groups;
}
function groupLabel(g) {
	if (!g.parent) return "No parent";
	return g.gone ? `${g.parent} (parent gone)` : `Under ${g.parent}`;
}
function tickable(it) {
	return it.action === "close" || it.action === "close_keep_branch";
}
function selectAllSafe(items, keepBranch) {
	return new Set(items.filter((i) => i.action === "close" || keepBranch && i.action === "close_keep_branch").map((i) => i.title));
}
function toggle(sel, it) {
	const next = new Set(sel);
	if (next.has(it.title)) next.delete(it.title);
	else if (tickable(it)) next.add(it.title);
	return next;
}
function toClose(items, sel) {
	return items.filter((i) => sel.has(i.title) && tickable(i)).map((i) => i.title);
}
function closeLabel(n) {
	if (n <= 0) return "Close finished sessions";
	return `Close ${n} finished session${n === 1 ? "" : "s"}`;
}
function closeTitle(n, busy = false) {
	if (busy) return "Closing…";
	if (n <= 0) return "Tick the sessions to close";
	return "Closes the ticked sessions — their folder and branch stay; reopen any from Recently closed";
}
function tallyLine(items) {
	const safe = items.filter((i) => i.action === "close").length;
	const keep = items.filter((i) => i.action === "close_keep_branch").length;
	const look = items.filter((i) => i.action === "open").length;
	return [
		safe ? `${safe} can close safely` : "",
		keep ? `${keep} hold${keep === 1 ? "s" : ""} unmerged work` : "",
		look ? `${look} need${look === 1 ? "s" : ""} a look` : ""
	].filter(Boolean).join(" · ");
}
function ageText(s) {
	return relTime(0, {
		suffix: "",
		now: Math.max(0, s || 0)
	});
}
function resultLine(r) {
	const parts = [];
	if (r.closed.length) parts.push(`Closed ${r.closed.length} — reopen any from Recently closed.`);
	const refused = Object.entries(r.refused || {});
	if (refused.length) parts.push("Not closed: " + refused.map(([t, why]) => `${t} (${why})`).join("; "));
	if (!parts.length) parts.push("Nothing was closed.");
	return parts.join(" ");
}
//#endregion
//#region src/lib/verifyStop.ts
var WHERE_BRANCH = "branch";
var READY_MINUTES_MAX = 1440;
var ENV_NAME_MAX = 40;
var ENV_REACH_MAX = 500;
var VERIFY_NOTES_MAX = 2e3;
var READY = [
	"now",
	"on_branch",
	"after_prev"
];
var WHO = [
	"both",
	"agent",
	"you"
];
var int = (v, d) => {
	const n = Number(v);
	return v !== "" && v !== null && v !== void 0 && Number.isFinite(n) ? Math.trunc(n) : d;
};
function verifyConfig(c) {
	const cfg = c || {};
	const legacy = cfg.wait_live === true || cfg.wait_live === "true";
	const where = String(cfg.where ?? "").trim() || (legacy ? "live" : WHERE_BRANCH);
	const rawReady = String(cfg.ready ?? "");
	const ready = READY.includes(rawReady) ? rawReady : legacy ? "on_branch" : "now";
	const rawWho = String(cfg.who ?? "");
	const who = WHO.includes(rawWho) ? rawWho : "both";
	return {
		where,
		ready: where === WHERE_BRANCH && ready === "on_branch" ? "now" : ready,
		ready_minutes: Math.min(READY_MINUTES_MAX, Math.max(0, int(cfg.ready_minutes, 0))),
		who,
		notes: String(cfg.notes ?? ""),
		post_to_pr: cfg.post_to_pr === true || cfg.post_to_pr === "true"
	};
}
function withVerifyChoice(c, patch) {
	const next = {
		...verifyConfig(c),
		...patch
	};
	if (next.where === WHERE_BRANCH && next.ready === "on_branch") next.ready = "now";
	const out = {
		...c || {},
		...next
	};
	delete out.wait_live;
	return out;
}
function readyChoices(where) {
	const all = [
		{
			value: "now",
			label: "Right away"
		},
		{
			value: "on_branch",
			label: "When it reaches the environment's branch"
		},
		{
			value: "after_prev",
			label: "Minutes after the stop before"
		}
	];
	return where === WHERE_BRANCH ? all.filter((o) => o.value !== "on_branch") : all;
}
function showsReadyMinutes(ready) {
	return ready === "on_branch" || ready === "after_prev";
}
var READY_MINUTES_HINT = "0 = the environment's deploy time";
var WHO_CHOICES = [
	{
		value: "both",
		label: "Agent, then me",
		explain: "The agent does its steps; the route waits on you for the ones only a person can do."
	},
	{
		value: "agent",
		label: "Agent only",
		explain: "The agent attempts every step itself and shows its evidence; the route waits on you only if something ends blocked or failed."
	},
	{
		value: "you",
		label: "Agent, then my sign-off",
		explain: "The agent verifies, then the route always waits for you to confirm."
	}
];
var VERIFY_FACE_WHO = {
	both: "agent, then you",
	agent: "agent only",
	you: "agent, then your sign-off"
};
var FIX_ROUNDS = 2;
function verifyWhenWords(v, envs = known) {
	const onBranch = v.where === WHERE_BRANCH;
	const mins = Math.max(0, v.ready_minutes || 0);
	if (v.ready === "on_branch" && !onBranch) {
		const b = envBranch(v.where, envs);
		return "once the work reaches " + (b ? b : v.where + "'s branch") + (mins > 0 ? " and " + durationWords(mins) + " more" : " and " + v.where + "'s deploy time has passed");
	}
	if (v.ready === "after_prev") {
		if (mins > 0) return durationWords(mins) + " after the stop before";
		return onBranch ? "as soon as the route gets here" : v.where + "'s deploy time after the stop before";
	}
	return "as soon as the route gets here";
}
function durationWords(minutes) {
	const m = Math.max(0, Math.trunc(minutes));
	if (m < 60) return m + " min";
	const h = Math.floor(m / 60);
	const r = m % 60;
	return h + " h" + (r ? " " + r + " min" : "");
}
var VERIFY_ON_FAIL = {
	halt: "the route halts here, red, with the failed steps — you Retry, Skip or Let the agent fix it",
	agent: "the failed steps and their evidence go back to the session's agent, then it verifies again (up to 2 rounds, then the route halts)",
	skip: "the route goes on as if this stop was not there",
	you: "the route waits on you, amber, showing the failed steps"
};
function verifySentence(c, onFail = "halt", envs = known) {
	const v = verifyConfig(c);
	const where = v.where === WHERE_BRANCH ? "this branch" : v.where;
	const atEnd = String(c?.ask ?? "") === "end";
	const who = v.who === "agent" ? "it does every step itself, a person's too, and goes on without you when they pass" : v.who === "you" ? atEnd ? "the route carries on and asks for your sign-off at the end" : "then the route waits for your sign-off, even when every step passes" : atEnd ? "the route carries on and asks you for the steps only a person can do at the end" : "you confirm the steps only a person can do";
	const fail = onFail === "agent" ? "a failure goes back to the agent, up to 2 rounds" : onFail === "skip" ? "a failure is ignored and the route goes on" : onFail === "you" ? "a failure waits on you" : "a failure halts the route";
	return "Its agent verifies on " + where + " " + verifyWhenWords(v, envs) + "; " + who + "; " + fail + (v.post_to_pr ? "; the results go on the PR" : "") + ".";
}
var known = null;
function rememberEnvironments(r) {
	known = r && typeof r === "object" ? {
		repos: r.repos || {},
		names: r.names || []
	} : null;
}
function envBranch(name, envs = known) {
	const branches = /* @__PURE__ */ new Set();
	for (const list of Object.values(envs?.repos || {})) for (const e of list || []) if (e.name === name && e.branch) branches.add(e.branch);
	return branches.size === 1 ? [...branches][0] : "";
}
function verifyFace(c, envs = known) {
	const v = verifyConfig(c);
	return "Verify on " + (v.where === WHERE_BRANCH ? "this branch" : v.where) + " · " + VERIFY_FACE_WHO[v.who] + " · " + readyWords(v, envs);
}
function readyWords(v, envs = known) {
	const onBranch = v.where === WHERE_BRANCH;
	if (v.ready === "on_branch" && !onBranch) return "once on " + (envBranch(v.where, envs) || v.where) + (v.ready_minutes > 0 ? " + " + v.ready_minutes + " min" : "");
	if (v.ready === "after_prev") {
		if (v.ready_minutes > 0) return v.ready_minutes + " min after the stop before";
		return onBranch ? "after the stop before" : "after the deploy time";
	}
	return "right away";
}
function whereOptions(envs, current = "") {
	const out = [{
		value: WHERE_BRANCH,
		label: "This branch's code",
		title: "A fresh checkout of this branch — no deployment"
	}];
	const names = [];
	for (const n of envs?.names || []) if (n && n !== WHERE_BRANCH && !names.includes(n)) names.push(n);
	for (const list of Object.values(envs?.repos || {})) for (const e of list || []) if (e.name && e.name !== WHERE_BRANCH && !names.includes(e.name)) names.push(e.name);
	for (const n of names) out.push({
		value: n,
		label: n,
		title: envTitle(n, envs) || void 0
	});
	const cur = current.trim();
	if (cur && !out.some((o) => o.value === cur)) out.push({
		value: cur,
		label: cur,
		title: "Not an environment of any watched repo yet",
		custom: true
	});
	return out;
}
function envTitle(name, envs) {
	const lines = [];
	for (const [repo, list] of Object.entries(envs?.repos || {})) {
		const e = (list || []).find((x) => x.name === name);
		if (!e) continue;
		const bits = [
			e.reach?.trim() ? clip(e.reach.trim(), 60) : "",
			e.branch ? "deploys from " + e.branch : "",
			e.deploy_minutes ? e.deploy_minutes + " min to deploy" : ""
		].filter(Boolean);
		lines.push(repo + (bits.length ? ": " + bits.join(" · ") : ""));
	}
	return lines.join("\n");
}
var clip = (s, n) => s.length > n ? s.slice(0, n - 1) + "…" : s;
var ENV_NAME_RE = /^[a-z0-9_-]+$/;
function envNameError(name, others = []) {
	const n = name.trim();
	if (!n) return "Give it a name";
	if (n.length > ENV_NAME_MAX) return "At most 40 characters";
	if (!ENV_NAME_RE.test(n)) return "Lowercase letters, digits, - and _ only";
	if (n === WHERE_BRANCH) return "“branch” means this branch's own code — pick another name";
	if (others.includes(n)) return "Another environment has this name";
	return "";
}
function envRowErrors(rows) {
	return rows.map((r, i) => envNameError(r.name, rows.filter((_, j) => j !== i).map((x) => x.name.trim())));
}
function envsOf(block) {
	const list = block && typeof block === "object" ? block.environments : null;
	if (!Array.isArray(list)) return [];
	return list.filter((e) => !!e && typeof e === "object").map((e) => ({
		name: String(e.name ?? ""),
		reach: String(e.reach ?? ""),
		branch: String(e.branch ?? ""),
		deploy_minutes: Math.min(READY_MINUTES_MAX, Math.max(0, int(e.deploy_minutes, 0)))
	}));
}
var isBlankEnv = (r) => !r.name.trim() && !r.reach.trim() && !r.branch.trim() && !int(r.deploy_minutes, 0);
function envsToSave(rows) {
	const kept = rows.filter((r) => !isBlankEnv(r));
	if (envRowErrors(kept).some(Boolean)) return null;
	return kept.map((r) => ({
		name: r.name.trim(),
		reach: r.reach.trim().slice(0, ENV_REACH_MAX),
		branch: r.branch.trim(),
		deploy_minutes: Math.min(READY_MINUTES_MAX, Math.max(0, int(r.deploy_minutes, 0)))
	}));
}
//#endregion
//#region src/state/queries.ts
var queryClient = new QueryClient({ defaultOptions: { queries: {
	retry: 1,
	refetchOnWindowFocus: false,
	staleTime: 2e3
} } });
var POLL_VISIBLE_MS = 4e3;
var POLL_HIDDEN_MS = 3e4;
function pollInterval() {
	return document.hidden ? POLL_HIDDEN_MS : POLL_VISIBLE_MS;
}
function useInstances() {
	(0, import_react.useEffect)(bridgeSessionSetEvents, []);
	return useQuery({
		queryKey: ["instances"],
		queryFn: async () => {
			const fetched = normalizeFlightRows(splitLockedRows(await api("/api/instances")));
			window.mindflock?.__setSessions?.(fetched);
			noteGateRows(fetched);
			return mergePending(withHeldWorking(withHeldStatus(withoutEnding(withMoving(fetched, Date.now()), Date.now()), Date.now()), Date.now()), queryClient.getQueryData(["instances"]), Date.now());
		},
		refetchInterval: pollInterval,
		refetchIntervalInBackground: true,
		placeholderData: (prev) => prev
	});
}
function useConfig() {
	return useQuery({
		queryKey: ["config"],
		queryFn: () => api("/api/config").then((c) => {
			noteServerHome(c?.home);
			return c;
		}),
		staleTime: 6e4
	});
}
function refreshConfig() {
	return queryClient.invalidateQueries({ queryKey: ["config"] });
}
var PROVIDERS_STALE_MS = 3e5;
function providersQuery() {
	return {
		queryKey: ["providers"],
		queryFn: () => api("/api/providers"),
		staleTime: PROVIDERS_STALE_MS
	};
}
function refreshProviders() {
	return queryClient.invalidateQueries({ queryKey: ["providers"] });
}
function useProviderEfforts() {
	return useQuery({
		...providersQuery(),
		select: (d) => {
			const out = {};
			for (const p of d?.providers || []) if (p?.name && p.effort) out[p.name] = p.effort;
			return out;
		}
	});
}
function useAgentChoices() {
	return useQuery({
		...providersQuery(),
		select: (d) => ({
			names: (d?.providers || []).map((x) => x.name || "").filter(Boolean),
			fallback: d?.default || ""
		})
	});
}
var EXTENSIONS_STALE_MS = 3e5;
function extensionsQuery() {
	return {
		queryKey: ["addons"],
		queryFn: () => api("/api/addons"),
		staleTime: EXTENSIONS_STALE_MS
	};
}
function extensionsOf(d) {
	return (d?.addons || []).filter((a) => a && a.id && a.extension).map((a) => ({
		id: String(a.id),
		label: a.label || String(a.id),
		enabled: a.enabled !== false,
		origin: a.origin === "user" ? "user" : "builtin",
		extension: a.extension
	}));
}
function extensionsNow() {
	return extensionsOf(queryClient.getQueryData(["addons"]));
}
function useExtensions() {
	return useQuery({
		...extensionsQuery(),
		select: (d) => extensionsOf(d)
	});
}
function refreshExtensions() {
	return queryClient.invalidateQueries({ queryKey: ["addons"] });
}
function useAssistantActivity() {
	return useQuery({
		queryKey: ["assistant-state"],
		queryFn: () => api("/api/assistant/state"),
		refetchInterval: pollInterval,
		placeholderData: (prev) => prev,
		retry: false
	});
}
function useDoctor(opts = {}) {
	return useQuery({
		queryKey: ["doctor"],
		queryFn: () => api("/api/doctor"),
		enabled: opts.enabled ?? true,
		refetchInterval: opts.refetchInterval ?? false,
		refetchIntervalInBackground: false
	});
}
async function reprobeDoctor(refresh = true) {
	const d = await api("/api/doctor" + (refresh ? "?refresh=1" : ""));
	queryClient.setQueryData(["doctor"], d);
	return d;
}
function useMindflockStatus() {
	return useQuery({
		queryKey: ["mindflock-status"],
		queryFn: () => api("/api/mindflock/status"),
		refetchInterval: 4e3,
		retry: false
	});
}
function refreshMemory() {
	return queryClient.invalidateQueries({ queryKey: ["system-memory"] });
}
function gateMoved(e) {
	return e?.data?.cause === "launch_gate";
}
var memoryBridged = false;
function bridgeMemoryEvents() {
	const ev = window.mindflock?.events;
	if (memoryBridged || !ev) return;
	memoryBridged = true;
	const bump = () => {
		refreshMemory();
		queryClient.invalidateQueries({ queryKey: ["memory-detail"] });
	};
	for (const name of ["system.memory_changed", "system.sessions_slept"]) ev.subscribe(name, bump);
	ev.subscribe("system.memory_changed", (e) => {
		if (gateMoved(e)) refreshInstancesSoon();
	});
	ev.onStatus((status) => {
		if (status === "connected") refreshMemory();
	});
}
function gateRowsKey(rows) {
	const bits = [];
	for (const r of rows || []) {
		const w = r.waiting_for_memory;
		if (w) bits.push("w:" + r.title + ":" + (w.why || "") + ":" + w.position);
		if (r.start_failed) bits.push("f:" + r.title + ":" + r.start_failed.at);
	}
	return bits.sort().join("|");
}
var lastGateRows = null;
function noteGateRows(rows) {
	const key = gateRowsKey(rows);
	const was = lastGateRows;
	lastGateRows = key;
	if (was !== null && was !== key) refreshMemory();
}
function useMemory() {
	(0, import_react.useEffect)(bridgeMemoryEvents, []);
	return useQuery({
		queryKey: ["system-memory"],
		queryFn: () => api("/api/system/memory"),
		refetchInterval: (q) => q.state.data?.gate?.holding ? 5e3 : 15e3,
		retry: false
	});
}
function useMemoryDetail(enabled) {
	return useQuery({
		queryKey: ["memory-detail"],
		queryFn: () => api("/api/memory"),
		refetchInterval: 15e3,
		refetchIntervalInBackground: false,
		retry: false,
		enabled
	});
}
function useMemoryHistory(enabled) {
	return useQuery({
		queryKey: ["memory-history", 60],
		queryFn: () => api("/api/memory/history?minutes=60"),
		refetchInterval: 6e4,
		refetchIntervalInBackground: false,
		retry: false,
		enabled
	});
}
function useSlots(enabled) {
	return useQuery({
		queryKey: ["system-slots"],
		queryFn: () => api("/api/system/slots"),
		refetchInterval: 15e3,
		retry: false,
		enabled
	});
}
function refreshMindflockStatus() {
	return queryClient.invalidateQueries({ queryKey: ["mindflock-status"] });
}
function usePeerLinks() {
	return useQuery({
		queryKey: ["peer-links"],
		queryFn: () => api("/api/peer"),
		refetchInterval: 1e4,
		retry: false
	});
}
function useDevices() {
	return useQuery({
		queryKey: ["devices"],
		queryFn: () => api("/api/devices"),
		refetchInterval: 3e4,
		placeholderData: (prev) => prev
	});
}
function refreshUsage() {
	return queryClient.invalidateQueries({ queryKey: ["usage"] });
}
var usageBridged = false;
var usageRefreshedAt = null;
var usageTrailing = null;
function nudgeUsageNow() {
	const decision = nudgeUsage(Date.now(), usageRefreshedAt, usageTrailing != null);
	if (decision.action === "skip") return;
	if (decision.action === "refresh") {
		usageRefreshedAt = Date.now();
		refreshUsage();
		return;
	}
	usageTrailing = setTimeout(() => {
		usageTrailing = null;
		usageRefreshedAt = Date.now();
		refreshUsage();
	}, decision.delayMs);
}
function bridgeUsageEvents() {
	if (usageBridged) return;
	const ev = window.mindflock?.events;
	if (!ev) return;
	usageBridged = true;
	ev.subscribe("session.activity_changed", (env) => {
		if (typeof ev.isReplay === "function" && ev.isReplay(env)) return;
		nudgeUsageNow();
	});
	ev.subscribe("session.usage_restored", () => nudgeUsageNow());
	ev.onStatus((status) => {
		if (status === "connected") nudgeUsageNow();
	});
}
function useUsage(enabled = true) {
	(0, import_react.useEffect)(bridgeUsageEvents, []);
	return useQuery({
		queryKey: ["usage"],
		queryFn: () => api("/api/usage"),
		refetchInterval: 3e4,
		refetchOnWindowFocus: true,
		enabled,
		placeholderData: (prev) => prev
	});
}
function useAuthProfiles() {
	return useQuery({
		queryKey: ["auth-profiles"],
		queryFn: () => api("/api/settings/auth-profiles"),
		staleTime: 3e4,
		placeholderData: (prev) => prev
	});
}
function refreshAuthProfiles() {
	return queryClient.invalidateQueries({ queryKey: ["auth-profiles"] });
}
function refreshInstances() {
	return queryClient.invalidateQueries({ queryKey: ["instances"] });
}
var PENDING_TTL_MS = 2e4;
var pend = (r) => r;
var isPendingRow = (r) => pend(r).pending_create === true;
function numberedFrom(t, base) {
	return t === base || t.startsWith(base + "-") && /^\d+$/.test(t.slice(base.length + 1));
}
function mergePending(fetched, cached, now, ttl = PENDING_TTL_MS) {
	const waiting = (cached || []).filter(isPendingRow);
	if (!waiting.length) return fetched;
	const listed = new Set(fetched.map((r) => r.title));
	const known = new Set((cached || []).filter((r) => !isPendingRow(r)).map((r) => r.title));
	const fresh = fetched.map((r) => r.title).filter((t) => !known.has(t) && !waiting.some((w) => w.title === t));
	const claimed = /* @__PURE__ */ new Set();
	const keep = waiting.filter((r) => {
		if (listed.has(r.title)) return false;
		const at = pend(r).pending_at;
		if (typeof at !== "number" || now - at > ttl) return false;
		const base = pend(r).pending_base;
		const hit = base ? fresh.find((t) => !claimed.has(t) && numberedFrom(t, base)) : void 0;
		if (hit) {
			claimed.add(hit);
			return false;
		}
		return true;
	});
	return keep.length ? [...fetched, ...keep] : fetched;
}
function notePendingCreated(rows, title, data, now) {
	if (!title) return rows;
	const same = rows.findIndex((r) => r.title === title);
	if (same >= 0) {
		if (!isPendingRow(rows[same]) || !pend(rows[same]).pending_base) return rows;
		const next = rows.slice();
		next[same] = {
			...rows[same],
			pending_base: void 0
		};
		return next;
	}
	const i = rows.findIndex((r) => isPendingRow(r) && !!pend(r).pending_base && numberedFrom(title, pend(r).pending_base));
	if (i >= 0) {
		const next = rows.slice();
		next[i] = {
			...rows[i],
			title,
			pending_base: void 0,
			pending_at: now
		};
		return next;
	}
	const row = {
		title,
		status: "loading",
		pending_create: true,
		pending_at: now
	};
	if (typeof data.parent === "string" && data.parent) row.parent = data.parent;
	if (typeof data.program === "string" && data.program) row.program = data.program;
	if (data.quiet === true) row.quiet = true;
	return [...rows, row];
}
function landPendingRow(rows, guess, real, now) {
	const t = real.title;
	if (!t) return rows;
	const listed = rows.some((r) => r.title === t && !isPendingRow(r));
	const out = [];
	let placed = listed;
	for (const r of rows) {
		if (!isPendingRow(r) || r.title !== guess && r.title !== t) {
			out.push(r);
			continue;
		}
		if (placed) continue;
		out.push({
			...r,
			...real,
			pending_create: true,
			pending_at: now,
			pending_base: void 0
		});
		placed = true;
	}
	return placed ? out : [...out, {
		...real,
		pending_create: true,
		pending_at: now
	}];
}
function dropPendingRow(rows, title) {
	return rows.some((r) => isPendingRow(r) && r.title === title) ? rows.filter((r) => !(isPendingRow(r) && r.title === title)) : rows;
}
var MOVE_TTL_MS = 6e4;
var isMovingRow = (r) => r.moving === true;
var movingSince = /* @__PURE__ */ new Map();
function withMoving(rows, now, since = movingSince, ttl = MOVE_TTL_MS) {
	for (const [t, at] of since) if (now - at > ttl) since.delete(t);
	if (!since.size) return rows;
	return rows.map((r) => since.has(r.title) && !isMovingRow(r) ? {
		...r,
		moving: true
	} : r);
}
function markMoving(title, now = Date.now()) {
	movingSince.set(title, now);
	queryClient.setQueryData(["instances"], (rows) => rows ? withMoving(rows, now) : rows);
	setTimeout(() => {
		if (movingSince.get(title) === now) clearMoving(title);
	}, MOVE_TTL_MS);
}
function clearMoving(title) {
	movingSince.delete(title);
	queryClient.setQueryData(["instances"], (rows) => rows && rows.some((r) => r.title === title && isMovingRow(r)) ? rows.map((r) => r.title === title && isMovingRow(r) ? {
		...r,
		moving: void 0
	} : r) : rows);
}
function movedToastText(name, to) {
	return to ? `Moved “${name}” to ${to}` : `Moved “${name}”`;
}
function movedTitle(env) {
	return String(env?.session || (env?.data)?.title || "");
}
function onSessionMoved(env, replay = false) {
	const title = movedTitle(env);
	if (!title) return;
	clearMoving(title);
	refreshInstances();
	if (!replay) toast(movedToastText(windowName(title), String(env.data?.to || "")), { duration: 5e3 });
}
function onSessionMoveFailed(env, replay = false) {
	const title = movedTitle(env);
	if (!title) return;
	clearMoving(title);
	refreshInstances();
	if (!replay) errorPop(`Moving “${windowName(title)}” failed`, String(env.data?.error || "no reason recorded"));
}
var ENDING_TTL_MS = 6e4;
var endingSince = /* @__PURE__ */ new Map();
function withoutEnding(rows, now, since = endingSince, ttl = ENDING_TTL_MS) {
	for (const [t, at] of since) if (now - at > ttl) since.delete(t);
	if (!since.size) return rows;
	return rows.some((r) => since.has(r.title) && !isPendingRow(r)) ? rows.filter((r) => !since.has(r.title) || isPendingRow(r)) : rows;
}
function markEnding(titles, now = Date.now()) {
	for (const t of titles) if (t) endingSince.set(t, now);
	queryClient.setQueryData(["instances"], (rows) => rows ? withoutEnding(rows, now) : rows);
}
async function endSettled(titles) {
	try {
		await refreshInstances();
	} finally {
		for (const t of titles) endingSince.delete(t);
	}
}
async function endFailed(titles) {
	for (const t of titles) endingSince.delete(t);
	await refreshInstances();
}
function clearEnding(title) {
	endingSince.delete(title);
}
function onSessionTeardownFailed(env, replay = false) {
	if (replay) return;
	const d = env?.data || {};
	const title = String(env?.session || d.title || "");
	const id = String(d.id || "");
	if (!title) return;
	queryClient.invalidateQueries({ queryKey: ["leftovers"] });
	errorPop(teardownFailedTitle(windowName(title), d.wipe === true), teardownFailedText(String(d.step || ""), String(d.error || ""), String(d.folder || "")), id ? [{
		label: "Try again",
		primary: true,
		run: () => void api("/api/teardowns/" + encodeURIComponent(id) + "/retry", { method: "POST" }).catch((err) => errorPop("Couldn't try again", err instanceof Error ? err.message : String(err)))
	}] : void 0);
}
function teardownFailedTitle(name, wiped) {
	return teardownHead({
		title: name,
		wipe: wiped
	});
}
function teardownFailedText(step, error, folder) {
	return teardownLeft({
		step,
		error,
		folder
	});
}
var instancesTimer = null;
var INSTANCES_COALESCE_MS = 150;
function refreshInstancesSoon() {
	if (instancesTimer) return;
	instancesTimer = setTimeout(() => {
		instancesTimer = null;
		refreshInstances();
	}, INSTANCES_COALESCE_MS);
}
var sessionSetBridged = false;
function bridgeSessionSetEvents() {
	const ev = window.mindflock?.events;
	if (sessionSetBridged || !ev) return;
	sessionSetBridged = true;
	const replay = (env) => typeof ev.isReplay === "function" && ev.isReplay(env);
	ev.subscribe("session.created", (env) => {
		const title = String(env?.session || "");
		if (title && !replay(env) && !isVerifySession(title)) queryClient.setQueryData(["instances"], (rows) => rows ? notePendingCreated(rows, title, env.data || {}, Date.now()) : rows);
		refreshInstancesSoon();
	});
	ev.subscribe("session.create_failed", (env) => {
		const title = String(env?.session || "");
		if (title) queryClient.setQueryData(["instances"], (rows) => rows ? dropPendingRow(rows, title) : rows);
		refreshInstancesSoon();
	});
	ev.subscribe("session.moved", (env) => onSessionMoved(env, replay(env)));
	ev.subscribe("session.move_failed", (env) => onSessionMoveFailed(env, replay(env)));
	ev.subscribe("session.teardown_failed", (env) => onSessionTeardownFailed(env, replay(env)));
	for (const name of [
		"session.deleted",
		"session.renamed",
		"session.quiet_changed",
		"session.sleep_changed",
		"session.paused",
		"session.resumed"
	]) ev.subscribe(name, refreshInstancesSoon);
	ev.subscribe("session.answered", (env) => {
		const title = String(env?.session || "");
		if (title && !replay(env)) {
			const before = queryClient.getQueryData(["instances"]);
			const after = before ? rowsAnswered(before, title, env.data || {}) : before;
			if (after && after !== before) {
				queryClient.setQueryData(["instances"], after);
				forceActivity(title, "working");
			}
		}
		refreshInstancesSoon();
	});
	ev.subscribe("session.activity_changed", (env) => {
		const title = String(env?.session || "");
		if (!title || replay(env) || env.new !== "clarify" || !env.data?.asking) return;
		const before = queryClient.getQueryData(["instances"]);
		const after = before ? rowsAsking(before, title, env.data.asking, env.ts) : before;
		if (after && after !== before) {
			queryClient.setQueryData(["instances"], after);
			forceActivity(title, "clarify");
		}
	});
}
function refreshRecentlyClosed() {
	return queryClient.invalidateQueries({ queryKey: ["recently-closed"] });
}
function useTraffic(enabled, days = 90) {
	return useQuery({
		queryKey: ["traffic", days],
		queryFn: () => api("/api/traffic?days=" + days),
		enabled,
		staleTime: 6e4,
		placeholderData: (prev) => prev,
		retry: false
	});
}
function refreshTraffic(days = 90) {
	return queryClient.fetchQuery({
		queryKey: ["traffic", days],
		queryFn: () => api("/api/traffic?days=" + days + "&refresh=1"),
		staleTime: 0,
		retry: false
	});
}
var STATUS_HOLD_MS = 2e4;
var heldStatus = /* @__PURE__ */ new Map();
function withHeldStatus(rows, now, held = heldStatus) {
	for (const [t, h] of held) if (now > h.until) held.delete(t);
	if (!held.size) return rows;
	let changed = false;
	const out = rows.map((r) => {
		const h = held.get(r.title);
		if (!h) return r;
		if (h.settle.includes(r.status)) {
			held.delete(r.title);
			return r;
		}
		changed = true;
		return {
			...r,
			status: h.status
		};
	});
	return changed ? out : rows;
}
function holdStatus(title, status, settle = [status], now = Date.now()) {
	if (!title) return;
	heldStatus.set(title, {
		status,
		settle,
		until: now + STATUS_HOLD_MS
	});
	patchInstance(title, { status });
}
function releaseStatus(title) {
	heldStatus.delete(title);
}
var SEND_HOLD_MS = 4e3;
var heldWorking = /* @__PURE__ */ new Map();
function withHeldWorking(rows, now, held = heldWorking, show = forceActivity) {
	if (!held.size) return rows;
	let changed = false;
	const out = rows.map((r) => {
		const h = held.get(r.title);
		if (!h) return r;
		if (now > h.until || r.activity !== "idle" || (Number(r.activity_since) || 0) !== h.since || r.status !== "running") {
			held.delete(r.title);
			show(r.title, r.activity || "idle");
			return r;
		}
		changed = true;
		return {
			...r,
			activity: "working"
		};
	});
	for (const [t, h] of held) if (now > h.until) held.delete(t);
	return changed ? out : rows;
}
function holdWorking(title, now = Date.now()) {
	const row = queryClient.getQueryData(["instances"])?.find((r) => r.title === title);
	if (!row || row.activity !== "idle" || row.status !== "running") return;
	heldWorking.set(title, {
		since: Number(row.activity_since) || 0,
		until: now + SEND_HOLD_MS
	});
	forceActivity(title, "working");
	patchInstance(title, { activity: "working" });
	setTimeout(refreshInstancesSoon, 700);
	setTimeout(refreshInstancesSoon, 1800);
}
function releaseWorking(title) {
	if (!heldWorking.delete(title)) return;
	const row = queryClient.getQueryData(["instances"])?.find((r) => r.title === title);
	if (row) forceActivity(title, row.activity || "idle");
	refreshInstancesSoon();
}
function patchInstance(title, patch) {
	queryClient.setQueryData(["instances"], (rows) => rows?.map((r) => r.title === title ? {
		...r,
		...patch
	} : r));
}
var PANEL_STALE_MS = 2e4;
var PANEL_STALE_RETRY_MS = 2e3;
var PANEL_STALE_STREAK = 3;
var PANEL_BACKOFF_MS = 15e3;
var PANEL_GC_MS = 36e5;
var PANELS = {
	tickets: "/api/tickets",
	"github-prs": "/api/github/prs",
	"github-issues": "/api/github/issues"
};
var staleRuns = /* @__PURE__ */ new Map();
function panelRefetchMs(stale, run) {
	if (!stale) return false;
	return run >= PANEL_STALE_STREAK ? PANEL_BACKOFF_MS : PANEL_STALE_RETRY_MS;
}
async function fetchPanel(key, fresh = false) {
	let r;
	try {
		r = await api(PANELS[key] + (fresh ? "?fresh=1" : ""));
	} catch (err) {
		staleRuns.set(key, (staleRuns.get(key) ?? 0) + 1);
		throw err;
	}
	const stale = !!r?.stale;
	staleRuns.set(key, stale ? (staleRuns.get(key) ?? 0) + 1 : 0);
	return r;
}
async function sweepPanel(key) {
	await queryClient.cancelQueries({ queryKey: [key] });
	return queryClient.fetchQuery({
		queryKey: [key],
		queryFn: () => fetchPanel(key, true),
		staleTime: 0,
		retry: false
	}).catch(() => void 0);
}
function usePanelQuery(key, opts = {}) {
	const q = useQuery({
		queryKey: [key],
		queryFn: () => fetchPanel(key),
		enabled: opts.enabled ?? true,
		staleTime: PANEL_STALE_MS,
		gcTime: PANEL_GC_MS,
		placeholderData: (prev) => prev,
		retry: false,
		refetchInterval: (query) => panelRefetchMs(query.state.data?.stale, staleRuns.get(key) ?? 0)
	});
	const refresh = () => sweepPanel(key);
	const stalled = !!q.data?.stale && (staleRuns.get(key) ?? 0) >= PANEL_STALE_STREAK;
	return {
		...q,
		refresh,
		stalled
	};
}
function refreshPanel(key) {
	return sweepPanel(key);
}
function prefetchIntakePanels() {
	for (const key of Object.keys(PANELS)) queryClient.prefetchQuery({
		queryKey: [key],
		queryFn: () => fetchPanel(key),
		staleTime: PANEL_STALE_MS,
		gcTime: PANEL_GC_MS,
		retry: false
	});
}
var EPICS_POLL_MS = 6e4;
function useEpicsQuery() {
	const q = useQuery({
		queryKey: ["epics"],
		queryFn: () => api("/api/epics"),
		staleTime: 3e4,
		gcTime: PANEL_GC_MS,
		placeholderData: (prev) => prev,
		retry: false,
		refetchInterval: EPICS_POLL_MS
	});
	const refresh = async () => {
		await queryClient.cancelQueries({ queryKey: ["epics"] });
		return queryClient.fetchQuery({
			queryKey: ["epics"],
			queryFn: () => api("/api/epics?refresh=1"),
			staleTime: 0,
			retry: false
		}).catch(() => void 0);
	};
	return {
		...q,
		refresh
	};
}
var SETTINGS_STALE_MS = 3e4;
function useSettingsDoc(enabled) {
	return useQuery({
		queryKey: ["settings"],
		queryFn: async () => (await api("/api/settings"))?.settings || {},
		staleTime: SETTINGS_STALE_MS,
		enabled,
		placeholderData: (prev) => prev
	});
}
function putSettingsDoc(settings) {
	queryClient.setQueryData(["settings"], settings);
}
function fetchSettingsDoc() {
	return queryClient.fetchQuery({
		queryKey: ["settings"],
		queryFn: async () => (await api("/api/settings"))?.settings || {},
		staleTime: 0
	});
}
function useTicketingCatalog(enabled) {
	return useQuery({
		queryKey: ["ticketing-catalog"],
		queryFn: async () => (await api("/api/settings/providers/ticketing"))?.providers || [],
		staleTime: Infinity,
		enabled
	});
}
function useTicketingSources(enabled) {
	return useQuery({
		queryKey: ["ticketing-sources"],
		queryFn: async () => (await api("/api/settings/ticketing/sources"))?.sources || [],
		staleTime: SETTINGS_STALE_MS,
		enabled,
		placeholderData: (prev) => prev
	});
}
function putTicketingSources(sources) {
	queryClient.setQueryData(["ticketing-sources"], sources);
}
function prefetchIntakeMeta() {
	queryClient.prefetchQuery({
		queryKey: ["settings"],
		queryFn: async () => (await api("/api/settings"))?.settings || {},
		staleTime: SETTINGS_STALE_MS
	});
	queryClient.prefetchQuery({
		queryKey: ["ticketing-sources"],
		queryFn: async () => (await api("/api/settings/ticketing/sources"))?.sources || [],
		staleTime: SETTINGS_STALE_MS
	});
	queryClient.prefetchQuery({
		queryKey: ["ticketing-catalog"],
		queryFn: async () => (await api("/api/settings/providers/ticketing"))?.providers || [],
		staleTime: Infinity
	});
	queryClient.prefetchQuery(providersQuery());
}
var PANEL_WARM_MS = 24e4;
function useIntakeWarm(enabled) {
	(0, import_react.useEffect)(() => {
		prefetchIntakeMeta();
	}, []);
	(0, import_react.useEffect)(() => {
		if (!enabled) return;
		const warm = () => {
			if (!document.hidden) prefetchIntakePanels();
		};
		warm();
		const timer = window.setInterval(warm, PANEL_WARM_MS);
		document.addEventListener("visibilitychange", warm);
		return () => {
			window.clearInterval(timer);
			document.removeEventListener("visibilitychange", warm);
		};
	}, [enabled]);
}
var TEST_PLANS_POLL_MS = 1e4;
var testPlansBridged = false;
function bridgeTestPlanEvents() {
	const ev = window.mindflock?.events;
	if (testPlansBridged || !ev) return;
	testPlansBridged = true;
	const bump = (env) => {
		if (typeof ev.isReplay === "function" && ev.isReplay(env)) return;
		refreshTestPlans();
	};
	ev.subscribe("session.test_plan_ready", bump);
	const say = (env, text) => {
		if (typeof ev.isReplay === "function" && ev.isReplay(env)) return;
		refreshTestPlans();
		toast(text(env?.data || {}));
	};
	ev.subscribe("session.test_plan_ready", (env) => say(env, (d) => {
		const n = Number(d.steps) || 0;
		return (d.refreshed ? "Rewrote the behaviors for " : "New behaviors for ") + String(d.plan || "a session") + " — " + n + (n === 1 ? " behavior" : " behaviors");
	}));
	ev.subscribe("session.test_plan_due", (env) => say(env, (d) => String(d.title || d.plan || "A change") + " shipped to " + String(d.live_branch || "the live branch") + " — its behaviors are ready on its route in the Overview"));
	ev.subscribe("session.test_plan_failed", (env) => say(env, (d) => "Couldn't write the behaviors for " + String(d.plan || "a session") + ": " + String(d.error || "no reason recorded")));
	ev.subscribe("session.create_failed", (env) => {
		if (typeof ev.isReplay === "function" && ev.isReplay(env)) return;
		const session = String(env?.session || "");
		if (!isVerifySession(session) && !session.startsWith("fix-")) return;
		refreshTestPlans();
		const data = env?.data || {};
		errorPop(isVerifySession(session) ? "Verify couldn't start." : "The session to fix it couldn't start", String(data.error || "no reason recorded"));
	});
	ev.subscribe("session.test_plan_gave_up", (env) => say(env, (d) => "Gave up on the verify run for " + String(d.title || d.plan || "these behaviors") + " — " + String(d.run_session || "the session") + " never wrote its answers. Press Check now to try again."));
	ev.subscribe("session.test_plan_checked", (env) => say(env, checkedToastText));
}
function checkedToastText(d) {
	const failed = Number(d.failed) || 0;
	const mine = Number(d.needs_you) || 0;
	const bits = [failed ? failed + (failed === 1 ? " behavior failed" : " behaviors failed") : "", mine ? mine + (mine === 1 ? " behavior needs you" : " behaviors need you") : ""].filter(Boolean);
	return String(d.title || d.plan || "The behaviors") + (d.before_merge === true ? " checked on the branch" : " checked") + (bits.length ? " — " + bits.join(", ") : " — every behavior verified");
}
function useGithubConnected(enabled = true) {
	return useQuery({
		...githubStatusQuery(enabled),
		select: (r) => !!r.connected
	});
}
function githubStatusQuery(enabled) {
	return {
		queryKey: ["github-status"],
		queryFn: async () => await api("/api/github/status") || {},
		enabled,
		staleTime: 6e4,
		retry: false
	};
}
function useGithubStatus(enabled = true) {
	return useQuery(githubStatusQuery(enabled));
}
function refreshGithubStatus() {
	return queryClient.invalidateQueries({ queryKey: ["github-status"] });
}
function useTestPlans(enabled = true) {
	(0, import_react.useEffect)(bridgeTestPlanEvents, []);
	return useQuery({
		queryKey: ["test-plans"],
		queryFn: () => api("/api/test-plans"),
		enabled,
		refetchInterval: TEST_PLANS_POLL_MS,
		placeholderData: (prev) => prev,
		retry: false
	});
}
function useCachedLiveBranch() {
	return useQuery({
		queryKey: ["test-plans"],
		queryFn: () => api("/api/test-plans"),
		enabled: false
	}).data?.live_branch || "";
}
function useVerifyEnvironments(enabled = true) {
	return useQuery({
		queryKey: ["test-plan-environments"],
		queryFn: async () => {
			const r = await api("/api/test-plans/environments");
			const ok = r && typeof r === "object" && Array.isArray(r.names) ? r : null;
			rememberEnvironments(ok);
			if (!ok) throw new Error("no environments list");
			return ok;
		},
		enabled,
		staleTime: 6e4,
		retry: false
	}, queryClient);
}
function refreshTestPlans() {
	return queryClient.invalidateQueries({ queryKey: ["test-plans"] });
}
var FLIGHTS_LIVE_MS = 5e3;
var FLIGHTS_IDLE_MS = 3e4;
var FLIGHTS_MISSING_MS = 12e4;
var routeMissing = (e) => !!e && typeof e === "object" && "status" in e && (e.status === 404 || e.status === 405);
async function orNull(p) {
	try {
		return await p;
	} catch (e) {
		if (routeMissing(e)) return null;
		throw e;
	}
}
var flightsBridged = false;
function bridgeFlightEvents() {
	const ev = window.mindflock?.events;
	if (flightsBridged || !ev) return;
	flightsBridged = true;
	const bump = () => {
		queryClient.invalidateQueries({ queryKey: ["flights"] });
		queryClient.invalidateQueries({ queryKey: ["instances"] });
	};
	for (const name of [
		"flight.changed",
		"flight.needs_you",
		"flight.finished"
	]) ev.subscribe(name, bump);
}
function useFlights(enabled = true) {
	(0, import_react.useEffect)(bridgeFlightEvents, []);
	return useQuery({
		queryKey: ["flights"],
		queryFn: () => orNull(api("/api/flights").then((d) => d?.flights || [])),
		enabled,
		refetchInterval: (q) => q.state.data === null ? FLIGHTS_MISSING_MS : (q.state.data || []).some((f) => f.state === "running" || f.state === "waiting_you") && !document.hidden ? FLIGHTS_LIVE_MS : FLIGHTS_IDLE_MS,
		refetchIntervalInBackground: true,
		placeholderData: (prev) => prev,
		retry: false
	});
}
function useFlightPlans(enabled = true) {
	(0, import_react.useEffect)(bridgeFlightEvents, []);
	return useQuery({
		queryKey: ["flight-plans"],
		queryFn: () => orNull(api("/api/flights/plans").then((d) => d?.plans || [])),
		enabled,
		staleTime: 3e4,
		placeholderData: (prev) => prev,
		retry: false
	});
}
function useFlightKinds(enabled = true) {
	return useQuery({
		queryKey: ["flight-kinds"],
		queryFn: () => orNull(api("/api/flights/kinds").then((d) => d?.kinds || [])),
		enabled,
		staleTime: 6e5,
		retry: false
	});
}
//#endregion
export { useTicketingSources as $, openRouteTab as $a, heldQueuedText as $c, perchedOnYou as $d, pathBasename as $f, saveHere as $i, poppedOut as $l, endMany as $n, deviceLineage as $o, releaseTerms as $r, parseBehaviorsHash as $s, runPlaybook as $t, loadArm as $u, useConfig as A, tallyLine$1 as Aa, needsYouAction as Ac, WAITING_KIND_BADGE as Ad, SOURCE_RUNGS as Af, download as Ai, installMainLink as Al, modeLine as An, dtHasFiles as Ao, selectWindow as Ar, SIDEBAR_DEFAULT_W as As, groupLabel as At, settleFields as Au, useInstances as B, planVerdict as Ba, SESSIONS_AT_ONCE_HINT as Bc, flightProgress as Bd, askWordKey as Bf, kindLabel as Bi, closeThisPopout as Bl, cleanupMissing as Bn, pickInDecisions as Bo, sessionLabel as Br, useUi as Bs, pushedDialog as Bt, orderedSections as Bu, refreshTraffic as C, takePushNoWord as Ca, dropActivity as Cc, MAIN_TRIGGERS as Cd, LANE_CHOICES as Cf, copyInto as Ci, headerItems as Cl, reportedCount as Cn, runNote as Co, rememberClosed as Cr, sleptLine as Cs, withVerifyChoice as Ct, presetKey as Cu, useAssistantActivity as D, nextNeedingYou as Da, haltPointLabel as Dc, TRIGGER_GROUPS as Dd, ROUTE_LABEL as Df, copyRef as Di, resolvePaneHeader as Dl, workerStatus as Dn, errorPop as Do, resumeSession as Dr, pushedTail as Ds, closeLabel as Dt, setPrefBeacon as Du, useAgentChoices as E, behaviorsOnARoute as Ea, forceActivity as Ec, STOP_MIME as Ed, LANE_ORDER as Ef, copyPath as Ei, placePaneItem as El, workerRows as En, splitRail as Eo, rerunSetup as Er, pushNoWord as Es, ageText as Et, refusedFields as Eu, useFlightKinds as F, isWaitingOnYou as Fa, verifyGlyph as Fc, defaultOnFail as Fd, routeOfLane as Ff, freePath as Fi, POPOUT_PARAM as Fl, MAX_TITLE_LEN as Fn, dragItems as Fo, undoLastClose as Fr, effectiveViewMode as Fs, teardownHead as Ft, GAUGE_BARS as Fu, useMindflockStatus as G, ASK_FIRST_LABEL as Ga, runWaitBadge as Gc, isParallelSafe as Gd, withoutChipWords as Gf, raiseItemLimit as Gi, isPopoutWindow as Gl, commitSession as Gn, dropSideFor as Go, handOffTerms as Gr, modeHintSeen as Gs, openTeamRun as Gt, BREAK_MIN_MINUTES as Gu, useMemory as H, stepIsYours as Ha, gateWhy as Hc, haltedWhy as Hd, chipSaidWords as Hf, newCount as Hi, focusPopout as Hl, closeSession as Hn, DROP_PH as Ho, focusTerm as Hr, DECK_MODE_WORDS as Hs, fetchDialog as Ht, setExtBarDefaults as Hu, useFlightPlans as I, latestRun as Ia, verifyLine as Ic, extrasFormOf as Id, sourceRungLabel as If, hasThumb as Ii, POP_VIEWS as Il, MOVE_MID_TURN as In, freshStage as Io, nameTakenBy as Ir, forgetNewSessionProfile as Is, teardownLeft as It, SESSIONS_KEY as Iu, useProviderEfforts as J, askFirstApplies as Ja, waitLine as Jc, legacyFlightsRoute as Jd, firstLine as Jf, refTokenAt as Ji, isViewWindow as Jl, deleteManyConfirmText as Jn, reconcileGridRows as Jo, leaveGridAction as Jr, subscribeDeckMode as Js, sameKindOption as Jt, IDLE_MIN_MINUTES as Ju, usePanelQuery as K, SERVER_NO_SPLIT as Ka, stopWaitingToast as Kc, isShown$1 as Kd, displayBranch as Kf, rawUrl as Ki, isPoppedOut as Kl, copySession as Kn, placeInGrid as Ko, lastTypedAt as Kr, modeHintWords as Ks, pasteWrapup as Kt, IDLE_DEFAULT_MINUTES as Ku, useFlights as L, planForSession$1 as La, verifyOf as Lc, extrasOf as Ld, ACTION_WORDS as Lf, humanSize as Li, SESSION_DRAG_MIME as Ll, PR_FALLBACK_HINT as Ln, DECISIONS_PICK_HELP as Lo, publishWindowName as Lr, lastNewSessionChoice as Ls, tickable as Lt, SIDEBAR_BARS as Lu, useDoctor as M, verifyWords as Ma, notifyRuleFor as Mc, builtinPlanFor as Md, laneLabel as Mf, dropProblem as Mi, postLink as Ml, overlapLines as Mn, uploadFileToWorkspace as Mo, showSetupLog as Mr, SIDEBAR_MIN_W as Ms, resultLine as Mt, writeGens as Mu, useEpicsQuery as N, CHECK_MARK as Na, startFailedHint as Nc, canFixStep as Nd, laneOfRoute as Nf, expiryLabel as Ni, publishHeld as Nl, runStages as Nn, uploadFilesAsPathText as No, startPendingCreate as Nr, clampSidebarWidth as Ns, selectAllSafe as Nt, writeLocal as Nu, useAuthProfiles as O, orphanPlans as Oa, idleUncommittedHint as Oc, TRIGGER_HINT as Od, SESSION_DEPTHS as Of, copyRefs as Oi, tileMenuEntries as Ol, cardTone as On, glyphMarkup as Oo, selectRailKey as Or, DEFAULT_SETTINGS_SCREEN as Os, closeTitle as Ot, setPrefSender as Ou, useExtensions as P, isFailing as Pa, uncommittedWhat as Pc, currentElapsed as Pd, normalizeLane as Pf, findByRef as Pi, useHeldByMain as Pl, stepCaption as Pn, HUB_MIME as Po, submitMakePr as Pr, displayName as Ps, tallyLine as Pt, EXT_BAR_PREFIX as Pu, useTicketingCatalog as Q, moveOutOfGroup as Qa, heldNoticeText as Qc, perchLabel as Qd, humanSize$1 as Qf, removeItems as Qi, popoutView as Ql, dockView as Qn, attentionItems as Qo, releaseTerm as Qr, openBehaviors as Qs, isRemote as Qt, fmtElapsed as Qu, useGithubConnected as R, planName as Ra, verifyProgress as Rc, fieldOptions as Rd, NEED_YOU_COUNT_CLASS as Rf, hush as Ri, VIEW_LABEL as Rl, beginEnd as Rn, decisionsPick as Ro, slotNumber as Rr, rememberNewSessionChoice as Rs, toClose as Rt, defaultHiddenBars as Ru, refreshTestPlans as S, sweepSteps as Sa, deriveSessionState as Sc, FIX_LEADS as Sd, youText as Sf, copyImage as Si, fitStep as Sl, progressOf as Sn, queuedTitle as So, redZoneBreaches as Sr, isMemoryCancel as Ss, whereOptions as St, planBoot as Su, reprobeDoctor as T, behaviorSummary as Ta, fmtClock as Tc, PLAN_FIELD as Td, LANE_LABEL as Tf, copyItemText as Ti, paneItemDef as Tl, threadBadge as Tn, splitKeys as To, reopenFromList as Tr, withMemoryConfirm as Ts, KIND_LABEL as Tt, readLocal as Tu, useMemoryDetail as U, stepResult as Ua, gaugeOkWords as Uc, hookUrl as Ud, toneClass as Uf, pinItems as Ui, focusViewPopout as Ul, commitLaneHint as Un, computeVisible as Uo, freezeTerm as Ur, deckMode as Us, isDialogAnswered as Ut, BREAK_DEFAULT_MINUTES as Uu, useIntakeWarm as V, stepCheck as Va, gateCover as Vc, haltedRemedies as Vd, chipOf as Vf, matchItems as Vi, focusMainWindow as Vl, clearStaleAlias as Vn, setDecisionsPicker as Vo, UNREACHABLE_MS as Vr, windowKey as Vs, answerFresh as Vt, setCalmBarDefaults as Vu, useMemoryHistory as W, ASK_FIRST_DESC as Wa, holdHead as Wc, isLive as Wd, toneOf as Wf, putInPrompt as Wi, installPopoutRegistry as Wl, commitNow as Wn, computeVisibleSlots as Wo, getTerm as Wr, markModeHintSeen as Ws, isDialogChanged as Wt, BREAK_MAX_MINUTES as Wu, useSlots as X, laneChoice as Xa, heldNoticeHidden as Xc, optionLabel as Xd, fmtTokens as Xf, remoteItems as Xi, popoutSupported as Xl, deleteSession as Xn, withoutParked as Xo, parkedTitles as Xr, findPlan as Xs, focusQueueInput as Xt, clampBreakMinutes as Xu, useSettingsDoc as Y, detachableGroup as Ya, heldLine as Yc, newStep as Yd, fmtDurationShort as Yf, refreshHub as Yi, keyView as Yl, deleteMenuTitle as Yn, withParked as Yo, parkTerms as Yr, behaviorsHash as Ys, whatChanged as Yt, armBreak as Yu, useTestPlans as Z, laneLockReason as Za, heldNoticeKey as Zc, parallelSpan as Zd, fmtUsd as Zf, removeItem as Zi, popoutTitle as Zl, dockSession as Zn, askedQuestion as Zo, peekTerm as Zr, installVerifyRedirect as Zs, forkBlockReason as Zt, clampIdleMinutes as Zu, refreshInstancesSoon as _, nextStep as _a, VERIFYING_LABEL as _c, setToastSink as _d, triggerMakesSession as _f, addText as _i, agentTabName as _l, leadsTeamRun as _n, useRuns as _o, require_jsx_runtime as _p, pauseSession as _r, parentChip as _s, showsReadyMinutes as _t, lsKeyFor as _u, isMovingRow as a, useHub as aa, nextTip as ac, wasAway as ad, scheduleOfWhen as af, isShown as ai, backgroundJobs as al, chipFor as an, cancelRun as ao, noteServerHome as ap, hideSession as ar, placeNewWorkers as as, FIX_ROUNDS as at, viewPopoutSupported as au, refreshProviders as b, stageMeta as ba, agentBlockedState as bc, EVENT_LABEL as bd, whenFormOf as bf, canCopyImage as bi, fitForget as bl, newestReportTs as bn, groupTitle as bo, __toESM as bp, popOutView as br, workerLine as bs, verifySentence as bt, noteRefused as bu, prefetchIntakePanels as c, whoLabel as ca, CLASS_IDLE as cc, guestNote as cd, sourcePlanOptions as cf, useWsTerm as ci, formatSpan as cl, codeSpans as cn, runPath as co, splitPath as cp, keptRunningText as cr, isVerifySession as cs, VERIFY_NOTES_MAX as ct, isDevShell as cu, queryClient as d, checkChip as da, railClassOf as dc, apiRaw as dd, stepStateOf as df, clampTermFontSize as di, parseDuration as dl, decidePrompt as dn, refreshRuns as do, Dl as dp, mergeSession as dr, escalationText as ds, WHO_CHOICES as dt, PREF_MAP as du, say as ea, useBehaviorsFocus as ec, loadSeen as ed, planChoices as ef, rethemeAll as ei, heldRows as el, splitGate as en, pickFastTrack as eo, provLabel as ep, endRefused as er, keepFamiliesTogether as es, useTraffic as et, renamePopout as eu, refreshAuthProfiles as f, chipState as fa, railSortStep as fc, apiText as fd, stopsBefore as ff, onTermFontChange as fi, BRANCH_ROOM_PX as fl, deliveryText as fn, ruleOn as fo, useQuery as fp, moveErrorText as fr, inFamily as fs, envRowErrors as ft, SEEDED_KEY as fu, refreshInstances as g, liveStep as ga, VERIFIED_LABEL as gc, retractToast as gd, triggerGroup as gf, addFiles as gi, accountSwitched as gl, headerSummary as gn, useRun as go, useQueryClient as gp, openMoveSession as gr, messageToastText as gs, readyChoices as gt, flushPrefsOnHide as gu, refreshGithubStatus as h, followAutopilot as ha, STATE_LABEL as hc, publishToast as hd, stripParts as hf, agentCopyText as hi, TITLE_ROOM_PX as hl, finishedStatus as hn, useOutbox as ho, QueryClientProvider as hp, moveToRepoSession as hr, messageNotif as hs, envsToSave as ht, flushPrefWrites as hu, holdWorking as i, usageLine as ia, markUsed as ic, snoozeArm as id, rowWaitsOnYou as if, installRepaintTriggers as ii, backgroundChip as il, TEAM_RUN_LABEL as in, teamRunCaps as io, isWindowsFullPath as ip, hasPrSupport as ir, placeNewRunMembers as is, ENV_REACH_MAX as it, viewKey as iu, useDevices as j, verifyStopFace as ja, noteActivity as jc, WAITING_KIND_HEAD as jd, laneDefault as jf, dragSet as ji, installPopoutLink as jl, orderWorthShowing as jn, installGlobalDropGuards as jo, sessionsWord as jr, SIDEBAR_MAX_W as js, leftoverCount as jt, withoutEcho as ju, useCachedLiveBranch as k, planForSession as ka, idleUncommittedText as kc, TRIGGER_LABEL as kd, SOURCE_OFF_LABEL as kf, deviceNotes as ki, togglePaneItem as kl, fenceChips as kn, copyText as ko, selectSession as kr, openSettings as ks, groupByParent as kt, setRefusedListener as ku, putSettingsDoc as l, __vitePreload as la, RAIL_SORT_LABEL as lc, ApiError as ld, sourceReach as lf, TERM_FONT_SIZE_MAX as li, jobPastExpectedNote as ll, composeChips as ln, suggestedBudget as lo, L as lp, landPendingSession as lr, LANE_HEAD as ls, VERIFY_ON_FAIL as lt, isFullScreen as lu, refreshExtensions as m, fastTrackStep as ma, REASON_LABEL as mc, looksLikeError as md, stripDots as mf, termFontSize as mi, TAB_ICON as ml, familyOf as mn, useNotifyConfig as mo, QueryClientContext as mp, moveSession as mr, lineageMark as ms, envsOf as mt, dirtyFields as mu, extensionsNow as n, stateWord as na, markDismissed as nc, saveArm as nd, repeatLines as nf, subscribeTermStates as ni, isHeldOffline as nl, suggestionPill as nn, splitBlockReason as no, agentName as np, folderInUseText as nr, orderedInstances as ns, useVerifyEnvironments as nt, usePoppedOut as nu, patchInstance as o, useHubDevices as oa, saveTipsProgress as oc, wasReload as od, sessionGone as of, repaintTerm as oi, EXPECT_PRESETS as ol, claimComposeRequest as on, raiseBudget as oo, pathLeaf as op, ideSession as or, railNesting as os, READY_MINUTES_HINT as ot, hasNativeWindowControls as ou, refreshConfig as p, clearStep as pa, PAUSED_BY_YOU_LABEL as pc, instApi as pd, stopsSummaryWords as pf, setTermFontSize as pi, FIT_START as pl, diffText as pn, runLookups as po, keepPreviousData as pp, moveRefusal as pr, laneOf as ps, envTitle as pt, THEME_CHANGED as pu, usePeerLinks as q, SERVER_NO_TOGETHER as qa, waitClears as qc, kindOfGroup as qd, errMsg as qf, rebuildHub as qi, isViewPoppedOut as ql, deleteConfirmText as qn, previewRowsFor as qo, leaseTerms as qr, setDeckMode as qs, sameDialogShape as qt, IDLE_MAX_MINUTES as qu, fetchSettingsDoc as r, updateItem as ra, markShown as rc, saveSeen as rd, retryWorksGone as rf, termCover as ri, isHeldRefusal as rl, ALL_WORKERS as rn, splitSession as ro, fullPathHint as rp, forgetClosed as rr, orderedKeys as rs, ENV_NAME_MAX as rt, usePoppedViews as ru, prefetchIntakeMeta as s, useHubUi as sa, tipShouldHide as sc, create as sd, skipCarriesOn as sf, trackRepaint as si, expectOf as sl, clockTime as sn, runAction$1 as so, serverIsWindows as sp, instances as sr, sameNest as ss, READY_MINUTES_MAX as st, inShell as su, endSettled as t, startDrag as ta, loadTipsProgress as tc, openArm as td, planFromSteps as tf, setWheelDamping as ti, heldWasQueued as tl, splitSuggestion as tn, setLaneWhenReady as to, relTime as tp, failPendingSession as tr, movedRailOrder as ts, useUsage as tt, usePopouts as tu, putTicketingSources as u, activityChip as ua, inRailOrder as uc, api as ud, stepActor as uf, TERM_FONT_SIZE_MIN as ui, jobPastExpectedRow as ul, composePlaceholder as un, taskPath as uo, o as up, makePrSession as ur, childrenByParent as us, WHERE_BRANCH as ut, onFullScreenChanged as uu, refreshMindflockStatus as v, reconcileLoopReset as va, agentBlocked as vc, toast as vd, triggerPausable as vf, addedToast as vi, asPaneHeaderPref as vl, logEntries as vn, RUN_DONE_STATES as vo, require_react as vp, popOutCurrent as vr, rollup as vs, verifyConfig as vt, normalizePresets as vu, releaseWorking as w, withVerifyVerdict as wa, effectiveActivity as wc, ON_FAIL_LABEL as wd, LANE_DESC as wf, copyIntoMany as wi, movePaneItem as wl, sendPlan as wn, shippedBadge as wo, reopenClosed as wr, subscribeMemoryConfirm as ws, ACTION_LABEL as wt, readAllLocal as wu, refreshRecentlyClosed as x, stepInFlight as xa, agentMissing as xc, EVENT_TRIGGERS as xd, youItems as xf, codesOf as xi, fitLevelOf as xl, normThread as xn, queuedLine as xo, pushSession as xr, currentMemoryConfirm as xs, verifyWhenWords as xt, pendingFields as xu, refreshPanel as y, resetStep as ya, agentBlockedLine as yc, EVENT_GROUP_HINT as yd, waitingAuto as yf, bringHere as yi, diffTab as yl, mergeOlder as yn, groupLanding as yo, __commonJSMin as yp, popOutSession as yr, shipLine as ys, verifyFace as yt, notePrefWrite as yu, useGithubStatus as z, planShipped as za, verifyWord as zc, flightDrives as zd, STATE_WORDS as zf, itemsWord as zi, announcePopout as zl, branchSession as zn, doorStart as zo, windowName as zr, tabForTarget as zs, toggle as zt, orderedBars as zu };
