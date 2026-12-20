from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.dateformat import format as date_format
from django.utils.html import format_html
from django.utils.translation import gettext as _
from django.utils.translation import override, pgettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from django_htmx.http import HttpResponseClientRefresh, trigger_client_event
from wagtail.admin.auth import require_admin_access

from phoxtail.core.forms import refused
from phoxtail.core.htmx import changed, page_query
from phoxtail.core.tabs import Tab, Tabs
from phoxtail.users.services import UserService

_TEMPLATE_ROOT = "users/admin/account"

# The account's sections with a drawer; the photo is changed in place.
SECTIONS = ("profile", "preferences", "notifications")


def _details(form):
    """A form's fields as a card shows them: label and value, in words."""
    details = []
    for bound_field in form:
        value = bound_field.value()
        if isinstance(value, bool):
            value = pgettext("setting", "On") if value else pgettext("setting", "Off")
        elif choices := getattr(bound_field.field, "choices", None):
            value = dict(choices).get(value, value)
        details.append((bound_field.label, value, None))
    return details


def _profile_details(user):
    """The person's profile as its card shows it: label and value."""
    return [
        (_("Name"), user.get_full_name(), None),
        (_("Date of birth"), date_format(user.born_at, "M j, Y") if user.born_at else None, None),
        (_("Gender"), getattr(user.gender, "name", None), None),
        (_("Country"), user.country.name if user.country else None, None),
        (_("Phone number"), user.phone_number.as_international if user.phone_number else None, None),
    ]


def _security_details(user):
    """How the person signs in, as allauth keeps it: their email, verified
    or not, and whether they have a password, each with allauth's page."""
    from allauth.account.models import EmailAddress

    address = EmailAddress.objects.get_primary(user)
    if address and address.verified:
        state = format_html('<span class="phx-tag phx-tag--small phx-tag--success">{}</span>', _("Verified"))
    else:
        state = format_html('<span class="phx-tag phx-tag--small phx-tag--warning">{}</span>', _("Unverified"))
    email = format_html("{} {}", user.email, state) if user.email else None
    if user.has_usable_password():
        password = ("••••••••", (pgettext("button", "Change"), reverse("account_change_password")))
    else:
        password = (None, (pgettext("button", "Set"), reverse("account_set_password")))
    return [
        (pgettext("contact detail", "Email"), email, (pgettext("button", "Manage"), reverse("account_email"))),
        (_("Password"), *password),
    ]


def _context(request, forms):
    details = {"profile": _profile_details(request.user), "security": _security_details(request.user)}
    details["preferences"] = [line for form in forms["preferences"].values() for line in _details(form)]
    if forms["notifications"]:
        details["notifications"] = _details(forms["notifications"]["notifications"])
    sections = [
        Tab("profile", _("Profile"), icon="person"),
        Tab("preferences", _("Preferences"), icon="tune"),
        *([Tab("notifications", _("Notifications"), icon="mail")] if "notifications" in details else []),
        Tab("security", _("Security"), icon="security"),
    ]
    tabs = Tabs("account", sections, param="section", query=page_query(request))
    return {"details": details, "tabs": tabs}


@never_cache
@require_admin_access
def account_admin_view(request):
    """The person's own account in the admin: their profile, Wagtail's
    preferences that apply to them and links to allauth for their email and
    password, each section edited in its own drawer. Served at Wagtail's own
    account address, so every link to Wagtail's page (its menus, emails and
    shortcuts dialog) opens it. An htmx request answers the cards alone.
    Never cached, as Wagtail's own admin pages: it shows the person's own
    details, and a browser's back button or a shared machine must not serve
    an old copy."""
    service = UserService(request.user)
    context = _context(request, {section: service.public.get_update_forms(section) for section in SECTIONS})
    if request.htmx:
        return render(request, f"{_TEMPLATE_ROOT}/partials/cards.html", context)
    return render(request, f"{_TEMPLATE_ROOT}/index.html", context)


def account_update_form_admin_view(request, section):
    """A section's Edit drawer (GET) and its save (POST): a save that went
    through answers 204 with events, the cards redrawing themselves; a new
    theme or language reloads the page, whose root and words change with
    them. A refused save redraws the fields with their errors."""
    if section not in SECTIONS:
        raise Http404
    service = UserService(request.user)
    data = (request.POST, request.FILES) if request.method == "POST" else ()
    forms = service.public.get_update_forms(section, *data)
    if not forms:
        raise Http404
    context = {"forms": forms, "section": section}

    if request.method == "POST":
        try:
            saved = service.public.update(section, forms)
        except ValidationError:
            refused(request)
            return render(request, f"{_TEMPLATE_ROOT}/partials/forms/update/form_response.html", context)
        if not saved:
            # Nothing changed: the drawer closes, nothing redraws.
            response = trigger_client_event(HttpResponse(status=204), "closeModal")
            return trigger_client_event(response, "showToast", {"message": _("No changes were made."), "type": "info"})
        if section == "preferences":
            # In the language just chosen, as Wagtail's own page says it.
            with override(service.get_preferred_language()):
                messages.success(request, _("Your account settings have been changed successfully!"))
            return HttpResponseClientRefresh()
        model = get_user_model() if section == "profile" else "wagtailusers.UserProfile"
        return changed(model, _("Your account settings have been changed successfully!"))

    return render(request, f"{_TEMPLATE_ROOT}/partials/forms/update/form.html", context)


@require_POST
def account_photo_admin_view(request):
    """The person's photo, changed from the account card: a chosen file saves
    at once, a clear removes it, and the cards redraw. A refused file (not an
    image) answers its reason as a toast: there is no form on the page to
    show it on."""
    service = UserService(request.user)
    forms = service.public.get_update_forms("photo", request.POST, request.FILES)
    try:
        saved = service.public.update("photo", forms)
    except ValidationError:
        reason = next(iter(forms["photo"].errors.get("avatar", [])), _("The photo could not be saved."))
        return trigger_client_event(HttpResponse(status=204), "showToast", {"message": reason, "type": "error"})
    if not saved:
        return HttpResponse(status=204)
    if request.user.avatar:
        return changed(get_user_model(), _("Your photo has been updated."), close=False)
    return changed(get_user_model(), _("Your photo has been removed."), close=False)
