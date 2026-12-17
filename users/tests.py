import json
import re
import shutil
import subprocess
import tempfile
from html import unescape
from pathlib import Path

from unittest import skipUnless

from django.conf import settings
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from core.translations import get_translation
from users.models import Company, User
HAS_NODE = shutil.which('node') is not None

# Only executable JavaScript is worth parsing; src= blocks live in a file and
# type="application/json" blocks are data, not code.
SCRIPT_RE = re.compile(r'<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>', re.S | re.I)

TEMPLATES = [
    'registration/password_reset_complete.html',
    'registration/password_reset_confirm.html',
]


def inline_scripts(html):
    """Return the body of every inline JavaScript block in the page."""
    bodies = []
    for match in SCRIPT_RE.finditer(html):
        attrs = (match.group('attrs') or '').lower()
        if 'src=' in attrs:
            continue
        if 'application/json' in attrs or 'text/template' in attrs:
            continue
        body = match.group('body')
        if body.strip():
            bodies.append(body)
    return bodies


def node_syntax_error(code):
    """Return a Node syntax error message for `code`, or None if it parses."""
    handle = tempfile.NamedTemporaryFile('w', suffix='.js',
                                         delete=False, encoding='utf-8')
    try:
        handle.write(code)
        handle.close()
        proc = subprocess.run(['node', '--check', handle.name],
                              capture_output=True, text=True)
    finally:
        import os
        os.unlink(handle.name)
    if proc.returncode == 0:
        return None
    lines = [ln.strip() for ln in proc.stderr.splitlines()
             if 'Error' in ln or ln.strip().startswith('^')]
    return ' | '.join(lines[:3])


class RegistrationTemplateScriptTests(SimpleTestCase):
    """The password-reset pages must hand the browser valid JavaScript.

    Regression cover for a real defect: the translation payload was
    injected as `window.SKLAT_T={{ translations_json|safe }};`, which puts a
    Django tag in JavaScript *code* position. VS Code (and any linter that
    parses the file before Django renders it) reported "Property assignment
    expected" / "Declaration or statement expected" there. It is also fragile
    at runtime, because raw JSON can contain a `</script>` sequence that
    terminates the block early. Wrapping it as
    `JSON.parse('{{ translations_json|escapejs }}')` keeps the tag inside a
    string literal, so it parses both before and after rendering, and
    escapejs stops the payload from breaking out of the string.
    """

    def render(self, template):
        return render_to_string(template, {
            'csrf_token': 'test-csrf-token-123',
            'current_language': 'uz',
            'translations_json': json.dumps({'replenish': "To'ldirish"}),
        })

    # ---------- the specific defect ----------

    def test_translation_payload_is_not_in_code_position(self):
        for name in TEMPLATES:
            with self.subTest(template=name):
                html = self.render(name)
                self.assertNotIn('window.SKLAT_T={{', html)
                self.assertIn('window.SKLAT_T=JSON.parse(', html)

    def test_no_unrendered_template_tags_reach_the_page(self):
        for name in TEMPLATES:
            with self.subTest(template=name):
                html = self.render(name)
                self.assertNotIn('{{', html)
                self.assertNotIn('{%', html)

    def test_translation_payload_survives_as_valid_json(self):
        for name in TEMPLATES:
            with self.subTest(template=name):
                html = self.render(name)
                match = re.search(
                    r"window\.SKLAT_T=JSON\.parse\('(?P<payload>.*?)'\)",
                    html, re.S,
                )
                self.assertIsNotNone(match, 'SKLAT_T assignment not found')
                # Undo exactly what Django's escapejs does to the payload.
                payload = (match.group('payload')
                           .replace('\\u0022', '"')
                           .replace('\\u0027', "'")
                           .replace('\\u003C', '<')
                           .replace('\\u003E', '>')
                           .replace('\\u0026', '&')
                           .replace('\\/', '/'))
                self.assertEqual(json.loads(payload), {'replenish': "To'ldirish"})

    def test_client_side_translation_helper_is_defined(self):
        # window.t() is used by the auth pages; it must survive the change.
        for name in TEMPLATES:
            with self.subTest(template=name):
                html = self.render(name)
                self.assertIn('window.t=function(key,fallback)', html)

    @skipUnless(HAS_NODE, 'node is not installed')
    def test_rendered_script_blocks_are_valid_javascript(self):
        for name in TEMPLATES:
            blocks = inline_scripts(self.render(name))
            self.assertTrue(blocks, 'no inline script found in %s' % name)
            for i, block in enumerate(blocks, 1):
                with self.subTest(template=name, block=i):
                    error = node_syntax_error(block)
                    self.assertIsNone(
                        error,
                        '%s script block %d is not valid JavaScript: %s'
                        % (name, i, error),
                    )

    @skipUnless(HAS_NODE, 'node is not installed')
    def test_source_script_blocks_parse_before_rendering(self):
        """What an editor sees.

        VS Code checks the file as written, with the Django tags still in
        place, so this is the check that maps to the "Problems" tab. It
        catches a tag landing in code position even when the rendered page
        happens to be fine.
        """
        from django.conf import settings
        import os

        for name in TEMPLATES:
            path = os.path.join(str(settings.TEMPLATES[0]['DIRS'][0]),
                                *name.split('/'))
            with open(path, encoding='utf-8') as fh:
                src = fh.read()
            blocks = inline_scripts(src)
            self.assertTrue(blocks, 'no inline script found in %s' % name)
            for i, block in enumerate(blocks, 1):
                with self.subTest(template=name, block=i):
                    error = node_syntax_error(block)
                    self.assertIsNone(
                        error,
                        '%s source script block %d does not parse: %s'
                        % (name, i, error),
                    )


class EmployeeListPageTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            company_name='Employee Page Test',
            slug='employee-page-test',
            email='employee-page-test@example.com',
        )
        self.admin = User.objects.create_user(
            email='employee-admin@example.com',
            password='Secure-Admin-Password-58!',
            company=self.company,
            role='COMPANY_ADMIN',
            first_name='Admin',
            last_name='User',
        )
        self.client.force_login(self.admin)

    def set_language(self, language):
        session = self.client.session
        session['language'] = language
        session.save()

    def test_empty_state_and_search_placeholder_are_localized(self):
        for language in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(language=language):
                self.set_language(language)
                response = self.client.get(reverse('users:employee_list'))
                html = response.content.decode()
                visible_text = unescape(html)

                self.assertEqual(response.status_code, 200)
                self.assertIn(get_translation('employees', language), visible_text)
                self.assertIn(get_translation('no_employees', language), visible_text)
                self.assertIn(
                    get_translation('employee_empty_description', language),
                    visible_text,
                )
                self.assertIn(
                    f'placeholder="{get_translation("search_placeholder", language)}"',
                    visible_text,
                )
                self.assertNotIn(
                    get_translation('add_first_product', language),
                    visible_text,
                )
                self.assertNotIn('Qidirish......', html)
                self.assertIn(
                    get_translation('employee_table_actions', language),
                    visible_text,
                )
                self.assertIn(
                    get_translation('employee_count', language).format(count=0),
                    visible_text,
                )
                for key in (
                    'employee_table_name',
                    'employee_table_email',
                    'employee_table_phone',
                    'employee_table_role',
                    'employee_table_status',
                    'employee_table_created',
                    'add_employee',
                    'employee_create_subtitle',
                    'employee_edit_subtitle',
                    'first_name',
                    'last_name',
                    'email',
                    'phone',
                    'role',
                    'employee_password_label',
                    'employee_confirm_password_label',
                    'employee_select_role',
                    'save',
                    'cancel',
                    'employee_delete_title',
                    'employee_delete_confirmation',
                    'delete',
                ):
                    self.assertIn(get_translation(key, language), visible_text)

    def test_employee_table_localizes_role_and_formats_date(self):
        employee = User.objects.create_user(
            email='manager@example.com',
            password='Manager-Password-763!',
            company=self.company,
            role='MANAGER',
            first_name='Dilnoza',
            last_name='Karimova',
        )

        for language in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(language=language):
                self.set_language(language)
                response = self.client.get(reverse('users:employee_list'))
                html = response.content.decode()

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, employee.email)
                self.assertContains(
                    response,
                    get_translation('employee_role_manager', language),
                )
                self.assertContains(
                    response,
                    get_translation('employee_status_active', language),
                )
                self.assertRegex(html, r'\d{1,2}/\d{1,2}/\d{4}')
                self.assertContains(response, 'text-transform: none;')
                self.assertContains(response, 'overflow-x: auto;')

        filtered = self.client.get(
            reverse('users:employee_list'),
            {'search': 'Dilnoza', 'role': 'MANAGER'},
        )
        self.assertEqual(
            [employee.pk for employee in filtered.context['employees']],
            [employee.pk],
        )

    def test_employee_actions_are_icon_only_and_modal_fields_are_balanced(self):
        employee = User.objects.create_user(
            email='staff@example.com',
            password='Staff-Password-649!',
            company=self.company,
            role='STAFF',
            first_name='Malika',
            last_name='Nazarova',
        )

        response = self.client.get(reverse('users:employee_list'))
        html = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'data-edit-employee')
        self.assertContains(response, f'data-delete-employee')
        self.assertContains(response, 'employee-action-btn--edit')
        self.assertContains(response, 'employee-action-btn--delete')
        self.assertContains(response, 'aria-label="Tahrirlash Malika Nazarova"')
        self.assertContains(response, 'aria-label="O&#x27;chirish Malika Nazarova"')
        self.assertNotIn('<span>Tahrirlash</span>', html)
        self.assertNotIn('<span>O\'chirish</span>', html)
        self.assertContains(response, 'employee-modal-field--wide')
        self.assertContains(response, 'grid-column: 1 / -1;')

    def test_employee_create_edit_and_delete_modal_actions_work(self):
        create_response = self.client.post(
            reverse('users:employee_create'),
            {
                'first_name': 'Malika',
                'last_name': 'Nazarova',
                'email': 'malika@example.com',
                'phone': '+998901234567',
                'role': 'STAFF',
                'password1': 'Pilot-Blue-Window-947!',
                'password2': 'Pilot-Blue-Window-947!',
            },
        )
        self.assertRedirects(create_response, reverse('users:employee_list'))
        employee = User.objects.get(email='malika@example.com')
        self.assertEqual(employee.company, self.company)

        list_response = self.client.get(reverse('users:employee_list'))
        self.assertContains(list_response, 'employee-create-modal')
        self.assertContains(list_response, 'employee-edit-modal')
        self.assertContains(list_response, 'employee-delete-modal')
        self.assertContains(list_response, 'data-edit-employee')
        self.assertContains(list_response, 'data-delete-employee')

        update_response = self.client.post(
            reverse('users:employee_update', kwargs={'pk': employee.pk}),
            {
                'first_name': 'Malika',
                'last_name': 'Nazarova',
                'phone': '+998901234568',
                'role': 'MANAGER',
                'is_active': 'on',
            },
        )
        self.assertRedirects(update_response, reverse('users:employee_list'))
        employee.refresh_from_db()
        self.assertEqual(employee.role, 'MANAGER')
        self.assertEqual(employee.phone, '+998901234568')

        delete_response = self.client.post(
            reverse('users:employee_delete', kwargs={'pk': employee.pk}),
        )
        self.assertRedirects(delete_response, reverse('users:employee_list'))
        employee.refresh_from_db()
        self.assertTrue(employee.is_deleted)

    def test_employee_row_actions_and_modal_use_semantic_accents(self):
        root = Path(__file__).resolve().parents[1]
        template = (root / 'templates' / 'users' / 'employee_list.html').read_text(
            encoding='utf-8'
        )
        tokens = (root / 'static' / 'css' / 'design-system.css').read_text(
            encoding='utf-8'
        )

        self.assertIn('min-width: 0;', template)
        self.assertIn(
            'style="overflow-x: auto; -webkit-overflow-scrolling: touch; width: 100%; max-width: 100%;"',
            template,
        )
        self.assertIn('overscroll-behavior-x: contain;', template)
        self.assertIn('tbody tr:hover td', template)
        self.assertIn('border-bottom: 1px solid var(--primary-800);', template)
        self.assertIn('border-left-color: var(--primary-500);', template)
        self.assertIn('background-color: var(--primary-50);', template)
        self.assertIn('[data-theme="dark"] .employees-page select.input-pro', template)
        self.assertIn('[data-theme="dark"] .employee-modal select.input-pro', template)
        self.assertIn('@media (max-width: 640px)', template)
        self.assertIn('var(--action-edit-frame)', template)
        self.assertIn('var(--action-delete-frame)', template)
        self.assertIn('var(--info-400)', template)
        self.assertIn('var(--danger-400)', template)
        self.assertIn('var(--modal-backdrop)', template)
        self.assertIn('animation: none;', template)

        self.assertIn('--action-edit-frame: rgba(59, 130, 246, 0.14);', tokens)
        self.assertIn('--action-delete-frame: rgba(239, 68, 68, 0.16);', tokens)
        self.assertIn('--modal-backdrop: rgba(2, 6, 23, 0.72);', tokens)
        self.assertIn('--info-400: #60a5fa;', tokens)
        self.assertIn('--danger-400: #f87171;', tokens)

    def test_employee_modal_form_accents_use_tokens(self):
        root = Path(__file__).resolve().parents[1]
        template = (root / 'templates' / 'users' / 'employee_list.html').read_text(
            encoding='utf-8'
        )

        self.assertIn('z-index: 999;', template)
        self.assertIn('box-shadow: inset 3px 0 0 var(--primary-500);', template)
        self.assertIn('.employee-modal label.input-pro-label', template)
        self.assertIn('color: var(--info-700);', template)
        self.assertIn('color: var(--gray-600);', template)
        self.assertIn('.employee-required', template)
        self.assertIn('color: var(--info-300);', template)
        self.assertIn('input.input-pro::placeholder', template)
        self.assertIn('color: var(--gray-500);', template)
        self.assertIn('input.input-pro:focus', template)
        self.assertIn('border-color: var(--primary-500);', template)
        self.assertIn('box-shadow: 0 0 0 3px var(--select-focus-ring);', template)
        self.assertIn('.employee-modal-footer .btn-pro-primary', template)
        self.assertIn('border-color: var(--info-500);', template)
        self.assertEqual(template.count('class="employee-required">*<'), 9)

        for language in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(language=language):
                self.set_language(language)
                response = self.client.get(reverse('users:employee_list'))
                html = unescape(response.content.decode())
                label = get_translation('first_name', language)
                self.assertIn(
                    f'>{label} <span class="employee-required">*</span></label>',
                    html,
                )
                self.assertIn(
                    get_translation('employee_first_name_placeholder', language),
                    html,
                )

    def test_create_button_and_modal_copy_are_consistent_in_all_languages(self):
        for language in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(language=language):
                self.set_language(language)
                response = self.client.get(reverse('users:employee_list'))
                html = unescape(response.content.decode())
                label = get_translation('add_employee', language)

                self.assertIn(f'>{label}</span>', html)
                self.assertIn(
                    f'id="employee-create-title">{label}</h2>',
                    html,
                )
                self.assertIn(
                    get_translation('employee_create_subtitle', language),
                    html,
                )
                self.assertIn('id="employeeCreateButton" class="page-hero-btn"', html)

    def test_all_visible_employee_page_strings_are_localized(self):
        keys = (
            'employees',
            'employees_subtitle',
            'employee_filters',
            'search_placeholder',
            'all_roles',
            'employee_filter_button',
            'employee_table_name',
            'employee_table_email',
            'employee_table_phone',
            'employee_table_role',
            'employee_table_status',
            'employee_table_created',
            'employee_table_actions',
            'employee_status_active',
            'employee_role_company_admin',
            'employee_role_manager',
            'employee_role_staff',
            'employee_role_viewer',
            'add_employee',
            'employee_create_subtitle',
            'employee_edit_subtitle',
            'employee_delete_title',
            'employee_delete_confirmation',
            'first_name',
            'last_name',
            'email',
            'phone',
            'role',
            'employee_password_label',
            'employee_confirm_password_label',
            'employee_first_name_placeholder',
            'employee_last_name_placeholder',
            'employee_email_placeholder',
            'employee_phone_placeholder',
            'employee_select_role',
            'employee_password_placeholder',
            'employee_confirm_password_placeholder',
            'cancel',
            'save',
        )
        for language in ('uz', 'uz_cyr', 'ru', 'en'):
            with self.subTest(language=language):
                self.set_language(language)
                response = self.client.get(reverse('users:employee_list'))
                html = unescape(response.content.decode())
                for key in keys:
                    self.assertIn(get_translation(key, language), html, key)


class PersistentAuthenticationSessionTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(
            company_name='Persistent Session Test',
            slug='persistent-session-test',
            email='persistent-session-test@example.com',
        )
        self.password = 'Persistent-Session-Password-58!'
        self.user = User.objects.create_user(
            email='persistent-session@example.com',
            password=self.password,
            company=self.company,
            role='COMPANY_ADMIN',
        )

    def test_login_form_has_no_remember_me_expiry_toggle(self):
        response = self.client.get(reverse('login'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="remember_me"')

    def test_login_session_persists_regardless_of_remember_me_post_value(self):
        expected_age = 60 * 60 * 24 * 365 * 5
        self.assertEqual(settings.SESSION_COOKIE_AGE, expected_age)
        self.assertTrue(settings.SESSION_SAVE_EVERY_REQUEST)
        self.assertFalse(settings.SESSION_EXPIRE_AT_BROWSER_CLOSE)

        for remember_value in ('', 'on'):
            with self.subTest(remember_me=remember_value):
                self.client.logout()
                response = self.client.post(
                    reverse('login'),
                    {
                        'username': self.user.email,
                        'password': self.password,
                        'remember_me': remember_value,
                    },
                )

                self.assertEqual(response.status_code, 302)
                cookie = response.cookies[settings.SESSION_COOKIE_NAME]
                self.assertEqual(int(cookie['max-age']), expected_age)
                self.assertFalse(self.client.session.get_expire_at_browser_close())

                refreshed = self.client.get(reverse('login'))
                self.assertEqual(refreshed.status_code, 302)
                self.assertIn(settings.SESSION_COOKIE_NAME, refreshed.cookies)

        self.client.get(reverse('logout'))
        self.assertNotIn('_auth_user_id', self.client.session)
