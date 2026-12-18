from django.urls import path

from . import views

app_name = 'telegram_bot'

urlpatterns = [
    path('customers/invite/', views.customer_invite, name='customer_invite'),
    path('webhook/<uuid:connection_id>/', views.webhook, name='webhook'),
    path('cron/reminders/', views.reminder_cron, name='reminder_cron'),
]
