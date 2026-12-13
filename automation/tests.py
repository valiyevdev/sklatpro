import json
import re

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from automation.models import (
    ACTION_TYPES,
    OPERATOR_CHOICES,
    TRIGGER_CATEGORIES,
    AutomationExecution,
    AutomationRule,
)
from core.translations import get_translation
from users.models import Company


class AutomationTemplateJavaScriptTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.company = Company.objects.create(
            company_name='Automation UI Tests',
            slug='automation-ui-tests',
        )
        self.user = User.objects.create_user(
            email='automation-ui@test.co',
            password='pass12345',
            company=self.company,
        )
        self.client.force_login(self.user)
        self.rule = AutomationRule.objects.create(
            company=self.company,
            name='Test rule',
            trigger_type='product.created',
            status='active',
        )
        self.execution = AutomationExecution.objects.create(
            rule=self.rule,
            company=self.company,
            event_id='test-event',
            event_type='product.created',
            status='failed',
            error_details={'message': 'Failure details'},
        )

    def test_rule_create_embeds_configuration_as_valid_json(self):
        response = self.client.get(reverse('automation:rule_create'))
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn('value="product"', body)
        self.assertIn(TRIGGER_CATEGORIES['product']['label'], body)

        for element_id, expected_data in (
            ('trigger-categories-data', TRIGGER_CATEGORIES),
            ('action-types-data', ACTION_TYPES),
            ('operator-choices-data', OPERATOR_CHOICES),
        ):
            match = re.search(
                rf'<script id="{element_id}" type="application/json">(.*?)</script>',
                body,
                re.DOTALL,
            )
            self.assertIsNotNone(match)
            self.assertEqual(
                json.loads(match.group(1)),
                json.loads(json.dumps(expected_data)),
            )

        self.assertIn('id="triggerCategory"', body)
        script_match = re.search(
            r'<script>\s*(var CATEGORIES.*?)</script>',
            body,
            re.DOTALL,
        )
        self.assertIsNotNone(script_match)
        self.assertIn('JSON.parse(document.getElementById', script_match.group(1))
        self.assertNotIn('{%', script_match.group(1))
        self.assertNotIn('{{', script_match.group(1))

    def test_rule_edit_embeds_all_dynamic_values_as_valid_json(self):
        self.rule.conditions = {
            'logic': 'all',
            'items': [{
                'field_path': 'product.name',
                'operator': 'equals',
                'value': 'quote \' and </script>',
            }],
        }
        self.rule.actions = [{
            'type': next(iter(ACTION_TYPES)),
            'config': {'message': 'Don\'t break JavaScript'},
        }]
        self.rule.save(update_fields=['conditions', 'actions'])

        response = self.client.get(
            reverse('automation:rule_edit', args=[self.rule.pk])
        )
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn('value="product"', body)
        self.assertIn(TRIGGER_CATEGORIES['product']['label'], body)

        for element_id, expected_data in (
            ('trigger-categories-data', TRIGGER_CATEGORIES),
            ('action-types-data', ACTION_TYPES),
            ('operator-choices-data', OPERATOR_CHOICES),
            ('existing-conditions-data', self.rule.conditions),
            ('existing-actions-data', self.rule.actions),
            ('existing-trigger-type-data', self.rule.trigger_type),
        ):
            match = re.search(
                rf'<script id="{element_id}" type="application/json">(.*?)</script>',
                body,
                re.DOTALL,
            )
            self.assertIsNotNone(match)
            self.assertEqual(
                json.loads(match.group(1)),
                json.loads(json.dumps(expected_data)),
            )

        script_match = re.search(
            r'<script>\s*(var CATEGORIES.*?)</script>',
            body,
            re.DOTALL,
        )
        self.assertIsNotNone(script_match)
        self.assertIn('EXISTING_TRIGGER_TYPE', script_match.group(1))
        self.assertNotIn('{%', script_match.group(1))
        self.assertNotIn('{{', script_match.group(1))

    def test_rule_list_and_detail_use_quoted_confirmation_data_attributes(self):
        list_response = self.client.get(reverse('automation:rule_list'))
        self.assertEqual(list_response.status_code, 200)
        self.assertIn('data-confirm-message=', list_response.content.decode())
        self.assertIn(
            'onsubmit="return confirm(this.dataset.confirmMessage)"',
            list_response.content.decode(),
        )

        self.rule.status = 'draft'
        self.rule.save(update_fields=['status'])
        detail_response = self.client.get(
            reverse('automation:rule_detail', args=[self.rule.pk])
        )
        self.assertEqual(detail_response.status_code, 200)
        detail_body = detail_response.content.decode()
        self.assertGreaterEqual(detail_body.count('data-confirm-message='), 2)
        self.assertIn(
            'onsubmit="return confirm(this.dataset.confirmMessage)"',
            detail_body,
        )
        self.assertNotIn('onclick="return confirm(', detail_body)

    def test_execution_detail_uses_valid_confirm_and_toggle_handlers(self):
        response = self.client.get(
            reverse('automation:execution_detail', args=[self.execution.pk])
        )
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()

        self.assertIn(
            f'data-confirm-message="{get_translation("confirm_retry", "uz")}"',
            body,
        )
        self.assertIn("button.dataset.confirmMessage", body)
        self.assertIn('[data-toggle-error-details]', body)
        self.assertNotIn('onclick="return confirm', body)

    def test_logs_use_uuid_as_data_instead_of_inline_javascript(self):
        response = self.client.get(reverse('automation:logs'))
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()

        self.assertIn(f'data-log-id="{self.execution.pk}"', body)
        self.assertIn('toggleLogDetail(row.dataset.logId)', body)
        self.assertNotIn('onclick="toggleLogDetail(', body)
