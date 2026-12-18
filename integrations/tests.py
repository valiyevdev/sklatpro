from cryptography.fernet import Fernet
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from integrations.models import (
    IntegrationConnection,
    IntegrationCredential,
    IntegrationProvider,
)
from users.models import Company, User


class TelegramCredentialViewTests(TestCase):
    def setUp(self):
        self.encryption_key = Fernet.generate_key().decode('ascii')
        self.settings_override = override_settings(
            INTEGRATION_ENCRYPTION_KEY=self.encryption_key
        )
        self.settings_override.enable()
        self.company = Company.objects.create(
            company_name='Test company',
            slug='test-company',
            email='company@example.com',
        )
        self.user = User.objects.create_user(
            email='manager@example.com',
            password='test-password-123',
            first_name='Test',
            last_name='Manager',
            company=self.company,
        )
        self.provider, _ = IntegrationProvider.objects.get_or_create(
            code='telegram_bot',
            defaults={
                'name': 'Telegram Bot',
                'category': 'messaging',
                'auth_type': 'api_key',
            },
        )
        self.client.force_login(self.user)

    def tearDown(self):
        self.settings_override.disable()

    def test_create_encrypts_bot_token_and_generates_webhook_secret(self):
        token = '123456:example-token'
        response = self.client.post(
            reverse('integrations:connection_create'),
            {
                'provider': str(self.provider.pk),
                'name': 'Customer bot',
                'environment': 'production',
                'config': '{}',
                'cred_bot_token': token,
            },
        )

        self.assertEqual(response.status_code, 302)
        connection = IntegrationConnection.objects.get(company=self.company)
        token_credential = connection.credentials.get(key_name='bot_token')
        webhook_credential = connection.credentials.get(key_name='webhook_secret')
        self.assertTrue(token_credential.is_encrypted)
        self.assertNotEqual(token_credential.value, token)
        self.assertEqual(token_credential.get_secret_value(), token)
        self.assertTrue(webhook_credential.is_encrypted)
        self.assertNotEqual(webhook_credential.get_secret_value(), '')

        self.assertEqual(connection.masked_credentials['bot_token'], '********')
        self.assertNotIn(token, connection.masked_credentials['bot_token'])

    def test_edit_leaves_existing_token_unchanged_when_blank(self):
        connection = IntegrationConnection.objects.create(
            company=self.company,
            provider=self.provider,
            name='Customer bot',
        )
        credential = IntegrationCredential(
            connection=connection,
            key_name='bot_token',
            key_type='api_key',
        )
        credential.set_secret_value('123456:original-token')
        credential.save()

        response = self.client.post(
            reverse('integrations:connection_edit', kwargs={'pk': connection.pk}),
            {
                'name': connection.name,
                'environment': 'production',
                'config': '{}',
                'cred_bot_token': '',
                'sync_interval_minutes': '60',
                'timeout_seconds': '30',
                'max_retries': '3',
            },
        )

        self.assertEqual(response.status_code, 302)
        credential.refresh_from_db()
        self.assertEqual(credential.get_secret_value(), '123456:original-token')

    def test_legacy_api_key_token_is_renamed_and_encrypted(self):
        connection = IntegrationConnection.objects.create(
            company=self.company,
            provider=self.provider,
            name='Legacy Telegram bot',
        )
        legacy_credential = IntegrationCredential.objects.create(
            connection=connection,
            key_name='api_key',
            key_type='api_key',
            value='123456:legacy-token',
        )

        call_command('migrate_telegram_credentials')

        legacy_credential.refresh_from_db()
        self.assertEqual(legacy_credential.key_name, 'bot_token')
        self.assertTrue(legacy_credential.is_encrypted)
        self.assertEqual(legacy_credential.get_secret_value(), '123456:legacy-token')
        self.assertTrue(connection.credentials.get(key_name='webhook_secret').is_encrypted)
