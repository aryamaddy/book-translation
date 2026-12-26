from django.conf import settings
from django.urls import reverse


def auth_status(request):
    """Use Google Identity Services when only the public web client ID is set."""
    app = settings.SOCIALACCOUNT_PROVIDERS['google']['APP']
    user = getattr(request, 'user', None)
    if not app['client_id'] or (user and user.is_authenticated):
        return {'google_auth_enabled': False, 'vercel_direct_upload': settings.IS_VERCEL}
    # Google permits plain HTTP on localhost but rejects a numeric login URI.
    use_localhost = settings.DEBUG and request.get_host() == '127.0.0.1:8000' and not request.is_secure()
    return {
        'vercel_direct_upload': settings.IS_VERCEL,
        'google_auth_enabled': True,
        'vercel_direct_upload': settings.IS_VERCEL,
        'google_client_id': app['client_id'],
        'google_use_oauth': bool(app['secret']),
        'google_use_localhost': use_localhost,
        'google_login_uri': request.build_absolute_uri(reverse('google_login_by_token')),
    }
