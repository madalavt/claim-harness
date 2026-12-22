import asyncio
import copy
import json
from unittest.mock import Mock

import pytest
from test_app import client
from mcp_catalog import CompactMCPTool, MAX_CATALOG_CHARS, prepare_mcp_tools, schema_page


def oversized_tool():
    obj = Mock()
    obj.tool_name = 'claims_updateContact'
    obj.tool_type = 'python'
    obj.tool_spec = {'name':obj.tool_name, 'description':'Update a contact.',
                     'inputSchema':{'json':{'type':'object','properties':{
                         'contact':{'$ref':'#/$defs/Contact'}}, 'required':['contact'],
                         '$defs':{'Contact':{'type':'object','properties':{
                             f'field{i}':{'type':'string','description':'Detailed metadata '*200} for i in range(100)}}}}}}
    return obj


def test_large_catalog_is_bounded_and_does_not_mutate_or_drop_tools():
    original = oversized_tool()
    before = copy.deepcopy(original.tool_spec)
    assert len(json.dumps(before)) > MAX_CATALOG_CHARS
    prepared = prepare_mcp_tools([original])
    assert sum(len(json.dumps(t.tool_spec)) for t in prepared) <= MAX_CATALOG_CHARS
    assert [t.tool_name for t in prepared] == [original.tool_name,'inspect_mcp_schema']
    assert original.tool_spec == before
    assert prepare_mcp_tools([]) == []


def test_schema_can_be_inspected_in_pages_with_refs_and_escaped_property_names():
    schema = oversized_tool().tool_spec['inputSchema']['json']
    assert schema_page(schema, '/properties/contact')['inspect_pointer'] == '/$defs/Contact'
    page = schema_page(schema, '/$defs/Contact')
    assert len(page['properties']) == 12 and page['next_offset'] == 12
    assert schema_page(schema, '/$defs/Contact',12)['properties'][0]['name'] == 'field12'
    assert schema_page(schema,'/$defs/Contact/properties/field99')['type'] == 'string'
    assert len(json.dumps(page)) < 12000
    assert schema_page({'properties':{'a/b':{'type':'string'}}}, '/properties/a~1b')['type']=='string'
    with pytest.raises(ValueError):schema_page(schema,'/missing')


def test_compact_tool_forwards_exact_original_arguments_and_cancellation_state():
    original = oversized_tool()
    seen = []
    async def stream(use, state, **kwargs):
        seen.append((use,state,kwargs))
        yield {'result':'ok'}
    original.stream = stream
    wrapper = CompactMCPTool(original)
    arguments = {'contact':{'field99':'value','nested':{'preserved':[1,2]}}}
    async def run():
        return [e async for e in wrapper.stream({'toolUseId':'t','name':original.tool_name,
            'input':{'arguments_json':json.dumps(arguments)}}, {'cancel_signal':'unchanged'})]
    assert asyncio.run(run()) == [{'result':'ok'}]
    assert seen[0][0]['input'] == arguments
    assert seen[0][0]['name'] == original.tool_name
    assert seen[0][1] == {'cancel_signal':'unchanged'}
    async def invalid():
        return [e async for e in wrapper.stream({'toolUseId':'t','input':{'arguments_json':'[]'}},{})]
    with pytest.raises(ValueError):asyncio.run(invalid())


def test_context_overflow_has_actionable_error_instead_of_connection_advice(client, monkeypatch):
    import server
    from strands.types.exceptions import ContextWindowOverflowException
    from test_app import HEADERS, session
    monkeypatch.setattr(server, 'summarize_request', lambda *_:'Tool context test')
    def overflow(*args):
        raise ContextWindowOverflowException('synthetic overflow')
    monkeypatch.setattr(server, 'open_agent', overflow)
    one = session(client)
    response = client.post('/api/sessions/'+one['id']+'/chat',json={'message':'Recognize the new MCP'},headers=HEADERS)
    events = [json.loads(line) for line in response.text.splitlines()]
    error = next(e['message'] for e in events if e['type']=='error')
    assert 'model context is full' in error
    assert 'not a connection error' in error
    assert events[-1] == {'type':'done','status':'error'}
