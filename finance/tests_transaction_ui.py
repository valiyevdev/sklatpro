import html
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.translations import get_translation
from finance.models import FinancialAccount, FinancialTransaction
from users.models import Company


class TransactionListUITests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.company = Company.objects.create(company_name='Txn Co', slug='txn-co')
        self.user = User.objects.create_user(
            email='txn@test.co', password='pass12345', company=self.company
        )
        self.account = FinancialAccount.objects.create(
            company=self.company, name='Kassa', code='KASSA', account_type='cash'
        )
        self.client.force_login(self.user)

    def _create_txn(self, **kwargs):
        data = {
            'company': self.company,
            'date': date(2026, 12, 13),
            'txn_type': 'expense',
            'direction': 'expense',
            'amount': Decimal('20000'),
            'payment_method': 'cash',
            'category': 'Ijara',
            'reference_number': 'REF-1',
            'description': 'Office rent',
            'created_by': self.user,
        }
        data.update(kwargs)
        return FinancialTransaction.objects.create(**data)

    def _body(self, lang):
        session = self.client.session
        session['language'] = lang
        session.save()
        response = self.client.get(reverse('finance:transaction_list'))
        self.assertEqual(response.status_code, 200)
        return html.unescape(response.content.decode('utf-8'))

    def test_page_strings_follow_selected_language(self):
        keys = (
            'fin_transactions',
            'fin_transactions_subtitle',
            'fin_new_transaction',
            'fin_create_transaction',
            'fin_transaction_modal_subtitle',
            'fin_transaction_edit_title',
            'fin_transaction_edit_subtitle',
            'fin_transaction_delete_title',
            'fin_transaction_delete_subtitle',
            'fin_transaction_delete_prefix',
            'fin_transaction_delete_suffix',
            'fin_transaction_empty_hint',
            'fin_transaction_amount_hint',
            'fin_transaction_date_placeholder',
            'fin_transaction_note_placeholder',
            'fin_date_from',
            'fin_date_to',
            'fin_all_types',
            'fin_all_directions',
            'cancel',
            'save',
            'delete',
            'close',
        )
        for lang in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(lang=lang):
                body = self._body(lang)
                for key in keys:
                    self.assertIn(
                        get_translation(key, lang), body,
                        f'{key} missing for {lang}',
                    )

    def test_type_and_method_labels_are_translated_in_table(self):
        self._create_txn(txn_type='expense', direction='expense', payment_method='cash')
        body_en = self._body('en')
        self.assertIn('>Expense</td>', body_en)
        self.assertIn('>Cash</td>', body_en)
        body_uz = self._body('uz')
        self.assertIn('>Xarajat</td>', body_uz)
        self.assertIn('>Naqd pul</td>', body_uz)

    def test_amount_uses_space_separator_and_currency(self):
        self._create_txn(amount=Decimal('1250000'), direction='income', txn_type='income')
        body = self._body('uz')
        self.assertIn("1 250 000 so'm", body)
        self.assertIn('txn-amount-cell is-income', body)

    def test_table_wrapper_has_mobile_scroll_style(self):
        body = self._body('uz')
        self.assertIn('overflow-x: auto', body)
        self.assertIn('-webkit-overflow-scrolling: touch', body)

    def test_modal_has_exact_backdrop_and_instant_styles(self):
        body = self._body('uz')
        self.assertIn('background-color: rgba(2, 6, 23, 0.72)', body)
        self.assertIn('backdrop-filter: blur(4px)', body)
        self.assertIn('z-index: 999', body)

    def test_actions_column_present(self):
        self._create_txn()
        body = self._body('uz')
        self.assertIn('txn-col-actions', body)
        self.assertIn(get_translation('actions', 'uz'), body)

    def test_create_parses_dd_mm_yyyy_and_spaced_amount(self):
        response = self.client.post(
            reverse('finance:transaction_create'),
            {
                'date': '13/12/2026',
                'txn_type': 'income',
                'direction': 'income',
                'amount': "1 250 000 so'm",
                'account': str(self.account.pk),
                'category': 'Savdo',
                'reference_number': 'INV-9',
                'payment_method': 'card',
                'description': 'Cash sale',
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        txn = FinancialTransaction.objects.get(company=self.company)
        self.assertEqual(txn.date, date(2026, 12, 13))
        self.assertEqual(txn.amount, Decimal('1250000'))
        self.assertEqual(txn.direction, 'income')
        self.assertEqual(txn.account, self.account)
        self.assertIn(get_translation('transaction_created', 'uz'), html.unescape(response.content.decode('utf-8')))

    def test_create_rejects_invalid_date_and_amount(self):
        count = FinancialTransaction.objects.count()
        bad_date = self.client.post(
            reverse('finance:transaction_create'),
            {'date': '31/02/2026', 'txn_type': 'income', 'direction': 'income', 'amount': '1000'},
            follow=True,
        )
        self.assertEqual(FinancialTransaction.objects.count(), count)
        self.assertIn(get_translation('invalid_date', 'uz'), html.unescape(bad_date.content.decode('utf-8')))

        bad_amount = self.client.post(
            reverse('finance:transaction_create'),
            {'date': '13/12/2026', 'txn_type': 'income', 'direction': 'income', 'amount': 'abc'},
            follow=True,
        )
        self.assertEqual(FinancialTransaction.objects.count(), count)
        self.assertIn(get_translation('invalid_amount', 'uz'), html.unescape(bad_amount.content.decode('utf-8')))

    def test_update_changes_fields(self):
        txn = self._create_txn()
        response = self.client.post(
            reverse('finance:transaction_update', args=[txn.pk]),
            {
                'date': '01/01/2026',
                'txn_type': 'purchase',
                'direction': 'expense',
                'amount': '75 500',
                'account': str(self.account.pk),
                'category': 'Ta\'minot',
                'reference_number': 'PO-2',
                'payment_method': 'transfer',
                'description': 'Restock',
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        txn.refresh_from_db()
        self.assertEqual(txn.date, date(2026, 1, 1))
        self.assertEqual(txn.txn_type, 'purchase')
        self.assertEqual(txn.amount, Decimal('75500'))
        self.assertEqual(txn.payment_method, 'transfer')
        self.assertIn(get_translation('transaction_updated', 'uz'), html.unescape(response.content.decode('utf-8')))

    def test_delete_removes_transaction(self):
        txn = self._create_txn()
        response = self.client.post(
            reverse('finance:transaction_delete', args=[txn.pk]), follow=True
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(FinancialTransaction.objects.filter(pk=txn.pk).exists())
        self.assertIn(get_translation('transaction_deleted', 'uz'), html.unescape(response.content.decode('utf-8')))

    def test_date_filter_accepts_dd_mm_yyyy(self):
        self._create_txn(date=date(2026, 1, 5), description='January')
        self._create_txn(date=date(2026, 2, 5), description='February')
        response = self.client.get(
            reverse('finance:transaction_list'), {'date_from': '01/02/2026'}
        )
        self.assertEqual(response.status_code, 200)
        rows = list(response.context['page_obj'])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].description, 'February')

    def test_pagination_preserves_active_filters(self):
        for day in range(1, 26):
            self._create_txn(date=date(2026, 3, day), description=f'Row {day}')
        response = self.client.get(
            reverse('finance:transaction_list'), {'date_from': '01/03/2026'}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['page_obj'].paginator.num_pages, 2)
        body = html.unescape(response.content.decode('utf-8'))
        self.assertIn('page=2', body)
        self.assertIn('date_from=', body)

    def test_cannot_update_or_delete_other_company_transaction(self):
        other = Company.objects.create(company_name='Other Co', slug='other-co')
        foreign = FinancialTransaction.objects.create(
            company=other, date=date(2026, 1, 1), txn_type='income', direction='income',
            amount=Decimal('1000'),
        )
        self.assertEqual(
            self.client.post(reverse('finance:transaction_update', args=[foreign.pk]), {}).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse('finance:transaction_delete', args=[foreign.pk])).status_code,
            404,
        )
        self.assertTrue(FinancialTransaction.objects.filter(pk=foreign.pk).exists())
