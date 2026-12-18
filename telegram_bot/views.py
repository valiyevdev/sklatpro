import hmac
import hashlib
import json
import logging
import re
import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import redirect
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from core.translations import get_translation
from integrations.models import IntegrationConnection
from users.models import Company

from .models import TelegramCompanyInvite

from .services import (
    TelegramConfigurationError,
    get_connection_credential,
    log_bot_event,
    process_telegram_update,
    run_daily_reminders,
)
from .telegram_api import TelegramAPIError

logger = logging.getLogger(__name__)


@login_required
@require_POST
def customer_invite(request):
    lang = request.session.get('language', 'uz')
    company = getattr(request.user, 'company', None)
    if not company or not company.is_active:
        messages.error(request, get_translation('no_company_assigned', lang))
        return redirect('sales:customer_list')

    bot_username = getattr(settings, 'TELEGRAM_BOT_USERNAME', '').strip()
    if bot_username.startswith('@'):
        bot_username = bot_username[1:]
    if not re.fullmatch(r'[A-Za-z0-9_]{5,32}', bot_username):
        messages.error(
            request,
            get_translation('telegram_bot_username_missing', lang),
        )
        return redirect('sales:customer_list')

    invite_code = secrets.token_urlsafe(24)
    code_hash = hashlib.sha256(invite_code.encode('utf-8')).hexdigest()
    with transaction.atomic():
        locked_company = Company.objects.select_for_update().filter(
            pk=company.pk,
            is_active=True,
        ).first()
        if not locked_company:
            messages.error(request, get_translation('no_company_assigned', lang))
            return redirect('sales:customer_list')
        TelegramCompanyInvite.objects.filter(
            company=locked_company,
            is_active=True,
        ).update(is_active=False)
        TelegramCompanyInvite.objects.create(
            company=locked_company,
            code_hash=code_hash,
        )

    return HttpResponseRedirect(
        f'https://t.me/{bot_username}?start={invite_code}'
    )


@csrf_exempt
@require_POST
def webhook(request, connection_id):
    connection = IntegrationConnection.objects.filter(
        pk=connection_id,
        provider__code='telegram_bot',
        is_active=True,
        company__is_active=True,
    ).select_related('company', 'provider').first()
    if not connection:
        return JsonResponse({'error': 'connection_not_found'}, status=404)
    if len(request.body) > 1024 * 1024:
        return JsonResponse({'error': 'payload_too_large'}, status=413)

    try:
        expected_secret = get_connection_credential(connection, 'webhook_secret')
    except TelegramConfigurationError:
        logger.error('Webhook secret missing for Telegram connection %s', connection.pk)
        return JsonResponse({'error': 'integration_not_configured'}, status=503)

    provided_secret = request.headers.get('X-Telegram-Bot-Api-Secret-Token', '')
    if not hmac.compare_digest(expected_secret, provided_secret):
        return JsonResponse({'error': 'invalid_webhook_secret'}, status=403)

    try:
        payload = json.loads(request.body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({'error': 'invalid_json'}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({'error': 'invalid_payload'}, status=400)

    try:
        process_telegram_update(connection, payload)
    except TelegramConfigurationError:
        log_bot_event(
            connection,
            'webhook_processing_failed',
            'failed',
            {'reason': 'missing_bot_token'},
        )
        logger.exception('Telegram bot token missing for connection %s', connection.pk)
        return JsonResponse({'error': 'integration_not_configured'}, status=503)
    except TelegramAPIError:
        log_bot_event(
            connection,
            'telegram_api_error',
            'failed',
            {'operation': 'sendMessage'},
        )
        logger.exception('Telegram API request failed for connection %s', connection.pk)
        return JsonResponse({'error': 'telegram_api_unavailable'}, status=503)
    log_bot_event(connection, 'webhook_update_processed', 'success')
    return JsonResponse({'ok': True})


@csrf_exempt
@require_GET
def reminder_cron(request):
    expected_secret = getattr(settings, 'TELEGRAM_CRON_SECRET', '')
    if not expected_secret:
        logger.error('TELEGRAM_CRON_SECRET is not configured.')
        return JsonResponse({'error': 'cron_not_configured'}, status=503)

    provided_secret = request.headers.get('Authorization', '')
    if not hmac.compare_digest(
        provided_secret, f'Bearer {expected_secret}'
    ):
        return JsonResponse({'error': 'unauthorized'}, status=403)

    return JsonResponse(run_daily_reminders())
