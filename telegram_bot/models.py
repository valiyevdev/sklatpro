from django.db import models
from django.db.models import Q


class TelegramConversation(models.Model):
    STATE_CHOICES = [
        ('awaiting_name', 'Awaiting name'),
        ('awaiting_contact', 'Awaiting contact'),
        ('awaiting_alt_phone', 'Awaiting alt phone'),
    ]

    company = models.ForeignKey(
        'users.Company',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    connection = models.ForeignKey(
        'integrations.IntegrationConnection',
        on_delete=models.CASCADE,
        related_name='telegram_conversations',
        null=True,
        blank=True,
    )
    telegram_user_id = models.CharField(max_length=64)
    chat_id = models.CharField(max_length=64)
    username = models.CharField(max_length=100, blank=True)
    full_name = models.CharField(max_length=200, blank=True)
    contact_phone = models.CharField(max_length=20, blank=True, default='')
    state = models.CharField(
        max_length=24, choices=STATE_CHOICES, default='awaiting_name'
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['company', 'telegram_user_id'],
                name='telegram_conversation_company_user_uniq',
            ),
            models.UniqueConstraint(
                fields=['telegram_user_id'],
                condition=Q(connection__isnull=True),
                name='tg_shared_conversation_user_uniq',
            ),
        ]


class TelegramCustomerLink(models.Model):
    company = models.ForeignKey(
        'users.Company',
        on_delete=models.CASCADE,
        related_name='telegram_customer_links',
    )
    connection = models.ForeignKey(
        'integrations.IntegrationConnection',
        on_delete=models.CASCADE,
        related_name='telegram_customer_links',
        null=True,
        blank=True,
    )
    customer = models.ForeignKey(
        'sales.Customer',
        on_delete=models.CASCADE,
        related_name='telegram_links',
    )
    telegram_user_id = models.CharField(max_length=64)
    chat_id = models.CharField(max_length=64)
    username = models.CharField(max_length=100, blank=True)
    phone_number = models.CharField(max_length=20)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['company', 'telegram_user_id'],
                name='telegram_link_company_user_uniq',
            ),
            models.UniqueConstraint(
                fields=['company', 'chat_id'],
                name='telegram_link_company_chat_uniq',
            ),
            models.UniqueConstraint(
                fields=['company', 'customer'],
                name='telegram_link_company_customer_uniq',
            ),
        ]
        indexes = [
            models.Index(fields=['company', 'phone_number']),
        ]

    def clean(self):
        if self.customer_id and self.company_id != self.customer.company_id:
            from django.core.exceptions import ValidationError

            raise ValidationError('Customer and Telegram link must belong to the same company.')
        if self.connection_id and self.company_id != self.connection.company_id:
            from django.core.exceptions import ValidationError

            raise ValidationError('Connection and Telegram link must belong to the same company.')


class TelegramReminderLog(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('sent', 'Sent'),
        ('failed', 'Failed'),
    ]

    company = models.ForeignKey(
        'users.Company',
        on_delete=models.CASCADE,
        related_name='telegram_reminder_logs',
    )
    link = models.ForeignKey(
        TelegramCustomerLink,
        on_delete=models.CASCADE,
        related_name='reminder_logs',
    )
    debt_source = models.CharField(max_length=32)
    debt_id = models.PositiveBigIntegerField()
    reminder_key = models.CharField(max_length=40)
    status = models.CharField(
        max_length=12, choices=STATUS_CHOICES, default='pending'
    )
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['company', 'debt_source', 'debt_id', 'reminder_key'],
                name='telegram_reminder_debt_key_uniq',
            ),
        ]
        indexes = [
            models.Index(fields=['company', 'status']),
        ]


class TelegramBotEventLog(models.Model):
    OUTCOME_CHOICES = [
        ('success', 'Success'),
        ('rejected', 'Rejected'),
        ('failed', 'Failed'),
        ('partial', 'Partial'),
    ]

    company = models.ForeignKey(
        'users.Company',
        on_delete=models.CASCADE,
        related_name='telegram_bot_event_logs',
    )
    connection = models.ForeignKey(
        'integrations.IntegrationConnection',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='telegram_bot_event_logs',
    )
    event_type = models.CharField(max_length=40)
    outcome = models.CharField(max_length=12, choices=OUTCOME_CHOICES)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(
                fields=['company', 'created_at'],
                name='tg_event_company_time_idx',
            ),
            models.Index(
                fields=['event_type', 'created_at'],
                name='tg_event_type_time_idx',
            ),
        ]


class TelegramCompanyInvite(models.Model):
    company = models.ForeignKey(
        'users.Company',
        on_delete=models.CASCADE,
        related_name='telegram_bot_invites',
    )
    code_hash = models.CharField(max_length=64, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['company'],
                condition=Q(is_active=True),
                name='tg_one_active_invite_per_company',
            ),
        ]
        indexes = [
            models.Index(
                fields=['company', 'is_active'],
                name='tg_invite_company_active_idx',
            ),
        ]


class TelegramAdminLink(models.Model):
    company = models.ForeignKey(
        'users.Company',
        on_delete=models.CASCADE,
        related_name='telegram_admin_links',
    )
    admin_chat_id = models.CharField(max_length=64)
    telegram_user_id = models.CharField(max_length=64)
    is_group = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['company', 'admin_chat_id', 'telegram_user_id'],
                name='tg_admin_link_uniq',
            ),
        ]
        indexes = [
            models.Index(
                fields=['company', 'is_active'],
                name='tg_admin_link_comp_act_idx',
            ),
        ]


class TelegramAdminInvite(models.Model):
    company = models.ForeignKey(
        'users.Company',
        on_delete=models.CASCADE,
        related_name='telegram_admin_invites',
    )
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    used_by_telegram_user_id = models.CharField(max_length=64, blank=True, default='')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(
                fields=['company', 'is_active', 'expires_at'],
                name='tg_admin_inv_comp_exp_idx',
            ),
        ]


class TelegramLinkRequest(models.Model):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('expired', 'Expired'),
    ]

    company = models.ForeignKey(
        'users.Company',
        on_delete=models.CASCADE,
        related_name='telegram_link_requests',
    )
    customer = models.ForeignKey(
        'sales.Customer',
        on_delete=models.CASCADE,
        related_name='telegram_link_requests',
    )
    telegram_user_id = models.CharField(max_length=64)
    chat_id = models.CharField(max_length=64)
    username = models.CharField(max_length=100, blank=True, default='')
    contact_phone = models.CharField(max_length=20, blank=True, default='')
    requested_phone = models.CharField(max_length=20)
    status = models.CharField(
        max_length=16, choices=STATUS_CHOICES, default='pending'
    )
    expires_at = models.DateTimeField()
    reviewed_by_telegram_user_id = models.CharField(max_length=64, blank=True, default='')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['company', 'customer', 'telegram_user_id'],
                condition=Q(status='pending'),
                name='tg_link_req_pending_uniq',
            ),
        ]
        indexes = [
            models.Index(
                fields=['telegram_user_id', 'created_at'],
                name='tg_link_req_user_time_idx',
            ),
            models.Index(
                fields=['company', 'status', 'expires_at'],
                name='tg_link_req_comp_stat_idx',
            ),
        ]
