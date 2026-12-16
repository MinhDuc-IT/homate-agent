"""Secrets are encrypted separately from authentication signing keys."""
from cryptography.fernet import Fernet, InvalidToken
from homate.infrastructure.postgres.connection import connect

DEFAULTS = dict(provider='local', voice='Kore', style='friendly', contextual=True, encrypted_key=None)


class SpeechPreferences:
    def __init__(self, url, encryption_key):
        self.url, self.encryption_key = url, encryption_key

    def load(self, home_id):
        with connect(self.url) as conn:
            row = conn.execute('SELECT provider,voice,style,contextual,encrypted_key FROM speech_preferences WHERE home_id=%s', (home_id,)).fetchone()
        return dict(row) if row else dict(DEFAULTS)

    def cipher(self):
        if not self.encryption_key:
            raise ValueError('Máy chủ chưa cấu hình SPEECH_CREDENTIAL_KEY để lưu API key.')
        try:
            return Fernet(self.encryption_key.encode())
        except (ValueError, TypeError):
            raise ValueError('SPEECH_CREDENTIAL_KEY không hợp lệ.') from None

    def save(self, home_id, body):
        with connect(self.url) as conn:
            # Serialize first writes as well as updates for this home.
            conn.execute('SELECT id FROM homes WHERE id=%s FOR UPDATE', (home_id,))
            row = conn.execute('SELECT encrypted_key FROM speech_preferences WHERE home_id=%s', (home_id,)).fetchone()
            encrypted = row['encrypted_key'] if row else None
            supplied = body.api_key.get_secret_value().strip() if body.api_key else ''
            if body.remove_key and supplied:
                raise ValueError('Chọn xóa key hoặc nhập key mới, không chọn cả hai.')
            if body.remove_key:
                encrypted = None
            elif supplied:
                if any(c.isspace() for c in supplied):
                    raise ValueError('API key không được chứa khoảng trắng.')
                encrypted = self.cipher().encrypt(supplied.encode()).decode()
            if body.provider == 'gemini' and not encrypted:
                raise ValueError('Cần nhập API key Gemini trước khi chọn Gemini TTS.')
            conn.execute('''INSERT INTO speech_preferences(home_id,provider,voice,style,contextual,encrypted_key)
                VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(home_id) DO UPDATE SET
                provider=excluded.provider,voice=excluded.voice,style=excluded.style,
                contextual=excluded.contextual,encrypted_key=excluded.encrypted_key,updated_at=now()''',
                (home_id, body.provider, body.voice, body.style, body.contextual, encrypted))

    def key(self, row):
        try:
            return self.cipher().decrypt(row['encrypted_key'].encode()).decode()
        except (InvalidToken, AttributeError):
            raise ValueError('Không giải mã được key. Hãy nhập lại key trong cài đặt.') from None


def public_preferences(row):
    return {k: row[k] for k in ('provider', 'voice', 'style', 'contextual')} | {'key_configured': bool(row['encrypted_key'])}
