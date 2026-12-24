"""Request-scoped identity; provider keys remain exclusively in backend."""
from contextvars import ContextVar
import json
from homate_ai.clients.llm import CompatibleChatModel
from homate_ai.agent.models import AgentUnavailable

identity = ContextVar('llm_identity', default='')


class HomeChatModel:
    def __init__(self, client): self.client = client

    async def complete(self, messages, tools):
        token = identity.get()
        if not token: raise AgentUnavailable('Vui lòng đăng nhập để dùng trợ lý.')
        return await CompatibleChatModel(self.client, 'home-configured', token, safe_errors=True).complete(messages, tools)


class ModelIdentityMiddleware:
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] not in ('http', 'websocket'):
            return await self.app(scope, receive, send)
        authorization = dict(scope.get('headers', [])).get(b'authorization', b'').decode('latin-1')
        current = identity.set(authorization[7:] if authorization.lower().startswith('bearer ') else '')
        async def scoped_receive():
            message = await receive()
            if scope['type'] == 'websocket' and message.get('text'):
                try:
                    event = json.loads(message['text'])
                    if isinstance(event, dict) and event.get('type') in ('start', 'renew_auth') and isinstance(event.get('token'), str):
                        identity.set(event['token'])
                except ValueError: pass
            return message
        try: await self.app(scope, scoped_receive, send)
        finally: identity.reset(current)
