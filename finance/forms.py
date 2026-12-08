from decimal import Decimal, InvalidOperation

from django import forms
from django.utils import timezone

from core.lang import ph
from .models import (CustomerDebt, SupplierDebt, Payment,
    FinancialAccount, FinancialTransaction, AccountTransfer,
    ExpenseCategory, IncomeCategory, Budget)

class CustomerDebtForm(forms.ModelForm):
    debt_amount = forms.CharField(
        required=True,
        widget=forms.TextInput(attrs={
            'class': 'form-control cdf-input cdf-amount',
            'placeholder': '1 500 000',
            'inputmode': 'numeric',
            'autocomplete': 'off',
            'required': True,
        }),
    )

    class Meta:
        model = CustomerDebt
        fields = ['customer_name', 'phone_number', 'item_description', 'debt_amount', 'debt_date', 'due_date', 'notes']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            if not self.initial.get('debt_date') and not getattr(self.instance, 'pk', None):
                self.initial['debt_date'] = timezone.now().date()
            amount = self.initial.get('debt_amount') or getattr(self.instance, 'debt_amount', None)
            if amount not in (None, ''):
                try:
                    value = Decimal(str(amount).replace(' ', '').replace(',', ''))
                    self.initial['debt_amount'] = f"{int(value.quantize(Decimal('1'))):,}".replace(',', ' ')
                except Exception:
                    pass
        widgets = {
            'customer_name': forms.TextInput(attrs={
                'class': 'form-control cdf-input',
                'placeholder': ph('ph_customer_name_debt'),
                'required': True,
                'autocomplete': 'name',
                'maxlength': '200',
            }),
            'phone_number': forms.TextInput(attrs={
                'class': 'form-control cdf-input',
                'placeholder': ph('ph_phone_debt'),
                'inputmode': 'tel',
                'autocomplete': 'tel',
                'maxlength': '20',
            }),
            'item_description': forms.TextInput(attrs={
                'class': 'form-control cdf-input',
                'placeholder': ph('ph_item_description_debt'),
                'required': True,
                'maxlength': '255',
            }),
            'debt_date': forms.DateInput(format='%Y-%m-%d', attrs={
                'class': 'form-control cdf-input',
                'type': 'date',
                'required': True,
            }),
            'due_date': forms.DateInput(format='%Y-%m-%d', attrs={
                'class': 'form-control cdf-input',
                'type': 'date',
                'required': True,
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control cdf-input cdf-textarea',
                'rows': 2,
                'placeholder': ph('ph_notes_debt'),
            }),
        }
        for field_name, widget in widgets.items():
            self.fields[field_name].widget = widget
        self.fields['customer_name'].label = ph('customer_full_name')
        self.fields['phone_number'].label = ph('phone_number_label')
        self.fields['item_description'].label = ph('product_or_service')
        self.fields['debt_amount'].label = ph('debt_amount_label')
        self.fields['debt_date'].label = ph('debt_date')
        self.fields['due_date'].label = ph('due_date')
        self.fields['notes'].label = ph('notes')

    def clean_customer_name(self):
        name = self.cleaned_data.get('customer_name')
        if not name or len(name.strip()) < 2:
            raise forms.ValidationError("Mijoz nomi kamida 2 ta belgidan iborat bo'lishi kerak.")
        return name.strip()

    def clean_phone_number(self):
        phone = (self.cleaned_data.get('phone_number') or '').strip()
        if not phone:
            return phone
        digits = ''.join(ch for ch in phone if ch.isdigit())
        if digits.startswith('998'):
            digits = digits[3:]
        digits = digits[-9:] if len(digits) > 9 else digits
        if len(digits) != 9:
            raise forms.ValidationError("Telefon raqamini to'liq kiriting (masalan: +998 90 123 45 67).")
        return '+998' + digits

    def clean_item_description(self):
        item = self.cleaned_data.get('item_description', '')
        item = (item or '').strip()
        if len(item) < 2:
            raise forms.ValidationError("Nima olayotgani kamida 2 ta belgidan iborat bo'lishi kerak.")
        return item

    def clean_debt_amount(self):
        raw = self.cleaned_data.get('debt_amount')
        if raw in (None, ''):
            raise forms.ValidationError("Qarz miqdori musbat bo'lishi kerak.")
        if isinstance(raw, str):
            raw = ''.join(ch for ch in raw if ch.isdigit())
        try:
            amount = Decimal(raw)
        except (InvalidOperation, TypeError, ValueError):
            raise forms.ValidationError("Qarz miqdorini to'g'ri kiriting.")
        if amount <= 0:
            raise forms.ValidationError("Qarz miqdori musbat bo'lishi kerak.")
        return amount.quantize(Decimal('1'))

    def clean(self):
        cleaned = super().clean()
        debt_date = cleaned.get('debt_date')
        due_date = cleaned.get('due_date')
        if debt_date and due_date and due_date < debt_date:
            self.add_error('due_date', "To'lov muddati qarz olingan sanadan oldin bo'lishi mumkin emas.")
        return cleaned

