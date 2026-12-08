from decimal import Decimal
from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from users.models import Company
from finance.models import CustomerDebt, Payment

class CustomerDebtListUITest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.company = Company.objects.create(company_name='Test Co', slug='test-co')
        self.user = User.objects.create_user(email='u1@test.co', password='pass12345', company=self.company)
        self.client.force_login(self.user)

    def test_list_renders_totals_and_empty_state(self):
        url = reverse('finance:customer_debt_list')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'cdl-empty__panel')
        self.assertContains(resp, 'cdl-empty__cta')
        self.assertContains(resp, '/finance/customer-debts/create/')

    def test_list_renders_debt_card_and_formatted_money(self):
        CustomerDebt.objects.create(
            company=self.company, customer_name='Ali', phone_number='998901234567',
            debt_amount=Decimal('1250000'), paid_amount=Decimal('250000'),
            due_date='2026-12-01', payment_status='partial', created_by=self.user,
        )
        resp = self.client.get(reverse('finance:customer_debt_list'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Ali')
        self.assertContains(resp, "1 250 000 so'm")
        self.assertContains(resp, "250 000 so'm")
        self.assertContains(resp, "1 000 000 so'm")
        self.assertContains(resp, 'cdl-card')

    def test_list_shows_item_and_formatted_phone(self):
        CustomerDebt.objects.create(
            company=self.company, customer_name='Dilnoza', phone_number='998931654423',
            item_description='10 ta un qop', debt_amount=Decimal('500000'),
            due_date='2026-12-01', created_by=self.user,
        )
        resp = self.client.get(reverse('finance:customer_debt_list'))
        self.assertContains(resp, '10 ta un qop')
        self.assertContains(resp, '+998 93 165 44 23')
        self.assertContains(resp, 'cdl-item')

    def test_list_exposes_clarified_actions_and_delete_confirmation(self):
        debt = CustomerDebt.objects.create(
            company=self.company, customer_name='Jasur', phone_number='998901112233',
            item_description='Xizmat', debt_amount=Decimal('300000'),
            due_date='2026-12-01', created_by=self.user,
        )
        resp = self.client.get(reverse('finance:customer_debt_list'))
        self.assertContains(resp, 'cdl-action--view')
        self.assertContains(resp, 'cdl-action--edit')
        self.assertContains(resp, 'cdl-action--pay')
        self.assertContains(resp, 'cdl-action--delete')
        self.assertContains(resp, 'title="O&#x27;chirish"')
        confirm = self.client.get(reverse('finance:customer_debt_delete', args=[debt.pk]))
        self.assertEqual(confirm.status_code, 200)
        self.assertContains(confirm, 'csrfmiddlewaretoken')
        self.assertContains(confirm, '+998 90 111 22 33')

    def test_multiple_debts_render_as_separate_rows(self):
        import re
        for name, phone, item in (
            ('Muhriddin', '998951565665', 'banan'),
            ('Yaxyobek', '998931654423', 'shakar'),
        ):
            CustomerDebt.objects.create(
                company=self.company, customer_name=name, phone_number=phone,
                item_description=item, debt_amount=Decimal('50000'),
                due_date='2026-12-01', created_by=self.user,
            )
        html = self.client.get(reverse('finance:customer_debt_list')).content.decode()
        tbody = re.search(r'<tbody>(.*?)</tbody>', html, re.S).group(1)
        rows = re.findall(r'<tr>.*?</tr>', tbody, re.S)
        self.assertEqual(len(rows), 2)
        muhriddin = [r for r in rows if 'Muhriddin' in r]
        yaxyobek = [r for r in rows if 'Yaxyobek' in r]
        self.assertEqual(len(muhriddin), 1)
        self.assertEqual(len(yaxyobek), 1)
        self.assertIsNot(muhriddin[0], yaxyobek[0])
        self.assertNotIn('Yaxyobek', muhriddin[0])
        self.assertNotIn('Muhriddin', yaxyobek[0])

    def test_phone_uz_filter(self):
        from core.templatetags.i18n_tags import phone_uz
        self.assertEqual(phone_uz('998931654423'), '+998 93 165 44 23')
        self.assertEqual(phone_uz('+998 93 165 44 23'), '+998 93 165 44 23')
        self.assertEqual(phone_uz('931654423'), '+998 93 165 44 23')
        self.assertEqual(phone_uz(None), '')
        self.assertEqual(phone_uz('123'), '123')


class CustomerDebtDetailUITest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.company = Company.objects.create(company_name='Detail Co', slug='detail-co')
        self.user = User.objects.create_user(email='detail@test.co', password='pass12345', company=self.company)
        self.client.force_login(self.user)
        self.debt = CustomerDebt.objects.create(
            company=self.company, customer_name='Yaxyobek', phone_number='998931654423',
            item_description='shakar', debt_amount=Decimal('52415'),
            debt_date='2026-11-20', due_date='2026-12-10', created_by=self.user,
        )

    def test_detail_shows_facts_money_and_actions(self):
        resp = self.client.get(reverse('finance:customer_debt_detail', args=[self.debt.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'cdd-back')
        self.assertContains(resp, 'Mijoz qarzlari')
        self.assertContains(resp, 'Yaxyobek')
        self.assertContains(resp, 'Nima olgani (mahsulot / xizmat)')
        self.assertContains(resp, 'shakar')
        self.assertContains(resp, '+998 93 165 44 23')
        self.assertContains(resp, '20.11.2026')
        self.assertContains(resp, '10.12.2026')
        self.assertContains(resp, "52 415 so'm")
        self.assertContains(resp, 'cdd-amt--remaining')
        self.assertContains(resp, reverse('finance:payment_create', args=['customer', self.debt.pk]))
        self.assertContains(resp, reverse('finance:customer_debt_update', args=[self.debt.pk]))

    def test_detail_lists_payments_with_formatted_money(self):
        Payment.objects.create(
            customer_debt=self.debt, amount=Decimal('10000'),
            notes='naqd', created_by=self.user,
        )
        resp = self.client.get(reverse('finance:customer_debt_detail', args=[self.debt.pk]))
        self.assertContains(resp, 'cdd-pay-item')
        self.assertContains(resp, "10 000 so'm")
        self.assertContains(resp, 'naqd')
        self.assertContains(resp, 'detail@test.co')

    def test_detail_shows_empty_payment_state(self):
        resp = self.client.get(reverse('finance:customer_debt_detail', args=[self.debt.pk]))
        self.assertContains(resp, 'cdd-pay-empty')
        self.assertContains(resp, 'Tranzaksiyalar yo&#x27;q')


class PaymentFormUITest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.company = Company.objects.create(company_name='Pay Co', slug='pay-co')
        self.user = User.objects.create_user(email='pay@test.co', password='pass12345', company=self.company)
        self.client.force_login(self.user)
        self.debt = CustomerDebt.objects.create(
            company=self.company, customer_name='Pay Customer', phone_number='998901234567',
            item_description='Xizmat', debt_amount=Decimal('52415'),
            debt_date='2026-11-20', due_date='2026-12-10', created_by=self.user,
        )
        self.detail_url = reverse('finance:customer_debt_detail', args=[self.debt.pk])
        self.pay_url = reverse('finance:payment_create', args=['customer', self.debt.pk])

    def test_back_and_cancel_use_valid_next(self):
        resp = self.client.get(self.pay_url, {'next': self.detail_url})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, f'href="{self.detail_url}"')
        self.assertContains(resp, f'name="next" value="{self.detail_url}"')
        self.assertContains(resp, 'pf-back')
        self.assertContains(resp, 'pf-cancel')

    def test_back_and_cancel_fall_back_to_debt_list(self):
        resp = self.client.get(self.pay_url)
        self.assertContains(resp, f'href="{reverse("finance:customer_debt_list")}"')

    def test_external_next_is_rejected(self):
        resp = self.client.get(self.pay_url, {'next': 'https://evil.example.com/steal'})
        self.assertNotContains(resp, 'evil.example.com')
        self.assertContains(resp, f'href="{reverse("finance:customer_debt_list")}"')

    def test_payment_page_uses_so_m_and_live_formatting_hooks(self):
        resp = self.client.get(self.pay_url)
        self.assertContains(resp, "52 415 so'm")
        self.assertContains(resp, "0 so'm")
        self.assertContains(resp, 'Jami qarz')
        self.assertContains(resp, 'Qolgan')
        self.assertContains(resp, 'xulosasi')
        self.assertContains(resp, 'inputmode="numeric"')
        self.assertContains(resp, 'type="datetime-local"')
        self.assertContains(resp, 'pf-after-remaining')
        self.assertNotContains(resp, '$52')

    def test_payment_date_is_prefilled(self):
        import re
        resp = self.client.get(self.pay_url)
        html = resp.content.decode()
        m = re.search(r'<input[^>]*name="payment_date"[^>]*>', html)
        self.assertIsNotNone(m)
        self.assertRegex(m.group(0), r'value="\d{4}-\d{2}-\d{2}T\d{2}:\d{2}"')

    def test_get_does_not_create_a_payment(self):
        self.client.get(self.pay_url, {'next': self.detail_url})
        self.assertEqual(Payment.objects.count(), 0)

    def test_post_accepts_space_formatted_amount(self):
        resp = self.client.post(self.pay_url, {
            'amount': '1 500',
            'payment_date': '2026-12-05T10:30',
            'notes': 'naqd',
            'next': self.detail_url,
        })
        self.assertRedirects(resp, self.detail_url)
        payment = Payment.objects.get()
        self.assertEqual(payment.amount, Decimal('1500'))
        self.debt.refresh_from_db()
        self.assertEqual(self.debt.paid_amount, Decimal('1500'))

    def test_invalid_post_keeps_next_for_back_and_cancel(self):
        resp = self.client.post(self.pay_url, {
            'amount': 'abc',
            'payment_date': '2026-12-05T10:30',
            'next': self.detail_url,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Payment.objects.count(), 0)
        self.assertContains(resp, f'href="{self.detail_url}"')
        self.assertContains(resp, f'name="next" value="{self.detail_url}"')
