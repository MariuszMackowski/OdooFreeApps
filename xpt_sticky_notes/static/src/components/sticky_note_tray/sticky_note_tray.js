import { Component, useState, useExternalListener, useRef } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";
import { stickyNoteState, notifyNoteChanged } from "../../sticky_note_state";

export class StickyNoteTray extends Component {
    static template = "xpt_sticky_notes.StickyNoteTray";
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.rootRef = useRef("root");
        this.stickyState = stickyNoteState; // reactive — template reads trigger re-renders
        this.state = useState({
            open: false,
            newBody: "",
            newColor: "yellow",
        });

        useExternalListener(window, "mousedown", (e) => {
            if (this.state.open && !this.rootRef.el?.contains(e.target)) {
                this.state.open = false;
                this.state.newBody = "";
            }
        });
    }

    /** Returns true when the component is on a form view with a saved record. */
    get isActive() {
        return !!(this.stickyState.resModel && this.stickyState.resId);
    }

    /** Toggle the dropdown open/closed; does nothing when not on an active record. */
    toggle() {
        if (!this.isActive) return;
        this.state.open = !this.state.open;
        if (!this.state.open) {
            this.state.newBody = "";
            this.state.newColor = "yellow";
        }
    }

    /**
     * Create a new sticky note for the current record, notify the banner to
     * reload (which sets the authoritative count), and close the dropdown.
     */
    async saveNote() {
        if (!this.state.newBody.trim() || !this.stickyState.resId) return;
        await this.orm.create("xpt.sticky.note", [
            {
                res_model: this.stickyState.resModel,
                res_id: this.stickyState.resId,
                body: this.state.newBody.trim(),
                color: this.state.newColor,
            },
        ]);
        notifyNoteChanged();
        this.state.newBody = "";
        this.state.newColor = "yellow";
        this.state.open = false;
    }
}

registry.category("systray").add(
    "xpt_sticky_notes.StickyNoteTray",
    { Component: StickyNoteTray },
    { sequence: 100 }
);
