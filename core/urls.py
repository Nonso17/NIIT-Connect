"""
URL configuration for core project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.shortcuts import redirect
from django.conf.urls.static import static
from dashboard import views as dashboard_views
from accounts import views as account_views


def home(request):
    return redirect("/dashboard/")


urlpatterns = [
    path("", home),
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("dashboard/", include("dashboard.urls")),
    path("posts/", include("posts.urls")),
    path("chats/", include("chats.urls")),
    path("admin-panel/", dashboard_views.admin_panel, name="admin_panel"),
    path("admin-panel/register/", account_views.register_view, name="register_user"),
    path("admin-panel/manage/", dashboard_views.manage_users, name="manage_users"),
    path("admin-panel/posts/", dashboard_views.manage_posts, name="manage_posts"),
    path(
        "admin-panel/posts/delete/<int:post_id>/",
        dashboard_views.admin_delete_post,
        name="admin_delete_post",
    ),
    path("__reload__/", include("django_browser_reload.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
