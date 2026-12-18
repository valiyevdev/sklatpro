from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('telegram_bot', '0002_telegramboteventlog'),
    ]

    operations = [
        migrations.AlterField(
            model_name='telegramconversation',
            name='connection',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='telegram_conversations',
                to='integrations.integrationconnection',
            ),
        ),
        migrations.AlterField(
            model_name='telegramcustomerlink',
            name='connection',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='telegram_customer_links',
                to='integrations.integrationconnection',
            ),
        ),
        migrations.AddConstraint(
            model_name='telegramconversation',
            constraint=models.UniqueConstraint(
                condition=models.Q(('connection__isnull', True)),
                fields=('telegram_user_id',),
                name='tg_shared_conversation_user_uniq',
            ),
        ),
        migrations.CreateModel(
            name='TelegramCompanyInvite',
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
                ('code_hash', models.CharField(max_length=64, unique=True)),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                (
                    'company',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='telegram_bot_invites',
                        to='users.company',
                    ),
                ),
            ],
            options={
                'indexes': [
                    models.Index(
                        fields=['company', 'is_active'],
                        name='tg_invite_company_active_idx',
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name='telegramcompanyinvite',
            constraint=models.UniqueConstraint(
                condition=models.Q(('is_active', True)),
                fields=('company',),
                name='tg_one_active_invite_per_company',
            ),
        ),
    ]
