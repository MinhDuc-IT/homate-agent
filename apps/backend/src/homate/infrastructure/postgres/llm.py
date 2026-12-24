from homate.infrastructure.postgres.connection import connect
from homate.infrastructure.postgres.speech import SpeechPreferences


class LLMPreferences:
    def __init__(self, url, encryption_key):
        self.url = url
        self.secrets = SpeechPreferences(url, encryption_key)

    def load(self, home_id):
        with connect(self.url) as conn:
            row = conn.execute('SELECT source,provider,model,encrypted_key FROM llm_preferences WHERE home_id=%s', (home_id,)).fetchone()
        return dict(row) if row else dict(source='environment', provider='openai', model='gpt-4o-mini', encrypted_key=None)

    def save(self, home_id, body):
        supplied = body.api_key.get_secret_value().strip() if body.api_key else ''
        if body.remove_key and supplied:
            raise ValueError('Chọn xóa key hoặc nhập key mới, không chọn cả hai.')
        if supplied and any(c.isspace() for c in supplied):
            raise ValueError('API key không được chứa khoảng trắng.')
        with connect(self.url) as conn:
            conn.execute('SELECT id FROM homes WHERE id=%s FOR UPDATE', (home_id,))
            old = conn.execute('SELECT provider,encrypted_key FROM llm_preferences WHERE home_id=%s', (home_id,)).fetchone()
            encrypted = old['encrypted_key'] if old and old['provider'] == body.provider else None
            if body.remove_key: encrypted = None
            elif supplied: encrypted = self.secrets.cipher().encrypt(supplied.encode()).decode()
            conn.execute('''INSERT INTO llm_preferences(home_id,source,provider,model,encrypted_key)
                VALUES (%s,%s,%s,%s,%s) ON CONFLICT(home_id) DO UPDATE SET
                source=excluded.source,provider=excluded.provider,model=excluded.model,
                encrypted_key=excluded.encrypted_key,updated_at=now()''',
                (home_id, body.source, body.provider, body.model, encrypted))

    def public(self, row, settings):
        provider, model, key = environment(settings)
        return {**{k: row[k] for k in ('source','provider','model')},
                'key_configured': bool(row['encrypted_key']),
                'environment': {'provider': provider, 'model': model, 'key_configured': bool(key)}}

    def resolve(self, row, settings):
        if row['source'] == 'environment': return environment(settings)
        if not row['encrypted_key']: raise ValueError('Nhà chưa có API key LLM. Nhờ admin cập nhật trong cài đặt.')
        return row['provider'], row['model'], self.secrets.key(row)


def environment(settings):
    if settings.llm_provider == 'openai':
        return 'openai', settings.openai_model_name, settings.openai_api_key.get_secret_value()
    return 'openrouter', settings.openrouter_model_name, settings.openrouter_api_key.get_secret_value()
