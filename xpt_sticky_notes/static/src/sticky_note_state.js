import { reactive } from "@odoo/owl";

/** Reactive state shared between StickyNoteBanner and StickyNoteTray. */
export const stickyNoteState = reactive({
    resModel: null,
    resId: null,
    count: 0,
});

/** Dispatch a DOM event so the banner reloads when the tray creates a note. */
export function notifyNoteChanged() {
    window.dispatchEvent(new CustomEvent("xpt-sticky-notes-changed"));
}
