from django.contrib.auth.models import Permission, User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from . import plans
from .models import Book, PlanRequest


class SubscriptionManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser('manager', password='test-login')
        cls.reader = User.objects.create_user('reader', email='reader@example.com', password='test-login')

    def setUp(self):
        cache.clear()
        self.url = reverse('manage_plans')
        self.login_url = reverse('admin_login')

    def sign_in(self, username='manager'):
        return self.client.post(self.login_url, {'username': username, 'password': 'test-login'})

    def test_access_requires_authorized_password_login(self):
        self.assertRedirects(self.client.get(self.url), self.login_url)
        self.assertEqual(self.sign_in('reader').status_code, 403)
        self.client.force_login(self.reader)
        self.assertRedirects(self.client.post(self.url, {'action': 'give_gold', 'target': self.reader.pk}), self.login_url)
        self.assertFalse(PlanRequest.objects.exists())
        self.client.force_login(self.admin)
        self.assertRedirects(self.client.get(self.url), self.login_url)
        self.assertRedirects(self.sign_in(), self.url)
        self.assertContains(self.client.get(self.url), 'Give Gold')
        self.admin.is_staff = False
        self.admin.save()
        self.assertRedirects(self.client.get(self.url), self.login_url)

    def test_website_login_and_logout(self):
        self.client.post(reverse('login_user'), {'username': 'manager', 'password': 'test-login'})
        self.assertContains(self.client.get(self.url), 'Subscriptions')
        self.client.post(reverse('logout_user'))
        self.assertRedirects(self.client.get(self.url), self.login_url)

    def test_complimentary_gold_is_immediate_and_cannot_be_granted_twice(self):
        self.sign_in()
        url = self.url + '?tab=gold&q=reader%40example.com'
        self.assertContains(self.client.get(url), 'reader@example.com')
        for _ in range(2):
            self.client.post(url, {'action': 'give_gold', 'target': self.reader.pk})
        item = PlanRequest.objects.get()
        self.assertEqual(item.price_inr, 0)
        self.assertEqual(item.reviewed_by, self.admin)
        self.assertEqual(plans.membership(self.reader), (plans.PLANS['gold'], item.expires_at))
        self.assertEqual(item.expires_at, plans.next_month(item.reviewed_at.astimezone(plans.IST)))
        self.assertContains(self.client.get(url), 'Gold active')
        self.assertContains(self.client.get(self.url + '?tab=history'), 'Complimentary')

    def test_pending_must_be_reviewed_and_review_is_final(self):
        self.sign_in()
        item = plans.request_plan(self.reader, 'silver')
        self.client.post(self.url, {'action': 'give_gold', 'target': self.reader.pk})
        self.assertEqual(PlanRequest.objects.count(), 1)
        for action in ('reject', 'approve'):
            self.client.post(self.url, {'action': action, 'target': item.pk})
        item.refresh_from_db()
        self.assertEqual(item.status, 'rejected')
        item = plans.request_plan(self.reader, 'gold')
        self.client.post(self.url, {'action': 'approve', 'target': item.pk})
        self.assertEqual(plans.membership(self.reader)[0].code, 'gold')

    def test_staff_reviewer_cannot_grant_complimentary_access(self):
        reviewer = User.objects.create_user('reviewer', password='test-login', is_staff=True)
        reviewer.user_permissions.add(Permission.objects.get(codename='change_planrequest'))
        self.assertRedirects(self.sign_in('reviewer'), self.url)
        self.assertNotContains(self.client.get(self.url + '?tab=gold&q=reader'), 'reader@example.com')
        self.client.post(self.url, {'action': 'give_gold', 'target': self.reader.pk})
        self.assertFalse(PlanRequest.objects.exists())
        with self.assertRaises(PermissionError):
            plans.give_gold(self.reader.pk, reviewer)

    def test_revoke_returns_to_free_preserving_books_and_prior_decisions(self):
        self.sign_in()
        book = Book.objects.create(user=self.reader, title='Test PDF', pdf_file='sample.pdf', size_bytes=1)
        original = plans.request_plan(self.reader, 'silver')
        plans.review(original.pk, self.admin, True)
        gold = plans.give_gold(self.reader.pk, self.admin)
        history = self.url + '?tab=history'
        self.assertContains(self.client.get(history), 'value="revoke"', count=1)
        self.assertContains(self.client.get(self.url + '?tab=active'), 'Gold active')
        payload = {'action': 'revoke', 'target': self.reader.pk, 'subscription': gold.pk}
        self.client.post(history, payload)
        self.client.post(history, payload)
        self.assertEqual(plans.membership(self.reader), (plans.PLANS['free'], None))
        self.assertEqual(PlanRequest.objects.filter(status='approved').count(), 2)
        self.assertEqual(PlanRequest.objects.get(status='revoked').reviewed_by, self.admin)
        self.assertTrue(self.reader.books.filter(pk=book.pk).exists())
        self.assertNotContains(self.client.get(history), 'value="revoke"')
        self.assertNotContains(self.client.get(self.url + '?tab=active'), self.reader.email)
        self.assertContains(self.client.get(self.url + '?tab=gold'), 'Free plan')
        self.client.force_login(self.reader)
        self.assertContains(self.client.get(reverse('plans')), 'Revoked')

    def test_grant_extend_change_and_stale_control(self):
        self.sign_in()
        data = {'target': self.reader.pk, 'plan': 'bronze', 'action': 'grant'}
        self.client.post(self.url, data)
        grant = PlanRequest.objects.get()
        self.assertEqual(grant.plan, 'bronze')
        data.update(action='extend', subscription=grant.pk)
        self.client.post(self.url, data)
        self.client.post(self.url, data)
        extension = plans.active_grants().get()
        self.assertEqual(extension.expires_at, plans.next_month(grant.expires_at.astimezone(plans.IST)))
        data.update(action='change', subscription=extension.pk, plan='silver')
        self.client.post(self.url, data)
        data.update(action='revoke')
        self.client.post(self.url, data)
        self.assertEqual(plans.membership(self.reader)[0].code, 'silver')
        self.assertEqual(PlanRequest.objects.count(), 3)

    def test_only_superuser_can_manage_current_subscription(self):
        grant = plans.give_gold(self.reader.pk, self.admin)
        reviewer = User.objects.create_user('reviewer', password='test-login', is_staff=True)
        reviewer.user_permissions.add(Permission.objects.get(codename='change_planrequest'))
        self.sign_in('reviewer')
        self.assertNotContains(self.client.get(self.url + '?tab=history'), 'value="revoke"')
        for action in ('extend', 'revoke', 'change'):
            self.client.post(self.url, {'action': action, 'target': self.reader.pk,
                                        'subscription': grant.pk, 'plan': 'silver'})
        self.assertEqual(plans.active_grants().get(), grant)
        self.assertEqual(PlanRequest.objects.count(), 1)
