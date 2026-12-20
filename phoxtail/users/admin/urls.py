from django.urls import path

from .views import account_photo_admin_view, account_update_form_admin_view

app_name = "users_account"

urlpatterns = [
    # Ahead of the sections: "photo" is no section with a drawer.
    path("photo/", account_photo_admin_view, name="photo"),
    path("<slug:section>/", account_update_form_admin_view, name="update_form"),
]
