import hashlib
import re
import secrets
import uuid

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from telegram_bot.models import TelegramCompanyInvite
from users.models import Company


class Command(BaseCommand):
    help = 'Create or rotate a Telegram customer invite link for a company.'

    def add_arguments(self, parser):
        parser.add_argument('company_id')
        parser.add_argument('--bot-username', required=True)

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

        invite_code = secrets.token_urlsafe(24)
        code_hash = hashlib.sha256(invite_code.encode('utf-8')).hexdigest()
        with transaction.atomic():
            TelegramCompanyInvite.objects.filter(
                company=company,
                is_active=True,
            ).update(is_active=False)
            TelegramCompanyInvite.objects.create(
                company=company,
                code_hash=code_hash,
            )

        self.stdout.write(
            self.style.SUCCESS(
                f'https://t.me/{bot_username}?start={invite_code}'
            )
        )
