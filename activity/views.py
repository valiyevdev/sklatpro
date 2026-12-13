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


def _format_amount(value):
    try:
        amount = Decimal(value.replace(',', '').replace(' ', '')).quantize(
            Decimal('1'),
            rounding=ROUND_HALF_UP,
        )
    except (InvalidOperation, ValueError):
        return value
    return f"{amount:,.0f}".replace(',', ' ') + " so'm"


def _format_activity_description(description):
    def replace_amount(match):
        return (
            f"{match.group('prefix')}{match.group('separator')}"
            f"{_format_amount(match.group('amount'))}"
        )

    formatted = ACTIVITY_AMOUNT_PATTERN.sub(replace_amount, description)
    transaction_match = FINANCIAL_TRANSACTION_AMOUNT_PATTERN.search(formatted)
    if transaction_match:
        formatted = FINANCIAL_TRANSACTION_AMOUNT_PATTERN.sub(
            lambda match: (
                f"{match.group('prefix')}{_format_amount(match.group('amount'))}"
            ),
            formatted,
        )
    return formatted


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
        activity.display_description = _format_activity_description(
            activity.description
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



