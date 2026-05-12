try:
    from . import test_res_partner
except ModuleNotFoundError:
    # Odoo is not importable in this environment (e.g. running standalone pytest).
    # The Odoo test runner will import this module inside a proper Odoo context.
    pass
