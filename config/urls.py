from django.contrib import admin
from django.urls import path, include
from reader.views import safe_google_login

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/google/login/', safe_google_login, name='google_login'),
    path('accounts/', include('allauth.urls')),
    path('', include('reader.urls')),
]
