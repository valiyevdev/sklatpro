from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from finance.models import AccountTransfer, FinancialTransaction, Payment
from .services import (
    notify_financial_transaction,
    notify_payment_received,
    notify_transfer_completed,
)


@receiver(post_save, sender=Payment)
def payment_created_notification(sender, instance, created, **kwargs):
    if created:
        payment_id = instance.pk
        transaction.on_commit(
            lambda: notify_payment_received(payment_id)
        )


@receiver(post_save, sender=FinancialTransaction)
def finance_transaction_created_notification(sender, instance, created, **kwargs):
    if created and instance.txn_type in {'income', 'expense'}:
        transaction_id = instance.pk
        transaction.on_commit(
            lambda: notify_financial_transaction(transaction_id)
        )


@receiver(post_save, sender=AccountTransfer)
def transfer_created_notification(sender, instance, created, **kwargs):
    if created and instance.status == 'completed':
        transfer_id = instance.pk
        transaction.on_commit(
            lambda: notify_transfer_completed(transfer_id)
        )
