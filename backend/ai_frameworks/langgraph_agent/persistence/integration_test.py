"""Explicit local smoke test; uses a synthetic thread, never existing chat data."""
from uuid import uuid4

from ..runner import stream_agent
from .checkpointer import open_checkpointer
from .checkpoints import delete_checkpoints, inspect_checkpoints, locked_thread, ThreadBusy
from .threads import build_thread_id


def run_integration_test():
    owner = 'phase104-smoke-test'
    conversation = str(uuid4())
    secret = 'private-context-' + str(uuid4())
    thread_id = build_thread_id(owner, conversation)
    assert thread_id != build_thread_id(owner + '-other', conversation)
    assert thread_id != build_thread_id(owner, conversation + '-other')
    assert thread_id == build_thread_id(owner, conversation)
    with locked_thread(owner, conversation):
        try:
            try:
                with locked_thread(owner, conversation):
                    raise AssertionError('Second session unexpectedly acquired lock')
            except ThreadBusy:
                print('Concurrent lock: PASS')
            for question, expected in [('Calculate 25 * 12', 'The result is 300.'),
                                       ('Calculate 8 + 2', 'The result is 10.')]:
                events = list(stream_agent(question, owner, mode='agent',
                    memory_context=secret, history=[{'content': secret}],
                    include_tokens=True, thread_id=thread_id))
                nodes = [event['node'] for event in events if 'node' in event]
                assert nodes == ['initialize', 'router', 'calculator', 'generate'], nodes
                assert events[-1]['data']['answer'] == expected, events[-1]
                assert ''.join(event['token'] for event in events if 'token' in event) == expected
                print('Persistent graph:', expected)
            info = inspect_checkpoints(thread_id)
            assert info['checkpoint_count'] > 0
            assert info['checkpoints'][0]['completed']
            assert len({r['turn_id'] for r in info['checkpoints'] if r['turn_id']}) >= 2
            print('Saved checkpoint count:', info['checkpoint_count'])
            with open_checkpointer() as saver:
                config = {'configurable': {'thread_id': thread_id, 'checkpoint_ns': ''}}
                records = list(saver.list(config))
                for record in records:
                    values = record.checkpoint.get('channel_values', {})
                    assert not {'question', 'owner_sub', 'history', 'memory_context', 'attachment_passages', 'passages', 'answer', 'tool_result'} & values.keys(), values.keys()
                    assert secret not in repr(record)
                    assert 'Calculate 25 * 12' not in repr(record)
                    assert 'The result is 300.' not in repr(record)
            print('Checkpoint content minimization: PASS')
            other = inspect_checkpoints(build_thread_id(owner + '-other', conversation))
            assert other['checkpoint_count'] == 0
            print('Thread separation: PASS')
        finally:
            delete_checkpoints(thread_id)
        assert inspect_checkpoints(thread_id)['checkpoint_count'] == 0
        print('Checkpoint deletion: PASS')
    print('Persistent agent integration: PASS')
