from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST
from django.db.models import Sum, Count, F
from django.utils import timezone
from datetime import date
from .utils import get_date_range, get_company, fmt_number
from core.translations import t as _t
from . import services
from .models import SavedReport
from .forms import ReportFilterForm, SavedReportForm
from .export import export_csv


REPORT_TYPE_TRANSLATION_KEYS = {
    'sales_summary': 'saved_type_sales_summary',
    'sales_trend': 'saved_type_sales_trend',
    'sales_by_product': 'saved_type_sales_by_product',
    'sales_by_customer': 'saved_type_sales_by_customer',
    'sales_by_employee': 'saved_type_sales_by_employee',
    'purchase_summary': 'saved_type_purchase_summary',
    'purchase_by_supplier': 'saved_type_purchase_by_supplier',
    'inventory_summary': 'saved_type_inventory_summary',
    'stock_movement': 'saved_type_stock_movement',
    'stock_by_warehouse': 'saved_type_stock_by_warehouse',
    'finance_summary': 'saved_type_finance_summary',
    'cash_flow': 'cash_flow',
    'budget_vs_actual': 'saved_type_budget_vs_actual',
    'abc_analysis': 'saved_type_abc_analysis',
    'xyz_analysis': 'saved_type_xyz_analysis',
    'abc_xyz_matrix': 'saved_type_abc_xyz_matrix',
    'rfm_analysis': 'rfm',
    'customer_analytics': 'customer_analytics',
    'supplier_analytics': 'supplier_analytics',
    'product_profitability': 'saved_type_product_profitability',
    'order_analytics': 'order_analytics',
    'pos_analytics': 'pos_reports',
    'task_analytics': 'task_analytics',
    'warehouse_analytics': 'warehouse_analytics',
    'kpi_summary': 'kpi_dashboard',
}


def _saved_report_choices(language):
    report_types = [
        (value, _t(REPORT_TYPE_TRANSLATION_KEYS[value], language))
        for value, _label in SavedReport.REPORT_TYPES
    ]
    visibility = [
        (value, _t('visibility_' + value, language))
        for value, _label in SavedReport.VISIBILITY
    ]
    return report_types, visibility


def _ctx(request, **extra):
    company = get_company(request)
    start_date, end_date = get_date_range(request)
    ctx = {
        'company': company, 'start_date': start_date, 'end_date': end_date,
        'now': timezone.now(),
    }
    ctx.update(extra)
    return ctx


@login_required
@never_cache
def reports_index(request):
    company = get_company(request)
    start_date, end_date = get_date_range(request)
    kpis = services.kpi_summary(company, start_date, end_date)
    saved = SavedReport.objects.filter(company=company, owner=request.user)[:10]
    report_type_choices, visibility_choices = _saved_report_choices(
        getattr(request, 'LANGUAGE_CODE', 'uz')
    )
    return render(request, 'reports/reports_index.html', {
        'kpis': kpis, 'saved_reports': saved,
        'start_date': start_date, 'end_date': end_date,
        'company': company, 'now': timezone.now(),
        'saved_report_type_choices': report_type_choices,
        'saved_report_visibility_choices': visibility_choices,
    })


