from django.contrib.auth.models import Permission, User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from . import plans
from .models import PlanRequest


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
