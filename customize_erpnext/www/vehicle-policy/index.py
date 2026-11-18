# Public page for the vehicle Zalo Mini App - Zalo requires a policy URL when the Mini App
# is submitted for review. Content = Vehicle Management Settings.privacy_policy.
# Public on purpose; nothing else from Settings is rendered.
from customize_erpnext.employee_portal.legal_page import build_context

no_cache = 1


def get_context(context):
	build_context(context, "privacy_policy", "Privacy Policy", "Vehicle Management Settings")