@login_required
@never_cache
def report_sales(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    summary = services.sales_summary(company, sd, ed)
    trend = services.sales_trend(company, sd, ed, 'month')
    top_prods = services.top_products(company, sd, ed, 10)
    by_customer = services.sales_by_field(company, sd, ed, 'sale__customer__name', 10)
    by_employee = services.sales_by_field(company, sd, ed, 'sale__created_by__email', 10)
    return render(request, 'reports/report_sales.html', {
        'start_date': sd, 'end_date': ed,
        'summary': summary, 'trend': trend,
        'top_products': top_prods, 'by_customer': by_customer, 'by_employee': by_employee,
    })


@login_required
@never_cache
def report_sales_by_product(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    top_prods = services.top_products(company, sd, ed, 20)
    by_cat = services.sales_by_field(company, sd, ed, 'product__category_fk__name', 10)
    return render(request, 'reports/report_sales_by_product.html', {
        'start_date': sd, 'end_date': ed,
        'top_products': top_prods, 'by_category': by_cat,
    })


@login_required
@never_cache
def report_sales_by_customer(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    by_cust = services.sales_by_field(company, sd, ed, 'sale__customer__name', 20)
    return render(request, 'reports/report_sales_by_customer.html', {
        'start_date': sd, 'end_date': ed, 'by_customer': by_cust,
    })


@login_required
@never_cache
def report_purchases(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    summary = services.purchase_summary(company, sd, ed)
    by_supplier = services.purchases_by_supplier(company, sd, ed, 10)
    trend = services.sales_trend(company, sd, ed, 'month')
    return render(request, 'reports/report_purchases.html', {
        'start_date': sd, 'end_date': ed,
        'summary': summary, 'by_supplier': by_supplier, 'trend': trend,
    })


@login_required
@never_cache
def report_inventory(request):
    company = get_company(request)
    start_date, end_date = get_date_range(request)
    summary = services.inventory_summary(company)
    by_warehouse = services.stock_by_warehouse(company)
    by_category = services.stock_by_category(company)
    low_stock = services.low_stock_products(company)

    def format_number(value):
        return fmt_number(value).replace(',', ' ')

    summary['total_stock_value'] = sum(
        (item.get('total_value') or 0 for item in by_category),
        0,
    )
    summary['total_stock_value_display'] = format_number(
        summary['total_stock_value'],
    )
    for key in ('total_products', 'low_stock_count', 'out_of_stock_count'):
        summary[key + '_display'] = format_number(summary.get(key, 0))

    for item in by_warehouse + by_category:
        for key in ('total_qty', 'total_value', 'product_count'):
            item[key + '_display'] = format_number(item.get(key, 0))

    for item in low_stock:
        for key in ('quantity', 'max_stock', 'price'):
            setattr(
                item,
                key + '_display',
                format_number(getattr(item, key, 0)),
            )

    return render(request, 'reports/report_inventory.html', {
        'start_date': start_date, 'end_date': end_date,
        'summary': summary, 'by_warehouse': by_warehouse,
        'by_category': by_category, 'low_stock': low_stock,
    })


@login_required
@never_cache
def report_stock_movement(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    movements = services.stock_movement_report(company, sd, ed, 200)
    return render(request, 'reports/report_stock_movement.html', {
        'start_date': sd, 'end_date': ed, 'movements': movements,
    })


@login_required
@never_cache
def report_profit(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    summary = services.sales_summary(company, sd, ed)
    purch = services.purchase_summary(company, sd, ed)
    net_sales = summary['net_sales']
    cogs = purch['net_purchases']
    gross_profit = net_sales - cogs
    margin_data = services.safe_pct(gross_profit, net_sales) if net_sales else 0
    trend = []
    sales_trend = services.sales_trend(company, sd, ed, 'month')
    for row in sales_trend:
        trend.append({'period': row['period'], 'revenue': row['total_sales'],
                       'cost': cogs, 'profit': row['total_sales'] - cogs})
    return render(request, 'reports/report_profit.html', {
        'start_date': sd, 'end_date': ed,
        'total_revenue': net_sales, 'total_cost': cogs,
        'net_profit': gross_profit, 'profit_margin': margin_data,
        'monthly_profit': trend,
        'export_url_name': 'reports:export_profit_csv',
    })


@login_required
@never_cache
def report_finance(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    summary = services.finance_summary(company, sd, ed)
    return render(request, 'reports/report_finance.html', {
        'start_date': sd, 'end_date': ed, 'summary': summary,
        'export_url_name': 'reports:export_finance_csv',
    })


@login_required
@never_cache
def report_cash_flow(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    period = request.GET.get('period', 'month')
    flow = services.cash_flow(company, sd, ed, period)
    total_in = sum(r['income'] for r in flow)
    total_out = sum(r['expense'] for r in flow)
    if request.GET.get('export') == 'csv':
        return export_csv(flow, 'cash_flow_report')
    return render(request, 'reports/report_cash_flow.html', {
        'start_date': sd, 'end_date': ed, 'period': period,
        'flow': flow, 'total_in': total_in, 'total_out': total_out, 'net': total_in - total_out,
    })


@login_required
@never_cache
def report_budget(request):
    company = get_company(request)
    year = int(request.GET.get('year', timezone.now().year))
    budgets = services.budget_vs_actual(company, year)
    for budget in budgets:
        planned = budget['planned'] or 0
        actual = budget['actual'] or 0
        budget['variance'] = actual - planned
        budget['variance_percent'] = (
            services.safe_pct(budget['variance'], planned) if planned else 0
        )
    start_date = date(year, 1, 1)
    end_date = date(year, 12, 31)
    if request.GET.get('export') == 'csv':
        return export_csv([
            {
                'year': year,
                'category': budget['category__name'],
                'month': budget['month'],
                'planned': budget['planned'] or 0,
                'actual': budget['actual'] or 0,
                'variance': budget['variance'],
                'variance_percent': budget['variance_percent'],
            }
            for budget in budgets
        ], 'budget_report')
    return render(request, 'reports/report_budget.html', {
        'year': year, 'budgets': budgets,
        'start_date': start_date, 'end_date': end_date,
    })


@login_required
@never_cache
def report_abc(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    metric = request.GET.get('metric', 'revenue')
    abc = services.abc_analysis(company, sd, ed, metric)
    a_count = sum(1 for x in abc if x['class'] == 'A')
    b_count = sum(1 for x in abc if x['class'] == 'B')
    c_count = sum(1 for x in abc if x['class'] == 'C')
    return render(request, 'reports/report_abc.html', {
        'start_date': sd, 'end_date': ed, 'metric': metric,
        'abc': abc, 'a_count': a_count, 'b_count': b_count, 'c_count': c_count,
    })


@login_required
@never_cache
def report_xyz(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    xyz = services.xyz_analysis(company, sd, ed)
    x_count = sum(1 for x in xyz if x['class'] == 'X')
    y_count = sum(1 for x in xyz if x['class'] == 'Y')
    z_count = sum(1 for x in xyz if x['class'] == 'Z')
    if request.GET.get('export') == 'csv':
        return export_csv(xyz, 'xyz_analysis')
    return render(request, 'reports/report_xyz.html', {
        'start_date': sd, 'end_date': ed,
        'xyz': xyz, 'x_count': x_count, 'y_count': y_count, 'z_count': z_count,
    })


@login_required
@never_cache
def report_abc_xyz(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    abc = services.abc_analysis(company, sd, ed, 'revenue', 50)
    xyz = services.xyz_analysis(company, sd, ed)
    matrix = services.abc_xyz_matrix(abc, xyz)
    all_combos = ['AX', 'AY', 'AZ', 'BX', 'BY', 'BZ', 'CX', 'CY', 'CZ']
    matrix_dict = {}
    for combo in all_combos:
        data = matrix.get(combo, {'count': 0, 'products': []})
        matrix_dict[combo] = data
    if request.GET.get('export') == 'csv':
        return export_csv([
            {
                'abc_class': combo[0],
                'xyz_class': combo[1],
                'count': matrix_dict[combo]['count'],
                'products': ', '.join(matrix_dict[combo]['products']),
            }
            for combo in all_combos
        ], 'abc_xyz_matrix')
    return render(request, 'reports/report_abc_xyz.html', {
        'start_date': sd, 'end_date': ed, 'matrix_dict': matrix_dict,
    })


@login_required
@never_cache
def report_rfm(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    rfm = services.rfm_analysis(company, sd, ed)
    return render(request, 'reports/report_rfm.html', {
        'start_date': sd, 'end_date': ed, 'rfm': rfm,
    })


@login_required
@never_cache
def report_customers(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    analytics = services.customer_analytics(company, sd, ed)
    context = {
        'start_date': sd, 'end_date': ed,
        'analytics': analytics,
        'total_customers': analytics.get('total_customers') or 0,
        'active_customers': analytics.get('active_customers') or 0,
        'new_customers': analytics.get('new_customers') or 0,
        'repeat_customers': analytics.get('repeat_customers') or 0,
        'repeat_rate': analytics.get('repeat_rate') if analytics.get('repeat_rate') is not None else 0,
        'top_customers': analytics.get('top_customers') or [],
        'export_url_name': 'reports:export_customers_csv',
    }
    return render(request, 'reports/report_customers.html', context)


@login_required
@never_cache
def report_suppliers(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    analytics = services.supplier_analytics(company, sd, ed)
    return render(request, 'reports/report_suppliers.html', {
        'start_date': sd, 'end_date': ed,
        'analytics': analytics,
        'total_suppliers': analytics.get('total_suppliers') or 0,
        'total_debt': analytics.get('total_debt') or 0,
        'supplier_data': analytics.get('supplier_data') or [],
        'export_url_name': 'reports:export_suppliers_csv',
    })


@login_required
@never_cache
def report_product_profitability(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    products = services.product_profitability(company, sd, ed, 20)
    total_revenue = sum((item['revenue'] for item in products), 0)
    total_cost = sum((item['cost'] for item in products), 0)
    total_profit = sum((item['profit'] for item in products), 0)
    if request.GET.get('export') == 'csv':
        return export_csv(products, 'product_profitability')
    return render(request, 'reports/report_product_profitability.html', {
        'start_date': sd, 'end_date': ed, 'products': products,
        'total_revenue': total_revenue, 'total_cost': total_cost,
        'total_profit': total_profit,
    })


@login_required
@never_cache
def report_orders(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    analytics = services.order_analytics(company, sd, ed)
    context = {
        'start_date': sd, 'end_date': ed,
        'analytics': analytics,
        'total_orders': analytics.get('total_orders') or 0,
        'confirmed': analytics.get('confirmed') or 0,
        'completed': analytics.get('completed') or 0,
        'cancelled': analytics.get('cancelled') or 0,
        'fulfillment_rate': analytics.get('fulfillment_rate') if analytics.get('fulfillment_rate') is not None else 0,
        'total_value': analytics.get('total_value') or 0,
        'export_url_name': 'reports:export_orders_csv',
    }
    return render(request, 'reports/report_orders.html', context)


@login_required
@never_cache
def report_pos(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    analytics = services.pos_analytics(company, sd, ed)
    context = {
        'start_date': sd, 'end_date': ed,
        'analytics': analytics,
        'total_transactions': analytics.get('total_transactions') or 0,
        'revenue': analytics.get('revenue') or 0,
        'avg_check': analytics.get('avg_check') or 0,
        'total_shifts': analytics.get('total_shifts') or 0,
        'payment_methods': analytics.get('payment_methods') or [],
        'export_url_name': 'reports:export_pos_csv',
    }
    return render(request, 'reports/report_pos.html', context)


@login_required
@never_cache
def report_tasks(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    analytics = services.task_analytics(company)
    context = {
        'start_date': sd, 'end_date': ed,
        'analytics': analytics,
        'total': analytics.get('total') or 0,
        'completed': analytics.get('completed') or 0,
        'overdue': analytics.get('overdue') or 0,
        'in_progress': analytics.get('in_progress') or 0,
        'completion_rate': analytics.get('completion_rate') if analytics.get('completion_rate') is not None else 0,
        'by_type': analytics.get('by_type') or [],
        'by_priority': analytics.get('by_priority') or [],
        'by_employee': analytics.get('by_employee') or [],
        'export_url_name': 'reports:export_tasks_csv',
    }
    return render(request, 'reports/report_tasks.html', context)


@login_required
@never_cache
def report_warehouses(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    analytics = services.warehouse_analytics(company)
    warehouses = analytics.get('warehouses') or []
    # ensure stable keys
    norm = []
    for w in warehouses:
        norm.append({
            'name': w.get('warehouse__name') or w.get('name') or '',
            'total_qty': w.get('total_qty') or 0,
            'total_reserved': w.get('total_reserved') or 0,
            'total_value': w.get('total_value') or 0,
            'product_count': w.get('product_count') or 0,
        })
    context = {
        'start_date': sd, 'end_date': ed,
        'analytics': analytics,
        'warehouses': norm,
        'low_stock_by_warehouse': analytics.get('low_stock_by_warehouse') or [],
        'export_url_name': 'reports:export_warehouses_csv',
    }
    return render(request, 'reports/report_warehouses.html', context)


@login_required
@never_cache
def report_kpi(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    kpis = services.kpi_summary(company, sd, ed)
    context = {
        'start_date': sd,
        'end_date': ed,
        'date_from': sd,
        'date_to': ed,
        'kpis': kpis,
        'preset': request.GET.get('preset', ''),
    }
    if isinstance(kpis, dict):
        if 'sales' in kpis and isinstance(kpis['sales'], dict):
            context.update(kpis['sales'])
        if 'purchases' in kpis and isinstance(kpis['purchases'], dict):
            context.update(kpis['purchases'])
            context['total_purchases'] = kpis['purchases'].get('gross_purchases', 0)
            context['purchase_count'] = kpis['purchases'].get('total_count', 0)
        if 'finance' in kpis and isinstance(kpis['finance'], dict):
            context.update(kpis['finance'])
        if 'inventory' in kpis and isinstance(kpis['inventory'], dict):
            context.update(kpis['inventory'])
            context['low_stock'] = kpis['inventory'].get('low_stock_count', 0)
            context['out_of_stock'] = kpis['inventory'].get('out_of_stock_count', 0)
        if 'new_customers' in kpis:
            context['new_customers'] = kpis['new_customers']
    return render(request, 'reports/report_kpi.html', context)


# === SAVED REPORTS ===

@login_required
@never_cache
def saved_report_list(request):
    company = get_company(request)
    language = getattr(request, 'LANGUAGE_CODE', 'uz')
    reports = list(SavedReport.objects.filter(company=company, owner=request.user))
    report_type_choices, visibility_choices = _saved_report_choices(language)
    report_type_labels = dict(report_type_choices)
    visibility_labels = dict(visibility_choices)
    for report in reports:
        report.report_type_display = report_type_labels.get(
            report.report_type,
            report.get_report_type_display(),
        )
        report.visibility_display = visibility_labels.get(
            report.visibility,
            report.get_visibility_display(),
        )
    return render(request, 'reports/saved_report_list.html', {
        'reports': reports,
        'report_type_choices': report_type_choices,
        'visibility_choices': visibility_choices,
    })


@login_required
@never_cache
def saved_report_create(request):
    company = get_company(request)
    language = getattr(request, 'LANGUAGE_CODE', 'uz')
    report_type_choices, visibility_choices = _saved_report_choices(language)
    if request.method == 'POST':
        form = SavedReportForm(request.POST)
        if form.is_valid():
            rpt = form.save(commit=False)
            rpt.company = company
            rpt.owner = request.user
            rpt.save()
            messages.success(request, _t('report_saved'))
            return redirect('reports:saved_report_list')
    else:
        form = SavedReportForm()
    return render(request, 'reports/saved_report_form.html', {
        'form': form,
        'report_type_choices': report_type_choices,
        'visibility_choices': visibility_choices,
    })


@login_required
@never_cache
def saved_report_run(request, pk):
    company = get_company(request)
    rpt = get_object_or_404(SavedReport, pk=pk, company=company)
    report_views = {
        'sales_summary': report_sales,
        'sales_trend': report_sales,
        'purchase_summary': report_purchases,
        'inventory_summary': report_inventory,
        'finance_summary': report_finance,
        'abc_analysis': report_abc,
        'xyz_analysis': report_xyz,
        'rfm_analysis': report_rfm,
        'customer_analytics': report_customers,
        'supplier_analytics': report_suppliers,
        'order_analytics': report_orders,
        'pos_analytics': report_pos,
        'task_analytics': report_tasks,
        'warehouse_analytics': report_warehouses,
        'kpi_summary': report_kpi,
        'cash_flow': report_cash_flow,
        'budget_vs_actual': report_budget,
        'product_profitability': report_product_profitability,
    }
    view_func = report_views.get(rpt.report_type)
    if view_func:
        for key, val in rpt.filters.items():
            request.GET = request.GET.copy()
            request.GET[key] = val
        return view_func(request)
    return redirect('reports:reports_index')


@login_required
@require_POST
def saved_report_delete(request, pk):
    company = get_company(request)
    rpt = get_object_or_404(SavedReport, pk=pk, company=company, owner=request.user)
    rpt.delete()
    messages.success(request, _t('report_deleted'))
    return redirect('reports:saved_report_list')


# === EXPORT VIEWS ===

@login_required
def export_sales_csv(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    from sales.models import Sale
    sales = Sale.objects.filter(company=company, date__gte=sd, date__lte=ed).values(
        'reference', 'date', 'customer__name', 'total', 'discount', 'tax', 'payment_status', 'status'
    )
    return export_csv(list(sales), 'sales_report')


@login_required
def export_purchases_csv(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    from purchases.models import Purchase
    purchases = Purchase.objects.filter(company=company, order_date__gte=sd, order_date__lte=ed).values(
        'reference', 'order_date', 'supplier__name', 'total', 'discount', 'tax', 'payment_status', 'status'
    )
    return export_csv(list(purchases), 'purchase_report')


@login_required
def export_inventory_csv(request):
    company = get_company(request)
    from products.models import Product
    products = Product.objects.filter(company=company).values(
        'name', 'sku', 'category_fk__name', 'quantity', 'price', 'purchase_price', 'min_stock', 'max_stock'
    )
    return export_csv(list(products), 'inventory_report')


@login_required
def export_profit_csv(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    summary = services.sales_summary(company, sd, ed)
    purch = services.purchase_summary(company, sd, ed)
    net_sales = summary['net_sales']
    cogs = purch['net_purchases']
    gross_profit = net_sales - cogs
    rows = [{
        'start_date': sd,
        'end_date': ed,
        'total_revenue': net_sales,
        'total_cost': cogs,
        'net_profit': gross_profit,
        'profit_margin': services.safe_pct(gross_profit, net_sales) if net_sales else 0,
    }]
    return export_csv(rows, 'profit_report')


@login_required
def export_finance_csv(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    summary = services.finance_summary(company, sd, ed)
    rows = [{
        'start_date': sd,
        'end_date': ed,
        'income': summary.get('income', 0),
        'expense': summary.get('expense', 0),
        'profit': summary.get('profit', 0),
        'margin': summary.get('margin', 0),
        'growth': summary.get('growth', 0),
        'total_balance': summary.get('total_balance', 0),
    }]
    return export_csv(rows, 'finance_report')


@login_required
def export_customers_csv(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    analytics = services.customer_analytics(company, sd, ed)
    rows = []
    for item in analytics.get('top_customers', []):
        rows.append({
            'start_date': sd,
            'end_date': ed,
            'customer': item.get('customer__name') or '',
            'revenue': item.get('revenue') or 0,
            'orders': item.get('orders') or 0,
            'avg_order': item.get('avg_order') or 0,
        })
    if not rows:
        rows = [{
            'start_date': sd,
            'end_date': ed,
            'total_customers': analytics.get('total_customers') or 0,
            'active_customers': analytics.get('active_customers') or 0,
            'new_customers': analytics.get('new_customers') or 0,
            'repeat_customers': analytics.get('repeat_customers') or 0,
            'repeat_rate': analytics.get('repeat_rate') or 0,
        }]
    return export_csv(rows, 'customers_report')

@login_required
def export_suppliers_csv(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    analytics = services.supplier_analytics(company, sd, ed)
    rows = []
    for item in analytics.get('supplier_data', []):
        rows.append({
            'start_date': sd, 'end_date': ed,
            'supplier': item.get('supplier__name') or '',
            'total_value': item.get('total_value') or 0,
            'count': item.get('count') or 0,
            'avg_value': item.get('avg_value') or 0,
        })
    if not rows:
        rows = [{'start_date': sd, 'end_date': ed, 'total_suppliers': analytics.get('total_suppliers') or 0, 'total_debt': analytics.get('total_debt') or 0}]
    return export_csv(rows, 'suppliers_report')

@login_required
def export_orders_csv(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    a = services.order_analytics(company, sd, ed)
    rows = [{
        'start_date': sd, 'end_date': ed,
        'total_orders': a.get('total_orders') or 0,
        'confirmed': a.get('confirmed') or 0,
        'completed': a.get('completed') or 0,
        'cancelled': a.get('cancelled') or 0,
        'fulfillment_rate': a.get('fulfillment_rate') or 0,
        'total_value': a.get('total_value') or 0,
    }]
    return export_csv(rows, 'orders_report')

@login_required
def export_pos_csv(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    a = services.pos_analytics(company, sd, ed)
    rows = []
    for pm in a.get('payment_methods', []):
        rows.append({'start_date': sd, 'end_date': ed, 'payment_method': pm.get('payment_method') or '', 'count': pm.get('count') or 0, 'total': pm.get('total') or 0})
    if not rows:
        rows = [{'start_date': sd, 'end_date': ed, 'total_transactions': a.get('total_transactions') or 0, 'revenue': a.get('revenue') or 0, 'avg_check': a.get('avg_check') or 0, 'total_shifts': a.get('total_shifts') or 0}]
    return export_csv(rows, 'pos_report')

@login_required
def export_tasks_csv(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    a = services.task_analytics(company)
    rows = [{
        'start_date': sd, 'end_date': ed,
        'total': a.get('total') or 0,
        'completed': a.get('completed') or 0,
        'overdue': a.get('overdue') or 0,
        'in_progress': a.get('in_progress') or 0,
        'completion_rate': a.get('completion_rate') or 0,
    }]
    return export_csv(rows, 'tasks_report')

@login_required
def export_warehouses_csv(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    a = services.warehouse_analytics(company)
    rows = []
    for w in a.get('warehouses', []):
        rows.append({
            'start_date': sd, 'end_date': ed,
            'warehouse': w.get('warehouse__name') or w.get('name') or '',
            'total_qty': w.get('total_qty') or 0,
            'total_reserved': w.get('total_reserved') or 0,
            'total_value': w.get('total_value') or 0,
            'product_count': w.get('product_count') or 0,
        })
    if not rows:
        rows = [{'start_date': sd, 'end_date': ed, 'warehouse': '', 'total_qty': 0, 'total_reserved': 0, 'total_value': 0, 'product_count': 0}]
    return export_csv(rows, 'warehouses_report')


@login_required
def export_stock_movement_csv(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    from inventory.models import StockMovement
    movements = StockMovement.objects.filter(
        company=company, created_at__date__gte=sd, created_at__date__lte=ed
    ).values(
        'created_at', 'product__name', 'warehouse__name', 'direction',
        'movement_type', 'quantity', 'before_quantity', 'after_quantity', 'user__email'
    )
    return export_csv(list(movements), 'stock_movements')


@login_required
def export_abc_csv(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    metric = request.GET.get('metric', 'revenue')
    abc = services.abc_analysis(company, sd, ed, metric)
    return export_csv(abc, 'abc_analysis')


@login_required
def export_rfm_csv(request):
    company = get_company(request)
    sd, ed = get_date_range(request)
    rfm = services.rfm_analysis(company, sd, ed)
    return export_csv(rfm.get('segments', []), 'rfm_analysis')
