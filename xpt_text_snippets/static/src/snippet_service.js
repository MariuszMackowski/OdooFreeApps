import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";

/** @returns {boolean} True if el is a text-editable element */
function isEditable(el) {
    if (!el) return false;
    const tag = el.tagName;
    if (tag === "INPUT") {
        const type = (el.type || "text").toLowerCase();
        return ["text", "search", "url", "email", "tel"].includes(type);
    }
    if (tag === "TEXTAREA") return true;
    if (el.isContentEditable) return true;
    return false;
}

/**
 * Returns text content from the start of el up to the current cursor,
 * and the cursor offset. Works for both input/textarea and contenteditable.
 */
function getTextBeforeCursor(el) {
    if (el.tagName === "INPUT" || el.tagName === "TEXTAREA") {
        return { text: el.value.slice(0, el.selectionStart), offset: el.selectionStart };
    }
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount || !el.contains(sel.anchorNode)) return null;
    const range = document.createRange();
    range.setStart(el, 0);
    range.setEnd(sel.anchorNode, sel.anchorOffset);
    return { text: range.toString(), anchorNode: sel.anchorNode, anchorOffset: sel.anchorOffset };
}

/**
 * Inserts text into a plain input or textarea, replacing the range
 * [fromPos, fromPos + length] with the given text.
 */
function insertInInput(el, text, fromPos, length) {
    el.setRangeText(text, fromPos, fromPos + length, "end");
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.focus();
}

/**
 * Inserts text into a contenteditable element, replacing the //search text.
 * Assumes anchorNode is a text node and anchorOffset >= length (common case:
 * user just finished typing //search in one text node).
 */
function insertInContentEditable(text, anchorNode, anchorOffset, length) {
    if (!anchorNode || anchorNode.nodeType !== Node.TEXT_NODE) return;
    if (anchorOffset < length) {
        console.warn("[xpt_text_snippets] insertInContentEditable: anchorOffset < length, skipping insert");
        return;
    }
    const range = document.createRange();
    range.setStart(anchorNode, anchorOffset - length);
    range.setEnd(anchorNode, anchorOffset);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    // execCommand is deprecated but remains the only cross-browser way to
    // insert text into a contenteditable while preserving undo history.
    document.execCommand("insertText", false, text);
}

const CACHE_TTL = 5 * 60 * 1000; // 5 minutes

