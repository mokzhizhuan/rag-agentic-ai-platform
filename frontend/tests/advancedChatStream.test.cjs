const test = require('node:test');
const assert = require('node:assert/strict');
const { validateChatEvent } = require('../.chat-stream-test-build/chatStream.js');
const event = {node:'advanced_tool',status:'completed',iteration_count:2,tool_call_count:2,model_call_count:2,tool:'calculator',tool_status:'success'};
test('advanced progress accepted',()=>assert.deepEqual(validateChatEvent('graph_node',event).payload,event));
test('invalid advanced counts rejected',()=>assert.throws(()=>validateChatEvent('graph_node',{...event,tool_call_count:6})));
test('unknown advanced node rejected',()=>assert.throws(()=>validateChatEvent('graph_node',{...event,node:'advanced_shell'})));
test('unknown advanced tool rejected',()=>assert.throws(()=>validateChatEvent('graph_node',{...event,tool:'shell'})));
test('legacy graph events preserved',()=>assert.equal(validateChatEvent('graph_node',{node:'router',status:'completed'}).payload.node,'router'));
