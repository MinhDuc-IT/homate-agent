import json
import time
import re
import httpx
from homate_ai.agent.models import AgentUnavailable, ModelReply, ToolCall
from homate_ai.agent.timing import streaming, measure, events, text_preview


class CompatibleChatModel:
    """Chat Completions adapter for the existing provider/model defaults."""
    def __init__(self, client: httpx.AsyncClient, model: str, api_key: str, *, safe_errors=False):
        self.client, self.model, self.api_key = client, model, api_key
        self.safe_errors = safe_errors

    async def complete(self, messages, tools):
        if not self.api_key: raise AgentUnavailable('Chưa cấu hình API key cho LLM. Thêm key vào .env rồi khởi động lại ai-service.')
        try:
            interpreting = len(tools) == 1 and tools[0]['function']['name'] == 'submit_interpretation'
            payload = {'model': self.model, 'messages': messages, 'tools': tools,
                       'parallel_tool_calls': False, 'max_completion_tokens': 4000 if interpreting else 1200}
            if interpreting:
                payload['tool_choice'] = {'type': 'function', 'function': {'name': 'submit_interpretation'}}
            elif any(t['function']['name'] == 'finish_voice_turn' for t in tools):
                payload['tool_choice'] = 'required'
            if streaming.get():
                return await self.stream_completion(payload)
            response = await self.client.post('/chat/completions', headers={'Authorization':f'Bearer {self.api_key}'}, json=payload)
            response.raise_for_status()
            message = response.json()['choices'][0]['message']
            calls = []
            for item in message.get('tool_calls') or []:
                args = json.loads(item['function']['arguments'])
                if not isinstance(args, dict): raise ValueError('Invalid arguments')
                calls.append(ToolCall(item['id'], item['function']['name'], args))
            return ModelReply(message.get('content') or '', calls)
        except httpx.TimeoutException:
            raise AgentUnavailable('Dịch vụ AI phản hồi quá chậm. Bạn thử lại sau nhé.', 'provider_timeout') from None
        except httpx.HTTPStatusError as error:
            if self.safe_errors:
                try:
                    await error.response.aread()
                    detail = error.response.json().get('detail')
                    if isinstance(detail, str) and len(detail) < 500:
                        raise AgentUnavailable(detail, 'llm_gateway_error', error.response.status_code) from None
                except (ValueError, httpx.HTTPError): pass
            code = 'provider_rate_limited' if error.response.status_code == 429 else 'provider_http_error'
            raise AgentUnavailable('Dịch vụ AI hiện chưa sẵn sàng. Bạn thử lại sau nhé.', code, error.response.status_code) from None
        except httpx.HTTPError:
            raise AgentUnavailable('LLM không phản hồi hợp lệ. Kiểm tra cấu hình provider, model và hạn mức.', 'provider_http_error') from None
        except (ValueError, KeyError, IndexError, TypeError):
            raise AgentUnavailable('LLM trả output không hợp lệ. Vui lòng thử diễn đạt lại.', 'provider_response_invalid') from None

    async def stream_completion(self, payload):
        """Aggregate SSE completely before exposing tool calls to the executor."""
        content, calls, finish, done, size = [], {}, None, False, 0
        started, first = time.perf_counter(), True
        preview = text_preview.get()
        if preview: preview.reset()
        with measure('llm_stream', 'receive_complete'):
            async with self.client.stream('POST', '/chat/completions',
                    headers={'Authorization': f'Bearer {self.api_key}'}, json={**payload, 'stream': True}) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith('data:'): continue
                    data = line[5:].strip()
                    if data == '[DONE]':
                        done = True
                        break
                    event = json.loads(data)
                    if 'error' in event: raise ValueError('Provider stream error')
                    for choice in event.get('choices', []):
                        if choice.get('index', 0) != 0: continue
                        delta = choice.get('delta', {})
                        if first and (delta.get('content') or delta.get('tool_calls')):
                            first = False
                            if events.get() is not None:
                                events.get().append({'category': 'llm_stream', 'name': 'first_delta',
                                    'ms': round((time.perf_counter() - started) * 1000, 2), 'status': 'ok'})
                        text = delta.get('content') or ''
                        size += len(text)
                        content.append(text)
                        for item in delta.get('tool_calls', []):
                            index = item['index']
                            if not isinstance(index, int) or not 0 <= index < 8: raise ValueError('Invalid tool index')
                            target = calls.setdefault(index, {'id': '', 'name': '', 'arguments': ''})
                            target['id'] += item.get('id') or ''
                            function = item.get('function') or {}
                            for key in ('name', 'arguments'):
                                part = function.get(key) or ''
                                target[key] += part
                                size += len(part)
                        if size > 100000: raise ValueError('Oversized stream')
                        if preview:
                            if not calls:
                                preview.feed(''.join(content))
                            elif len(calls) == 1:
                                call = next(iter(calls.values()))
                                if call['name'] == 'finish_voice_turn':
                                    match = re.search(r'"reply"\s*:\s*', call['arguments'])
                                    if match:
                                        preview.started = True
                                        try:
                                            spoken, _ = json.JSONDecoder().raw_decode(call['arguments'][match.end():])
                                            if isinstance(spoken, str): preview.feed(spoken, final=True)
                                        except ValueError: pass
                        if choice.get('finish_reason'): finish = choice['finish_reason']
        if not done or finish not in {'stop', 'tool_calls'}: raise ValueError('Incomplete stream')
        result = []
        for _, call in sorted(calls.items()):
            args = json.loads(call['arguments'])
            if not isinstance(args, dict) or not call['id'] or not call['name']: raise ValueError('Invalid tool call')
            result.append(ToolCall(call['id'], call['name'], args))
        if preview and not result: preview.feed(''.join(content), final=True)
        return ModelReply(''.join(content), result)
