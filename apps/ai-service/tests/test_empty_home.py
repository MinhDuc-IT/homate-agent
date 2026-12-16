"""Empty inventory remains valid evidence, not a global feature restriction."""
import asyncio
import json
from uuid import uuid4

import pytest

from homate_ai.agent.tool_agent import ToolConversationAgent
from test_tool_agent import Model, call
from test_runtime import Backend, Workflow


class EmptyBackend(Backend):
    async def call(self, token, request_id, name, arguments):
        if name == 'get_home_snapshot':
            self.calls.append((name, arguments))
            return {'rooms': [], 'devices': [], 'scenes': [], 'device_conflicts': []}
        return await super().call(token, request_id, name, arguments)


@pytest.mark.parametrize('device_id', ['', 'invented-device'])
def test_unknown_target_cannot_prepare_plan_in_empty_house(device_id):
    async def run():
        model = Model([
            call('propose_plan', steps=[{'tool': 'control_device', 'arguments': {
                'device_id': device_id, 'action': 'turn_on', 'parameters': {}}}]),
            call('finish_voice_turn', reply='Nhà chưa có thiết bị đó.',
                 expect_reply=False, close_session=False),
        ])
        backend, workflow = EmptyBackend(), Workflow()
        agent = ToolConversationAgent(model, backend, workflow)
        response = await agent.chat('valid', str(uuid4()), 'Bật thiết bị giúp tôi', [], voice_context={})
        assert not response['pending_actions']
        assert not workflow.commits[-1]['steps']
        assert all(name != 'validate_plan' for name, _ in backend.calls)
        rejected = json.loads(model.messages[1][-1]['content'])
        assert rejected['executed'] is False
        assert rejected['status'] == 'needs_correction'
    asyncio.run(run())


def test_empty_inventory_does_not_block_historical_energy_or_general_knowledge():
    class Retriever:
        def __init__(self): self.calls = []

        async def retrieve(self, token, query, device_id=None):
            self.calls.append((query, device_id))
            return []

    async def run():
        model = Model([
            call('get_energy_report', period='month'),
            call('finish_voice_turn', reply='Điện năng lịch sử là 12,5 kWh.',
                 expect_reply=False, close_session=False),
            call('search_knowledge', query='Cách tiết kiệm điện'),
            call('finish_voice_turn', reply='Chưa có tài liệu phù hợp.',
                 expect_reply=False, close_session=False),
        ])
        backend, workflow, retriever = EmptyBackend(), Workflow(), Retriever()
        agent = ToolConversationAgent(model, backend, workflow, retriever)
        first = await agent.chat('valid', str(uuid4()), 'Tháng này tốn bao nhiêu điện?', [], voice_context={})
        second = await agent.chat('valid', str(uuid4()), 'Có tài liệu tiết kiệm điện không?', [],
            first['conversation_id'], first['conversation_version'], voice_context={})
        assert ('get_energy_report', {'period': 'month'}) in backend.calls
        assert retriever.calls == [('Cách tiết kiệm điện', None)]
        assert not first['pending_actions'] and not second['pending_actions']
    asyncio.run(run())
