import secrets

from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from integrations.crypto import encrypt_secret
from integrations.models import IntegrationConnection, IntegrationCredential


class Command(BaseCommand):
    help = 'Encrypt credentials for existing Telegram bot integrations.'

    def handle(self, *args, **options):
        try:
            encrypt_secret('credential-key-check')
        except ImproperlyConfigured as exc:
            raise CommandError(str(exc)) from exc

        updated = 0
        connections = IntegrationConnection.objects.filter(
            provider__code='telegram_bot'
        ).prefetch_related('credentials')
        for connection in connections.iterator():
            with transaction.atomic():
                credentials = list(connection.credentials.all())
                bot_token = next(
                    (item for item in credentials if item.key_name == 'bot_token'),
                    None,
                )
                legacy_token = next(
                    (item for item in credentials if item.key_name == 'api_key'),
                    None,
                )
                if bot_token is None and legacy_token is not None:
                    legacy_token.key_name = 'bot_token'
                    legacy_token.key_type = 'api_key'
                    legacy_token.save(update_fields=['key_name', 'key_type', 'updated_at'])

                if not any(item.key_name == 'webhook_secret' for item in credentials):
                    secret = IntegrationCredential(
                        connection=connection,
                        key_name='webhook_secret',
                        key_type='webhook_secret',
                    )
                    secret.set_secret_value(secrets.token_urlsafe(32))
                    secret.save()

                for credential in credentials:
                    if not credential.is_encrypted:
                        credential.set_secret_value(credential.value)
                        credential.save(update_fields=[
                            'value', 'is_encrypted', 'updated_at',
                        ])
                        updated += 1

        self.stdout.write(self.style.SUCCESS(
            f'Encrypted {updated} Telegram credential(s).'
        ))