export const snippetService = {
    dependencies: ["orm"],

    start(env, { orm }) {
        /** @type {Array<{id: number, name: string, shortcut: string, body: string}>|null} */
        let cache = null;
        /** @type {number|null} Timestamp of last successful cache fill */
        let cacheTime = null;
        /** @type {HTMLElement|null} Currently open dropdown element */
        let dropdown = null;
        /** Monotonically-increasing counter; used to detect superseded input events */
        let inputGen = 0;
        /** Keyboard-navigable item elements currently rendered in the dropdown */
        let dropdownItems = [];
        /** Snippets currently rendered in the dropdown (parallel to dropdownItems) */
        let dropdownSnippets = [];
        /** Callback to invoke when a snippet is selected */
        let onSelectCallback = null;
        /** Index of the currently highlighted dropdown item (-1 = none) */
        let activeIndex = -1;

        async function loadSnippets() {
            const now = Date.now();
            if (cache !== null && cacheTime !== null && now - cacheTime < CACHE_TTL) {
                return cache;
            }
            cache = await orm.searchRead(
                "xpt.snippet",
                [],
                ["name", "shortcut", "body"],
                { order: "sequence asc, name asc" }
            );
            cacheTime = now;
            return cache;
        }

        function updateActiveItem(newIndex) {
            dropdownItems.forEach((item, i) =>
                item.classList.toggle("xpt-snippet-active", i === newIndex)
            );
            dropdownItems[newIndex]?.scrollIntoView({ block: "nearest" });
            activeIndex = newIndex;
        }

        function destroyDropdown() {
            dropdown?.remove();
            dropdown = null;
            dropdownItems = [];
            dropdownSnippets = [];
            onSelectCallback = null;
            activeIndex = -1;
        }

        /**
         * Builds and attaches a dropdown near anchorEl, calling onSelect(snippet)
         * when the user picks an item.
         */
        function buildDropdown(anchorEl, snippets, onSelect) {
            destroyDropdown();
            dropdownSnippets = snippets;
            onSelectCallback = onSelect;

            dropdown = document.createElement("div");
            dropdown.className = "xpt-snippet-dropdown";

            if (!snippets.length) {
                const empty = document.createElement("div");
                empty.className = "xpt-snippet-empty";
                empty.textContent = _t("No snippets found");
                dropdown.appendChild(empty);
            } else {
                snippets.forEach((s) => {
                    const item = document.createElement("div");
                    item.className = "xpt-snippet-item";
                    const title = document.createElement("span");
                    title.textContent = s.name;
                    item.appendChild(title);
                    if (s.shortcut) {
                        const badge = document.createElement("span");
                        badge.className = "xpt-snippet-shortcut";
                        badge.textContent = `//${s.shortcut}`;
                        item.appendChild(badge);
                    }
                    item.addEventListener("mousedown", (e) => {
                        e.preventDefault();
                        onSelect(s);
                        destroyDropdown();
                    });
                    dropdownItems.push(item);
                    dropdown.appendChild(item);
                });
                updateActiveItem(0);
            }

            // Position below the anchor element
            const rect = anchorEl.getBoundingClientRect();
            dropdown.style.top = `${rect.bottom + 4}px`;
            dropdown.style.left = `${rect.left}px`;

            document.body.appendChild(dropdown);

            // Shift left if the dropdown overflows the right edge of the viewport
            const dropRight = dropdown.getBoundingClientRect().right;
            if (dropRight > window.innerWidth) {
                dropdown.style.left = `${rect.right - dropdown.offsetWidth}px`;
            }
        }

        // ── Global keyboard trigger ──────────────────────────────────────────

        document.addEventListener("input", async (ev) => {
            const el = ev.target;
            if (!isEditable(el)) return;

            const info = getTextBeforeCursor(el);
            if (!info) return;

            const match = info.text.match(/\/\/(\w*)$/);
            if (!match) {
                destroyDropdown();
                return;
            }

            // Capture cursor state before the async boundary — state may change during RPC
            const snapshot = {
                el,
                matchIndex: match.index,
                matchLength: match[0].length,
                anchorNode: info.anchorNode,
                anchorOffset: info.anchorOffset,
            };

            const gen = ++inputGen;
            const snippets = await loadSnippets();
            if (gen !== inputGen) return; // a newer input event superseded this one

            const search = match[1].toLowerCase();
            const filtered = search
                ? snippets.filter(
                      (s) =>
                          s.name.toLowerCase().includes(search) ||
                          (s.shortcut && s.shortcut.toLowerCase().includes(search))
                  )
                : snippets;

            buildDropdown(el, filtered, (snippet) => {
                // snapshot is captured in the closure — not read from shared state
                if (snapshot.el.tagName === "INPUT" || snapshot.el.tagName === "TEXTAREA") {
                    insertInInput(snapshot.el, snippet.body, snapshot.matchIndex, snapshot.matchLength);
                } else {
                    insertInContentEditable(
                        snippet.body,
                        snapshot.anchorNode,
                        snapshot.anchorOffset,
                        snapshot.matchLength
                    );
                }
            });
        });

        // Close dropdown when clicking outside
        document.addEventListener("mousedown", (ev) => {
            if (dropdown && !dropdown.contains(ev.target)) {
                destroyDropdown();
            }
        });

        // Escape closes; ArrowDown/Up navigate; Enter selects
        document.addEventListener(
            "keydown",
            (ev) => {
                if (!dropdown) return;
                switch (ev.key) {
                    case "Escape":
                        destroyDropdown();
                        ev.stopPropagation();
                        break;
                    case "ArrowDown":
                        ev.preventDefault();
                        if (dropdownItems.length) {
                            updateActiveItem((activeIndex + 1) % dropdownItems.length);
                        }
                        break;
                    case "ArrowUp":
                        ev.preventDefault();
                        if (dropdownItems.length) {
                            updateActiveItem(
                                (activeIndex - 1 + dropdownItems.length) % dropdownItems.length
                            );
                        }
                        break;
                    case "Enter":
                        if (activeIndex >= 0 && dropdownSnippets[activeIndex]) {
                            ev.preventDefault();
                            ev.stopPropagation();
                            onSelectCallback?.(dropdownSnippets[activeIndex]);
                            destroyDropdown();
                        }
                        break;
                }
            },
            true
        );

        // ── Public API ───────────────────────────────────────────────────────

        /**
         * Opens the snippet picker anchored to anchorEl.
         * Calls onInsert(body) with the selected snippet's text.
         * Intended for the chatter toolbar button.
         *
         * @param {HTMLElement} anchorEl
         * @param {(body: string) => void} onInsert
         */
        function showSnippetPicker(anchorEl, onInsert) {
            loadSnippets().then((snippets) => {
                buildDropdown(anchorEl, snippets, (s) => onInsert(s.body));
            });
        }

        /**
         * Invalidates the local snippet cache, forcing a fresh fetch on next use.
         * Call this after creating or modifying snippets programmatically.
         */
        function invalidateCache() {
            cache = null;
            cacheTime = null;
        }

        return { showSnippetPicker, invalidateCache };
    },
};

registry.category("services").add("xpt_snippet", snippetService);
