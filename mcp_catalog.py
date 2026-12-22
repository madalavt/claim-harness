"""Bound model-facing MCP definitions without dropping tools or rewriting server arguments."""
from __future__ import annotations

import json

from strands import tool
from strands.types.tools import AgentTool

MAX_TOOL_CHARS = 8192
MAX_CATALOG_CHARS = 64000
PAGE_SIZE = 12


def schema_page(schema, pointer='', offset=0):
    """Return a bounded, navigable view of a schema, including locally referenced definitions."""
    if not isinstance(pointer, str) or len(pointer) > 2000 or offset < 0:
        raise ValueError('Use a JSON pointer and nonnegative page offset.')
    node = schema
    if pointer:
        if not pointer.startswith('/'):
            raise ValueError('JSON pointers start with /. Leave empty for the root schema.')
        try:
            for part in pointer[1:].split('/'):
                part = part.replace('~1', '/').replace('~0', '~')
                node = node[int(part)] if isinstance(node, list) else node[part]
        except (KeyError, ValueError, IndexError, TypeError):
            raise ValueError('Schema path not found.') from None
    if not isinstance(node, dict):
        return {'pointer':pointer, 'value':str(node)[:1000]}
    ref = node.get('$ref', '')
    if ref.startswith('#/'):
        return {'pointer':pointer, 'reference':ref, 'inspect_pointer':ref[1:]}
    result = {'pointer':pointer}
    for key in ['type', 'format', 'description', 'required', 'enum', 'const', 'additionalProperties',
                'minimum', 'maximum', 'minLength', 'maxLength', 'pattern']:
        value = node.get(key)
        if isinstance(value, str):
            result[key] = value[:600]
        elif isinstance(value, (int, float, bool)):
            result[key] = value
        elif isinstance(value, list):
            result[key] = [str(v)[:120] for v in value[offset:offset+PAGE_SIZE]]
            if len(value) > offset+PAGE_SIZE:
                result['next_offset'] = offset+PAGE_SIZE
    properties = list(node.get('properties', {}).items())
    if properties:
        result['properties'] = []
        for name, child in properties[offset:offset+PAGE_SIZE]:
            escaped = name.replace('~', '~0').replace('/', '~1')
            result['properties'].append({'name':name[:180], 'type':child.get('type', 'see schema'),
                'description':str(child.get('description', ''))[:180],
                'pointer':pointer+'/properties/'+escaped})
        if len(properties) > offset+PAGE_SIZE:
            result['next_offset'] = offset+PAGE_SIZE
    if 'items' in node:
        result['items_pointer'] = pointer+'/items'
    for key in ['anyOf', 'oneOf', 'allOf']:
        if isinstance(node.get(key), list):
            result[key] = [pointer+'/'+key+'/'+str(i) for i in range(offset, min(len(node[key]), offset+PAGE_SIZE))]
    # No full recursive schemas or metadata strings may accidentally re-enter the model context.
    if len(json.dumps(result)) > 12000:
        raise ValueError('Schema page is too large; inspect a narrower JSON pointer.')
    return result


class CompactMCPTool(AgentTool):
    """Same MCP tool name and implementation, with JSON-string arguments and on-demand schema."""
    def __init__(self, original):
        super().__init__()
        self.original = original
        self.spec = {
            'name':original.tool_name,
            'description':str(original.tool_spec.get('description', ''))[:500] +
                ' Inspect exact argument fields with inspect_mcp_schema(tool_name="' + original.tool_name +
                '"). Pass original MCP arguments as a JSON object encoded in arguments_json. Do not guess fields.',
            'inputSchema':{'json':{'type':'object', 'properties':{
                'arguments_json':{'type':'string', 'description':'JSON object with the original MCP tool arguments.'}},
                'required':['arguments_json'], 'additionalProperties':False}},
        }
        if 'annotations' in original.tool_spec:
            self.spec['annotations'] = original.tool_spec['annotations']

    @property
    def tool_name(self):
        return self.original.tool_name

    @property
    def tool_type(self):
        return self.original.tool_type

    @property
    def tool_spec(self):
        return self.spec

    async def stream(self, tool_use, invocation_state, **kwargs):
        try:
            arguments = json.loads(tool_use['input']['arguments_json'])
        except (ValueError, KeyError, TypeError):
            raise ValueError('arguments_json must contain a valid JSON object.') from None
        if not isinstance(arguments, dict):
            raise ValueError('arguments_json must contain a JSON object, not an array or scalar.')
        async for event in self.original.stream({**tool_use, 'input':arguments}, invocation_state, **kwargs):
            yield event


def prepare_mcp_tools(tools):
    specs = {t.tool_name:t.tool_spec for t in tools}
    sizes = {name:len(json.dumps(spec)) for name, spec in specs.items()}
    wrapped = {name for name, size in sizes.items() if size > MAX_TOOL_CHARS}
    prepared = {t.tool_name:CompactMCPTool(t) if t.tool_name in wrapped else t for t in tools}
    for name in sorted(sizes, key=sizes.get, reverse=True):
        if sum(len(json.dumps(t.tool_spec)) for t in prepared.values()) <= MAX_CATALOG_CHARS - 3000:
            break
        if name not in wrapped:
            prepared[name] = CompactMCPTool(prepared[name])
            wrapped.add(name)
    if not wrapped:
        return tools

    @tool
    def inspect_mcp_schema(tool_name: str, pointer: str = '', offset: int = 0) -> str:
        """Inspect an MCP tool's exact input schema without loading a huge definition.

        Args:
            tool_name: Exact tool name, including its server prefix.
            pointer: JSON pointer from a previous result; empty for the root. Follow inspect_pointer for refs.
            offset: Page offset; use next_offset from the result to see more properties/required fields/enums.
        """
        if tool_name not in specs:
            raise ValueError('Unknown MCP tool name.')
        return json.dumps(schema_page(specs[tool_name]['inputSchema']['json'], pointer, offset))

    result = [*prepared.values(), inspect_mcp_schema]
    if sum(len(json.dumps(t.tool_spec)) for t in result) > MAX_CATALOG_CHARS:
        raise ValueError('Too many MCP tools for the model context. Disable unused servers in Settings.')
    return result
