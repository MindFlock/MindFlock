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
var GLYPHS = new Map(Array.from("<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"0\" height=\"0\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"1.6\" stroke-linecap=\"round\" stroke-linejoin=\"round\" aria-hidden=\"true\">\n<!-- MindFlock 1.0 icon set. Original, drawn for MindFlock, Apache-2.0 (ICONS.md has one row per glyph).\n     One style: a 24-unit grid, 1.6 stroke at every size, round caps and joins, currentColor;\n     no fills except small dots, the paused bars and the bird. icons/Icon.tsx draws them. -->\n<!-- Views -->\n<symbol id=\"v-terminals\" viewBox=\"0 0 24 24\"><rect x=\"3.5\" y=\"3.5\" width=\"7\" height=\"7\" rx=\"1.5\"/><rect x=\"13.5\" y=\"3.5\" width=\"7\" height=\"7\" rx=\"1.5\"/><rect x=\"3.5\" y=\"13.5\" width=\"7\" height=\"7\" rx=\"1.5\"/><rect x=\"13.5\" y=\"13.5\" width=\"7\" height=\"7\" rx=\"1.5\"/></symbol>\n<symbol id=\"route\" viewBox=\"0 0 24 24\"><circle cx=\"4.5\" cy=\"12\" r=\"2\"/><circle cx=\"12\" cy=\"12\" r=\"2\"/><circle cx=\"19.5\" cy=\"12\" r=\"2\"/><path d=\"M6.5 12h3.5M14 12h3.5\"/></symbol>\n<symbol id=\"sidebar\" viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"4.5\" width=\"18\" height=\"15\" rx=\"2.5\"/><path d=\"M9.5 4.5v15\"/></symbol>\n<symbol id=\"popout\" viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"4.5\" width=\"18\" height=\"15\" rx=\"2.5\"/><path d=\"M3 8.5h18M10 16.5l5-5M11.5 11.5H15V15\"/></symbol>\n<symbol id=\"bird\" viewBox=\"0 0 24 24\"><path fill=\"currentColor\" stroke=\"none\" d=\"M12 5.2c.9 0 1.6.7 1.6 1.6v.9c2.3-1.5 5.1-2.2 8.6-2-2.7 1.4-5 3.2-6.8 5.4l-1.5 1.8.8 5.9-2.7-2.9-2.7 2.9.8-5.9-1.5-1.8C6.8 8.9 4.5 7.1 1.8 5.7c3.5-.2 6.3.5 8.6 2v-.9c0-.9.7-1.6 1.6-1.6z\"/></symbol>\n<!-- States: shape and colour; the word goes in the tooltip and aria -->\n<symbol id=\"st-working\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"3\" fill=\"currentColor\" stroke=\"none\"/><circle class=\"i-turn\" cx=\"12\" cy=\"12\" r=\"8\" stroke-dasharray=\"2.6 3.68\"/></symbol>\n<symbol id=\"st-asks\" viewBox=\"0 0 24 24\"><path d=\"M6.5 4.5h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H11l-4.5 3.5v-3.5a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2z\"/><path d=\"M12 7.6v3.6\"/><circle cx=\"12\" cy=\"13.8\" r=\"1\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"st-review\" viewBox=\"0 0 24 24\"><path d=\"M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12z\"/><circle cx=\"12\" cy=\"12\" r=\"2.6\"/></symbol>\n<symbol id=\"st-paused\" viewBox=\"0 0 24 24\"><rect x=\"7\" y=\"6\" width=\"3.6\" height=\"12\" rx=\"1.2\" fill=\"currentColor\" stroke=\"none\"/><rect x=\"13.4\" y=\"6\" width=\"3.6\" height=\"12\" rx=\"1.2\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"st-failed\" viewBox=\"0 0 24 24\"><path d=\"M12 3.8l8.8 15.4H3.2z\"/><path d=\"M12 9.6v4\"/><circle cx=\"12\" cy=\"16.4\" r=\"1\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"st-offline\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8\" stroke-dasharray=\"4.6 3.78\"/><path d=\"M6.6 17.4L17.4 6.6\"/></symbol>\n<symbol id=\"st-waiting\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M12 7.5V12l3 2\"/></symbol>\n<symbol id=\"st-idle\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"7.5\"/></symbol>\n<symbol id=\"st-landed\" viewBox=\"0 0 24 24\"><path d=\"M6.5 11l3.5 3.5L17.5 7M4 19h16\"/></symbol>\n<!-- Git and shipping -->\n<symbol id=\"branch\" viewBox=\"0 0 24 24\"><circle cx=\"6.5\" cy=\"5.5\" r=\"2\"/><circle cx=\"6.5\" cy=\"18.5\" r=\"2\"/><circle cx=\"17.5\" cy=\"7.5\" r=\"2\"/><path d=\"M6.5 7.5v9M17.5 9.5c0 4-5 3.5-9.6 7.6\"/></symbol>\n<symbol id=\"commit\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"3.5\"/><path d=\"M3 12h5.5M15.5 12H21\"/></symbol>\n<symbol id=\"push\" viewBox=\"0 0 24 24\"><path d=\"M12 15V4.5M7.5 9L12 4.5 16.5 9M5 19.5h14\"/></symbol>\n<symbol id=\"pr\" viewBox=\"0 0 24 24\"><circle cx=\"6.5\" cy=\"5.5\" r=\"2\"/><circle cx=\"6.5\" cy=\"18.5\" r=\"2\"/><circle cx=\"17.5\" cy=\"18.5\" r=\"2\"/><path d=\"M6.5 7.5v9M17.5 16.5v-7A2.5 2.5 0 0 0 15 7h-4M12.5 4.5L10 7l2.5 2.5\"/></symbol>\n<symbol id=\"merge\" viewBox=\"0 0 24 24\"><circle cx=\"6.5\" cy=\"5.5\" r=\"2\"/><circle cx=\"6.5\" cy=\"18.5\" r=\"2\"/><circle cx=\"17.5\" cy=\"13\" r=\"2\"/><path d=\"M6.5 7.5v9M6.5 8c0 3.5 4 5 9 5\"/></symbol>\n<symbol id=\"ci\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M8.3 12.3l2.5 2.5 4.9-5.3\"/></symbol>\n<symbol id=\"diff\" viewBox=\"0 0 24 24\"><rect x=\"4.5\" y=\"3.5\" width=\"15\" height=\"17\" rx=\"2.5\"/><path d=\"M12 7v6M9 10h6M9 16.5h6\"/></symbol>\n<!-- Places -->\n<symbol id=\"plus\" viewBox=\"0 0 24 24\"><path d=\"M12 5v14M5 12h14\"/></symbol>\n<symbol id=\"incoming\" viewBox=\"0 0 24 24\"><path d=\"M3.5 13.5l2.5-8h12l2.5 8v5a1.5 1.5 0 0 1-1.5 1.5H5a1.5 1.5 0 0 1-1.5-1.5z\"/><path d=\"M3.5 13.5H9l1 2h4l1-2h5.5\"/></symbol>\n<symbol id=\"send\" viewBox=\"0 0 24 24\"><path d=\"M4.5 11.8L19.5 4.5l-5.2 15-3.1-6.4zM11.2 13.1l8.3-8.6\"/></symbol>\n<symbol id=\"idea\" viewBox=\"0 0 24 24\"><path d=\"M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.7.6 1.1 1.4 1.1 2.2h5c0-.8.4-1.6 1.1-2.2A6 6 0 0 0 12 3z\"/></symbol>\n<symbol id=\"schedule\" viewBox=\"0 0 24 24\"><rect x=\"3.5\" y=\"5\" width=\"17\" height=\"15.5\" rx=\"2\"/><path d=\"M3.5 9.5h17M8 3v4M16 3v4M12 12.5v3l2 1.2\"/></symbol>\n<symbol id=\"shared\" viewBox=\"0 0 24 24\"><path d=\"M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z\"/><circle cx=\"9.5\" cy=\"13.5\" r=\"1.6\"/><circle cx=\"15\" cy=\"13.5\" r=\"1.6\"/><path d=\"M11.1 13.5h2.3\"/></symbol>\n<symbol id=\"gear\" viewBox=\"0 0 24 24\"><path d=\"M18.5 9.3l.3.9 2.3.2v3.2l-2.3.2-.3.9-.4.8 1.4 1.8-2.2 2.2-1.8-1.4-.8.4-.9.3-.2 2.3h-3.2l-.2-2.3-.9-.3-.8-.4-1.8 1.4-2.2-2.2 1.4-1.8-.4-.8-.3-.9-2.3-.2v-3.2l2.3-.2.3-.9.4-.8-1.4-1.8 2.2-2.2 1.8 1.4.8-.4.9-.3.2-2.3h3.2l.2 2.3.9.3.8.4 1.8-1.4 2.2 2.2-1.4 1.8z\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/></symbol>\n<symbol id=\"help\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M9.6 9.5a2.5 2.5 0 1 1 3.4 2.3c-.6.3-1 .8-1 1.5v.6\"/><circle cx=\"12\" cy=\"17\" r=\"1\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"bell\" viewBox=\"0 0 24 24\"><path d=\"M18 9.5a6 6 0 0 0-12 0c0 6.5-2.5 8-2.5 8h17s-2.5-1.5-2.5-8M10 20.5a2.2 2.2 0 0 0 4 0\"/></symbol>\n<symbol id=\"mic\" viewBox=\"0 0 24 24\"><rect x=\"9\" y=\"3.5\" width=\"6\" height=\"11\" rx=\"3\"/><path d=\"M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3\"/></symbol>\n<symbol id=\"folder\" viewBox=\"0 0 24 24\"><path d=\"M3.5 7A1.5 1.5 0 0 1 5 5.5h4l2 2h8A1.5 1.5 0 0 1 20.5 9v8.5A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z\"/></symbol>\n<!-- Actions -->\n<symbol id=\"agent\" viewBox=\"0 0 24 24\"><path d=\"M12 4l2.1 5.9L20 12l-5.9 2.1L12 20l-2.1-5.9L4 12l5.9-2.1z\"/></symbol>\n<symbol id=\"terminal\" viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"4.5\" width=\"18\" height=\"15\" rx=\"2.5\"/><path d=\"M7 9.5l3 2.5-3 2.5M12.5 15H17\"/></symbol>\n<symbol id=\"search\" viewBox=\"0 0 24 24\"><circle cx=\"11\" cy=\"11\" r=\"6.5\"/><path d=\"M16 16l4.5 4.5\"/></symbol>\n<symbol id=\"restart\" viewBox=\"0 0 24 24\"><path d=\"M4.5 12a7.5 7.5 0 1 0 2.2-5.3M4.5 4v4.5H9\"/></symbol>\n<symbol id=\"play\" viewBox=\"0 0 24 24\"><path d=\"M8 5.5v13l10-6.5z\"/></symbol>\n<symbol id=\"pause\" viewBox=\"0 0 24 24\"><path d=\"M9 6v12M15 6v12\"/></symbol>\n<symbol id=\"stop\" viewBox=\"0 0 24 24\"><rect x=\"6\" y=\"6\" width=\"12\" height=\"12\" rx=\"2\"/></symbol>\n<symbol id=\"copy\" viewBox=\"0 0 24 24\"><rect x=\"8.5\" y=\"8.5\" width=\"12\" height=\"12\" rx=\"2\"/><path d=\"M15.5 8.5v-3a2 2 0 0 0-2-2h-8a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h3\"/></symbol>\n<symbol id=\"edit\" viewBox=\"0 0 24 24\"><path d=\"M14.5 5.5l4 4L8 20H4v-4zM12.5 7.5l4 4\"/></symbol>\n<symbol id=\"trash\" viewBox=\"0 0 24 24\"><path d=\"M4.5 6.5h15M9.5 6.5v-2h5v2M6.5 6.5l1 13h9l1-13M10.5 10.5v5.5M13.5 10.5v5.5\"/></symbol>\n<symbol id=\"more\" viewBox=\"0 0 24 24\"><circle cx=\"5\" cy=\"12\" r=\"1.5\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"12\" cy=\"12\" r=\"1.5\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"19\" cy=\"12\" r=\"1.5\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"x\" viewBox=\"0 0 24 24\"><path d=\"M6.5 6.5l11 11M17.5 6.5l-11 11\"/></symbol>\n<symbol id=\"chev-l\" viewBox=\"0 0 24 24\"><path d=\"M14.5 6l-6 6 6 6\"/></symbol>\n<symbol id=\"chev-r\" viewBox=\"0 0 24 24\"><path d=\"M9.5 6l6 6-6 6\"/></symbol>\n<symbol id=\"chev-u\" viewBox=\"0 0 24 24\"><path d=\"M6 14.5l6-6 6 6\"/></symbol>\n<symbol id=\"chev-d\" viewBox=\"0 0 24 24\"><path d=\"M6 9.5l6 6 6-6\"/></symbol>\n<symbol id=\"check\" viewBox=\"0 0 24 24\"><path d=\"M5 12.5l4.5 4.5L19 7.5\"/></symbol>\n<symbol id=\"external\" viewBox=\"0 0 24 24\"><path d=\"M14 4.5h5.5V10M19.5 4.5L11 13M17 14v4a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 18V8.5A1.5 1.5 0 0 1 6 7h4\"/></symbol>\n<symbol id=\"pin\" viewBox=\"0 0 24 24\"><path d=\"M9 3.5h6M10 3.5V9l-3.5 4h11L14 9V3.5M12 13v7.5\"/></symbol>\n<symbol id=\"star\" viewBox=\"0 0 24 24\"><path d=\"M12 3.8l2.5 5.2 5.6.7-4.1 3.9 1 5.6-5-2.7-5 2.7 1-5.6-4.1-3.9 5.6-.7z\"/></symbol>\n<symbol id=\"filter\" viewBox=\"0 0 24 24\"><path d=\"M4 5.5h16l-6.2 7.3v5.7l-3.6 2v-7.7z\"/></symbol>\n<symbol id=\"sort\" viewBox=\"0 0 24 24\"><path d=\"M8 4.5v15M4.5 16L8 19.5l3.5-3.5M16 19.5v-15M12.5 8L16 4.5 19.5 8\"/></symbol>\n<symbol id=\"keyboard\" viewBox=\"0 0 24 24\"><rect x=\"2.5\" y=\"6\" width=\"19\" height=\"12\" rx=\"2\"/><path d=\"M6.5 10h.01M10 10h.01M13.5 10h.01M17 10h.01M7.5 14h9\"/></symbol>\n<symbol id=\"undo\" viewBox=\"0 0 24 24\"><path d=\"M9 7l-4.5 4.5L9 16M4.5 11.5H15a4.5 4.5 0 0 1 0 9h-2\"/></symbol>\n<symbol id=\"grip\" viewBox=\"0 0 24 24\"><circle cx=\"9\" cy=\"7.5\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"15\" cy=\"7.5\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"9\" cy=\"12\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"15\" cy=\"12\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"9\" cy=\"16.5\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/><circle cx=\"15\" cy=\"16.5\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"dot\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"3.2\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<!-- Bar pills and popovers -->\n<symbol id=\"device\" viewBox=\"0 0 24 24\"><rect x=\"4.5\" y=\"5\" width=\"15\" height=\"10\" rx=\"1.5\"/><path d=\"M2.5 18.5h19\"/></symbol>\n<symbol id=\"phone\" viewBox=\"0 0 24 24\"><rect x=\"7\" y=\"2.5\" width=\"10\" height=\"19\" rx=\"2.5\"/><path d=\"M11 18.5h2\"/></symbol>\n<symbol id=\"queue\" viewBox=\"0 0 24 24\"><path d=\"M4 6.5h16M4 12h16M4 17.5h9M17 15.5l3 2-3 2\"/></symbol>\n<symbol id=\"port\" viewBox=\"0 0 24 24\"><rect x=\"5.5\" y=\"7.5\" width=\"13\" height=\"5.5\" rx=\"1.5\"/><path d=\"M8 3.5v4M16 3.5v4M8.5 13v1.5a3.5 3.5 0 0 0 7 0V13M12 18v3\"/></symbol>\n<symbol id=\"memory\" viewBox=\"0 0 24 24\"><path d=\"M4 16a8 8 0 0 1 16 0M12 16l3.5-4.5M3 19.5h18\"/><circle cx=\"12\" cy=\"16\" r=\"1.2\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"cpu\" viewBox=\"0 0 24 24\"><path d=\"M2.5 12.5h4l2.5-6 4 12 2.8-8 1.7 2h4\"/></symbol>\n<symbol id=\"update\" viewBox=\"0 0 24 24\"><path d=\"M12 3.5v11M7.5 10l4.5 4.5 4.5-4.5M4.5 15.5v3a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-3\"/></symbol>\n<symbol id=\"account\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"8.5\" r=\"3.5\"/><path d=\"M5 20c.8-3.7 3.6-5.5 7-5.5s6.2 1.8 7 5.5\"/></symbol>\n<symbol id=\"flock\" viewBox=\"0 0 24 24\"><path d=\"M2.5 13.5c1.7-1 3.2-.6 4.4 1 1.2-1.6 2.7-2 4.4-1M12.5 6.5c1.5-.9 2.8-.5 3.8.9 1-1.4 2.3-1.8 3.8-.9M13.5 17c1.2-.7 2.3-.4 3.1.7.8-1.1 1.9-1.4 3.1-.7\"/></symbol>\n<symbol id=\"cloud\" viewBox=\"0 0 24 24\"><path d=\"M7 18.5a4 4 0 0 1-.6-7.95A5.5 5.5 0 0 1 17 9.2a4.65 4.65 0 0 1 .5 9.3z\"/></symbol>\n<symbol id=\"moon\" viewBox=\"0 0 24 24\"><path d=\"M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z\"/></symbol>\n<!-- Decisions: the No that returns work, and the kind glyphs -->\n<symbol id=\"send-back\" viewBox=\"0 0 24 24\"><path d=\"M10 6l-5.5 5.5L10 17M5 11.5h9a5.5 5.5 0 0 1 5.5 5.5v1\"/></symbol>\n<symbol id=\"k-permission\" viewBox=\"0 0 24 24\"><path d=\"M12 3l7 3v5.5c0 4.2-3 7.6-7 9.5-4-1.9-7-5.3-7-9.5V6z\"/><circle cx=\"12\" cy=\"10.5\" r=\"1.6\"/><path d=\"M12 12.1v3.4\"/></symbol>\n<symbol id=\"k-review\" viewBox=\"0 0 24 24\"><path d=\"M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12z\"/><circle cx=\"12\" cy=\"12\" r=\"2.6\"/></symbol>\n<symbol id=\"k-stop\" viewBox=\"0 0 24 24\"><path d=\"M8 13V6.5a1.3 1.3 0 0 1 2.6 0V12M10.6 11V5a1.3 1.3 0 0 1 2.6 0v6M13.2 11V6a1.3 1.3 0 0 1 2.6 0v6.5M15.8 9.5a1.3 1.3 0 0 1 2.6 0V14c0 4-2.7 6.5-6.2 6.5-2.6 0-4.3-1.3-5.6-3.4L4.5 14c-.7-1.1.6-2.4 1.7-1.6L8 14\"/></symbol>\n<symbol id=\"k-failed\" viewBox=\"0 0 24 24\"><path d=\"M8.3 3h7.4L21 8.3v7.4L15.7 21H8.3L3 15.7V8.3z\"/><path d=\"M12 7.5V13\"/><circle cx=\"12\" cy=\"16.2\" r=\"1\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"k-paused\" viewBox=\"0 0 24 24\"><rect x=\"7\" y=\"6\" width=\"3.6\" height=\"12\" rx=\"1.2\"/><rect x=\"13.4\" y=\"6\" width=\"3.6\" height=\"12\" rx=\"1.2\"/></symbol>\n<symbol id=\"k-plan\" viewBox=\"0 0 24 24\"><path d=\"M3.5 6.5L9 4l6 2.5L20.5 4v13.5L15 20l-6-2.5-5.5 2.5zM9 4v13.5M15 6.5V20\"/></symbol>\n<symbol id=\"k-question\" viewBox=\"0 0 24 24\"><path d=\"M4 5.5h16v10H10l-4.5 4v-4H4z\"/><path d=\"M10 9a2 2 0 1 1 3 1.7c-.7.4-1 .8-1 1.5\"/><circle cx=\"12\" cy=\"13.9\" r=\".9\" fill=\"currentColor\" stroke=\"none\"/></symbol>\n<symbol id=\"k-followup\" viewBox=\"0 0 24 24\"><circle cx=\"10.5\" cy=\"10.5\" r=\"6.5\"/><path d=\"M15.2 15.2l5.3 5.3M8 9.3h5M8 11.8h3.5\"/></symbol>\n<symbol id=\"k-ship\" viewBox=\"0 0 24 24\"><circle cx=\"6.5\" cy=\"5.5\" r=\"2\"/><circle cx=\"6.5\" cy=\"18.5\" r=\"2\"/><circle cx=\"17.5\" cy=\"18.5\" r=\"2\"/><path d=\"M6.5 7.5v9M17.5 16.5v-7A2.5 2.5 0 0 0 15 7h-4M12.5 4.5L10 7l2.5 2.5\"/></symbol>\n<symbol id=\"k-account\" viewBox=\"0 0 24 24\"><circle cx=\"9\" cy=\"8.5\" r=\"3\"/><circle cx=\"16.5\" cy=\"9.5\" r=\"2.5\"/><path d=\"M3.5 19c.5-3.3 2.7-5 5.5-5s5 1.7 5.5 5M16 14c2.6 0 4.2 1.5 4.6 4.5\"/></symbol>\n<symbol id=\"k-move\" viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"5\" width=\"11\" height=\"8\" rx=\"1.5\"/><path d=\"M6 17h5M15 15h6M18.5 12.5L21 15l-2.5 2.5\"/></symbol>\n<!-- Route stops: the route editor's stop kinds, redrawn at 1.6 on this grid -->\n<symbol id=\"stop-agent\" viewBox=\"0 0 24 24\"><path d=\"M12 4l2.1 5.9L20 12l-5.9 2.1L12 20l-2.1-5.9L4 12l5.9-2.1z\"/></symbol>\n<symbol id=\"stop-task\" viewBox=\"0 0 24 24\"><rect x=\"5\" y=\"5\" width=\"14\" height=\"16\" rx=\"2\"/><path d=\"M9 5V3.5h6V5M8.5 10.5h7M8.5 14.5h5\"/></symbol>\n<symbol id=\"stop-session\" viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"4\" width=\"18\" height=\"16\" rx=\"2.5\"/><path d=\"M7 10l3 3-3 3M12 16h4\"/></symbol>\n<symbol id=\"stop-ship\" viewBox=\"0 0 24 24\"><path d=\"M12 16V4M7 9l5-5 5 5M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3\"/></symbol>\n<symbol id=\"stop-verify\" viewBox=\"0 0 24 24\"><rect x=\"3.5\" y=\"3.5\" width=\"17\" height=\"17\" rx=\"3\"/><path d=\"M8 12.5l3 3L16.5 9\"/></symbol>\n<symbol id=\"stop-wait\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M12 7.5V12l3 2\"/></symbol>\n<symbol id=\"stop-reviews\" viewBox=\"0 0 24 24\"><path d=\"M20 14a2 2 0 0 1-2 2H8l-4 4V6a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2zM8 9h8M8 12.5h5\"/></symbol>\n<symbol id=\"stop-checks\" viewBox=\"0 0 24 24\"><path d=\"M12 3l7.5 3v5.5c0 4.4-3.2 8.2-7.5 9.5-4.3-1.3-7.5-5.1-7.5-9.5V6zM8.5 12l2.5 2.5 4.5-4.5\"/></symbol>\n<symbol id=\"stop-command\" viewBox=\"0 0 24 24\"><path d=\"M4 17l6-6-6-6M12 19h8\"/></symbol>\n<symbol id=\"stop-ticket\" viewBox=\"0 0 24 24\"><path d=\"M3 8a2 2 0 0 1 0 4 2 2 0 0 1 0 4v2h18v-2a2 2 0 0 1 0-4 2 2 0 0 1 0-4V6H3z\"/><path d=\"M14 6v12\" stroke-dasharray=\"2 2\"/></symbol>\n<symbol id=\"stop-notify\" viewBox=\"0 0 24 24\"><path d=\"M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0\"/></symbol>\n<symbol id=\"stop-add\" viewBox=\"0 0 24 24\"><path d=\"M12 5v14M5 12h14\"/></symbol>\n<symbol id=\"stop-flown\" viewBox=\"0 0 24 24\"><path d=\"M2.5 12.5l4 4L14 8M10 15.5l1 1L21.5 6\"/></symbol>\n<symbol id=\"stop-split\" viewBox=\"0 0 24 24\"><path d=\"M4 12h5M9 12c3 0 4-6 8-6h3M9 12c3 0 4 6 8 6h3\"/></symbol>\n<symbol id=\"stop-join\" viewBox=\"0 0 24 24\"><path d=\"M4 6h3c4 0 5 6 8 6M4 18h3c4 0 5-6 8-6M15 12h5\"/></symbol>\n<symbol id=\"stop-test\" viewBox=\"0 0 24 24\"><path d=\"M9.5 3h5M10 3v6.2L5 18.5A1.8 1.8 0 0 0 6.6 21h10.8a1.8 1.8 0 0 0 1.6-2.5L14 9.2V3M7.5 15.5h9\"/></symbol>\n<symbol id=\"stop-sync\" viewBox=\"0 0 24 24\"><path d=\"M4 6h4c3 0 4 6 8 6h4M4 18h4c3 0 4-6 8-6M17 9l3 3-3 3\"/></symbol>\n<symbol id=\"stop-checkpoint\" viewBox=\"0 0 24 24\"><path d=\"M6 21V3.5M6 4.5h11.5l-2.5 4 2.5 4H6\"/></symbol>\n<symbol id=\"stop-land\" viewBox=\"0 0 24 24\"><path d=\"M3.5 9.5l3-1 4 3.5 6.5-2.3a1.6 1.6 0 0 1 1.1 3L8 16.5l-3.5-1M4 20h16\"/></symbol>\n<symbol id=\"stop-budget\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"8.5\"/><path d=\"M14.5 9.3c-.5-.9-1.4-1.3-2.5-1.3-1.6 0-2.6.8-2.6 1.9 0 2.6 5.3 1.3 5.3 4 0 1.2-1.1 2.1-2.7 2.1-1.3 0-2.3-.5-2.8-1.5M12 6v12\"/></symbol>\n<symbol id=\"stop-review\" viewBox=\"0 0 24 24\"><path d=\"M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12z\"/><circle cx=\"12\" cy=\"12\" r=\"2.8\"/></symbol>\n<symbol id=\"stop-judge\" viewBox=\"0 0 24 24\"><path d=\"M12 4v16M8 20h8M5 7h14M2.5 13L5 7l2.5 6a2.5 2.5 0 0 1-5 0zM16.5 13L19 7l2.5 6a2.5 2.5 0 0 1-5 0z\"/></symbol>\n<symbol id=\"stop-call\" viewBox=\"0 0 24 24\"><path d=\"M7 8V4.5M11 8V4.5M4.5 8h9v3a4.5 4.5 0 0 1-9 0zM9 15.5V20M15 12h5.5M18 9.5l2.5 2.5-2.5 2.5\"/></symbol>\n<symbol id=\"stop-listen\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"9.5\" r=\"1.6\"/><path d=\"M12 11v10M8.5 6a5 5 0 0 0 0 7M15.5 6a5 5 0 0 1 0 7M5.5 3.5a9 9 0 0 0 0 12M18.5 3.5a9 9 0 0 1 0 12\"/></symbol>\n<symbol id=\"stop-someone\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"8\" r=\"3.6\"/><path d=\"M4.5 20.5c.8-4 3.9-6 7.5-6s6.7 2 7.5 6\"/></symbol>\n<symbol id=\"stop-preview\" viewBox=\"0 0 24 24\"><rect x=\"3\" y=\"4\" width=\"18\" height=\"12\" rx=\"2\"/><circle cx=\"12\" cy=\"10\" r=\"3.6\"/><path d=\"M9 20h6M12 16v4M8.4 10h7.2M12 6.4c1.6 1.8 1.6 5.4 0 7.2M12 6.4c-1.6 1.8-1.6 5.4 0 7.2\"/></symbol>\n<symbol id=\"stop-loop\" viewBox=\"0 0 24 24\"><path d=\"M19.5 12a7.5 7.5 0 1 1-2.2-5.3M18.5 3v4.2h-4.2\"/></symbol>\n<symbol id=\"stop-screenshot\" viewBox=\"0 0 24 24\"><path d=\"M4 8.5h3l1.6-2.5h6.8L17 8.5h3a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5H4A1.5 1.5 0 0 1 2.5 18v-8A1.5 1.5 0 0 1 4 8.5z\"/><circle cx=\"12\" cy=\"13.5\" r=\"3.2\"/></symbol>\n<symbol id=\"stop-you\" viewBox=\"0 0 24 24\"><path d=\"M8 13V6.5a1.3 1.3 0 0 1 2.6 0V12M10.6 11V5a1.3 1.3 0 0 1 2.6 0v6M13.2 11V6a1.3 1.3 0 0 1 2.6 0v6.5M15.8 9.5a1.3 1.3 0 0 1 2.6 0V14c0 4-2.7 6.5-6.2 6.5-2.6 0-4.3-1.3-5.6-3.4L4.5 14c-.7-1.1.6-2.4 1.7-1.6L8 14\"/></symbol>\n<symbol id=\"stop-other\" viewBox=\"0 0 24 24\"><circle cx=\"12\" cy=\"12\" r=\"6\"/></symbol>\n</svg>\n".matchAll(/<symbol id="([^"]+)" viewBox="0 0 24 24">([\s\S]*?)<\/symbol>/g), (m) => [m[1], m[2]]));
function glyphMarkup(name) {
	return GLYPHS.get(name) ?? "";
}
//#endregion
export { __exportAll as a, __commonJSMin as i, require_jsx_runtime as n, __toESM as o, require_react as r, glyphMarkup as t };
