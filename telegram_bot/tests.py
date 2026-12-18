import hashlib
import json
from urllib.parse import parse_qs, urlparse
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from finance.models import CustomerDebt
from integrations.models import IntegrationConnection, IntegrationCredential, IntegrationProvider
from sales.models import Customer, Debt as POSDebt, Sale
from users.models import Company, User
from warehouses.models import Warehouse

from .models import (
    TelegramCompanyInvite,
    TelegramConversation,
    TelegramCustomerLink,
    TelegramReminderLog,
)
from .services import (
    _reminder_key,
    format_customer_status,
    normalize_uz_phone,
    process_telegram_update,
    run_daily_reminders,
)


class FakeTelegramClient:
    def __init__(self):
        self.messages = []

    def send_message(self, chat_id, text, reply_markup=None):
        self.messages.append((str(chat_id), text, reply_markup))


class TelegramBotTestCase(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            company_name='Test company',
            slug='telegram-test-company',
            email='company@example.com',
            currency='UZS',
        )
        self.provider, _ = IntegrationProvider.objects.get_or_create(
            code='telegram_bot',
            defaults={
                'name': 'Telegram Bot',
                'category': 'messaging',
                'auth_type': 'api_key',
            },
        )
        self.connection = IntegrationConnection.objects.create(
            company=self.company,
            provider=self.provider,
            name='Customer bot',
        )

    def create_customer(self, phone='+998901112233', company=None, name='Ali Valiyev'):
        return Customer.objects.create(
            company=company or self.company,
            name=name,
            phone=phone,
        )

    def create_link(self, customer=None, phone='+998901112233'):
        customer = customer or self.create_customer(phone=phone)
        return TelegramCustomerLink.objects.create(
            company=self.company,
            connection=self.connection,
            customer=customer,
            telegram_user_id='1001',
            chat_id='1001',
            username='ali',
            phone_number=normalize_uz_phone(phone),
        )

    def create_finance_debt(self, company, phone, due_date, **kwargs):
        defaults = {
            'customer_name': 'Ali Valiyev',
            'phone_number': phone,
            'debt_amount': Decimal('12500'),
            'paid_amount': Decimal('0'),
            'due_date': due_date,
            'payment_status': 'unpaid',
        }
        defaults.update(kwargs)
        return CustomerDebt.objects.create(company=company, **defaults)


class TelegramPhoneTests(TestCase):
    def test_normalizes_common_uzbek_phone_formats(self):
        self.assertEqual(normalize_uz_phone('+998 (90) 111-22-33'), '+998901112233')
        self.assertEqual(normalize_uz_phone('90 111 22 33'), '+998901112233')
        self.assertEqual(normalize_uz_phone('0 90 111 22 33'), '+998901112233')
        self.assertIsNone(normalize_uz_phone('12345'))


