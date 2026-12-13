import html
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.translations import get_translation
from finance.models import (
    AccountTransfer,
    ExpenseCategory,
    FinancialAccount,
    FinancialTransaction,
    IncomeCategory,
)
from users.models import Company


LANGUAGES = ('uz', 'uz_cyr', 'ru', 'en')


class FinanceDashboardQuickActionModalTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.company = Company.objects.create(
            company_name='Quick Action Tests',
            slug='quick-action-tests',
        )
        self.user = User.objects.create_user(
            email='quick-actions@test.co',
            password='pass12345',
            company=self.company,
        )
        self.client.force_login(self.user)
        self.source = FinancialAccount.objects.create(
            company=self.company,
            name='Main cash',
            code='QA-CASH',
            account_type='cash',
            currency='UZS',
            opening_balance=Decimal('10000'),
        )
        self.destination = FinancialAccount.objects.create(
            company=self.company,
            name='Bank',
            code='QA-BANK',
            account_type='bank',
            currency='UZS',
            opening_balance=Decimal('5000'),
        )
        self.expense_category = ExpenseCategory.objects.create(
            company=self.company,
            name='Supplies',
        )
        self.income_category = IncomeCategory.objects.create(
            company=self.company,
            name='Other income',
        )

    def _dashboard(self, language):
        session = self.client.session
        session['language'] = language
        session.save()
        response = self.client.get(reverse('finance:financial_dashboard'))
        self.assertEqual(response.status_code, 200)
        return html.unescape(response.content.decode('utf-8'))

    def test_dashboard_quick_action_modals_are_translated(self):
        keys = (
            'fin_create_transaction',
            'fin_new_expense',
            'fin_new_income',
            'fin_new_transfer',
            'fin_transaction_modal_subtitle',
            'fin_expense_modal_subtitle',
            'fin_income_form_subtitle',
            'fin_transfer_modal_subtitle',
            'date',
            'amount',
            'fin_type',
            'fin_direction',
            'fin_account',
            'fin_category',
            'fin_method',
            'fin_method_cash',
            'fin_method_card',
            'fin_method_transfer',
            'fin_method_terminal',
            'fin_method_online',
            'fin_method_other',
            'fin_type_sale',
            'fin_type_purchase',
            'fin_type_customer_payment',
            'fin_type_supplier_payment',
            'fin_type_customer_refund',
            'fin_type_supplier_refund',
            'fin_type_income',
            'fin_type_expense',
            'fin_type_transfer_in',
            'fin_type_transfer_out',
            'fin_type_adjustment',
            'fin_direction_income',
            'fin_direction_expense',
            'fin_reference',
            'fin_from_account',
            'fin_to_account',
            'fin_select_account',
            'fin_select_category',
            'fin_select_method',
            'fin_transaction_note_placeholder',
            'fin_expense_note_placeholder',
            'fin_transfer_notes_placeholder',
            'fin_transaction_date_placeholder',
            'fin_transaction_amount_hint',
            'fin_enter_category',
            'fin_enter_reference',
            'cancel',
            'save',
            'fin_create_expense',
            'fin_create_income',
            'fin_create_transfer',
            'saving',
        )
        for language in LANGUAGES:
            with self.subTest(language=language):
                body = self._dashboard(language)
                for key in keys:
                    self.assertIn(get_translation(key, language), body, key)
                self.assertEqual(body.count('placeholder="dd/mm/yyyy"'), 4)
                self.assertIn('id="finTransactionModal"', body)
                self.assertIn('id="finExpenseModal"', body)
                self.assertIn('id="finIncomeModal"', body)
                self.assertIn('id="finTransferModal"', body)
                self.assertIn('data-finance-modal-open="finTransactionModal"', body)
                self.assertNotIn(
                    'href="/finance/transactions/create/"',
                    body,
                )
                self.assertNotIn('Havolani kiriting', body)

    def test_quick_action_creations_return_to_dashboard_and_update_totals(self):
        dashboard_url = reverse('finance:financial_dashboard')
        create_cases = (
            (
                'finance:transaction_create',
                {
                    'date': '13/12/2026',
                    'amount': '1000',
                    'txn_type': 'income',
                    'direction': 'income',
                    'account': self.source.pk,
                    'payment_method': 'cash',
                    'next': dashboard_url,
                },
            ),
            (
                'finance:expense_create',
                {
                    'date': '13/12/2026',
                    'amount': '250',
                    'account': self.source.pk,
                    'category': self.expense_category.pk,
                    'payment_method': 'cash',
                    'description': 'Office supplies',
                    'next': dashboard_url,
                },
            ),
            (
                'finance:income_create',
                {
                    'date': '13/12/2026',
                    'amount': '500',
                    'account': self.source.pk,
                    'category': self.income_category.pk,
                    'payment_method': 'cash',
                    'description': 'Other income',
                    'next': dashboard_url,
                },
            ),
            (
                'finance:transfer_create',
                {
                    'from_account': self.source.pk,
                    'to_account': self.destination.pk,
                    'amount': '100',
                    'date': '13/12/2026',
                    'notes': 'Cash transfer',
                    'next': dashboard_url,
                },
            ),
        )
        for view_name, payload in create_cases:
            with self.subTest(view=view_name):
                response = self.client.post(reverse(view_name), payload)
                self.assertRedirects(response, dashboard_url, fetch_redirect_response=False)

        self.assertEqual(AccountTransfer.objects.filter(company=self.company).count(), 1)
        self.assertEqual(
            FinancialTransaction.objects.filter(company=self.company).count(),
            5,
        )

        response = self.client.get(dashboard_url)
        self.assertContains(response, "1 600 so'm")
        self.assertContains(response, "350 so'm")
        self.source.refresh_from_db()
        self.destination.refresh_from_db()
        self.assertEqual(self.source.current_balance, Decimal('11150'))
        self.assertEqual(self.destination.current_balance, Decimal('5100'))

    def test_dashboard_return_target_rejects_external_redirects(self):
        response = self.client.post(reverse('finance:transaction_create'), {
            'date': '13/12/2026',
            'amount': '1000',
            'txn_type': 'income',
            'direction': 'income',
            'next': 'https://outside.example/',
        })
        self.assertRedirects(
            response,
            reverse('finance:transaction_list'),
            fetch_redirect_response=False,
        )
