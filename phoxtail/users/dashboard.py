from django.utils.translation import gettext_lazy as _

from phoxtail.dashboard.registry import DashboardModule, registry

# A widget-only module: the users app mounts its own URLs, so it contributes
# no url_patterns here and needs no prefix.
module = DashboardModule(app_name="users", verbose_name=_("Account"), icon="account_circle")

module.add_widget(
    name="admin",
    title=_("Admin Portal"),
    description=_("Go to the admin portal."),
    icon="admin_panel_settings",
    url_name="wagtailadmin_home",
    permissions=("wagtailadmin.access_admin",),
    # Its own template only so a project without the Wagtail admin mounted
    # draws no card; the markup is the default card's.
    template_name="phoxtail_dashboard/widgets/admin.html",
    order=90,
)

module.add_widget(
    name="account",
    title=_("Account management"),
    description=_("Review and manage your details and settings."),
    icon="manage_accounts",
    url_name="users:account",
    order=100,
)

module.add_widget(
    name="password",
    title=_("Change password"),
    description=_("Choose a new password for your account."),
    icon="lock",
    url_name="account_change_password",
    order=110,
)

module.add_widget(
    name="email",
    title=_("Manage email"),
    description=_("Add, remove and verify your email addresses."),
    icon="email",
    url_name="account_email",
    order=120,
)

registry.register(module)