class TelegramRegistrationTests(TelegramBotTestCase):
    def test_registration_is_limited_to_private_chat(self):
        client = FakeTelegramClient()
        with patch('telegram_bot.services.get_bot_client', return_value=client):
            process_telegram_update(self.connection, {
                'message': {
                    'from': {'id': 1001, 'username': 'ali'},
                    'chat': {'id': -1001, 'type': 'group'},
                    'text': '/start',
                },
            })

        self.assertFalse(TelegramConversation.objects.filter(company=self.company).exists())
        self.assertIn('shaxsiy chatda', client.messages[-1][1])

    def test_start_name_and_owned_contact_create_customer_and_link(self):
        client = FakeTelegramClient()
        with patch('telegram_bot.services.get_bot_client', return_value=client):
            process_telegram_update(self.connection, {
                'message': {
                    'from': {'id': 1001, 'username': 'ali'},
                    'chat': {'id': 1001, 'type': 'private'},
                    'text': '/start',
                },
            })
            conversation = TelegramConversation.objects.get(
                company=self.company, telegram_user_id='1001'
            )
            self.assertEqual(conversation.state, 'awaiting_name')

            process_telegram_update(self.connection, {
                'message': {
                    'from': {'id': 1001, 'username': 'ali'},
                    'chat': {'id': 1001, 'type': 'private'},
                    'text': 'Ali Valiyev',
                },
            })
            conversation.refresh_from_db()
            self.assertEqual(conversation.state, 'awaiting_contact')
            self.assertTrue(client.messages[-1][2]['keyboard'][0][0]['request_contact'])

            process_telegram_update(self.connection, {
                'message': {
                    'from': {'id': 1001, 'username': 'ali'},
                    'chat': {'id': 1001, 'type': 'private'},
                    'contact': {
                        'user_id': 1001,
                        'phone_number': '+998 (90) 111-22-33',
                    },
                },
            })

        customer = Customer.objects.get(company=self.company)
        link = TelegramCustomerLink.objects.get(company=self.company)
        self.assertEqual(customer.name, 'Ali Valiyev')
        self.assertEqual(customer.phone, '+998901112233')
        self.assertEqual(link.customer, customer)
        self.assertEqual(link.username, 'ali')
        self.assertFalse(TelegramConversation.objects.filter(company=self.company).exists())

    def test_existing_customer_is_matched_by_normalized_phone(self):
        customer = self.create_customer(phone='+998 (90) 111-22-33')
        client = FakeTelegramClient()
        with patch('telegram_bot.services.get_bot_client', return_value=client):
            self._complete_registration(client, '998901112233')

        self.assertEqual(Customer.objects.filter(company=self.company).count(), 1)
        self.assertEqual(
            TelegramCustomerLink.objects.get(company=self.company).customer_id,
            customer.pk,
        )

    def test_contact_must_belong_to_sender(self):
        client = FakeTelegramClient()
        with patch('telegram_bot.services.get_bot_client', return_value=client):
            self._begin_contact_step(client)
            process_telegram_update(self.connection, {
                'message': {
                    'from': {'id': 1001, 'username': 'ali'},
                    'chat': {'id': 1001, 'type': 'private'},
                    'contact': {'user_id': 2002, 'phone_number': '+998901112233'},
                },
            })

        self.assertFalse(TelegramCustomerLink.objects.filter(company=self.company).exists())
        self.assertIn('o‘zingizning telefon', client.messages[-1][1])

    def test_ambiguous_phone_does_not_link_or_create_customer(self):
        self.create_customer(phone='+998901112233', name='Ali Valiyev')
        self.create_customer(phone='998 (90) 111-22-33', name='Ali Valiyev 2')
        client = FakeTelegramClient()
        with patch('telegram_bot.services.get_bot_client', return_value=client):
            self._complete_registration(client, '+998901112233')

        self.assertFalse(TelegramCustomerLink.objects.filter(company=self.company).exists())
        self.assertEqual(Customer.objects.filter(company=self.company).count(), 2)
        self.assertIn('bir nechta mijozga', client.messages[-1][1])

    def _begin_contact_step(self, client):
        update = {
            'message': {
                'from': {'id': 1001, 'username': 'ali'},
                'chat': {'id': 1001, 'type': 'private'},
                'text': '/start',
            },
        }
        process_telegram_update(self.connection, update)
        update['message']['text'] = 'Ali Valiyev'
        process_telegram_update(self.connection, update)

    def _complete_registration(self, client, phone):
        self._begin_contact_step(client)
        process_telegram_update(self.connection, {
            'message': {
                'from': {'id': 1001, 'username': 'ali'},
                'chat': {'id': 1001, 'type': 'private'},
                'contact': {'user_id': 1001, 'phone_number': phone},
            },
        })


