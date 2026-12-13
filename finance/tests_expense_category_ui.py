import html

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.translations import get_translation
from finance.models import ExpenseCategory
from users.models import Company


class ExpenseCategoryUITests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.company = Company.objects.create(company_name='Expense Cat Co', slug='expense-cat-co')
        self.user = User.objects.create_user(
            email='expensecat@test.co', password='pass12345', company=self.company
        )
        self.client.force_login(self.user)
        self.url = reverse('finance:expense_category_list')

    def _body(self, lang='uz'):
        session = self.client.session
        session['language'] = lang
        session.save()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return html.unescape(response.content.decode('utf-8'))

    def test_empty_state_has_no_actions_column(self):
        body = self._body('uz')
        self.assertIn(get_translation('fin_no_expense_categories', 'uz'), body)
        self.assertIn(get_translation('fin_expense_category_empty_hint', 'uz'), body)
        self.assertNotIn('<th class="excat-col-actions">', body)
        self.assertIn('<td colspan="3" class="excat-empty-cell">', body)
        self.assertIn(
            'style="overflow-x: auto; -webkit-overflow-scrolling: touch; '
            'width: 100%; max-width: 100%;"',
            body,
        )

    def test_create_category_via_modal_form(self):
        response = self.client.post(self.url, {
            'name': 'Ijara',
            'code': 'IJARA',
            'description': 'Ofis ijarasi',
        })
        self.assertRedirects(response, self.url)
        self.assertTrue(
            ExpenseCategory.objects.filter(company=self.company, name='Ijara').exists()
        )

    def test_update_and_delete_category(self):
        category = ExpenseCategory.objects.create(
            company=self.company, name='Eski nom', code='OLD', description='Eski'
        )

        response = self.client.post(
            reverse('finance:expense_category_update', args=[category.pk]),
            {'name': 'Yangi nom', 'code': 'NEW', 'description': ''},
        )
        self.assertRedirects(response, self.url)
        category.refresh_from_db()
        self.assertEqual(category.name, 'Yangi nom')
        self.assertEqual(category.code, 'NEW')
        self.assertEqual(category.description, '')

        response = self.client.post(
            reverse('finance:expense_category_delete', args=[category.pk])
        )
        self.assertRedirects(response, self.url)
        self.assertFalse(ExpenseCategory.objects.filter(pk=category.pk).exists())

    def test_actions_column_and_dash_for_empty_fields(self):
        ExpenseCategory.objects.create(company=self.company, name='Kommunal', code='')
        body = self._body('uz')
        self.assertIn('<th class="excat-col-actions">Amallar</th>', body)
        self.assertIn('data-category-edit', body)
        self.assertIn('data-category-delete', body)
        self.assertIn('>Kommunal</td>', body)
        self.assertIn('<td class="text-secondary-500">-</td>', body)

    def test_header_back_button_and_subtitle(self):
        body = self._body('uz')
        self.assertIn('class="excat-header-left"', body)
        self.assertIn(reverse('finance:expense_list'), body)
        self.assertIn('excat-back-btn', body)
        self.assertIn(get_translation('fin_expense_categories_subtitle', 'uz'), body)
        self.assertIn(get_translation('fin_add_category', 'uz'), body)
        self.assertIn('.excat-add-btn { width: 100%;', body)

    def test_language_switch_translates_page_and_modals(self):
        ExpenseCategory.objects.create(
            company=self.company, name='Soliq', code='TAX', description='Davlat solig\'i'
        )
        keys = (
            'fin_expense_categories',
            'fin_expense_categories_subtitle',
            'fin_add_category',
            'fin_name',
            'fin_code',
            'description',
            'actions',
            'fin_new_expense_category',
            'fin_new_expense_category_subtitle',
            'fin_edit_expense_category',
            'fin_edit_expense_category_subtitle',
            'fin_delete_expense_category',
            'fin_expense_category_delete_subtitle',
            'fin_category_delete_prefix',
            'fin_category_delete_suffix',
            'fin_expense_category_name_placeholder',
            'fin_category_code_placeholder',
            'fin_expense_note_placeholder',
            'cancel',
            'save',
            'delete',
            'close',
            'edit',
            'back',
        )
        for lang in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(lang=lang):
                body = self._body(lang)
                for key in keys:
                    value = get_translation(key, lang)
                    self.assertTrue(value in body, f'{key} missing for {lang}')
