/* MindFlock Left over words — the phone page's twin of
* frontend/src/components/tidy/tidyPhone.ts (GENERATED from it: in frontend/,
* node scripts/build-tidy-words.mjs; do not edit here).
* window.MindFlockTidyWords: heldLine, emptyBody, emptiedLine, putBackLine,
* othersText, startHere, START_HERE, HELD_EMPTY, seenOf, humanSize, relTime — the
* desktop's own words for backend/web/static/mobile-leftovers.js. */
var MindFlockTidyWords = (function(exports) {
	Object.defineProperty(exports, Symbol.toStringTag, { value: "Module" });
	//#region src/lib/format.ts
	/** "40s ago" / "6m ago" / "2h ago" / "3d ago" since `ts` (epoch seconds) —
	* THE relative-time formatter. `suffix` replaces " ago": "" for the bare "6m"
	* a status line wants ("working · 6m"), " old" for an item's age. `now` pins
	* the clock (epoch seconds; default the real one). A future `ts` reads 0s. */
	function relTime(ts, opts = {}) {
		const suffix = opts.suffix ?? " ago";
		const [n, unit] = ladder((opts.now ?? Date.now() / 1e3) - ts);
		return n + unit + suffix;
	}
	/** The one step from seconds to s / m / h / d, rounded down. */
	function ladder(seconds) {
		const secs = Math.max(0, Math.floor(seconds));
		if (secs < 60) return [secs, "s"];
		if (secs < 3600) return [Math.floor(secs / 60), "m"];
		if (secs < 86400) return [Math.floor(secs / 3600), "h"];
		return [Math.floor(secs / 86400), "d"];
	}
	function humanSize(bytes) {
		if (bytes < 1024) return bytes + " B";
		if (bytes < 1048576) return (bytes / 1024).toFixed(1) + " KB";
		if (bytes < 1073741824) return (bytes / 1048576).toFixed(1) + " MB";
		return (bytes / 1073741824).toFixed(2) + " GB";
	}
	//#endregion
	//#region src/components/tidy/tidyModel.ts
	/** The sentence about programs MindFlock didn't start in a folder that is
	* about to move (judge 17, Z2): they are named, never ended. */
	function othersText(names) {
		return "Also in use by programs MindFlock didn't start: " + names.join(", ") + ". They keep running; the folder moves under them.";
	}
	/** The result line's one button after a deleted session's folder came
	* back: a new session in that folder, on its branch. */
	const START_HERE = "Start a session here";
	/** The Recently closed row a Put back's one folder still has (one folder
	* only: several get no button), or null. The cleanup story: after Put back,
	* Reopen when the row exists, Start a session here only when it does not. */
	function reopenHere(r) {
		if (r.back.length !== 1) return null;
		const ro = r.back[0].reopen;
		return ro && ro.id ? {
			id: ro.id,
			title: ro.title
		} : null;
	}
	/** The folder Put back returned whose session was deleted and is no longer
	* in Recently closed (one folder only: several get no button), or null. */
	function startHere(r) {
		if (r.back.length !== 1 || !r.back[0].start || !r.back[0].path || reopenHere(r)) return null;
		return {
			path: r.back[0].path,
			title: r.back[0].title
		};
	}
	/** One held row's line: who moved it, and, when no Trash is on its disk,
	* why it can't go there and where it is. */
	function heldLine(h) {
		return h.why + "." + (h.commits ? " " + h.commits + "." : "") + (h.trash === false && h.trash_words ? " " + h.trash_words + "." : "");
	}
	/** The Move to Trash dialog of one held folder (judge 12: MindFlock
	* never deletes it; the person's own Trash does, when they empty it). */
	function emptyBody(h) {
		return emptyBodyOf(h) + reopenLost(h?.reopen ? [h.reopen] : []);
	}
	/** What a Move to Trash ends: Reopen of a closed session whose folder this
	* is can no longer bring the folder back ("" when no such session). */
	function reopenLost(rows) {
		if (!rows.length) return "";
		if (rows.length === 1) return ` Reopen of ${rows[0].title} can no longer bring its folder back unless you put it back from the Trash first.`;
		return ` Reopen can no longer bring the folders of ${rows.length} closed sessions back unless you put them back from the Trash first.`;
	}
	function emptyBodyOf(h) {
		if (h?.clone && h.commits?.startsWith("May hold")) return "Moves it to the Trash. It may hold a whole clone (not all of it was searched): commits never pushed could exist only in it, and would leave with it when you empty the Trash.";
		if (h?.clone && h.commits?.startsWith("Holds")) return "Moves it to the Trash. It h" + h.commits.slice(1).replace(/: commits never pushed exist only in it$/, "") + ": commits in it that were never pushed exist only there, and leave with it when you empty the Trash.";
		if (h?.clone) return "Moves it to the Trash. It is a whole clone: commits in it that were never pushed exist only in it, and leave with it when you empty the Trash.";
		return "Moves it to the Trash. It leaves your disk when you empty the Trash.";
	}
	/** The rows the dialog listed, sent with Move to Trash: the server moves
	* only those (a row no dialog showed is never moved). */
	function seenOf(items) {
		const out = {};
		for (const h of items) if (h.trash !== false) out[h.id] = 0;
		return out;
	}
	/** A folder's path as a line says it: the home folder as ~, and a long one
	* cut in the middle (the start says where, the end names it). Windows: any
	* drive's Users folder, either slash, any case ("c:/users/sam/w" is ~/w);
	* a folder on another drive keeps its letter ("D:\\work\\w"), and the shared
	* profiles (Public, Default) are nobody's home. */
	function shownPath(path, max = 56) {
		const p = path.replace(/^(\/Users\/[^/]+|\/home\/[^/]+|[A-Za-z]:[\\/]Users[\\/](?!(?:Public|Default|Default User|All Users)(?:[\\/]|$))[^\\/]+)(?=[/\\]|$)/i, "~");
		if (p.length <= max) return p;
		const keep = max - 1;
		const head = Math.ceil(keep * .4);
		return p.slice(0, head) + "…" + p.slice(p.length - (keep - head));
	}
	/** What a Put back did, in one line: one folder says where it is now (its
	* session may be gone, so "where it was" names no place to look). */
	function putBackLine(r, name = (id) => id) {
		const parts = [];
		if (r.back.length === 1) parts.push(r.back[0].path ? `${name(r.back[0].id)} is back in ${shownPath(r.back[0].shown || r.back[0].path)}.` : `${name(r.back[0].id)} is back where it was.`);
		else if (r.back.length) parts.push(`${r.back.length} folders are back where they were.`);
		for (const b of r.back) if (b.note) parts.push(b.note);
		if (startHere(r)) parts.push("Its session is no longer in Recently closed.");
		const kept = Object.entries(r.kept);
		if (kept.length) parts.push(`${name(kept[0][0])} stays put away: ${kept[0][1]}.`);
		return parts.join(" ");
	}
	/** What a Move to Trash did, in one line: one folder by its name, several
	* counted. */
	function emptiedLine(r, name) {
		const n = r.emptied.length;
		const parts = [];
		if (n) parts.push(`Moved ${n === 1 ? name ? name(r.emptied[0].id) : "1 folder" : n + " folders"} to the Trash` + (r.bytes ? ` (${humanSize(r.bytes)})` : "") + `. ${n === 1 ? "It leaves" : "They leave"} your disk when you empty the Trash.`);
		const kept = Object.entries(r.kept);
		if (kept.length) parts.push(`${kept.length} not moved: ${kept[0][1]}.`);
		return parts.join(" ");
	}
	//#endregion
	exports.HELD_EMPTY = "Nothing put away. When you delete a session, its folder waits here until you put it back or move it to the Trash.";
	exports.START_HERE = START_HERE;
	exports.emptiedLine = emptiedLine;
	exports.emptyBody = emptyBody;
	exports.heldLine = heldLine;
	exports.humanSize = humanSize;
	exports.othersText = othersText;
	exports.putBackLine = putBackLine;
	exports.relTime = relTime;
	exports.reopenHere = reopenHere;
	exports.seenOf = seenOf;
	exports.startHere = startHere;
	return exports;
})({});
