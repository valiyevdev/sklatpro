import html
import re
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.translations import get_translation
from finance.models import (
    CustomerDebt,
    FinancialAccount,
    FinancialTransaction,
    Payment,
    SupplierDebt,
)
from users.models import Company

LANGS = ('uz', 'uz_cyr', 'ru', 'en')


class FinanceModuleI18nTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.company = Company.objects.create(company_name='Finance i18n Co', slug='finance-i18n-co')
        self.user = User.objects.create_user(
            email='finance-i18n@test.co', password='pass12345', company=self.company
        )
        self.client.force_login(self.user)

    def _body(self, url_name, lang):
        session = self.client.session
        session['language'] = lang
        session.save()
        response = self.client.get(reverse(url_name))
        self.assertEqual(response.status_code, 200, f'{url_name} failed for {lang}')
        return html.unescape(response.content.decode('utf-8'))

    def _assert_keys(self, url_name, keys, leftovers=()):
        for lang in LANGS:
            with self.subTest(url=url_name, lang=lang):
                body = self._body(url_name, lang)
                for key in keys:
                    self.assertIn(
                        get_translation(key, lang), body,
                        f'{key} missing for {lang} on {url_name}',
                    )
                for leftover in leftovers:
                    if lang == 'uz':
                        continue
                    self.assertNotIn(leftover, body, f'{leftover!r} leaked on {url_name} for {lang}')

    def test_income_pages_translated(self):
        self._assert_keys(
            'finance:income_list',
            (
                'fin_income_page_subtitle',
                'fin_income_all_time',
                'fin_income_current_month',
                'fin_income_this_month_meta',
                'fin_income_count',
                'fin_income_entries_meta',
                'fin_income_modal_subtitle',
                'fin_income_delete_title',
                'fin_income_delete_subtitle',
                'fin_income_empty_hint',
            ),
            leftovers=("Qo'shimcha tushumlar", 'Kirimlar soni', 'Amallar'),
        )
        self._assert_keys(
            'finance:income_create',
            (
                'fin_income_form_subtitle',
                'fin_date_format_hint',
                'fin_transaction_note_placeholder',
                'fin_create_income',
                'cancel',
            ),
            leftovers=("Qo'shimcha tushum va",),
        )
        self._assert_keys(
            'finance:income_category_list',
            (
                'fin_income_categories_subtitle',
                'fin_income_category_add_btn',
                'fin_new_income_category',
                'fin_new_income_category_subtitle',
                'fin_income_category_name_placeholder',
                'fin_income_category_code_placeholder',
                'fin_income_category_delete_subtitle',
                'fin_income_category_empty_hint',
                'fin_delete_income_category',
                'description',
                'actions',
            ),
            leftovers=("Daromadlarni guruhlash", "Tur qo'shish", 'Amallar'),
        )

    def test_income_table_header_and_method_translated(self):
        FinancialTransaction.objects.create(
            company=self.company,
            txn_type='income',
            direction='income',
            amount=Decimal('500000'),
            payment_method='cash',
            description='Test income',
            created_by=self.user,
        )
        for lang in LANGS:
            with self.subTest(lang=lang):
                body = self._body('finance:income_list', lang)
                self.assertIn(
                    f'<th class="income-col-actions">{get_translation("actions", lang)}</th>',
                    body,
                )
                self.assertIn(get_translation('fin_method_cash', lang), body)

    def test_finance_dashboard_formatting_and_localization(self):
        customer_debt = CustomerDebt.objects.create(
            company=self.company,
            customer_name='Sample customer',
            debt_amount=Decimal('153059'),
            paid_amount=Decimal('0'),
            due_date=date(2026, 12, 31),
            payment_status='unpaid',
        )
        SupplierDebt.objects.create(
            company=self.company,
            supplier_name='Sample supplier',
            amount_owed=Decimal('4520000'),
            paid_amount=Decimal('0'),
            due_date=date(2026, 12, 31),
            payment_status='unpaid',
        )
        payment_date = timezone.now().replace(
            hour=12, minute=35, second=0, microsecond=0
        )
        Payment.objects.create(
            company=self.company,
            payment_type='customer',
            customer_debt=customer_debt,
            amount=Decimal('20000'),
            payment_date=payment_date,
        )
        FinancialAccount.objects.create(
            company=self.company,
            name='Main account',
            account_type='bank',
            opening_balance=Decimal('1500000'),
        )
        FinancialTransaction.objects.create(
            company=self.company,
            txn_type='income',
            direction='income',
            amount=Decimal('1500000'),
            date=date(2026, 12, 11),
            created_by=self.user,
        )
        FinancialTransaction.objects.create(
            company=self.company,
            txn_type='expense',
            direction='expense',
            amount=Decimal('6020000'),
            date=date(2026, 12, 8),
            created_by=self.user,
        )

        keys = (
            'finance_title',
            'finance_subtitle',
            'view_customer_debts',
            'view_supplier_debts',
            'today_payments_label',
            'overdue',
            'recent_customer_debts_title',
            'recent_supplier_debts_title',
            'recent_payments_title',
            'customer',
            'supplier',
            'debt_th',
            'paid_th',
            'status',
            'type_th',
            'debtor_th',
            'amount_th',
            'date',
            'note_th',
            'fin_total_income',
            'fin_total_expenses',
            'fin_net_profit',
            'fin_accounts',
            'all',
            'fin_recent_transactions',
            'fin_type',
            'fin_direction',
            'fin_direction_income',
            'fin_direction_expense',
            'fin_account',
            'description',
            'fin_quick_actions',
            'fin_new_transaction',
            'fin_new_expense',
            'fin_new_income',
            'fin_new_transfer',
            'fin_reports',
            'fin_budgets',
            'create_customer_debt_btn',
            'create_supplier_debt_btn',
        )
        expected_amounts = (
            "153 059 so'm",
            "4 520 000 so'm",
            "20 000 so'm",
            "1 500 000 so'm",
            "6 020 000 so'm",
            "-4 520 000 so'm",
        )
        for lang in LANGS:
            with self.subTest(lang=lang):
                body = self._body('finance:financial_dashboard', lang)
                for key in keys:
                    self.assertIn(get_translation(key, lang), body, key)
                self.assertIn(get_translation('partial', lang), body)
                self.assertIn(get_translation('unpaid', lang), body)
                self.assertIn(get_translation('fin_type_expense', lang), body)
                self.assertIn(get_translation('fin_account_type_bank', lang), body)
                for amount in expected_amounts:
                    self.assertIn(amount, body)

                money_cells = re.findall(
                    r'<(?:div|td)[^>]*class="[^"]*fin-dashboard-money[^"]*"[^>]*>(.*?)</(?:div|td)>',
                    body,
                    re.DOTALL,
                )
                self.assertTrue(money_cells)
                for cell in money_cells:
                    self.assertNotIn('$', cell)
                    self.assertNotIn('UZS', cell)
                    self.assertIn("so'm", cell)

                self.assertIn('11/12/2026', body)
                self.assertIn('08/12/2026', body)
                self.assertIn(
                    timezone.localtime(payment_date).strftime('%d/%m/%Y %H:%M'),
                    body,
                )
                self.assertIn('.fin-dashboard .table-pro th {\n        text-transform: none;', body)
                self.assertIn('.fin-dashboard-actions > .btn-pro-ghost', body)
                self.assertIn('class="page-hero fin-dashboard-header"', body)

    def test_budget_pages_translated(self):
        self._assert_keys(
            'finance:budget_list',
            ('fin_budget_list_subtitle',),
            leftovers=('Rejalashtirilgan byudjetlar',),
        )
        self._assert_keys(
            'finance:budget_create',
            (
                'fin_budget_form_subtitle',
                'fin_budget_back_list',
                'fin_budget_step1_title',
                'fin_budget_step1_sub',
                'fin_budget_no_expense_category',
                'fin_budget_step2_title',
                'fin_budget_step2_sub',
                'fin_budget_not_selected',
                'fin_budget_amount_hint',
                'fin_budget_step3_title',
                'fin_budget_step3_sub',
                'fin_budget_required_note',
                'safe_saved',
                'auto_format',
            ),
            leftovers=("Byudjet davri va rejalashtirilgan", "Xarajat kategoriyasi topilmadi", "Majburiy maydonlar"),
        )

    def test_reports_hub_translated(self):
        self._assert_keys(
            'finance:reports_hub',
            ('fin_reports_hub_subtitle',),
            leftovers=('Foyda-zarar, pul oqimi',),
        )

    def test_debt_lists_translated(self):
        self._assert_keys(
            'finance:customer_debt_list',
            (
                'fin_debt_count_suffix',
                'fin_debt_stats_aria',
                'fin_total_debt_meta',
                'fin_total_paid_meta',
                'fin_remaining_meta',
                'fin_debt_entries_meta',
                'fin_debt_filter_aria',
                'fin_customer_debts_aria',
            ),
            leftovers=('Jami qarz summasi', "To'langan summa", 'Qarz yozuvlari'),
        )
        self._assert_keys(
            'finance:supplier_debt_list',
            ('fin_debt_count_suffix',),
            leftovers=(' ta qarz',),
        )

    def test_supplier_debt_form_translated(self):
        self._assert_keys(
            'finance:supplier_debt_create',
            (
                'fin_supplier_form_subtitle',
                'fin_supplier_back',
                'fin_supplier_section_info',
                'fin_supplier_section_info_sub',
                'fin_supplier_name_label',
                'fin_supplier_phone',
                'fin_supplier_phone_hint',
                'fin_supplier_section_debt',
                'fin_supplier_section_debt_sub',
                'fin_supplier_debt_amount',
                'fin_supplier_amount_hint',
                'fin_supplier_item',
                'fin_supplier_item_hint',
                'fin_supplier_section_dates',
                'fin_supplier_section_dates_sub',
                'fin_supplier_debt_date',
                'fin_supplier_due_date',
                'fin_supplier_notes',
                'fin_supplier_notes_hint',
                'fin_supplier_required_note',
                'fin_open_calendar',
                'fin_date_format_hint',
                'safe_saved',
                'auto_format',
            ),
            leftovers=('Taminotchi qarzlariga qaytish', "Majburiy maydonlar", 'Kalendarni ochish'),
        )

    def test_report_date_placeholders_translated(self):
        self._assert_keys(
            'finance:profit_loss_report',
            ('fin_income_date_placeholder',),
        )
        self._assert_keys(
            'finance:cash_flow_report',
            ('fin_income_date_placeholder',),
        )
