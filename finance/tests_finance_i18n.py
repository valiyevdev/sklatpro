import html
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.translations import get_translation
from finance.models import FinancialTransaction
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
