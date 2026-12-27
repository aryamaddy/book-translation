"""Plan approvals, library storage and per-month translation limits."""
from calendar import monthrange
from dataclasses import dataclass
from secrets import randbelow
from zoneinfo import ZoneInfo

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import Book, HinglishUsage, PlanRequest

IST = ZoneInfo('Asia/Kolkata')
MB = 1024 * 1024
MAX_PDF = 100 * MB


@dataclass(frozen=True)
class Plan:
    code: str
    price: int
    megabytes: int | None
    books: int | None

    @property
    def storage(self):
        if self.megabytes is None:
            return 'Unlimited'
        return '1 GB' if self.megabytes == 1024 else f'{self.megabytes} MB'

    @property
    def limit(self):
        return self.megabytes * MB if self.megabytes else None


PLANS = {p.code: p for p in (
    Plan('free', 0, 50, 1),
    Plan('bronze', 49, 100, 10),
    Plan('silver', 99, 500, None),
    Plan('gold', 199, 1024, None),
)}
ADMIN = Plan('admin', 0, None, None)


class LimitReached(Exception):
    pass


def next_month(value):
    year = value.year + (value.month == 12)
    month = value.month % 12 + 1
    return value.replace(year=year, month=month, day=min(value.day, monthrange(year, month)[1]))


def month_start():
    return timezone.localdate(timezone=IST).replace(day=1)


def lock_user(user):
    # Serializes approvals and quota commits for one account on PostgreSQL.
    User.objects.select_for_update().only('pk').get(pk=user.pk)


def membership(user):
    if user.is_superuser:
        return ADMIN, None
    active = user.plan_requests.filter(
        status=PlanRequest.Status.APPROVED, expires_at__gt=timezone.now()
    ).order_by('-reviewed_at', '-pk').first()
    return (PLANS[active.plan], active.expires_at) if active else (PLANS['free'], None)


@transaction.atomic
def request_plan(user, code):
    lock_user(user)
    plan = PLANS.get(code)
    current, _ = membership(user)
    if user.is_superuser or not plan or not plan.price or plan.price < current.price:
        raise LimitReached('Choose an available paid plan.')
    if user.plan_requests.filter(status='pending').exists():
        raise LimitReached('You already have a request waiting for review.')
    return PlanRequest.objects.create(user=user, plan=code, price_inr=plan.price)


@transaction.atomic
def review(request_id, reviewer, approve):
    if not reviewer.has_perm('reader.change_planrequest'):
        raise PermissionError
    item = PlanRequest.objects.select_related('user').get(pk=request_id)
    lock_user(item.user)
    item = PlanRequest.objects.select_for_update().get(pk=request_id)
    if item.status != 'pending':
        return False
    now = timezone.now()
    if approve:
        current, expiry = membership(item.user)
        if item.user.is_superuser or current.price > item.price_inr:
            return False
        start = expiry if current.code == item.plan else now
        item.expires_at = next_month(start.astimezone(IST))
        item.status = 'approved'
    else:
        item.status = 'rejected'
    item.reviewed_at = now
    item.reviewed_by = reviewer
    item.save(update_fields=['status', 'reviewed_at', 'reviewed_by', 'expires_at'])
    return True


@transaction.atomic
def give_gold(user_id, reviewer):
    """Give one complimentary month, recording the same history as a plan review."""
    if not (reviewer.is_active and reviewer.is_staff and reviewer.is_superuser):
        raise PermissionError
    user = User.objects.select_for_update().get(pk=user_id, is_active=True, is_superuser=False)
    current, _ = membership(user)
    if current.code == 'gold':
        raise LimitReached('This reader already has Gold.')
    if user.plan_requests.filter(status='pending').exists():
        raise LimitReached('Review the pending plan request before giving Gold.')
    now = timezone.now()
    return PlanRequest.objects.create(
        user=user, plan='gold', price_inr=0, status='approved', reviewed_by=reviewer,
        reviewed_at=now, expires_at=next_month(now.astimezone(IST)),
    )


def storage_used(user):
    books = Book.objects.filter(user=user)
    # Resolve older uploads lazily, once per file. Avoid guessing missing sizes.
    for book in books.filter(size_bytes__isnull=True):
        try:
            size = book.pdf_file.size
        except FileNotFoundError:
            size = 0
        except Exception:
            return None
        books.filter(pk=book.pk, size_bytes__isnull=True).update(size_bytes=size)
    return books.aggregate(total=Sum('size_bytes'))['total'] or 0


def allowance(plan, used):
    if plan.limit is None:
        return MAX_PDF
    if used is None:
        return 0
    return max(0, min(MAX_PDF, plan.limit - used))


def check_storage(user, size, *, per_file=True):
    plan, _ = membership(user)
    used = storage_used(user)
    if used is None and plan.limit is not None:
        raise LimitReached('Storage could not be checked. Try again in a moment.')
    if (size <= 0 or (per_file and size > MAX_PDF)
            or (plan.limit is not None and used + size > plan.limit)):
        raise LimitReached('Not enough storage. Delete a PDF or choose a larger plan.')


@transaction.atomic
def save_book(user, title, pdf, size):
    lock_user(user)
    books = Book.objects.filter(user=user)
    if isinstance(pdf, str):
        linked = books.filter(pdf_file=pdf).first()
        if linked:
            return linked
    existing = books.filter(title__iexact=title).first()
    if existing:
        return existing
    check_storage(user, size)
    return Book.objects.create(user=user, title=title, pdf_file=pdf,
                               size_bytes=size, cover_color=randbelow(8))


def month_usage(user):
    return HinglishUsage.objects.filter(user=user, month=month_start())


def check_hinglish(user, book_id, *, record=False):
    if record:
        lock_user(user)
    plan, _ = membership(user)
    month = month_start()
    usage = HinglishUsage.objects.filter(user=user, month=month)
    if usage.filter(book_id=book_id).exists():
        return
    if plan.books and usage.count() >= plan.books:
        raise LimitReached('Monthly Hinglish limit reached. Your saved pages are still available. '
                           'Choose a higher plan or wait until the first of next month.')
    if record:
        HinglishUsage.objects.get_or_create(user=user, month=month, book_id=book_id)


def overview(user):
    plan, expiry = membership(user)
    used = storage_used(user)
    return {
        'plan': plan, 'expires': expiry.astimezone(IST) if expiry else None,
        'pending': user.plan_requests.filter(status='pending').first(),
        'used_mb': used / MB if used is not None else None,
        'percent': min(100, round(100 * (used or 0) / plan.limit)) if plan.limit else 0,
        'available': allowance(plan, used),
        'hinglish_count': month_usage(user).count(),
        'reset': next_month(month_start()),
    }
