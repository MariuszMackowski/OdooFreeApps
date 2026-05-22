import { _t } from "@web/core/l10n/translation";
import { registerComposerAction } from "@mail/core/common/composer_actions";

registerComposerAction("xpt-snippets", {
    condition: () => true,
    icon: "fa fa-align-left",
    name: _t("Insert Snippet"),
    sequence: 10,
    onSelected({ owner }, ev) {
        const anchorEl = ev.currentTarget || ev.target;
        const snippetService = owner.env.services["xpt_snippet"];
        // addEmoji is the composer's public API for inserting arbitrary text at cursor position.
        snippetService.showSnippetPicker(anchorEl, (body) => owner.addEmoji(body));
    },
});
