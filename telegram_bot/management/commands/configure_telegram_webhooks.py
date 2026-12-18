from urllib.parse import urljoin

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.urls import reverse
from django.utils import timezone

from integrations.models import IntegrationConnection, IntegrationCredential
from telegram_bot.services import (
    TelegramConfigurationError,
    get_bot_client,
    get_connection_credential,
    log_bot_event,
)
from telegram_bot.telegram_api import TelegramAPIError
import secrets


class Command(BaseCommand):
    help = 'Register active company Telegram bots with Telegram webhooks.'

    def handle(self, *args, **options):
        base_url = getattr(settings, 'TELEGRAM_WEBHOOK_BASE_URL', '').rstrip('/')
        if not base_url.startswith('https://'):
            raise CommandError(
                'TELEGRAM_WEBHOOK_BASE_URL must be an HTTPS URL.'
            )

        connections = IntegrationConnection.objects.filter(
            provider__code='telegram_bot',
            is_active=True,
            company__is_active=True,
        ).select_related('company', 'provider')
        configured = 0
        for connection in connections.iterator():
            try:
                client = get_bot_client(connection)
            except TelegramConfigurationError as exc:
                raise CommandError(
                    f'Connection {connection.pk} is missing a bot token.'
                ) from exc

            secret_credential = connection.credentials.filter(
                key_name='webhook_secret'
            ).first()
            if not secret_credential:
                secret_credential = IntegrationCredential(
                    connection=connection,
                    key_name='webhook_secret',
                    key_type='webhook_secret',
                )
                secret_credential.set_secret_value(secrets.token_urlsafe(32))
                secret_credential.save()
            secret = get_connection_credential(connection, 'webhook_secret')

            webhook_path = reverse(
                'telegram_bot:webhook',
                kwargs={'connection_id': connection.pk},
            )
            webhook_url = urljoin(f'{base_url}/', webhook_path.lstrip('/'))
            try:
                client.set_webhook(webhook_url, secret)
            except TelegramAPIError as exc:
                log_bot_event(
                    connection,
                    'webhook_configuration_failed',
                    'failed',
                    {'reason': 'telegram_api_error'},
                )
                connection.status = 'error'
                connection.health_status = 'failing'
                connection.last_error = str(exc)
                connection.save(update_fields=[
                    'status', 'health_status', 'last_error', 'updated_at',
                ])
                raise CommandError(
                    f'Could not register webhook for connection {connection.pk}.'
                ) from exc

            config = getattr(connection, 'integration_config', None)
            if config:
                config.webhook_url = webhook_url
                config.save(update_fields=['webhook_url', 'updated_at'])
            connection.status = 'connected'
            connection.health_status = 'healthy'
            connection.last_error = ''
            connection.last_tested = timezone.now()
            connection.last_test_result = {'ok': True, 'webhook_configured': True}
            connection.save(update_fields=[
                'status', 'health_status', 'last_error', 'last_tested',
                'last_test_result', 'updated_at',
            ])
            log_bot_event(connection, 'webhook_configured', 'success')
            configured += 1
            self.stdout.write(self.style.SUCCESS(
                f'Configured Telegram webhook for {connection.company.company_name}.'
            ))

        if not configured:
            self.stdout.write('No active Telegram bot connections were found.')
