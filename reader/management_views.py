"""Staff-only subscription controls inside the reader website."""
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Exists, OuterRef, Q, Subquery
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods
from django_ratelimit.decorators import ratelimit

from . import plans
from .models import PlanRequest


def can_review(user):
    return user.is_active and user.is_staff and user.has_perm('reader.change_planrequest')


def signed_in(request):
    return can_review(request.user) and request.session.get('admin_password_user') == request.user.pk


@never_cache
@sensitive_post_parameters('password')
@require_http_methods(['GET', 'POST'])
@ratelimit(key='ip', rate='5/m', method='POST', block=False)
@ratelimit(key='post:username', rate='10/h', method='POST', block=False)
def admin_login(request):
    if signed_in(request):
        return redirect('manage_plans')
    error = ''
    status = 200
    if request.limited:
        error = 'Too many sign-in attempts. Please try again later.'
        status = 429
    elif request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid() and can_review(form.get_user()):
            user = form.get_user()
            login(request, user)
            request.session['admin_password_user'] = user.pk
            return redirect('manage_plans')
        error = 'Sign-in failed. Use your admin username and password.'
        status = 403
    return render(request, 'reader/manage.html', {'login_page': True, 'error': error}, status=status)


def _apply_action(request):
    action = request.POST.get('action')
    key = request.POST.get('target', '')
    if not key.isascii() or not key.isdecimal() or len(key) > 18:
        messages.error(request, 'Invalid selection. Try again.')
        return
    try:
        if action == 'give_gold' and request.user.is_superuser:
            grant = plans.give_gold(int(key), request.user)
            messages.success(request, f'Gold granted to {grant.user.username} until '
                                      f'{grant.expires_at:%d %b %Y, %H:%M} IST.')
        elif action in ('approve', 'reject'):
            if plans.review(int(key), request.user, action == 'approve'):
                messages.success(request, 'Request approved.' if action == 'approve' else 'Request rejected.')
            else:
                messages.error(request, 'This request is no longer eligible. Check the current plan.')
        else:
            messages.error(request, 'Action unavailable.')
    except plans.LimitReached as exc:
        messages.error(request, str(exc))
    except (User.DoesNotExist, PlanRequest.DoesNotExist):
        messages.error(request, 'That account or request is no longer available.')


def _readers(query):
    if not query:
        return User.objects.none()
    requests = PlanRequest.objects.filter(user_id=OuterRef('pk'))
    active = requests.filter(status='approved', expires_at__gt=timezone.now()).order_by('-reviewed_at', '-pk')
    return User.objects.filter(is_active=True, is_superuser=False).filter(
        Q(username__icontains=query) | Q(email__icontains=query)
    ).annotate(
        current_plan=Subquery(active.values('plan')[:1]),
        expiry=Subquery(active.values('expires_at')[:1]),
        waiting=Exists(requests.filter(status='pending')),
    ).order_by('username', 'pk')


@never_cache
@require_http_methods(['GET', 'POST'])
def manage_plans(request):
    if not signed_in(request):
        return redirect('admin_login')
    if request.method == 'POST':
        _apply_action(request)
        return redirect(request.get_full_path())

    query = request.GET.get('q', '').strip()[:150]
    tab = request.GET.get('tab', 'pending')
    pending = PlanRequest.objects.filter(status='pending')
    if tab == 'gold' and request.user.is_superuser:
        items = _readers(query)
    else:
        if tab == 'history':
            items = PlanRequest.objects.exclude(status='pending')
        else:
            tab = 'pending'
            items = pending.order_by('requested_at', 'pk')
        items = items.select_related('user', 'reviewed_by')
        if query:
            items = items.filter(Q(user__username__icontains=query) | Q(user__email__icontains=query))
    return render(request, 'reader/manage.html', {
        'tab': tab, 'query': query, 'pending_count': pending.count(),
        'page': Paginator(items, 12).get_page(request.GET.get('page')),
    })
