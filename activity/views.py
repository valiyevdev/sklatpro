import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.shortcuts import render, redirect

from django.contrib.auth.decorators import login_required

from django.contrib import messages

from django.core.paginator import Paginator

from django.views.decorators.cache import never_cache

from core.translations import get_translation

from .models import Activity


ACTIVITY_TRANSLATION_KEYS = {
    'stock_in': 'activity_stock_in_label',
    'stock_out': 'activity_stock_out_label',
    'customer_debt_created': 'activity_debt_created',
    'customer_debt_updated': 'activity_customer_debt_updated',
    'customer_debt_paid': 'activity_debt_paid',
    'supplier_debt_created': 'activity_supplier_debt_created',
    'supplier_debt_updated': 'activity_supplier_debt_updated',
    'supplier_debt_paid': 'activity_supplier_debt_paid',
    'shipment_status_changed': 'activity_shipment_status_changed',
    'delivery_status_changed': 'activity_delivery_status_changed',
    'shipment_assigned': 'activity_shipment_assigned',
}

ACTIVITY_AMOUNT_PATTERN = re.compile(
    r'(?P<prefix>'
    r'qarz miqdori|miqdor|nasiya to\'lovi|amount|total|difference|'
    r'income of|transfer of|opened with|'
    r'xarajat (?:yaratildi|yangilandi|o\'chirildi)|'
    r'expense (?:created|updated|deleted)'
    r')(?P<separator>\s*:\s*|\s+)'
    r'(?P<currency>\$)?'
    r'(?P<amount>(?:\d{1,3}(?:[ ,]\d{3})+|\d+(?:,\d{3})*)(?:\.\d+)?)'
    r'(?P<suffix>\s*(?:so\'m|UZS))?',
    re.IGNORECASE,
)
FINANCIAL_TRANSACTION_AMOUNT_PATTERN = re.compile(
    r'(?P<prefix>Financial transaction (?:created|updated|deleted):\s*[^0-9]*?)'
    r'(?P<amount>\d[\d,]*(?:\.\d+)?)\s*$',
    re.IGNORECASE,
)
ACCOUNT_DESCRIPTION_PATTERN = re.compile(
    r'^Financial account\s+["“](?P<name>.+?)["”]\s+'
    r'(?P<action>created|updated|deleted)\.?$',
    re.IGNORECASE,
)
BUDGET_DESCRIPTION_PATTERN = re.compile(
    r'^Budget\s+["“](?P<name>.+?)["”]\s+created\.?$',
    re.IGNORECASE,
)
TRANSFER_DESCRIPTION_PATTERN = re.compile(
    r'^Transfer of (?P<amount>[\d, .]+) from ["“](?P<from>.+?)["”] '
    r'to ["“](?P<to>.+?)["”]\.?$',
    re.IGNORECASE,
)


def _format_amount(value):
    try:
        amount = Decimal(value.replace(',', '').replace(' ', '')).quantize(
            Decimal('1'),
            rounding=ROUND_HALF_UP,
        )
    except (InvalidOperation, ValueError):
        return value
    return f"{amount:,.0f}".replace(',', ' ') + " so'm"


def _extract_activity_amount(description):
    match = ACTIVITY_AMOUNT_PATTERN.search(description)
    if match:
        return match.group('amount')
    match = FINANCIAL_TRANSACTION_AMOUNT_PATTERN.search(description)
    return match.group('amount') if match else None


def _activity_semantics(activity_type):
    if activity_type.endswith('_deleted'):
        return 'danger', 'trash3'
    if activity_type == 'stock_out':
        return 'warning', 'box-arrow-up'
    if activity_type.endswith('_updated') or activity_type.endswith('_changed'):
        return 'warning', 'pencil-square'
    if activity_type.endswith('_uncompleted'):
        return 'warning', 'arrow-counterclockwise'
    if activity_type.endswith('_paid'):
        return 'success', 'cash-coin'
    if activity_type.endswith('_completed'):
        return 'success', 'check-circle'
    if activity_type == 'stock_in':
        return 'success', 'box-arrow-in-down'
    if activity_type.endswith('_created') or activity_type.endswith('_added'):
        return 'success', 'plus-circle'
    if 'assigned' in activity_type or activity_type in {'user_login', 'user_logout'}:
        return 'info', 'person-check'
    return 'neutral', 'activity'