class TelegramDebtStatusTests(TelegramBotTestCase):
    def test_status_shows_both_sources_and_excludes_other_company(self):
        customer = self.create_customer()
        link = self.create_link(customer)
        other_company = Company.objects.create(
            company_name='Other company',
            slug='other-telegram-company',
            email='other@example.com',
        )
        self.create_finance_debt(
            self.company, '998 90 111 22 33', timezone.localdate() + timedelta(days=2),
            item_description='Mahsulot',
        )
        self.create_finance_debt(
            other_company, '+998901112233', timezone.localdate() + timedelta(days=2),
            customer_name='Other customer',
        )
        self.create_customer(
            phone='+998901112233',
            company=self.company,
            name='Second customer',
        )
        warehouse = Warehouse.objects.create(
            company=self.company,
            name='Main',
            code='MAIN',
        )
        sale = Sale.objects.create(
            company=self.company,
            reference='SALE-1',
            customer=customer,
            warehouse=warehouse,
            total=Decimal('50000'),
        )
        POSDebt.objects.create(
            company=self.company,
            sale=sale,
            customer=customer,
            total=Decimal('50000'),
            paid=Decimal('10000'),
            due_date=timezone.localdate() + timedelta(days=1),
        )

        status = format_customer_status(link)

        self.assertIn('POS jami: 40 000 so‘m', status)
        self.assertIn('Telefon raqami bo‘yicha qarz aniq bog‘lanmadi', status)
        self.assertNotIn('Other customer', status)
        self.assertNotIn('12 500 so‘m', status)


class TelegramReminderTests(TelegramBotTestCase):
    def test_daily_reminder_is_idempotent_and_stops_when_paid(self):
        link = self.create_link()
        today = timezone.localdate()
        debt = self.create_finance_debt(
            self.company, link.phone_number, today + timedelta(days=1)
        )
        client = FakeTelegramClient()
        with patch('telegram_bot.services.get_bot_client', return_value=client):
            result = run_daily_reminders(today=today)
            repeated = run_daily_reminders(today=today)
            debt.paid_amount = debt.debt_amount
            debt.payment_status = 'paid'
            debt.save(update_fields=['paid_amount', 'payment_status'])
            after_paid = run_daily_reminders(today=today + timedelta(days=1))

        self.assertEqual(result['sent'], 1)
        self.assertEqual(repeated['sent'], 0)
        self.assertEqual(after_paid['sent'], 0)
        self.assertEqual(len(client.messages), 1)
        self.assertEqual(
            TelegramReminderLog.objects.get(
                debt_source='finance_customerdebt',
                debt_id=debt.pk,
            ).status,
            'sent',
        )

    def test_pos_debt_reminder_sends_for_the_customer_in_its_company(self):
        link = self.create_link()
        warehouse = Warehouse.objects.create(
            company=self.company,
            name='Main',
            code='REM',
        )
        sale = Sale.objects.create(
            company=self.company,
            reference='SALE-REM',
            customer=link.customer,
            warehouse=warehouse,
            total=Decimal('30000'),
        )
        POSDebt.objects.create(
            company=self.company,
            sale=sale,
            customer=link.customer,
            total=Decimal('30000'),
            paid=Decimal('5000'),
            due_date=timezone.localdate(),
        )
        client = FakeTelegramClient()

        with patch('telegram_bot.services.get_bot_client', return_value=client):
            result = run_daily_reminders(today=timezone.localdate())

        self.assertEqual(result['sent'], 1)
        self.assertIn('SALE-REM', client.messages[0][1])
        self.assertEqual(
            TelegramReminderLog.objects.get(debt_source='sales_debt').status,
            'sent',
        )

    def test_reminder_schedule_uses_agreed_due_and_weekly_days(self):
        today = timezone.localdate()
        self.assertEqual(_reminder_key(today + timedelta(days=1), today), 'before_due')
        self.assertEqual(_reminder_key(today, today), 'due')
        self.assertEqual(_reminder_key(today - timedelta(days=7), today), 'overdue_1')
        self.assertIsNone(_reminder_key(today - timedelta(days=3), today))


