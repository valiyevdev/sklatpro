import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class TelegramAPIError(Exception):
    pass


class TelegramBotClient:
    def __init__(self, token, timeout=10):
        self.token = token
        self.timeout = timeout

    def call(self, method, payload):
        request = Request(
            f'https://api.telegram.org/bot{self.token}/{method}',
            data=json.dumps(payload).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read().decode('utf-8'))
        except HTTPError as exc:
            raise TelegramAPIError(
                f'Telegram API returned HTTP {exc.code}.'
            ) from None
        except (URLError, TimeoutError) as exc:
            raise TelegramAPIError(
                'Telegram API could not be reached.'
            ) from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TelegramAPIError(
                'Telegram API returned an invalid response.'
            ) from exc

        if not result.get('ok'):
            raise TelegramAPIError('Telegram API rejected the request.')
        return result.get('result')

    def send_message(self, chat_id, text, reply_markup=None):
        payload = {'chat_id': chat_id, 'text': text}
        if reply_markup is not None:
            payload['reply_markup'] = reply_markup
        return self.call('sendMessage', payload)

    def set_webhook(self, url, secret_token):
        return self.call('setWebhook', {
            'url': url,
            'secret_token': secret_token,
            'allowed_updates': ['message'],
        })

    def get_me(self):
        return self.call('getMe', {})
