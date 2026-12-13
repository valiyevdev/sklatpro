import re
from html import unescape
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase
from django.urls import reverse

from core.translations import get_translation
from users.models import Company, User
from .models import Activity


class ActivityTimelineTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            company_name='Activity Test',
            slug='activity-test',
            email='activity-test@example.com',
        )
        self.user = User.objects.create_user(
            email='activity-admin@example.com',
            password='test-password',
            company=self.company,
            role='COMPANY_ADMIN',
        )
        self.client.force_login(self.user)

    def set_language(self, language):
        session = self.client.session
        session['language'] = language
        session.save()

    def test_system_activity_without_user_renders_with_localized_actor(self):
        activity = Activity.objects.create(
            company=self.company,
            activity_type='task_created',
            description='Scheduled system task created',
            user=None,
        )
        expected = {
            'uz': ('Tizim', 'Vazifa yaratildi'),
            'uz_cyr': ('Тизим', 'Вазифа яратилди'),
            'ru': ('Система', 'Задача создана'),
            'en': ('System', 'Task created'),
        }

        for language, (system_actor, task_label) in expected.items():
            with self.subTest(language=language):
                self.set_language(language)
                response = self.client.get(reverse('activity:activity_timeline'))
                rendered = unescape(response.content.decode())

                self.assertEqual(response.status_code, 200)
                self.assertIn(system_actor, rendered)
                self.assertIn(task_label, rendered)
                self.assertEqual(
                    response.context['page_obj'][0].actor_display_name,
                    system_actor,
                )
                self.assertRegex(
                    rendered,
                    re.compile(r'\d{1,2}/\d{1,2}/\d{4} \d{2}:\d{2}'),
                )

        self.assertIsNone(activity.user)

    def test_activity_type_labels_are_localized_in_all_supported_languages(self):
        Activity.objects.create(
            company=self.company,
            activity_type='product_added',
            description='Product added to the catalog',
            user=self.user,
        )
        Activity.objects.create(
            company=self.company,
            activity_type='stock_in',
            description='Stock received',
            user=self.user,
        )

        for language in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(language=language):
                self.set_language(language)
                response = self.client.get(reverse('activity:activity_timeline'))
                activities = list(response.context['page_obj'])

                self.assertEqual(response.status_code, 200)
                for activity in activities:
                    self.assertNotEqual(
                        activity.localized_type,
                        f'activity_{activity.activity_type}',
                    )
                self.assertEqual(
                    next(a.localized_type for a in activities if a.activity_type == 'stock_in'),
                    get_translation('activity_stock_in_label', language),
                )

    def test_existing_finance_activity_types_have_four_language_labels(self):
        activity_types = (
            'account_created',
            'account_updated',
            'account_deleted',
            'budget_created',
            'expense_created',
            'expense_updated',
            'expense_deleted',
            'income_created',
            'income_updated',
            'income_deleted',
            'transaction_created',
            'transaction_updated',
            'transaction_deleted',
            'transfer_created',
        )
        for language in ('uz', 'uz_cyr', 'ru', 'en'):
            for activity_type in activity_types:
                with self.subTest(language=language, activity_type=activity_type):
                    label = get_translation(f'activity_{activity_type}', language)
                    self.assertNotEqual(label, f'activity_{activity_type}')

    def test_unknown_activity_type_uses_localized_generic_label(self):
        Activity.objects.create(
            company=self.company,
            activity_type='unmapped_technical_event',
            description='Background event completed',
            user=None,
        )
        expected = {
            'uz': 'Boshqa faoliyat',
            'uz_cyr': 'Бошқа фаолият',
            'ru': 'Другое действие',
            'en': 'Other activity',
        }

        for language, label in expected.items():
            with self.subTest(language=language):
                self.set_language(language)
                response = self.client.get(reverse('activity:activity_timeline'))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.context['page_obj'][0].localized_type,
                    label,
                )

    def test_pagination_limits_page_size_and_preserves_query_parameters(self):
        for index in range(25):
            Activity.objects.create(
                company=self.company,
                activity_type='account_created',
                description=f'Account created {index}',
                user=self.user,
            )

        response = self.client.get(
            reverse('activity:activity_timeline'),
            {'type': 'account_created', 'source': 'manual', 'page': '2'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['page_obj']), 12)
        self.assertEqual(response.context['page_obj'].paginator.per_page, 12)
        self.assertEqual(
            parse_qs(urlsplit(response.context['previous_page_url']).query),
            {'type': ['account_created'], 'source': ['manual'], 'page': ['1']},
        )
        self.assertEqual(
            parse_qs(urlsplit(response.context['next_page_url']).query),
            {'type': ['account_created'], 'source': ['manual'], 'page': ['3']},
        )
        self.assertContains(response, get_translation('previous', 'uz'))
        self.assertContains(response, get_translation('next', 'uz'))
        self.assertContains(response, 'aria-current="page"')

    def test_activity_descriptions_format_money_without_repeating_currency(self):
        descriptions = (
            ('expense_created', 'Xarajat yaratildi: 1500000', '1 500 000 so\'m'),
            ('customer_debt_created', 'Qarz miqdori: $25000', '25 000 so\'m'),
            (
                'transaction_created',
                'Financial transaction created: Customer payment 20000.00',
                '20 000 so\'m',
            ),
            ('income_created', 'Income of 1250000 created.', '1 250 000 so\'m created.'),
            ('supplier_debt_paid', 'Miqdor: 12 500 so\'m', '12 500 so\'m'),
        )
        for activity_type, description, expected_amount in descriptions:
            with self.subTest(activity_type=activity_type):
                Activity.objects.create(
                    company=self.company,
                    activity_type=activity_type,
                    description=description,
                    user=self.user,
                )

        response = self.client.get(reverse('activity:activity_timeline'))
        rendered_descriptions = [
            activity.display_description
            for activity in response.context['page_obj']
        ]
        for _, _, expected_amount in descriptions:
            with self.subTest(expected_amount=expected_amount):
                self.assertTrue(
                    any(expected_amount in description for description in rendered_descriptions)
                )
