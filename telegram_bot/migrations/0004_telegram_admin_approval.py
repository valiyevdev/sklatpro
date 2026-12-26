from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('sales', '0001_initial'),
        ('telegram_bot', '0003_neon_function_support'),
        ('users', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='telegramconversation',
            name='contact_phone',
            field=models.CharField(blank=True, default='', max_length=20),
        ),
        migrations.AlterField(
            model_name='telegramconversation',
            name='company',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                to='users.company',
            ),
        ),
        migrations.AlterField(
            model_name='telegramconversation',
            name='state',
            field=models.CharField(
                choices=[
                    ('awaiting_name', 'Awaiting name'),
                    ('awaiting_contact', 'Awaiting contact'),
                    ('awaiting_alt_phone', 'Awaiting alt phone'),
                ],
                default='awaiting_name',
                max_length=24,
            ),
        ),
        migrations.CreateModel(
            name='TelegramAdminInvite',
            fields=[
                (
                    'id',
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name='ID',
                    ),
                ),
                ('token_hash', models.CharField(max_length=64, unique=True)),
                ('expires_at', models.DateTimeField()),
                ('used_at', models.DateTimeField(blank=True, null=True)),
                (
                    'used_by_telegram_user_id',
                    models.CharField(blank=True, default='', max_length=64),
                ),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                (
                    'company',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='telegram_admin_invites',
                        to='users.company',
                    ),
                ),
            ],
            options={
                'indexes': [
                    models.Index(
                        fields=['company', 'is_active', 'expires_at'],
                        name='tg_admin_inv_comp_exp_idx',
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name='TelegramAdminLink',
            fields=[
                (
                    'id',
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name='ID',
                    ),
                ),
                ('admin_chat_id', models.CharField(max_length=64)),
                ('telegram_user_id', models.CharField(max_length=64)),
                ('is_group', models.BooleanField(default=False)),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                (
                    'company',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='telegram_admin_links',
                        to='users.company',
                    ),
                ),
            ],
            options={
                'indexes': [
                    models.Index(
                        fields=['company', 'is_active'],
                        name='tg_admin_link_comp_act_idx',
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name='telegramadminlink',
            constraint=models.UniqueConstraint(
                fields=('company', 'admin_chat_id', 'telegram_user_id'),
                name='tg_admin_link_uniq',
            ),
        ),
        migrations.CreateModel(
            name='TelegramLinkRequest',
            fields=[
                (
                    'id',
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name='ID',
                    ),
                ),
                ('telegram_user_id', models.CharField(max_length=64)),
                ('chat_id', models.CharField(max_length=64)),
                ('username', models.CharField(blank=True, default='', max_length=100)),
                ('contact_phone', models.CharField(blank=True, default='', max_length=20)),
                ('requested_phone', models.CharField(max_length=20)),
                (
                    'status',
                    models.CharField(
                        choices=[
                            ('pending', 'Pending'),
                            ('approved', 'Approved'),
                            ('rejected', 'Rejected'),
                            ('expired', 'Expired'),
                        ],
                        default='pending',
                        max_length=16,
                    ),
                ),
                ('expires_at', models.DateTimeField()),
                (
                    'reviewed_by_telegram_user_id',
                    models.CharField(blank=True, default='', max_length=64),
                ),
                ('reviewed_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                (
                    'company',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='telegram_link_requests',
                        to='users.company',
                    ),
                ),
                (
                    'customer',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='telegram_link_requests',
                        to='sales.customer',
                    ),
                ),
            ],
            options={
                'indexes': [
                    models.Index(
                        fields=['telegram_user_id', 'created_at'],
                        name='tg_link_req_user_time_idx',
                    ),
                    models.Index(
                        fields=['company', 'status', 'expires_at'],
                        name='tg_link_req_comp_stat_idx',
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name='telegramlinkrequest',
            constraint=models.UniqueConstraint(
                condition=models.Q(('status', 'pending')),
                fields=('company', 'customer', 'telegram_user_id'),
                name='tg_link_req_pending_uniq',
            ),
        ),
    ]
