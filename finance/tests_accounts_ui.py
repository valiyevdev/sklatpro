import html
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.translations import get_translation
from finance.models import AccountTransfer, FinancialAccount, FinancialTransaction
from users.models import Company

LANGS = ('uz', 'uz_cyr', 'ru', 'en')


class AccountsPageI18nTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.company = Company.objects.create(company_name='Accounts Co', slug='accounts-co')
        self.user = User.objects.create_user(
            email='accounts@test.co', password='pass12345', company=self.company
        )
        self.client.force_login(self.user)

    def _body(self, lang, url_name='finance:account_list'):
        session = self.client.session
        session['language'] = lang
        session.save()
        response = self.client.get(reverse(url_name))
        self.assertEqual(response.status_code, 200)
        return html.unescape(response.content.decode('utf-8'))

    def test_accounts_page_translated_and_balance_formatted(self):
        keys = (
            'fin_accounts',
            'fin_accounts_subtitle',
            'fin_total_accounts',
            'fin_total_balance',
            'fin_accounts_total_meta',
            'fin_accounts_balance_meta',
            'fin_create_account',
            'fin_new_transfer',
            'fin_no_accounts',
            'fin_accounts_empty_hint',
            'fin_account_modal_subtitle',
            'fin_account_name_placeholder',
            'fin_account_edit_subtitle',
            'fin_edit_account',
            'fin_update_account',
            'fin_account_delete_title',
            'fin_account_delete_subtitle',
            'fin_account_delete_suffix',
            'fin_account_delete_confirm',
            'fin_transfer_modal_subtitle',
            'fin_account_type_cash',
            'fin_account_type_bank',
            'fin_account_type_mobile',
            'fin_from_account',
            'fin_to_account',
            'fin_select_account',
            'fin_transfer_notes_placeholder',
            'fin_create_transfer',
            'cancel',
            'close',
            'delete',
            'notes',
            'amount',
            'date',
            'fin_name',
            'fin_code',
            'fin_type',
            'fin_currency',
            'fin_opening_balance',
            'fin_active',
            'saving',
            'fin_transfer_same_account',
        )
        leftovers = ('Jami hisoblar', 'Jami balans', 'Hisob yaratish', "Yangi o'tkazma", "Hisoblar yo'q")
        for lang in LANGS:
            with self.subTest(lang=lang):
                body = self._body(lang)
                for key in keys:
                    self.assertIn(
                        get_translation(key, lang), body,
                        f'{key} missing for {lang}',
                    )
                self.assertIn("0 so'm", body)
                self.assertNotIn('$', body)
                self.assertIn('font-variant-numeric: tabular-nums', body)
                self.assertIn('class="page-hero acc-page-header"', body)
                self.assertIn('id="accCreateBtn"', body)
                self.assertIn('id="accTransferBtn"', body)
                if lang != 'uz':
                    for leftover in leftovers:
                        self.assertNotIn(leftover, body, f'{leftover!r} leaked for {lang}')

    def test_account_type_labels_translated_in_rows(self):
        FinancialAccount.objects.create(
            company=self.company, name='Cash desk', account_type='cash', currency='UZS'
        )
        FinancialAccount.objects.create(
            company=self.company, name='Inactive account', code='ACC-BANK',
            account_type='bank',
            currency='UZS', is_active=False,
        )
        for lang in LANGS:
            with self.subTest(lang=lang):
                body = self._body(lang)
                self.assertIn(get_translation('fin_account_type_cash', lang), body)
                self.assertIn(get_translation('fin_account_type_bank', lang), body)
                for key in ('active', 'inactive', 'view', 'edit', 'delete'):
                    self.assertIn(get_translation(key, lang), body)
                self.assertIn('data-acc-edit', body)
                self.assertIn('data-acc-delete', body)

    def test_table_headers_translated(self):
        FinancialAccount.objects.create(
            company=self.company, name='Cash desk', account_type='cash', currency='UZS'
        )
        for lang in LANGS:
            with self.subTest(lang=lang):
                body = self._body(lang)
                for key in ('fin_name', 'fin_code', 'fin_type', 'fin_currency', 'fin_balance', 'status', 'actions'):
                    self.assertIn(
                        get_translation(key, lang), body,
                        f'{key} header missing for {lang}',
                    )
                self.assertIn(
                    'style="overflow-x: auto; -webkit-overflow-scrolling: touch; width: 100%; max-width: 100%;"',
                    body,
                )


class AccountsCrudTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.company = Company.objects.create(company_name='Accounts CRUD', slug='accounts-crud')
        self.user = User.objects.create_user(
            email='accounts-crud@test.co', password='pass12345', company=self.company
        )
        self.client.force_login(self.user)

    def test_create_account_generates_unique_codes(self):
        payload = {
            'name': 'Cash desk',
            'code': '',
            'account_type': 'cash',
            'currency': 'UZS',
            'opening_balance': '0',
            'is_active': '1',
        }
        self.client.post(reverse('finance:account_create'), payload)
        self.client.post(reverse('finance:account_create'), payload)
        codes = list(
            FinancialAccount.objects.filter(company=self.company).values_list('code', flat=True)
        )
        self.assertEqual(sorted(codes), ['ACC-001', 'ACC-002'])

    def test_edit_account_updates_fields(self):
        account = FinancialAccount.objects.create(
            company=self.company, name='Old', code='ACC-9', account_type='cash', currency='UZS'
        )
        self.client.post(reverse('finance:account_edit', args=[account.pk]), {
            'name': 'New name',
            'code': 'ACC-10',
            'account_type': 'bank',
            'currency': 'USD',
            'opening_balance': '1500',
            'is_active': '1',
        })
        account.refresh_from_db()
        self.assertEqual(account.name, 'New name')
        self.assertEqual(account.code, 'ACC-10')
        self.assertEqual(account.account_type, 'bank')
        self.assertEqual(account.currency, 'USD')
        self.assertEqual(account.opening_balance, Decimal('1500'))

    def test_delete_blocked_when_account_has_transactions(self):
        account = FinancialAccount.objects.create(
            company=self.company, name='Used', code='ACC-U', account_type='cash', currency='UZS'
        )
        FinancialTransaction.objects.create(
            company=self.company, txn_type='income', direction='income',
            amount=Decimal('1000'), account=account, created_by=self.user,
        )
        self.client.post(reverse('finance:account_delete', args=[account.pk]))
        self.assertTrue(FinancialAccount.objects.filter(pk=account.pk).exists())

    def test_delete_removes_unused_account(self):
        account = FinancialAccount.objects.create(
            company=self.company, name='Unused', code='ACC-E', account_type='cash', currency='UZS'
        )
        self.client.post(reverse('finance:account_delete', args=[account.pk]))
        self.assertFalse(FinancialAccount.objects.filter(pk=account.pk).exists())

    def test_transfer_creates_paired_transactions(self):
        source = FinancialAccount.objects.create(
            company=self.company, name='Source', code='ACC-S', account_type='cash', currency='UZS'
        )
        target = FinancialAccount.objects.create(
            company=self.company, name='Target', code='ACC-T', account_type='bank', currency='UZS'
        )
        self.client.post(reverse('finance:transfer_create'), {
            'from_account': source.pk,
            'to_account': target.pk,
            'amount': '250000',
            'date': timezone.now().date().strftime('%Y-%m-%d'),
            'notes': 'Move',
        })
        self.assertEqual(AccountTransfer.objects.filter(company=self.company).count(), 1)
        types = set(
            FinancialTransaction.objects.filter(company=self.company)
            .values_list('txn_type', flat=True)
        )
        self.assertEqual(types, {'transfer_out', 'transfer_in'})

    def test_transfer_rejects_same_account(self):
        account = FinancialAccount.objects.create(
            company=self.company, name='Only', code='ACC-O', account_type='cash', currency='UZS'
        )
        self.client.post(reverse('finance:transfer_create'), {
            'from_account': account.pk,
            'to_account': account.pk,
            'amount': '1000',
            'date': timezone.now().date().strftime('%Y-%m-%d'),
        })
        self.assertEqual(AccountTransfer.objects.count(), 0)
