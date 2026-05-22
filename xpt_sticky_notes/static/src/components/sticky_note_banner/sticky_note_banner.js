import {
    Component,
    useState,
    onMounted,
    onWillUpdateProps,
    onWillUnmount,
    useExternalListener,
    status,
} from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { user } from "@web/core/user";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { FormController } from "@web/views/form/form_controller";
import { stickyNoteState } from "../../sticky_note_state";

export class StickyNoteBanner extends Component {
    static template = "xpt_sticky_notes.StickyNoteBanner";
    static props = {
        resModel: String,
        resId: [Number, Boolean],
    };

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this._loadGen = 0;
        this.state = useState({
            notes: [],
            loading: false,
            expanded: false,
            editingId: null,
            editBody: "",
        });

        // Bind methods called via arrow functions in the template so `this` is preserved.
        this.startEdit = this.startEdit.bind(this);
        this.saveEdit = this.saveEdit.bind(this);
        this.cancelEdit = this.cancelEdit.bind(this);
        this.deleteNote = this.deleteNote.bind(this);
        this.isAuthor = this.isAuthor.bind(this);

        onMounted(() => this._loadNotes());

        onWillUpdateProps((nextProps) => {
            if (
                nextProps.resId !== this.props.resId ||
                nextProps.resModel !== this.props.resModel
            ) {
                this.state.expanded = false;
                this.state.editingId = null;
                this._loadNotes(nextProps.resModel, nextProps.resId);
            }
        });

        onWillUnmount(() => {
            stickyNoteState.resModel = null;
            stickyNoteState.resId = null;
            stickyNoteState.count = 0;
        });

        useExternalListener(window, "xpt-sticky-notes-changed", () => this._loadNotes());
    }

    /**
     * Load sticky notes for the given model/record combination.
     * Uses a generation counter to discard stale responses from rapid navigation.
     * @param {string} [resModel]
     * @param {number|false} [resId]
     */
    async _loadNotes(
        resModel = this.props.resModel,
        resId = this.props.resId
    ) {
        if (!resId) {
            this.state.notes = [];
            stickyNoteState.count = 0;
            return;
        }
        const gen = ++this._loadGen;
        this.state.loading = true;
        try {
            const notes = await this.orm.searchRead(
                "xpt.sticky.note",
                [
                    ["res_model", "=", resModel],
                    ["res_id", "=", resId],
                ],
                ["id", "body", "color", "author_id", "create_date"],
                { order: "create_date desc" }
            );
            if (gen !== this._loadGen || status(this) === "destroyed") return;
            this.state.notes = notes;
            stickyNoteState.resModel = resModel;
            stickyNoteState.resId = resId;
            stickyNoteState.count = notes.length;
        } finally {
            if (gen === this._loadGen && status(this) !== "destroyed") {
                this.state.loading = false;
            }
        }
    }

    /**
     * Returns true if the current user is the author of the given note.
     * @param {Object} note
     * @returns {boolean}
     */
    isAuthor(note) {
        return note.author_id[0] === user.userId;
    }

    /** Returns the notes visible in the collapsed view (max 5). */
    get visibleNotes() {
        return this.state.expanded
            ? this.state.notes
            : this.state.notes.slice(0, 5);
    }

    /** Returns the number of notes hidden when collapsed. */
    get hiddenCount() {
        return Math.max(0, this.state.notes.length - 5);
    }

    /**
     * Puts a note card into inline edit mode.
     * @param {Object} note
     */
    startEdit(note) {
        this.state.editingId = note.id;
        this.state.editBody = note.body;
    }

    /**
     * Saves the edited body to the server and reloads.
     * No-op if the body is blank.
     * @param {number} noteId
     */
    async saveEdit(noteId) {
        if (!this.state.editBody.trim()) return;
        await this.orm.write("xpt.sticky.note", [noteId], {
            body: this.state.editBody.trim(),
        });
        this.state.editingId = null;
        await this._loadNotes();
    }

    /** Cancels inline edit without saving. */
    cancelEdit() {
        this.state.editingId = null;
        this.state.editBody = "";
    }

    /**
     * Opens Odoo's confirmation dialog then deletes the note on confirm.
     * @param {number} noteId
     */
    deleteNote(noteId) {
        this.dialog.add(ConfirmationDialog, {
            title: _t("Delete note"),
            body: _t("Are you sure you want to delete this note?"),
            confirmLabel: _t("Delete"),
            confirmClass: "btn-danger",
            cancel: () => {},
            confirm: async () => {
                await this.orm.unlink("xpt.sticky.note", [noteId]);
                await this._loadNotes();
            },
        });
    }
}

FormController.components = { ...FormController.components, StickyNoteBanner };
