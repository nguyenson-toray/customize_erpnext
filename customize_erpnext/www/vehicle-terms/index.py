# Public page for the vehicle Zalo Mini App: terms of use. Content = Vehicle Management
# Settings.terms_of_use. Public on purpose; nothing else from Settings is rendered.
from customize_erpnext.employee_portal.legal_page import build_context

no_cache = 1


def get_context(context):
	build_context(context, "terms_of_use", "Terms of Use", "Vehicle Management Settings")
