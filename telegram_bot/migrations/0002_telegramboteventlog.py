from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('integrations', '0001_initial'),
        ('telegram_bot', '0001_initial'),
        ('users', '0006_sync_superuser_role'),
    ]

    operations = [
        migrations.CreateModel(
            name='TelegramBotEventLog',
            fields=[
                ('id', models.BigAutoField(
                    auto_created=True,
                    primary_key=True,
                    serialize=False,
                    verbose_name='ID',
                )),
                ('event_type', models.CharField(max_length=40)),
                ('outcome', models.CharField(
                    choices=[
                        ('success', 'Success'),
                        ('rejected', 'Rejected'),
                        ('failed', 'Failed'),
                        ('partial', 'Partial'),
                    ],
                    max_length=12,
                )),
                ('metadata', models.JSONField(blank=True, default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('company', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='telegram_bot_event_logs',
                    to='users.company',
                )),
                ('connection', models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='telegram_bot_event_logs',
                    to='integrations.integrationconnection',
                )),
            ],
            options={
                'indexes': [
                    models.Index(
                        fields=['company', 'created_at'],
                        name='tg_event_company_time_idx',
                    ),
                    models.Index(
                        fields=['event_type', 'created_at'],
                        name='tg_event_type_time_idx',
                    ),
                ],
            },
        ),
    ]