class SupplierDebtForm(forms.ModelForm):
    amount_owed = forms.CharField(
        required=True,
        widget=forms.TextInput(attrs={
            'class': 'form-control cdf-input cdf-amount',
            'placeholder': "1 500 000",
            'inputmode': 'numeric',
            'autocomplete': 'off',
            'required': True,
        }),
    )
    debt_date = forms.DateField(
        required=False,
        input_formats=['%d/%m/%Y', '%d.%m.%Y', '%d%m%Y', '%Y-%m-%d'],
        widget=forms.TextInput(attrs={
            'class': 'form-control cdf-input',
            'placeholder': 'kk/oo/yyyy',
            'autocomplete': 'off',
            'inputmode': 'numeric',
            'maxlength': '10',
        }),
    )
    due_date = forms.DateField(
        required=True,
        input_formats=['%d/%m/%Y', '%d.%m.%Y', '%d%m%Y', '%Y-%m-%d'],
        widget=forms.TextInput(attrs={
            'class': 'form-control cdf-input',
            'placeholder': 'kk/oo/yyyy',
            'autocomplete': 'off',
            'inputmode': 'numeric',
            'maxlength': '10',
            'required': True,
        }),
    )

    class Meta:
        model = SupplierDebt
        fields = ['supplier_name', 'phone_number', 'item_description', 'amount_owed', 'debt_date', 'due_date', 'notes']
        widgets = {
            'supplier_name': forms.TextInput(attrs={
                'class': 'form-control cdf-input',
                'placeholder': 'Masalan: Ali market / "Fayz" MChJ',
                'required': True,
                'maxlength': '200',
                'autocomplete': 'name',
            }),
            'phone_number': forms.TextInput(attrs={
                'class': 'form-control cdf-input',
                'placeholder': '+998 90 123 45 67',
                'inputmode': 'tel',
                'autocomplete': 'tel',
                'maxlength': '20',
            }),
            'item_description': forms.TextInput(attrs={
                'class': 'form-control cdf-input',
                'placeholder': 'Masalan: 10 ta un qop, yetkazib berish xizmati',
                'required': True,
                'maxlength': '255',
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control cdf-input cdf-textarea',
                'rows': 2,
                'placeholder': "Kelishuv tafsilotlari, to'lov sharti yoki eslatma"
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            if not self.initial.get('debt_date') and not getattr(self.instance, 'pk', None):
                self.initial['debt_date'] = timezone.now().date().strftime('%d/%m/%Y')
            elif getattr(self.instance, 'pk', None) and self.instance.debt_date:
                self.initial['debt_date'] = self.instance.debt_date.strftime('%d/%m/%Y')
            if getattr(self.instance, 'pk', None) and self.instance.due_date:
                self.initial['due_date'] = self.instance.due_date.strftime('%d/%m/%Y')
            amount = self.initial.get('amount_owed') or getattr(self.instance, 'amount_owed', None)
            if amount not in (None, ''):
                try:
                    value = Decimal(str(amount).replace(' ', '').replace(',', ''))
                    self.initial['amount_owed'] = f"{int(value.quantize(Decimal('1'))):,}".replace(',', ' ')
                except Exception:
                    pass

    def clean_supplier_name(self):
        name = self.cleaned_data.get('supplier_name')
        if not name or len(name.strip()) < 2:
            raise forms.ValidationError('Taminotchi nomi kamida 2 ta belgidan iborat bo\'lishi kerak.')
        return name.strip()

    def clean_phone_number(self):
        phone = (self.cleaned_data.get('phone_number') or '').strip()
        if not phone:
            return phone
        digits = ''.join(ch for ch in phone if ch.isdigit())
        if digits.startswith('998'):
            digits = digits[3:]
        digits = digits[-9:] if len(digits) > 9 else digits
        if len(digits) != 9:
            raise forms.ValidationError("Telefon raqamini to'liq kiriting (masalan: +998 90 123 45 67).")
        return '+998' + digits

    def clean_item_description(self):
        item = (self.cleaned_data.get('item_description') or '').strip()
        if len(item) < 2:
            raise forms.ValidationError("Nima olingani kamida 2 ta belgidan iborat bo'lishi kerak.")
        return item
    
    def clean_amount_owed(self):
        raw = self.cleaned_data.get('amount_owed')
        if raw in (None, ''):
            raise forms.ValidationError("Qarz miqdori musbat bo'lishi kerak.")
        if isinstance(raw, str):
            raw = ''.join(ch for ch in raw if ch.isdigit())
        try:
            amount = Decimal(raw)
        except (InvalidOperation, TypeError, ValueError):
            raise forms.ValidationError("Qarz miqdorini to'g'ri kiriting.")
        if amount <= 0:
            raise forms.ValidationError("Qarz miqdori musbat bo'lishi kerak.")
        return amount.quantize(Decimal('1'))

    def clean(self):
        cleaned = super().clean()
        debt_date = cleaned.get('debt_date')
        due_date = cleaned.get('due_date')
        if debt_date and due_date and due_date < debt_date:
            self.add_error('due_date', "To'lov muddati qarz olingan sanadan oldin bo'lishi mumkin emas.")
        return cleaned

class PaymentForm(forms.ModelForm):
    amount = forms.CharField(
        required=True,
        widget=forms.TextInput(attrs={
            'class': 'form-control input-pro pf-amount',
            'placeholder': ph('ph_payment_amount'),
            'inputmode': 'numeric',
            'autocomplete': 'off',
            'required': True,
        }),
    )

    class Meta:
        model = Payment
        fields = ['amount', 'payment_date', 'notes']
        widgets = {
            'payment_date': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M',
                attrs={
                    'class': 'form-control input-pro pf-date',
                    'type': 'datetime-local',
                    'required': True,
                },
            ),
            'notes': forms.Textarea(attrs={
                'class': 'form-control input-pro pf-textarea',
                'rows': 3,
                'placeholder': ph('ph_extra_notes'),
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            if not self.initial.get('payment_date'):
                self.initial['payment_date'] = timezone.localtime()
            amount = self.initial.get('amount') or getattr(self.instance, 'amount', None)
            if amount not in (None, ''):
                try:
                    value = Decimal(str(amount).replace(' ', '').replace(',', ''))
                    self.initial['amount'] = f"{int(value.quantize(Decimal('1'))):,}".replace(',', ' ')
                except Exception:
                    pass

    def clean_amount(self):
        raw = self.cleaned_data.get('amount')
        if raw in (None, ''):
            raise forms.ValidationError("To'lov miqdori musbat bo'lishi kerak.")
        if isinstance(raw, str):
            raw = ''.join(ch for ch in raw if ch.isdigit())
        try:
            amount = Decimal(raw)
        except (InvalidOperation, TypeError, ValueError):
            raise forms.ValidationError("To'lov miqdorini to'g'ri kiriting.")
        if amount <= 0:
            raise forms.ValidationError("To'lov miqdori musbat bo'lishi kerak.")
        return amount.quantize(Decimal('1'))


class FinancialAccountForm(forms.ModelForm):
    class Meta:
        model = FinancialAccount
        fields = ['name', 'code', 'account_type', 'currency', 'opening_balance', 'is_active', 'notes']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': ph('ph_account_name')}),
            'code': forms.TextInput(attrs={'class': 'form-control', 'placeholder': ph('ph_account_code')}),
            'account_type': forms.Select(attrs={'class': 'form-control'}),
            'currency': forms.Select(attrs={'class': 'form-control'}),
            'opening_balance': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }


class FinancialTransactionForm(forms.ModelForm):
    class Meta:
        model = FinancialTransaction
        fields = ['date', 'txn_type', 'direction', 'amount', 'account', 'category', 'reference_number', 'payment_method', 'description']
        widgets = {
            'date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'txn_type': forms.Select(attrs={'class': 'form-control'}),
            'direction': forms.Select(attrs={'class': 'form-control'}),
            'amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'account': forms.Select(attrs={'class': 'form-control'}),
            'category': forms.TextInput(attrs={'class': 'form-control'}),
            'reference_number': forms.TextInput(attrs={'class': 'form-control'}),
            'payment_method': forms.Select(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }


class AccountTransferForm(forms.ModelForm):
    class Meta:
        model = AccountTransfer
        fields = ['date', 'from_account', 'to_account', 'amount', 'notes']
        widgets = {
            'date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'from_account': forms.Select(attrs={'class': 'form-control'}),
            'to_account': forms.Select(attrs={'class': 'form-control'}),
            'amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }


class ExpenseCategoryForm(forms.ModelForm):
    class Meta:
        model = ExpenseCategory
        fields = ['name', 'code', 'description']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'code': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }


class IncomeCategoryForm(forms.ModelForm):
    class Meta:
        model = IncomeCategory
        fields = ['name', 'code', 'description']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'code': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }


class BudgetForm(forms.ModelForm):
    class Meta:
        model = Budget
        fields = ['name', 'category', 'period_type', 'year', 'month', 'planned_amount', 'notes']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'category': forms.Select(attrs={'class': 'form-control'}),
            'period_type': forms.Select(attrs={'class': 'form-control'}),
            'year': forms.NumberInput(attrs={'class': 'form-control'}),
            'month': forms.NumberInput(attrs={'class': 'form-control'}),
            'planned_amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }
