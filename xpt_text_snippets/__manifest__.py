{
    "name": "Text Snippets",
    "version": "19.0.1.0.0",
    "summary": "Insert reusable text snippets anywhere via // trigger or chatter button",
    "author": "Xpedyt",
    "website": "https://xpedyt.pl",
    "license": "LGPL-3",
    "category": "Tools",
    "depends": ["mail"],
    "data": [
        "security/ir.model.access.csv",
        "security/xpt_snippet_rules.xml",
        "views/xpt_snippet_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "xpt_text_snippets/static/src/snippet_service.js",
            "xpt_text_snippets/static/src/snippet_popover.scss",
            "xpt_text_snippets/static/src/composer_action.js",
        ],
        "web.assets_web_dark": [
            "xpt_text_snippets/static/src/snippet_popover.dark.scss",
        ],
    },
    "images": ["static/description/banner.png"],
    "installable": True,
    "auto_install": False,
    "application": False,
}
