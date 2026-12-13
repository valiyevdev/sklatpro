import re
from datetime import timedelta
from decimal import Decimal
from html import unescape

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.translations import get_translation
from finance.models import (
    AccountTransfer,
    CustomerDebt,
    FinancialAccount,
    FinancialTransaction,
    Payment,
)
from inventory.models import StockEngine, StockLevel
from notifications.models import Notification
from products.models import Product
from users.models import Company, User
from warehouses.models import Warehouse


class NotificationPageTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            company_name='Notification Test',
            slug='notification-test',
            email='notification-test@example.com',
        )
        self.user = User.objects.create_user(
            email='notification-user@example.com',
            password='test-password',
            company=self.company,
        )
        self.client.force_login(self.user)
        self.unread = self.create_notification('new_order', read=False)
        self.read = self.create_notification('sale_completed', read=True)

    def create_notification(self, notification_type='system', read=False, company=None):
        return Notification.objects.create(
            company=company or self.company,
            user=self.user,
            title='Test notification',
            message='Notification message',
            type=notification_type,
            read=read,
        )

    def set_language(self, language):
        session = self.client.session
        session['language'] = language
        session.save()

    def test_filter_tabs_return_matching_notifications(self):
        unread_response = self.client.get(reverse('notifications:notification_list'), {'filter': 'unread'})
        read_response = self.client.get(reverse('notifications:notification_list'), {'filter': 'read'})

        self.assertEqual(list(unread_response.context['notifications']), [self.unread])
        self.assertEqual(list(read_response.context['notifications']), [self.read])
        self.assertEqual(unread_response.context['unread_count'], 1)
        self.assertRegex(
            unread_response.content.decode(),
            re.compile(r'\d{2}/\d{2}/\d{4} \d{2}:\d{2}'),
        )

    def test_notification_copy_and_type_are_translated_in_all_languages(self):
        expected = {
            'uz': ('O\'qilmagan', 'Yangi buyurtma'),
            'uz_cyr': ('Ўқилмаган', 'Янги буюртма'),
            'ru': ('Непрочитанные', 'Новый заказ'),
            'en': ('Unread', 'New order'),
        }
        for language, strings in expected.items():
            with self.subTest(language=language):
                self.set_language(language)
                response = self.client.get(reverse('notifications:notification_list'))
                rendered = unescape(response.content.decode())
                self.assertIn(strings[0], rendered)
                self.assertIn(strings[1], rendered)
                for key in (
                    'all',
                    'clear',
                    'cancel',
                    'title',
                    'message',
                    'type_th',
                    'date',
                    'actions',
                    'mark_all_read',
                    'notifications_filter_read',
                    'notification_delete_title',
                    'notifications_clear_title',
                ):
                    self.assertIn(get_translation(key, language), rendered)

    def test_every_notification_type_has_all_four_translations(self):
        for notification_type, _label in Notification.TYPE_CHOICES:
            for language in ('uz', 'uz_cyr', 'ru', 'en'):
                with self.subTest(notification_type=notification_type, language=language):
                    translated = get_translation(f'notification_type_{notification_type}', language)
                    self.assertNotEqual(translated, f'notification_type_{notification_type}')

    def test_empty_state_is_not_clipped_inside_the_horizontal_table(self):
        Notification.objects.filter(company=self.company).delete()

        response = self.client.get(reverse('notifications:notification_list'))
        rendered = unescape(response.content.decode())

        self.assertIn('Bildirishnomalar yo\'q', rendered)
        self.assertIn('Yangi bildirishnomalar mavjud emas', rendered)
        self.assertNotIn('class="table-pro notifications-table"', rendered)

    def test_state_changes_are_post_only_and_keep_local_return_url(self):
        read_url = reverse('notifications:notification_read', args=[self.unread.pk])
        mark_all_url = reverse('notifications:notification_mark_all_read')
        delete_url = reverse('notifications:notification_delete', args=[self.read.pk])
        clear_url = reverse('notifications:notification_clear')

        for url in (read_url, mark_all_url, delete_url, clear_url):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 405)

        response = self.client.post(read_url, {'next': '/notifications/?filter=unread'})
        self.assertRedirects(response, '/notifications/?filter=unread', fetch_redirect_response=False)
        self.unread.refresh_from_db()
        self.assertTrue(self.unread.read)

    def test_notification_actions_are_scoped_to_the_current_company(self):
        other_company = Company.objects.create(
            company_name='Other Company',
            slug='other-notification-company',
            email='other-notification-company@example.com',
        )
        outside_notification = self.create_notification(company=other_company)

        response = self.client.post(
            reverse('notifications:notification_delete', args=[outside_notification.pk]),
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Notification.objects.filter(pk=outside_notification.pk).exists())

    def test_mark_all_and_clear_only_change_current_company_notifications(self):
        other_company = Company.objects.create(
            company_name='Other Company',
            slug='other-notification-company',
            email='other-notification-company@example.com',
        )
        outside_notification = self.create_notification(company=other_company, read=False)
        self.client.post(reverse('notifications:notification_mark_all_read'))
        outside_notification.refresh_from_db()
        self.assertFalse(outside_notification.read)

        self.client.post(reverse('notifications:notification_clear'))

        self.assertFalse(Notification.objects.filter(company=self.company).exists())
        self.assertTrue(Notification.objects.filter(pk=outside_notification.pk).exists())

    def test_external_return_url_is_rejected(self):
        response = self.client.post(
            reverse('notifications:notification_read', args=[self.unread.pk]),
            {'next': 'https://example.com/notifications/'},
        )

        self.assertRedirects(
            response,
            reverse('notifications:notification_list'),
            fetch_redirect_response=False,
        )


class NotificationEventTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            company_name='Event Test',
            slug='notification-event-test',
            email='notification-event@example.com',
        )
        self.user = User.objects.create_user(
            email='notification-event-user@example.com',
            password='test-password',
            company=self.company,
        )
        self.other_user = User.objects.create_user(
            email='notification-event-manager@example.com',
            password='test-password',
            company=self.company,
            role='MANAGER',
        )
        self.client.force_login(self.user)
        self.warehouse = Warehouse.objects.create(
            company=self.company,
            name='Main warehouse',
            code='EVENT-MAIN',
        )
        self.product = Product.objects.create(
            company=self.company,
            name='Event flour',
            sku='EVENT-FLOUR',
            price=Decimal('12000'),
            quantity=8,
            min_stock=5,
        )
        StockLevel.objects.create(
            company=self.company,
            product=self.product,
            warehouse=self.warehouse,
            quantity=8,
        )

    def change_stock(self, direction, quantity):
        return StockEngine.process_stock_change(
            product=self.product,
            warehouse=self.warehouse,
            company=self.company,
            direction=direction,
            movement_type='sale' if direction == 'OUT' else 'purchase',
            quantity=quantity,
            user=self.user,
        )

    def test_low_stock_event_triggers_once_and_realerts_after_recovery(self):
        self.change_stock('OUT', 4)
        self.change_stock('OUT', 1)

        self.assertEqual(
            Notification.objects.filter(company=self.company, type='low_stock').count(),
            2,
        )
        first_alerts = Notification.objects.filter(
            company=self.company,
            type='low_stock',
        )
        first_alerts.update(created_at=timezone.now() - timedelta(days=1))

        self.change_stock('IN', 5)
        self.change_stock('OUT', 4)

        self.assertEqual(
            Notification.objects.filter(company=self.company, type='low_stock').count(),
            4,
        )
        self.assertEqual(
            Notification.objects.filter(user=self.user, type='low_stock').count(),
            2,
        )
        self.assertEqual(
            Notification.objects.filter(user=self.other_user, type='low_stock').count(),
            2,
        )

    def test_low_stock_notification_content_and_navbar_are_localized(self):
        self.change_stock('OUT', 4)

        expected_titles = {
            'uz': 'Mahsulot zaxirasi kam qoldi',
            'uz_cyr': 'Маҳсулот захираси кам қолди',
            'ru': 'Заканчиваются запасы товара',
            'en': 'Product stock is low',
        }
        for language, title in expected_titles.items():
            with self.subTest(language=language):
                session = self.client.session
                session['language'] = language
                session.save()
                response = self.client.get(reverse('notifications:notification_list'))

                self.assertEqual(response.context['navbar_unread_count'], 1)
                self.assertEqual(
                    response.context['notifications'][0].localized_title,
                    title,
                )
                self.assertIn('Event flour', response.context['notifications'][0].localized_message)
                self.assertContains(response, title)
                self.assertContains(response, 'notifCount')

    def test_payment_creation_emits_notifications_for_company_users(self):
        debt = CustomerDebt.objects.create(
            company=self.company,
            customer_name='Dilshod',
            debt_amount=Decimal('50000'),
            due_date=timezone.localdate() + timedelta(days=7),
            created_by=self.user,
        )

        with self.captureOnCommitCallbacks(execute=True):
            payment = Payment.objects.create(
                company=self.company,
                payment_type='customer',
                customer_debt=debt,
                amount=Decimal('12500'),
                created_by=self.user,
            )

        notifications = Notification.objects.filter(
            company=self.company,
            type='payment_received',
            related_object_type='payment',
            related_object_id=payment.pk,
        )
        self.assertEqual(notifications.count(), 2)
        self.assertEqual(debt.__class__.objects.get(pk=debt.pk).paid_amount, Decimal('12500'))

        for language in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(language=language):
                session = self.client.session
                session['language'] = language
                session.save()
                response = self.client.get(reverse('notifications:notification_list'))
                localized = response.context['notifications'][0]
                rendered = unescape(response.content.decode())
                expected_message = get_translation(
                    'notification_event_customer_payment_message',
                    language,
                ).format(person='Dilshod', amount="12 500 so'm")

                self.assertEqual(response.context['navbar_unread_count'], 1)
                self.assertEqual(
                    localized.localized_title,
                    get_translation('notification_event_customer_payment_title', language),
                )
                self.assertEqual(localized.localized_message, expected_message)
                self.assertIn(localized.localized_title, rendered)
                self.assertRegex(
                    response.content.decode(),
                    r'id="notifCount"[^>]*>1</span>',
                )

    def test_completed_income_expense_and_transfer_emit_localized_events(self):
        source = FinancialAccount.objects.create(
            company=self.company,
            name='Main cash',
            code='EVENT-CASH',
        )
        destination = FinancialAccount.objects.create(
            company=self.company,
            name='Bank',
            code='EVENT-BANK',
            account_type='bank',
        )

        with self.captureOnCommitCallbacks(execute=True):
            FinancialTransaction.objects.create(
                company=self.company,
                txn_type='income',
                direction='income',
                amount=Decimal('25000'),
                currency='UZS',
                category='Sales',
                status='completed',
                created_by=self.user,
            )
            FinancialTransaction.objects.create(
                company=self.company,
                txn_type='expense',
                direction='expense',
                amount=Decimal('7500'),
                currency='UZS',
                category='Rent',
                status='completed',
                created_by=self.user,
            )
            AccountTransfer.objects.create(
                company=self.company,
                from_account=source,
                to_account=destination,
                amount=Decimal('10000'),
                currency='UZS',
                created_by=self.user,
            )

        self.assertEqual(
            Notification.objects.filter(company=self.company).count(),
            6,
        )

        expected_titles = {
            'income_received': 'notification_event_income_title',
            'expense_created': 'notification_event_expense_title',
            'transfer_completed': 'notification_event_transfer_title',
        }
        for language in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(language=language):
                session = self.client.session
                session['language'] = language
                session.save()
                response = self.client.get(reverse('notifications:notification_list'))
                localized_by_type = {
                    notification.type: notification
                    for notification in response.context['notifications']
                }

                for notification_type, title_key in expected_titles.items():
                    notification = localized_by_type[notification_type]
                    self.assertEqual(
                        notification.localized_title,
                        get_translation(title_key, language),
                    )
                    self.assertNotEqual(
                        notification.localized_type,
                        f'notification_type_{notification_type}',
                    )

                self.assertIn('Sales', localized_by_type['income_received'].localized_message)
                self.assertIn('25 000 so', localized_by_type['income_received'].localized_message)
                self.assertIn('Rent', localized_by_type['expense_created'].localized_message)
                self.assertIn('Main cash', localized_by_type['transfer_completed'].localized_message)
                self.assertIn('Bank', localized_by_type['transfer_completed'].localized_message)
