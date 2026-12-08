from django.test import TestCase, RequestFactory
from django.contrib.auth import get_user_model

from saas_platform.views import _require_platform_admin
from saas_platform.middleware import TenantMiddleware


User = get_user_model()


class PlatformAdminAccessTests(TestCase):
    def test_superuser_gets_super_admin_role_on_save(self):
        user = User.objects.create_superuser(
            email='root@example.com',
            password='pass12345',
            first_name='Root',
            last_name='User',
        )
        self.assertTrue(user.is_superuser)
        self.assertEqual(user.role, 'SUPER_ADMIN')
        self.assertTrue(user.is_super_admin())

    def test_existing_superuser_role_is_synced_by_save(self):
        user = User.objects.create(
            email='oldroot@example.com',
            first_name='Old',
            last_name='Root',
            is_superuser=True,
            is_staff=True,
            role='STAFF',
        )
        user.set_password('pass12345')
        user.save()
        user.refresh_from_db()
        self.assertEqual(user.role, 'SUPER_ADMIN')
        self.assertTrue(user.is_super_admin())

    def test_platform_admin_check_allows_superuser(self):
        user = User.objects.create(
            email='su@example.com',
            first_name='Su',
            last_name='User',
            is_superuser=True,
            is_staff=True,
            role='STAFF',
        )
        self.assertTrue(_require_platform_admin(user))

    def test_tenant_middleware_skips_superuser(self):
        user = User.objects.create_superuser(
            email='root2@example.com',
            password='pass12345',
            first_name='Root',
            last_name='Two',
        )
        rf = RequestFactory()
        request = rf.get('/dashboard/')
        request.user = user
        request.session = {}
        mw = TenantMiddleware(lambda r: None)
        response = mw.process_request(request)
        self.assertIsNone(response)
        self.assertIsNone(request.tenant)
