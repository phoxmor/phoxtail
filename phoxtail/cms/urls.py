"""Mounted at ``phoxtail-cms/``, outside the language prefix.

These addresses are permanent: an installed app keeps its manifest and its
start address.
"""

from django.urls import path

from . import views

app_name = "phoxtail_cms"

urlpatterns = [
    path("pwa/manifest.webmanifest", views.pwa_manifest, name="pwa_manifest"),
    path("pwa/start/", views.pwa_start, name="pwa_start"),
]
