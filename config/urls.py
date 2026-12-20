from django.contrib import admin
from django.urls import include, path

from quality import media

admin.site.site_header = "نظام إدارة الجودة"
admin.site.site_title = "إدارة الجودة"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("quality.urls")),
    # Photos: login + branch permission checked by Django; nginx sends the bytes when behind Docker.
    path("media/<path:path>", media.photo_file, name="media"),
]
