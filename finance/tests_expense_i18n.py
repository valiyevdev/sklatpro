import html
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.translations import get_translation
from finance.models import FinancialTransaction
from users.models import Company


class ExpenseListI18nTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.company = Company.objects.create(company_name='Expense Co', slug='expense-co')
        self.user = User.objects.create_user(
            email='expense@test.co', password='pass12345', company=self.company
        )
        self.client.force_login(self.user)

    def _body(self, lang):
        session = self.client.session
        session['language'] = lang
        session.save()
        response = self.client.get(reverse('finance:expense_list'))
        self.assertEqual(response.status_code, 200)
        return html.unescape(response.content.decode('utf-8'))

    def test_expense_page_strings_follow_selected_language(self):
        keys = (
            'fin_expense_page_subtitle',
            'fin_total_expenses',
            'fin_expense_current_month',
            'fin_expense_count',
            'fin_expense_average',
            'fin_expense_all_time',
            'fin_expense_this_month_meta',
            'fin_expense_entries_meta',
            'fin_expense_average_meta',
            'fin_create_expense',
            'fin_expense_modal_subtitle',
            'fin_expense_edit_title',
            'fin_expense_edit_subtitle',
            'fin_expense_delete_title',
            'fin_expense_delete_subtitle',
            'fin_expense_delete_prefix',
            'fin_expense_delete_suffix',
            'fin_expense_amount_hint',
            'fin_expense_date_placeholder',
            'fin_expense_note_placeholder',
            'fin_expense_empty_hint',
            'cancel',
            'save',
            'delete',
            'close',
        )
        for lang in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(lang=lang):
                body = self._body(lang)
                for key in keys:
                    self.assertTrue(
                        get_translation(key, lang) in body,
                        f'{key} missing for {lang}',
                    )
                self.assertNotIn('btn_save', body)
                self.assertNotIn('btn_cancel', body)

    def test_english_expense_page_has_no_uzbek_leftovers(self):
        body = self._body('en')
        for leftover in (
            'Xarajatlar va chiqimlarni hisobga olish',
            'Umumiy xarajatlar',
            "Xarajat qo'shish",
            'Haqiqatan ham',
            'Bekor qilish',
            'Saqlash',
            'Amallar',
            'Hozircha xarajatlar',
        ):
            self.assertNotIn(leftover, body)

    def test_payment_method_cell_uses_translated_label(self):
        FinancialTransaction.objects.create(
            company=self.company,
            txn_type='expense',
            direction='expense',
            amount=Decimal('1250000'),
            payment_method='cash',
            description='Test expense',
            created_by=self.user,
        )
        body_en = self._body('en')
        self.assertIn('<td class="text-secondary-500">Cash</td>', body_en)
        self.assertTrue(
            f'<th class="exp-col-actions">{get_translation("actions", "en")}</th>' in body_en,
            'actions header missing for en',
        )
        body_uz = self._body('uz')
        self.assertIn('<td class="text-secondary-500">Naqd pul</td>', body_uz)
        self.assertTrue(
            f'<th class="exp-col-actions">{get_translation("actions", "uz")}</th>' in body_uz,
            'actions header missing for uz',
        )

    def test_summary_grid_has_four_translated_cards(self):
        body = self._body('uz')
        self.assertEqual(body.count('class="stat-card exp-summary-card"'), 4)
        for key in (
            'fin_total_expenses',
            'fin_expense_current_month',
            'fin_expense_count',
            'fin_expense_average',
        ):
            self.assertTrue(
                f'<div class="stat-card-label">{get_translation(key, "uz")}</div>' in body,
                f'summary card label missing: {key}',
            )
        self.assertIn('grid-template-columns: repeat(4, minmax(0, 1fr))', body)
        self.assertIn('grid-template-columns: repeat(2, minmax(0, 1fr))', body)
        self.assertIn('font-variant-numeric: tabular-nums', body)
        self.assertIn('class="stat-card-value exp-summary-value exp-summary-count', body)

    def test_summary_metrics_use_expense_data(self):
        today = timezone.now().date()
        month_start = today.replace(day=1)
        common = {
            'company': self.company,
            'txn_type': 'expense',
            'direction': 'expense',
            'payment_method': 'cash',
            'created_by': self.user,
        }
        FinancialTransaction.objects.create(amount=Decimal('1000000'), date=today, **common)
        FinancialTransaction.objects.create(amount=Decimal('500000'), date=today, **common)
        FinancialTransaction.objects.create(
            amount=Decimal('300000'), date=month_start - timedelta(days=1), **common
        )

        response = self.client.get(reverse('finance:expense_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['expense_count'], 3)
        self.assertEqual(response.context['total_expenses'], Decimal('1800000'))
        self.assertEqual(response.context['current_month_expenses'], Decimal('1500000'))
        self.assertEqual(response.context['average_expense'], Decimal('600000'))
