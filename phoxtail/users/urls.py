from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "users"

urlpatterns = [
    path("account/", views.account_public_view, name="account"),
    # Ahead of the sections: "photo" is no section with a drawer.
    path("account/photo/", views.account_photo_public_view, name="account_photo"),
    path("account/<slug:section>/", views.account_update_form_public_view, name="account_update_form"),
    # The page's old address, kept by members' bookmarks and installed apps.
    path("profile/", RedirectView.as_view(pattern_name="users:account", permanent=True, query_string=True)),
]
