from decimal import Decimal, ROUND_HALF_UP

from django.contrib.auth import get_user_model
from django.utils import timezone

from core.translations import get_translation
from finance.models import AccountTransfer, FinancialTransaction, Payment
from products.models import Product
from .models import Notification


def _create_for_company(company, notification_type, title, message, related_type, related_id):
    User = get_user_model()
    recipients = User.objects.filter(
        company=company,
        is_active=True,
        is_deleted=False,
    )
    if notification_type == 'low_stock':
        notified_users = Notification.objects.filter(
            company=company,
            type=notification_type,
            related_object_type=related_type,
            related_object_id=related_id,
            created_at__date=timezone.localdate(),
        ).values_list('user_id', flat=True)
        recipients = recipients.exclude(pk__in=notified_users)

    Notification.objects.bulk_create([
        Notification(
            company=company,
            user=user,
            title=title,
            message=message,
            type=notification_type,
            related_object_type=related_type,
            related_object_id=related_id,
        )
        for user in recipients
    ])


def notify_low_stock(product, company):
    _create_for_company(
        company=company,
        notification_type='low_stock',
        title='Low stock alert',
        message='Product stock has fallen to or below its minimum level.',
        related_type='product',
        related_id=product.pk,
    )


def notify_payment_received(payment_id):
    payment = Payment.objects.select_related(
        'customer_debt',
        'supplier_debt',
    ).filter(pk=payment_id).first()
    if payment is None or payment.company_id is None:
        return

    _create_for_company(
        company=payment.company,
        notification_type='payment_received',
        title='Payment received',
        message='A debt payment was recorded.',
        related_type='payment',
        related_id=payment.pk,
    )


def notify_financial_transaction(transaction_id):
    financial_transaction = FinancialTransaction.objects.filter(
        pk=transaction_id,
        status='completed',
        txn_type__in=('income', 'expense'),
    ).first()
    if financial_transaction is None:
        return

    is_income = financial_transaction.txn_type == 'income'
    _create_for_company(
        company=financial_transaction.company,
        notification_type='income_received' if is_income else 'expense_created',
        title='Income recorded' if is_income else 'Expense recorded',
        message='A completed finance transaction was recorded.',
        related_type='financial_transaction',
        related_id=financial_transaction.pk,
    )


def notify_transfer_completed(transfer_id):
    transfer = AccountTransfer.objects.filter(
        pk=transfer_id,
        status='completed',
    ).first()
    if transfer is None:
        return

    _create_for_company(
        company=transfer.company,
        notification_type='transfer_completed',
        title='Account transfer completed',
        message='An account transfer was completed.',
        related_type='account_transfer',
        related_id=transfer.pk,
    )


def localize_notifications(notifications, language):
    notifications = list(notifications)
    if not notifications:
        return notifications

    product_ids = {
        notification.related_object_id
        for notification in notifications
        if notification.type == 'low_stock'
        and notification.related_object_type == 'product'
        and notification.related_object_id
    }
    payment_ids = {
        notification.related_object_id
        for notification in notifications
        if notification.type == 'payment_received'
        and notification.related_object_type == 'payment'
        and notification.related_object_id
    }
    transaction_ids = {
        notification.related_object_id
        for notification in notifications
        if notification.type in {'income_received', 'expense_created'}
        and notification.related_object_type == 'financial_transaction'
        and notification.related_object_id
    }
    transfer_ids = {
        notification.related_object_id
        for notification in notifications
        if notification.type == 'transfer_completed'
        and notification.related_object_type == 'account_transfer'
        and notification.related_object_id
    }
    company_ids = {notification.company_id for notification in notifications}
    products = Product.objects.filter(
        company_id__in=company_ids,
    ).in_bulk(product_ids)
    payments = Payment.objects.select_related(
        'customer_debt',
        'supplier_debt',
    ).filter(company_id__in=company_ids).in_bulk(payment_ids)
    financial_transactions = FinancialTransaction.objects.filter(
        company_id__in=company_ids,
    ).in_bulk(transaction_ids)
    transfers = AccountTransfer.objects.select_related(
        'from_account',
        'to_account',
    ).filter(company_id__in=company_ids).in_bulk(transfer_ids)

    for notification in notifications:
        notification.localized_type = get_translation(
            f'notification_type_{notification.type}', language
        )
        notification.localized_title = notification.title
        notification.localized_message = notification.message

        if notification.type == 'low_stock':
            product = products.get(notification.related_object_id)
            if product is not None:
                notification.localized_title = get_translation(
                    'notification_event_low_stock_title', language
                )
                notification.localized_message = get_translation(
                    'notification_event_low_stock_message', language
                ).format(product=product.name, quantity=product.quantity)
        elif notification.type == 'payment_received':
            payment = payments.get(notification.related_object_id)
            if payment is not None:
                is_supplier = payment.payment_type == 'supplier'
                debt = payment.supplier_debt if is_supplier else payment.customer_debt
                person = (
                    (debt.supplier_name if is_supplier else debt.customer_name)
                    if debt else ''
                )
                amount = payment.amount.quantize(Decimal('1'), rounding=ROUND_HALF_UP)
                amount_text = f"{amount:,.0f}".replace(',', ' ') + " so'm"
                title_key = (
                    'notification_event_supplier_payment_title'
                    if is_supplier else 'notification_event_customer_payment_title'
                )
                message_key = (
                    'notification_event_supplier_payment_message'
                    if is_supplier else 'notification_event_customer_payment_message'
                )
                notification.localized_title = get_translation(title_key, language)
                notification.localized_message = get_translation(
                    message_key, language
                ).format(person=person, amount=amount_text)
        elif notification.type in {'income_received', 'expense_created'}:
            financial_transaction = financial_transactions.get(
                notification.related_object_id
            )
            if financial_transaction is not None:
                is_income = notification.type == 'income_received'
                amount_text = _format_amount(
                    financial_transaction.amount,
                    financial_transaction.currency,
                )
                notification.localized_title = get_translation(
                    'notification_event_income_title' if is_income
                    else 'notification_event_expense_title',
                    language,
                )
                notification.localized_message = get_translation(
                    'notification_event_income_message' if is_income
                    else 'notification_event_expense_message',
                    language,
                ).format(
                    category=financial_transaction.category or '',
                    amount=amount_text,
                )
        elif notification.type == 'transfer_completed':
            transfer = transfers.get(notification.related_object_id)
            if transfer is not None:
                notification.localized_title = get_translation(
                    'notification_event_transfer_title', language
                )
                notification.localized_message = get_translation(
                    'notification_event_transfer_message', language
                ).format(
                    source=transfer.from_account.name,
                    destination=transfer.to_account.name,
                    amount=_format_amount(transfer.amount, transfer.currency),
                )

    return notifications


def _format_amount(amount, currency):
    rounded = amount.quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    formatted = f'{rounded:,.0f}'.replace(',', ' ')
    return f"{formatted} so'm" if currency == 'UZS' else f'{formatted} {currency}'
