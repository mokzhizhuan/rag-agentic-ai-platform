const test = require('node:test');
const assert = require('node:assert/strict');
const { validateChatEvent } = require('../.chat-stream-test-build/chatStream.js');
const event = {node:'advanced_tool',status:'completed',iteration_count:1,tool_call_count:1,model_call_count:1,tool:'calculator',tool_status:'success'};
test('MCP success progress accepted', () => {
    const payload = {...event,tool_transport:'mcp'};
    assert.deepEqual(validateChatEvent('graph_node',payload).payload,payload);
});
test('MCP controlled error accepted', () => {
    const payload = {...event,tool_transport:'mcp',tool_status:'error',tool_error_code:'mcp_timeout'};
    assert.deepEqual(validateChatEvent('graph_node',payload).payload,payload);
});
test('invalid MCP progress metadata rejected', () => {
    for (const payload of [
        {...event,tool_transport:'remote'},
        {...event,tool_transport:'mcp',tool_error_code:'mcp_timeout'},
        {...event,tool_status:'error',tool_error_code:'mcp_timeout'},
        {...event,tool_transport:'mcp',tool_status:'error',tool_error_code:'secret'},
        {...event,node:'advanced_plan',tool_transport:'mcp'},
    ]) assert.throws(() => validateChatEvent('graph_node',payload));
});
