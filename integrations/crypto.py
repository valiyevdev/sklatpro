from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _fernet():
    key = getattr(settings, 'INTEGRATION_ENCRYPTION_KEY', '')
    if not key:
        raise ImproperlyConfigured(
            'INTEGRATION_ENCRYPTION_KEY must be configured to use encrypted integration credentials.'
        )
    try:
        return Fernet(key.encode('ascii'))
    except (ValueError, UnicodeEncodeError) as exc:
        raise ImproperlyConfigured(
            'INTEGRATION_ENCRYPTION_KEY must be a valid Fernet key.'
        ) from exc


def encrypt_secret(value):
    return _fernet().encrypt(value.encode('utf-8')).decode('ascii')


def decrypt_secret(value):
    try:
        return _fernet().decrypt(value.encode('ascii')).decode('utf-8')
    except InvalidToken as exc:
        raise ImproperlyConfigured(
            'An integration credential could not be decrypted; check INTEGRATION_ENCRYPTION_KEY.'
        ) from exc
