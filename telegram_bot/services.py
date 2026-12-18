import logging
import re
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db import IntegrityError, transaction
from django.utils import timezone

from finance.models import CustomerDebt
from integrations.models import IntegrationConnection
from sales.models import Customer, Debt as POSDebt
from users.models import Company

from .models import (
    TelegramBotEventLog,
    TelegramConversation,
    TelegramCustomerLink,
    TelegramReminderLog,
)
from .telegram_api import TelegramAPIError, TelegramBotClient

logger = logging.getLogger(__name__)


class TelegramConfigurationError(Exception):
    pass


class AmbiguousCustomerError(Exception):
    pass


def log_bot_event(connection, event_type, outcome, metadata=None):
    allowed_metadata = {
        'reason',
        'matched_existing',
        'debt_source',
        'operation',
        'sent_count',
        'failed_count',
    }
    safe_metadata = {
        key: value
        for key, value in (metadata or {}).items()
        if key in allowed_metadata
        and isinstance(value, (str, int, bool))
    }
    TelegramBotEventLog.objects.create(
        company_id=connection.company_id,
        connection=connection,
        event_type=event_type,
        outcome=outcome,
        metadata=safe_metadata,
    )


def get_connection_credential(connection, key_name):
    credential = connection.credentials.filter(key_name=key_name).first()
    if not credential and key_name == 'bot_token':
        credential = connection.credentials.filter(key_name='api_key').first()
    if not credential:
        raise TelegramConfigurationError(
            f'Telegram integration is missing the {key_name} credential.'
        )
    return credential.get_secret_value()


def get_bot_client(connection):
    return TelegramBotClient(get_connection_credential(connection, 'bot_token'))


def normalize_uz_phone(value):
    digits = re.sub(r'\D', '', value or '')
    if digits.startswith('998') and len(digits) == 12:
        return f'+{digits}'
    if digits.startswith('0') and len(digits) == 10:
        return f'+998{digits[1:]}'
    if len(digits) == 9:
        return f'+998{digits}'
    return None


def _update_username(value):
    return (value or '')[:100]


def _sender_ids(message):
    user = message.get('from') or {}
    chat = message.get('chat') or {}
    if user.get('id') is None or chat.get('id') is None:
        return None, None
    return str(user['id']), str(chat['id'])


def _send(client, chat_id, text, reply_markup=None):
    return client.send_message(chat_id, text, reply_markup=reply_markup)


def process_telegram_update(connection, payload):
    message = payload.get('message')
    if not isinstance(message, dict):
        return
    chat = message.get('chat') or {}
    user_id, chat_id = _sender_ids(message)
    if not user_id or not chat_id:
        return

    sender = message.get('from') or {}
    username = _update_username(sender.get('username'))
    client = get_bot_client(connection)
    if chat.get('type') != 'private':
        log_bot_event(
            connection,
            'private_chat_required',
            'rejected',
        )
        _send(
            client,
            chat_id,
            'Mijoz ma’lumotlari xavfsizligi uchun botni shaxsiy chatda ishlating.',
        )
        return
    text = (message.get('text') or '').strip()
    command = text.split(maxsplit=1)[0].split('@', 1)[0].lower() if text else ''

    if command == '/start':
        _start_registration(connection, client, user_id, chat_id, username)
        return
    if command == '/status':
        _send_status(connection, user_id, client, chat_id)
        return

    contact = message.get('contact')
    if isinstance(contact, dict):
        _accept_contact(
            connection, client, contact, user_id, chat_id, username
        )
        return

    conversation = TelegramConversation.objects.filter(
        company=connection.company,
        telegram_user_id=user_id,
    ).first()
    if conversation and conversation.state == 'awaiting_name' and text:
        _accept_name(conversation, client, text)
        return

    if conversation and conversation.state == 'awaiting_contact':
        _send_contact_request(client, chat_id)
        return

    _send(
        client,
        chat_id,
        'Ro‘yxatdan o‘tish uchun /start buyrug‘ini, qarz holatini ko‘rish uchun /status buyrug‘ini yuboring.',
    )


def _start_registration(connection, client, user_id, chat_id, username):
    link = TelegramCustomerLink.objects.filter(
        company=connection.company,
        telegram_user_id=user_id,
    ).first()
    if link:
        log_bot_event(connection, 'registration_already_linked', 'success')
        _send(
            client,
            chat_id,
            f"Assalomu alaykum, {link.customer.name}. Qarz holatini /status buyrug‘i orqali ko‘rishingiz mumkin.",
        )
        return

    log_bot_event(connection, 'registration_started', 'success')
    TelegramConversation.objects.update_or_create(
        company=connection.company,
        telegram_user_id=user_id,
        defaults={
            'connection': connection,
            'chat_id': chat_id,
            'username': username,
            'full_name': '',
            'state': 'awaiting_name',
        },
    )
    _send(client, chat_id, 'Ism va familiyangizni yuboring.')


def _accept_name(conversation, client, text):
    full_name = ' '.join(text.split())
    if len(full_name) > 200 or len(full_name.split()) < 2:
        log_bot_event(
            conversation.connection,
            'registration_name_rejected',
            'rejected',
            {'reason': 'invalid_name'},
        )
        _send(client, conversation.chat_id, 'Iltimos, ism va familiyangizni to‘liq yuboring.')
        return

    conversation.full_name = full_name
    conversation.state = 'awaiting_contact'
    conversation.save(update_fields=['full_name', 'state', 'updated_at'])
    log_bot_event(conversation.connection, 'registration_name_accepted', 'success')
    _send_contact_request(client, conversation.chat_id)


def _send_contact_request(client, chat_id):
    _send(
        client,
        chat_id,
        'Ism, telefon raqamingiz va Telegram profilingiz mijozga bog‘lanadi. Bot qarz holati va to‘lov muddati haqida eslatma yuboradi. Rozilik bersangiz, o‘z raqamingizni quyidagi tugma orqali ulashing.',
        reply_markup={
            'keyboard': [[{
                'text': 'Telefon raqamimni yuborish',
                'request_contact': True,
            }]],
            'resize_keyboard': True,
            'one_time_keyboard': True,
        },
    )


def _matching_customers(company, normalized_phone):
    matches = []
    customers = Customer.objects.filter(company=company).exclude(phone='').only(
        'id', 'company_id', 'name', 'phone'
    )
    for customer in customers.iterator():
        if normalize_uz_phone(customer.phone) == normalized_phone:
            matches.append(customer)
    return matches


def _accept_contact(connection, client, contact, user_id, chat_id, username):
    contact_user_id = contact.get('user_id')
    if contact_user_id is None or str(contact_user_id) != user_id:
        log_bot_event(
            connection,
            'registration_contact_rejected',
            'rejected',
            {'reason': 'contact_not_owned'},
        )
        _send(
            client,
            chat_id,
            'Faqat o‘zingizning telefon raqamingizni yuborishingiz mumkin.',
        )
        return

    phone_number = normalize_uz_phone(contact.get('phone_number'))
    if not phone_number:
        log_bot_event(
            connection,
            'registration_contact_rejected',
            'rejected',
            {'reason': 'invalid_phone'},
        )
        _send(
            client,
            chat_id,
            'Telefon raqami noto‘g‘ri ko‘rinishda. O‘zbekiston raqamini qayta yuboring.',
        )
        return

    conversation = TelegramConversation.objects.filter(
        company=connection.company,
        telegram_user_id=user_id,
        connection=connection,
        state='awaiting_contact',
    ).first()
    if not conversation or not conversation.full_name:
        log_bot_event(
            connection,
            'registration_contact_rejected',
            'rejected',
            {'reason': 'registration_incomplete'},
        )
        _send(client, chat_id, 'Avval /start yuborib ism va familiyangizni kiriting.')
        return

    existing_link = TelegramCustomerLink.objects.filter(
        company=connection.company,
        telegram_user_id=user_id,
    ).select_related('customer').first()
    if existing_link:
        TelegramConversation.objects.filter(pk=conversation.pk).delete()
        log_bot_event(connection, 'registration_already_linked', 'success')
        _send(
            client,
            chat_id,
            f"Bu Telegram akkaunti {existing_link.customer.name} mijoziga ulangan. Holatni /status orqali ko‘ring.",
        )
        return

    try:
        with transaction.atomic():
            company = Company.objects.select_for_update().get(
                pk=connection.company_id
            )
            matches = _matching_customers(company, phone_number)
            if len(matches) > 1:
                raise AmbiguousCustomerError
            matched_existing = bool(matches)
            customer = matches[0] if matches else Customer.objects.create(
                company=company,
                name=conversation.full_name,
                phone=phone_number,
            )
            link = TelegramCustomerLink(
                company=company,
                connection=connection,
                customer=customer,
                telegram_user_id=user_id,
                chat_id=chat_id,
                username=username,
                phone_number=phone_number,
            )
            link.full_clean()
            link.save()
            conversation.delete()
            log_bot_event(
                connection,
                'registration_completed',
                'success',
                {'matched_existing': matched_existing},
            )
    except AmbiguousCustomerError:
        log_bot_event(
            connection,
            'registration_contact_rejected',
            'rejected',
            {'reason': 'ambiguous_phone'},
        )
        _send(
            client,
            chat_id,
            'Bu raqam bir nechta mijozga tegishli. Mijozlar ro‘yxatini tekshirtirish uchun do‘kon bilan bog‘laning.',
        )
        return
    except IntegrityError:
        log_bot_event(
            connection,
            'registration_contact_rejected',
            'rejected',
            {'reason': 'duplicate_link'},
        )
        _send(
            client,
            chat_id,
            'Bu telefon yoki Telegram akkaunti avval boshqa mijozga bog‘langan. Do‘kon bilan bog‘laning.',
        )
        return

    _send(
        client,
        chat_id,
        f"Ro‘yxatdan o‘tdingiz, {link.customer.name}. Qarzdorlik holatini /status buyrug‘i orqali ko‘rishingiz mumkin.",
        reply_markup={'remove_keyboard': True},
    )


def _send_status(connection, user_id, client, chat_id):
    log_bot_event(connection, 'status_requested', 'success')
    link = TelegramCustomerLink.objects.filter(
        company_id=connection.company_id,
        telegram_user_id=user_id,
    ).select_related('customer', 'company').first()
    if not link:
        log_bot_event(
            connection,
            'status_unregistered',
            'rejected',
        )
        _send(client, chat_id, 'Avval /start buyrug‘i orqali ro‘yxatdan o‘ting.')
        return
    _send(client, chat_id, format_customer_status(link))
    log_bot_event(connection, 'status_sent', 'success')


def format_uzs(value):
    amount = Decimal(value).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    return f"{format(amount, ',').replace(',', ' ')} so‘m"


def _finance_debts_for_link(link):
    matching_customers = _matching_customers(link.company, link.phone_number)
    if (
        len(matching_customers) != 1
        or matching_customers[0].pk != link.customer_id
    ):
        return None

    debts = CustomerDebt.objects.filter(
        company_id=link.company_id,
    ).exclude(payment_status='paid').order_by('due_date', 'id')
    result = []
    for debt in debts.iterator():
        if normalize_uz_phone(debt.phone_number) != link.phone_number:
            continue
        remaining = max(debt.debt_amount - debt.paid_amount, Decimal('0'))
        if remaining <= 0:
            continue
        result.append((debt, remaining))
    return result


def format_customer_status(link):
    today = timezone.localdate()
    lines = [f"Mijoz: {link.customer.name}", '', 'POS qarzlari:']
    pos_debts = POSDebt.objects.filter(
        company_id=link.company_id,
        customer_id=link.customer_id,
    ).exclude(status='paid').select_related('sale').order_by('due_date', 'id')
    pos_total = Decimal('0')
    has_pos = False
    for debt in pos_debts:
        remaining = max(debt.total - debt.paid, Decimal('0'))
        if remaining <= 0:
            continue
        has_pos = True
        pos_total += remaining
        state = 'Muddati o‘tgan' if debt.due_date < today else 'To‘lov kutilmoqda'
        lines.append(
            f"• {debt.sale.reference}: {format_uzs(remaining)}, "
            f"{state.lower()}, muddat {debt.due_date.strftime('%d.%m.%Y')}"
        )
    if has_pos:
        lines.append(f"POS jami: {format_uzs(pos_total)}")
    else:
        lines.append('Faol POS qarzi yo‘q.')

    lines.extend(['', 'Moliya qarzlari:'])
    finance_debts = _finance_debts_for_link(link)
    finance_total = Decimal('0')
    if finance_debts is None:
        lines.append('Telefon raqami bo‘yicha qarz aniq bog‘lanmadi. Do‘kon bilan bog‘laning.')
    elif finance_debts:
        for debt, remaining in finance_debts:
            finance_total += remaining
            state = 'Muddati o‘tgan' if debt.due_date < today else 'To‘lov kutilmoqda'
            description = f" — {debt.item_description}" if debt.item_description else ''
            lines.append(
                f"• {format_uzs(remaining)}{description}, {state.lower()}, "
                f"muddat {debt.due_date.strftime('%d.%m.%Y')}"
            )
        lines.append(f"Moliya jami: {format_uzs(finance_total)}")
    else:
        lines.append('Faol moliya qarzi yo‘q.')
    return '\n'.join(lines)


def _reminder_key(due_date, today):
    if due_date == today + timedelta(days=1):
        return 'before_due'
    if due_date == today:
        return 'due'
    if due_date < today:
        overdue_days = (today - due_date).days
        if overdue_days and overdue_days % 7 == 0:
            return f'overdue_{overdue_days // 7}'
    return None