def _localize_activity_description(activity, lang, localized_type):
    description = (activity.description or '').strip()

    account_match = ACCOUNT_DESCRIPTION_PATTERN.match(description)
    if account_match and activity.activity_type.startswith('account_'):
        action = activity.activity_type[len('account_'):]
        message = get_translation(f'activity_message_account_{action}', lang)
        if message != f'activity_message_account_{action}':
            return message.format(name=account_match.group('name'))

    budget_match = BUDGET_DESCRIPTION_PATTERN.match(description)
    if budget_match and activity.activity_type == 'budget_created':
        return get_translation('activity_message_budget_created', lang).format(
            name=budget_match.group('name'),
        )

    transfer_match = TRANSFER_DESCRIPTION_PATTERN.match(description)
    if transfer_match and activity.activity_type == 'transfer_created':
        return get_translation('activity_message_transfer', lang).format(
            amount=_format_amount(transfer_match.group('amount')),
            from_account=transfer_match.group('from'),
            to_account=transfer_match.group('to'),
        )

    amount = _extract_activity_amount(description)
    if amount:
        return get_translation('activity_message_amount', lang).format(
            label=localized_type,
            amount=_format_amount(amount),
        )
    return localized_type


@login_required

@never_cache

def activity_timeline(request):

    # Get company

    company = request.user.company

    lang = request.session.get('language', 'uz')

    if not company and not request.user.is_superuser:

        messages.error(request, get_translation('no_company_assigned', lang))

        return redirect('login')

    

    # Filter by company

    if company:

        activities = Activity.objects.filter(company=company).select_related('user')

    else:

        # Superuser sees all

        activities = Activity.objects.select_related('user').all()

    

    # Filter by user role

    if not request.user.is_superuser and not request.user.is_company_admin():

        # Staff and viewers see only their own activities

        if request.user.is_staff_user() or request.user.is_viewer():

            activities = activities.filter(user=request.user)

        # Managers see all activities in their company (already filtered above)

    

    # Filter by activity type

    activity_type = request.GET.get('type', '')

    if activity_type:

        activities = activities.filter(activity_type=activity_type)

    

    paginator = Paginator(activities, 12)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    def page_url(page):
        query = request.GET.copy()
        query['page'] = page
        return f'?{query.urlencode()}'

    page_links = [
        {
            'number': number,
            'url': page_url(number),
            'is_current': number == page_obj.number,
        }
        for number in range(
            max(1, page_obj.number - 2),
            min(paginator.num_pages, page_obj.number + 2) + 1,
        )
    ]
    for activity in page_obj.object_list:
        actor = activity.user
        activity.actor_display_name = (
            (actor.get_full_name() or getattr(actor, 'username', None))
            if actor is not None else None
        ) or get_translation('system_actor', lang)
        translation_key = ACTIVITY_TRANSLATION_KEYS.get(
            activity.activity_type,
            f'activity_{activity.activity_type}',
        )
        activity.localized_type = get_translation(translation_key, lang)
        if activity.localized_type == translation_key:
            activity.localized_type = get_translation('activity_other', lang)
        activity.display_description = _localize_activity_description(
            activity,
            lang,
            activity.localized_type,
        )
        activity.semantic_tone, activity.semantic_icon = _activity_semantics(
            activity.activity_type,
        )

    context = {
        'page_obj': page_obj,
        'activity_type': activity_type,
        'company': company,
        'page_links': page_links,
        'previous_page_url': (
            page_url(page_obj.previous_page_number()) if page_obj.has_previous() else ''
        ),
        'next_page_url': (
            page_url(page_obj.next_page_number()) if page_obj.has_next() else ''
        ),
    }

    return render(request, 'activity/activity_timeline.html', context)



