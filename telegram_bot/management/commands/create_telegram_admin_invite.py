from datetime import timedelta
import hashlib
import re
import secrets
import uuid

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from telegram_bot.models import TelegramAdminInvite
from users.models import Company


class Command(BaseCommand):
    help = 'Create a one-time, short-lived Telegram admin link invite for a company.'

    def add_arguments(self, parser):
        parser.add_argument('company_id')
        parser.add_argument('--bot-username', required=True)
        parser.add_argument('--ttl-minutes', type=int, default=15)

    def handle(self, *args, **options):
        try:
            company_id = uuid.UUID(options['company_id'])
        except ValueError as exc:
            raise CommandError('company_id must be a valid UUID.') from exc

        company = Company.objects.filter(pk=company_id, is_active=True).first()
        if not company:
            raise CommandError('No active company matches the supplied UUID.')

        bot_username = options['bot_username'].strip()
        if bot_username.startswith('@'):
            bot_username = bot_username[1:]
        if not re.fullmatch(r'[A-Za-z0-9_]{5,32}', bot_username):
            raise CommandError('bot_username must be a valid Telegram username.')

        ttl_minutes = options['ttl_minutes']
        if ttl_minutes < 1 or ttl_minutes > 1440:
            raise CommandError('ttl_minutes must be between 1 and 1440.')

        raw_token = secrets.token_urlsafe(24)
        token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
        expires_at = timezone.now() + timedelta(minutes=ttl_minutes)

        TelegramAdminInvite.objects.create(
            company=company,
            token_hash=token_hash,
            expires_at=expires_at,
            is_active=True,
        )

        self.stdout.write(
            self.style.SUCCESS(
                f'Private chat link: https://t.me/{bot_username}?start=admin_{raw_token}'
            )
        )
        self.stdout.write(
            f'Group command: /adminlink {raw_token}'
        )
        self.stdout.write(
            f'Expires at (UTC): {expires_at.isoformat()}'
        )