class TelegramEndpointSecurityTests(TelegramBotTestCase):
    def setUp(self):
        super().setUp()
        self.encryption_key = Fernet.generate_key().decode('ascii')
        self.settings_override = override_settings(
            INTEGRATION_ENCRYPTION_KEY=self.encryption_key,
            TELEGRAM_CRON_SECRET='cron-test-secret',
        )
        self.settings_override.enable()
        for key_name, value, key_type in (
            ('bot_token', '123456:test-token', 'api_key'),
            ('webhook_secret', 'webhook-test-secret', 'webhook_secret'),
        ):
            credential = IntegrationCredential(
                connection=self.connection,
                key_name=key_name,
                key_type=key_type,
            )
            credential.set_secret_value(value)
            credential.save()

    def tearDown(self):
        self.settings_override.disable()

    def test_webhook_rejects_bad_secret_and_accepts_valid_secret(self):
        url = reverse(
            'telegram_bot:webhook',
            kwargs={'connection_id': self.connection.pk},
        )
        body = json.dumps({'update_id': 10, 'message': {}})
        response = self.client.post(
            url,
            data=body,
            content_type='application/json',
            HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN='wrong',
        )
        self.assertEqual(response.status_code, 403)

        with patch('telegram_bot.views.process_telegram_update') as process:
            response = self.client.post(
                url,
                data=body,
                content_type='application/json',
                HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN='webhook-test-secret',
            )
        self.assertEqual(response.status_code, 200)
        process.assert_called_once()

    def test_cron_requires_bearer_secret(self):
        url = reverse('telegram_bot:reminder_cron')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 403)

        with patch('telegram_bot.views.run_daily_reminders', return_value={'sent': 2, 'failed': 0}):
            response = self.client.get(
                url,
                HTTP_AUTHORIZATION='Bearer cron-test-secret',
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'sent': 2, 'failed': 0})


class TelegramCustomerInviteViewTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            company_name='Invite company',
            slug='invite-company',
            email='invite@example.com',
        )
        self.user = User.objects.create_user(
            email='invite-manager@example.com',
            password='test-password-123',
            company=self.company,
        )
        self.client.force_login(self.user)
        self.url = reverse('telegram_bot:customer_invite')

    @override_settings(TELEGRAM_BOT_USERNAME='@sklatpro_bot')
    def test_post_creates_company_invite_and_opens_telegram(self):
        previous = TelegramCompanyInvite.objects.create(
            company=self.company,
            code_hash=hashlib.sha256(b'previous-link').hexdigest(),
        )
        other_company = Company.objects.create(
            company_name='Other company',
            slug='other-invite-company',
            email='other-invite@example.com',
        )
        other_invite = TelegramCompanyInvite.objects.create(
            company=other_company,
            code_hash=hashlib.sha256(b'other-link').hexdigest(),
        )

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 302)
        parsed_url = urlparse(response['Location'])
        self.assertEqual(parsed_url.scheme, 'https')
        self.assertEqual(parsed_url.netloc, 't.me')
        self.assertEqual(parsed_url.path, '/sklatpro_bot')
        invite_code = parse_qs(parsed_url.query)['start'][0]
        invite = TelegramCompanyInvite.objects.get(
            company=self.company,
            is_active=True,
        )
        self.assertEqual(
            invite.code_hash,
            hashlib.sha256(invite_code.encode('utf-8')).hexdigest(),
        )
        self.assertNotEqual(invite.code_hash, invite_code)
        previous.refresh_from_db()
        other_invite.refresh_from_db()
        self.assertFalse(previous.is_active)
        self.assertTrue(other_invite.is_active)

    @override_settings(TELEGRAM_BOT_USERNAME='')
    def test_missing_bot_username_does_not_create_invite(self):
        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('sales:customer_list'))
        self.assertFalse(TelegramCompanyInvite.objects.exists())
