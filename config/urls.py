from django.contrib import admin
from django.urls import path, include
from django.views.generic import RedirectView
from reader import management_views
from reader.views import safe_google_login

urlpatterns = [
    path('admin/', management_views.manage_plans, name='manage_plans'),
    path('admin/login/', management_views.admin_login, name='admin_login'),
    path('admin/reader/planrequest/', RedirectView.as_view(pattern_name='manage_plans')),
    path('admin/system/', admin.site.urls),
    path('accounts/google/login/', safe_google_login, name='google_login'),
    path('accounts/', include('allauth.urls')),
    path('', include('reader.urls')),
]
