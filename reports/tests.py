from decimal import Decimal
from html import unescape
from types import SimpleNamespace
from unittest.mock import patch

from django.template.loader import render_to_string
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.translations import get_translation
from reports.models import SavedReport
from reports.views import REPORT_TYPE_TRANSLATION_KEYS
from users.models import Company, User


class ReportsIndexPageTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            company_name='Reports Page Test',
            slug='reports-page-test',
            email='reports-page-test@example.com',
        )
        self.user = User.objects.create_user(
            email='reports-admin@example.com',
            password='Secure-Reports-Password-58!',
            company=self.company,
            role='COMPANY_ADMIN',
        )
        self.client.force_login(self.user)

    def set_language(self, language):
        session = self.client.session
        session['language'] = language
        session.save()

    @staticmethod
    def kpi_data():
        return {
            'sales': {'gross_sales': Decimal('1250000')},
            'purchases': {'gross_purchases': Decimal('20000')},
            'finance': {'profit': Decimal('-1500')},
            'inventory': {'total_products': 12000},
        }

    @patch('reports.views.services.kpi_summary')
    def test_dashboard_metadata_cards_and_currency_format(self, kpi_summary):
        kpi_summary.return_value = self.kpi_data()
        response = self.client.get(reverse('reports:reports_index'))
        html = unescape(response.content.decode())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['company'], self.company)
        self.assertIsNotNone(response.context['now'])
        self.assertRegex(html, r'\d{2}/\d{2}/\d{4} \d{2}:\d{2}')
        self.assertIn('Reports Page Test', html)
        self.assertIn("1 250 000 so'm", html)
        self.assertIn("20 000 so'm", html)
        self.assertIn("-1 500 so'm", html)
        self.assertIn('12 000', html)
        self.assertEqual(html.count('class="stat-card report-kpi-card"'), 4)
        self.assertEqual(html.count('class="card-pro reports-category-card"'), 11)
        self.assertEqual(html.count('class="card-pro reports-analytics-card"'), 8)

    @patch('reports.views.services.kpi_summary')
    def test_report_page_copy_and_saved_report_modal_are_localized(self, kpi_summary):
        kpi_summary.return_value = self.kpi_data()
        translated_keys = (
            'reports', 'reports_subtitle', 'report_categories', 'advanced_analytics',
            'saved_reports', 'save_report',
            'total_sales', 'total_purchases', 'net_profit', 'products',
            'period', 'today', 'yesterday', 'this_week', 'last_week',
            'this_month', 'last_month', 'this_quarter', 'last_quarter',
            'this_year', 'last_year', 'custom', 'start_date_label',
            'end_date_label', 'filter', 'clear',
            'sales_reports', 'sales_report_desc', 'purchase_reports',
            'purchase_report_desc', 'inventory_reports', 'inventory_report_desc',
            'profitability', 'profit_report_desc', 'finance_reports', 'finance_summary',
            'customer_analytics', 'customer_insights', 'supplier_analytics',
            'supplier_insights', 'order_analytics', 'fulfillment_insights',
            'pos_reports', 'retail_insights', 'task_analytics',
            'work_management_insights', 'warehouse_analytics', 'warehouse_insights',
            'kpi_dashboard', 'abc_analysis_desc',
            'xyz_analysis_desc', 'matrix_analysis_desc', 'rfm_analysis_desc',
            'profit_short', 'product_profitability_desc', 'cash_flow',
            'cash_flow_desc', 'budget', 'budget_analysis_desc', 'movements',
            'stock_movement_desc', 'last_updated', 'company',
            'save_report_modal_title', 'save_report_modal_subtitle',
            'report_name_label', 'report_name_placeholder', 'report_period_label',
            'visibility_private',
            'visibility_team', 'visibility_company', 'report_type', 'visibility',
            'select_type', 'select_visibility', 'close', 'cancel', 'save',
        )

        for language in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(language=language):
                self.set_language(language)
                response = self.client.get(reverse('reports:reports_index'))
                html = unescape(response.content.decode())
                self.assertEqual(response.status_code, 200)
                for key in translated_keys:
                    self.assertIn(get_translation(key, language), html, key)
                self.assertIn(
                    f'<a href="?" class="btn-pro btn-pro-secondary">'
                    f'{get_translation("clear", language)}</a>',
                    html,
                )
                self.assertIn(
                    f'<button type="button" class="btn-pro btn-pro-secondary" '
                    f'id="cancel-save-report">{get_translation("cancel", language)}</button>',
                    html,
                )
                self.assertNotIn('advanced_analytics</', html)
                report_choices = response.context['saved_report_type_choices']
                self.assertEqual(len(report_choices), len(SavedReport.REPORT_TYPES))
                for value, label in report_choices:
                    self.assertEqual(
                        label,
                        get_translation(REPORT_TYPE_TRANSLATION_KEYS[value], language),
                    )
                    self.assertNotIn('saved_type_', label)
                self.assertIn(( 'sales_summary', get_translation('saved_type_sales_summary', language)), report_choices)
                self.assertIn(( 'sales_trend', get_translation('saved_type_sales_trend', language)), report_choices)
                self.assertIn(( 'sales_by_customer', get_translation('saved_type_sales_by_customer', language)), report_choices)
                self.assertIn(( 'purchase_summary', get_translation('saved_type_purchase_summary', language)), report_choices)
                self.assertIn(( 'inventory_summary', get_translation('saved_type_inventory_summary', language)), report_choices)
                self.assertIn(( 'stock_movement', get_translation('saved_type_stock_movement', language)), report_choices)
                self.assertIn(( 'finance_summary', get_translation('saved_type_finance_summary', language)), report_choices)
                visibility_choices = response.context['saved_report_visibility_choices']
                self.assertEqual(len(visibility_choices), len(SavedReport.VISIBILITY))
                for value, label in visibility_choices:
                    self.assertEqual(
                        label,
                        get_translation('visibility_' + value, language),
                    )

    def test_saved_report_modal_posts_selected_filters_to_existing_endpoint(self):
        response = self.client.post(reverse('reports:saved_report_create'), {
            'name': 'Monthly sales',
            'report_type': 'sales_summary',
            'filters': '{"preset":"this_month","start_date":"2026-12-01"}',
            'visibility': 'private',
        })

        self.assertRedirects(response, reverse('reports:saved_report_list'))
        saved = SavedReport.objects.get(owner=self.user, company=self.company)
        self.assertEqual(saved.name, 'Monthly sales')
        self.assertEqual(saved.filters, {
            'preset': 'this_month',
            'start_date': '2026-12-01',
        })

    @patch('reports.views.get_company', return_value=None)
    @patch('reports.views.services.kpi_summary')
    def test_company_footer_has_a_localized_fallback(self, kpi_summary, _get_company):
        kpi_summary.return_value = self.kpi_data()
        self.set_language('en')

        response = self.client.get(reverse('reports:reports_index'))
        html = unescape(response.content.decode())

        self.assertEqual(response.status_code, 200)
        self.assertIn('Company not specified', html)
        self.assertNotIn('Company: -', html)


class InventoryReportPageTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            company_name='Inventory Report Page Test',
            slug='inventory-report-page-test',
            email='inventory-report-page-test@example.com',
        )
        self.user = User.objects.create_user(
            email='inventory-report-admin@example.com',
            password='Secure-Inventory-Report-Password-58!',
            company=self.company,
            role='COMPANY_ADMIN',
        )
        self.client.force_login(self.user)

    def set_language(self, language):
        session = self.client.session
        session['language'] = language
        session.save()

    @patch('reports.views.services.low_stock_products')
    @patch('reports.views.services.stock_by_category')
    @patch('reports.views.services.stock_by_warehouse')
    @patch('reports.views.services.inventory_summary')
    def test_inventory_report_range_value_format_and_localization(
        self,
        inventory_summary,
        stock_by_warehouse,
        stock_by_category,
        low_stock_products,
    ):
        inventory_summary.return_value = {
            'total_stock_value': Decimal('0'),
            'total_products': 1,
            'low_stock_count': 1,
            'out_of_stock_count': 0,
            'in_stock_count': 1,
        }
        stock_by_warehouse.return_value = [{
            'warehouse__name': 'Main warehouse',
            'total_qty': 1,
            'total_value': Decimal('400000'),
            'product_count': 1,
        }]
        stock_by_category.return_value = [{
            'category_fk__name': 'General',
            'total_qty': 1,
            'total_value': Decimal('400000'),
            'product_count': 1,
        }]
        low_stock_products.return_value = [SimpleNamespace(
            name='Low item',
            sku='SKU-001',
            quantity=3,
            max_stock=10,
            price=Decimal('250000'),
        )]
        translated_keys = (
            'inventory_report',
            'total_stock_value',
            'total_products',
            'low_stock',
            'out_of_stock',
            'stock_by_warehouse',
            'warehouse',
            'stock_by_category',
            'category',
            'units',
            'value',
            'products',
            'low_stock_products',
            'product_name',
            'sku',
            'quantity',
            'max_stock',
            'price',
            'back',
            'export',
            'period',
            'today',
            'yesterday',
            'this_week',
            'last_week',
            'this_month',
            'last_month',
            'this_quarter',
            'last_quarter',
            'this_year',
            'last_year',
            'custom',
            'start_date_label',
            'end_date_label',
            'filter',
            'clear',
        )

        for language in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(language=language):
                self.set_language(language)
                response = self.client.get(
                    reverse('reports:report_inventory'),
                    {
                        'preset': 'custom',
                        'start_date': '2026-11-16',
                        'end_date': '2026-12-16',
                    },
                )
                html = unescape(response.content.decode())

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.context['summary']['total_stock_value'],
                    Decimal('400000'),
                )
                self.assertEqual(
                    response.context['summary']['total_stock_value_display'],
                    '400 000',
                )
                self.assertIn('16/11/2026 — 16/12/2026', html)
                self.assertIn('400 000', html)
                self.assertIn('250 000', html)
                for key in translated_keys:
                    self.assertIn(get_translation(key, language), html, key)
                self.assertIn('inventory-report-table-scroll', html)
                self.assertIn('rgba(255, 255, 255, 0.04)', html)
                self.assertIn('overflow-x: auto', html)


class SavedReportListPageTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            company_name='Saved Reports Page Test',
            slug='saved-reports-page-test',
            email='saved-reports-page-test@example.com',
        )
        self.user = User.objects.create_user(
            email='saved-reports-admin@example.com',
            password='Secure-Saved-Reports-Password-58!',
            company=self.company,
            role='COMPANY_ADMIN',
        )
        self.client.force_login(self.user)

    def set_language(self, language):
        session = self.client.session
        session['language'] = language
        session.save()

    def test_empty_state_and_create_modal_are_localized(self):
        translated_keys = (
            'saved_reports',
            'create_report',
            'no_saved_reports',
            'saved_reports_empty_description',
            'saved_report_modal_subtitle',
            'report_name_label',
            'report_name_placeholder',
            'report_type',
            'visibility',
            'select_type',
            'select_visibility',
            'save',
            'cancel',
            'close',
            'saved_report_delete_title',
            'saved_report_delete_message',
        )

        for language in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(language=language):
                self.set_language(language)
                response = self.client.get(reverse('reports:saved_report_list'))
                html = unescape(response.content.decode())

                self.assertEqual(response.status_code, 200)
                for key in translated_keys:
                    self.assertIn(get_translation(key, language), html, key)
                self.assertContains(response, 'id="create-saved-report-modal"')
                self.assertContains(response, 'background-color: var(--modal-backdrop)')
                self.assertContains(response, 'backdrop-filter: blur(4px)')
                self.assertContains(response, 'z-index: 999')
                self.assertContains(response, 'animation: none')
                self.assertContains(response, 'id="delete-saved-report-modal"')
                self.assertContains(response, 'z-index: 1000')
                self.assertContains(response, 'box-shadow: 0 12px 32px -4px')
                self.assertContains(response, 'rgba(15, 23, 42, 0.65)')
                self.assertEqual(
                    len(response.context['report_type_choices']),
                    len(SavedReport.REPORT_TYPES),
                )
                for value, label in response.context['report_type_choices']:
                    self.assertEqual(
                        label,
                        get_translation(REPORT_TYPE_TRANSLATION_KEYS[value], language),
                    )
                for value, label in response.context['visibility_choices']:
                    self.assertEqual(
                        label,
                        get_translation('visibility_' + value, language),
                    )

    def test_saved_rows_use_localized_values_dates_and_icon_actions(self):
        report = SavedReport.objects.create(
            company=self.company,
            owner=self.user,
            name='Monthly sales',
            report_type='sales_summary',
            visibility='private',
        )

        for language in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(language=language):
                self.set_language(language)
                response = self.client.get(reverse('reports:saved_report_list'))
                html = unescape(response.content.decode())

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'Monthly sales')
                self.assertContains(
                    response,
                    get_translation(REPORT_TYPE_TRANSLATION_KEYS['sales_summary'], language),
                )
                self.assertContains(
                    response,
                    get_translation('visibility_private', language),
                )
                self.assertContains(
                    response,
                    timezone.localtime(report.created_at).strftime('%d/%m/%Y'),
                )
                self.assertContains(response, '.saved-reports-table th')
                self.assertContains(response, 'text-transform: none')
                self.assertContains(
                    response,
                    'style="overflow-x: auto; -webkit-overflow-scrolling: touch; '
                    'width: 100%; max-width: 100%;"',
                )
                self.assertContains(response, 'bi-play-fill')
                self.assertContains(response, 'bi-trash3')
                self.assertContains(response, 'class="card-pro min-w-0 saved-reports-card"')
                self.assertContains(response, 'class="js-delete-saved-report-form"')
                self.assertNotContains(response, 'onclick="return confirm(')
                self.assertIn(
                    f'aria-label="{get_translation("run", language)}: Monthly sales"',
                    html,
                )
                self.assertIn(
                    f'aria-label="{get_translation("delete", language)}: Monthly sales"',
                    html,
                )

    def test_create_modal_posts_to_saved_report_endpoint(self):
        response = self.client.get(reverse('reports:saved_report_list'))
        self.assertContains(
            response,
            f'action="{reverse("reports:saved_report_create")}"',
        )
        self.assertContains(response, 'name="filters" value="{}"')

        response = self.client.post(reverse('reports:saved_report_create'), {
            'name': 'Weekly purchases',
            'report_type': 'purchase_summary',
            'filters': '{}',
            'visibility': 'team',
        })

        self.assertRedirects(response, reverse('reports:saved_report_list'))
        self.assertTrue(
            SavedReport.objects.filter(
                company=self.company,
                owner=self.user,
                name='Weekly purchases',
                report_type='purchase_summary',
                visibility='team',
                filters={},
            ).exists()
        )

    def test_delete_confirmation_modal_preserves_post_delete_flow(self):
        report = SavedReport.objects.create(
            company=self.company,
            owner=self.user,
            name='Delete me',
            report_type='sales_summary',
            visibility='private',
        )
        response = self.client.get(reverse('reports:saved_report_list'))
        self.assertContains(response, 'id="delete-saved-report-modal"')
        self.assertContains(response, 'id="confirm-delete-saved-report"')
        self.assertContains(response, 'id="cancel-delete-saved-report"')

        response = self.client.post(
            reverse('reports:saved_report_delete', args=[report.pk]),
        )

        self.assertRedirects(response, reverse('reports:saved_report_list'))
        self.assertFalse(SavedReport.objects.filter(pk=report.pk).exists())


class ReportBackNavigationTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            company_name='Report Back Test',
            slug='report-back-test',
            email='report-back-test@example.com',
        )
        self.user = User.objects.create_user(
            email='report-back-admin@example.com',
            password='Secure-Report-Back-Password-58!',
            company=self.company,
            role='COMPANY_ADMIN',
        )
        self.client.force_login(self.user)

    def test_saved_report_run_link_carries_saved_list_origin(self):
        report = SavedReport.objects.create(
            company=self.company,
            owner=self.user,
            name='Sales from saved list',
            report_type='sales_summary',
            visibility='private',
        )
        response = self.client.get(reverse('reports:saved_report_list'))
        run_url = reverse('reports:saved_report_run', args=[report.pk])

        self.assertContains(
            response,
            f'href="{run_url}?next=/reports/saved/"',
        )

    def test_saved_report_run_uses_next_for_report_back_button(self):
        report = SavedReport.objects.create(
            company=self.company,
            owner=self.user,
            name='Sales from saved list',
            report_type='sales_summary',
            visibility='private',
        )
        response = self.client.get(
            reverse('reports:saved_report_run', args=[report.pk]),
            {'next': reverse('reports:saved_report_list')},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['back_url'], '/reports/saved/')
        self.assertContains(response, 'href="/reports/saved/" class="back-btn"')

    def test_report_back_button_prefers_safe_next(self):
        response = self.client.get(
            reverse('reports:report_sales'),
            {'next': reverse('reports:saved_report_list')},
        )

        self.assertEqual(response.context['back_url'], '/reports/saved/')
        self.assertContains(response, 'href="/reports/saved/" class="back-btn"')

    def test_report_back_button_falls_back_to_same_origin_referer(self):
        response = self.client.get(
            reverse('reports:report_sales'),
            HTTP_REFERER='http://testserver/reports/saved/',
        )

        self.assertEqual(response.context['back_url'], '/reports/saved/')

    def test_report_back_button_rejects_unsafe_origins(self):
        unsafe_cases = (
            ({'next': '//evil.example/'}, 'http://evil.example/reports/saved/'),
            ({'next': '/\\evil.example/'}, 'http://testserver/reports/sales/'),
            ({}, 'https://evil.example/reports/saved/'),
            ({}, 'http://testserver/reports/sales/?period=month'),
        )
        for query, referer in unsafe_cases:
            with self.subTest(query=query, referer=referer):
                response = self.client.get(
                    reverse('reports:report_sales'),
                    query,
                    HTTP_REFERER=referer,
                )
                self.assertEqual(response.context['back_url'], '/reports/')


class ReportEmptyStateTests(TestCase):
    def test_empty_state_has_orbit_and_animated_icon(self):
        html = render_to_string('reports/_empty_state.html', {'current_language': 'uz'})
        for token in (
            'report-empty-visual',
            'report-empty-orbit',
            'report-empty-halo',
            'report-empty-core',
            'bi bi-inbox',
        ):
            self.assertIn(token, html)

        styles = render_to_string('reports/_empty_state_styles.html')
        for token in (
            'sklatOrbitSpin',
            'sklatHaloPulse',
            'sklatIconFloat',
            'prefers-reduced-motion: reduce',
        ):
            self.assertIn(token, styles)

    def test_empty_state_default_hints_are_localized(self):
        expected = {
            'uz': "Tanlangan davr bo'yicha ma'lumot topilmadi",
            'uz_cyr': 'Танланган давр бўйича маълумот топилмади',
            'ru': 'За выбранный период данные не найдены',
            'en': 'No data found for the selected period',
        }
        for language, hint in expected.items():
            with self.subTest(language=language):
                html = render_to_string(
                    'reports/_empty_state.html',
                    {'current_language': language},
                )
                self.assertIn(hint, html)
