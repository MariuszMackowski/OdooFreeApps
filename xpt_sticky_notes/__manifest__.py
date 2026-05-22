{
    "name": "Sticky Notes",
    "version": "19.0.1.0.0",
    "summary": "Pin internal notes on any record — visible instantly at the top of every form",
    "author": "Xpedyt",
    "website": "https://xpedyt.pl",
    "license": "LGPL-3",
    "category": "Tools",
    "depends": ["web"],
    "data": [
        "security/ir.model.access.csv",
        "security/xpt_sticky_note_rules.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "xpt_sticky_notes/static/src/**/*",
            ("remove", "xpt_sticky_notes/static/src/**/*.dark.scss"),
        ],
        "web.assets_web_dark": [
            "xpt_sticky_notes/static/src/**/*.dark.scss",
        ],
    },
    "images": ["static/description/banner.png"],
    "installable": True,
    "auto_install": False,
    "application": False,
}