def _format_reminder(debt_label, remaining, due_date, reminder_key):
    if reminder_key == 'before_due':
        lead = 'To‘lov muddati ertaga.'
    elif reminder_key == 'due':
        lead = 'Bugun to‘lov muddati.'
    else:
        lead = 'To‘lov muddati o‘tgan.'
    return (
        f"{lead}\nQarz: {debt_label}\n"
        f"Qoldiq: {format_uzs(remaining)}\n"
        f"Muddat: {due_date.strftime('%d.%m.%Y')}"
    )


def _send_reminder(link, source, debt, remaining, label, today, client):
    reminder_key = _reminder_key(debt.due_date, today)
    reminder_keys = [reminder_key] if reminder_key else []
    failed_logs = TelegramReminderLog.objects.filter(
        company_id=link.company_id,
        link=link,
        debt_source=source,
        debt_id=debt.pk,
        status__in=['pending', 'failed'],
        attempts__lt=3,
    )
    reminder_keys.extend(
        log.reminder_key for log in failed_logs
        if log.reminder_key not in reminder_keys
    )
    sent_count = 0
    failed_count = 0

    for key in reminder_keys:
        log, _ = TelegramReminderLog.objects.get_or_create(
            company_id=link.company_id,
            debt_source=source,
            debt_id=debt.pk,
            reminder_key=key,
            defaults={'link': link},
        )
        if log.status == 'sent' or log.attempts >= 3:
            continue

        log.link = link
        log.status = 'pending'
        log.attempts += 1
        log.last_error = ''
        log.save(update_fields=['status', 'attempts', 'last_error'])
        try:
            client.send_message(
                link.chat_id,
                _format_reminder(label, remaining, debt.due_date, key),
            )
        except TelegramAPIError as exc:
            log.status = 'failed'
            log.last_error = str(exc)[:255]
            log.save(update_fields=['status', 'last_error'])
            failed_count += 1
            log_bot_event(
                link.connection,
                'reminder_failed',
                'failed',
                {'debt_source': source},
            )
            logger.warning(
                'Telegram reminder failed for company %s, source %s, debt %s: %s',
                link.company_id,
                source,
                debt.pk,
                exc,
            )
        else:
            log.status = 'sent'
            log.sent_at = timezone.now()
            log.save(update_fields=['status', 'sent_at'])
            log_bot_event(
                link.connection,
                'reminder_sent',
                'success',
                {'debt_source': source},
            )
            sent_count += 1
    return sent_count, failed_count


def run_daily_reminders(today=None):
    today = today or timezone.localdate()
    sent = 0
    failed = 0
    connections = IntegrationConnection.objects.filter(
        provider__code='telegram_bot',
        is_active=True,
        company__is_active=True,
    ).select_related('company', 'provider')

    for connection in connections.iterator():
        connection_sent = 0
        connection_failed = 0
        try:
            client = get_bot_client(connection)
        except TelegramConfigurationError:
            log_bot_event(
                connection,
                'reminder_job_failed',
                'failed',
                {'reason': 'missing_credentials'},
            )
            logger.exception(
                'Telegram credentials missing for connection %s',
                connection.pk,
            )
            failed += 1
            continue

        links = TelegramCustomerLink.objects.filter(
            company_id=connection.company_id,
            connection=connection,
        ).select_related('customer', 'company', 'connection')
        for link in links.iterator():
            pos_debts = POSDebt.objects.filter(
                company_id=link.company_id,
                customer_id=link.customer_id,
            ).exclude(status='paid').select_related('sale')
            for debt in pos_debts.iterator():
                remaining = max(debt.total - debt.paid, Decimal('0'))
                if remaining > 0:
                    debt_sent, debt_failed = _send_reminder(
                        link,
                        'sales_debt',
                        debt,
                        remaining,
                        debt.sale.reference,
                        today,
                        client,
                    )
                    connection_sent += debt_sent
                    connection_failed += debt_failed

            for debt, remaining in _finance_debts_for_link(link) or []:
                debt_sent, debt_failed = _send_reminder(
                    link,
                    'finance_customerdebt',
                    debt,
                    remaining,
                    debt.item_description or debt.customer_name,
                    today,
                    client,
                )
                connection_sent += debt_sent
                connection_failed += debt_failed

        log_bot_event(
            connection,
            'reminder_job_completed',
            'partial' if connection_failed else 'success',
            {
                'sent_count': connection_sent,
                'failed_count': connection_failed,
            },
        )
        sent += connection_sent
        failed += connection_failed

    return {'sent': sent, 'failed': failed}
