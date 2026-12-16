import json
from unittest import TestCase
from .planner import parse_decision, decision_schema
from .registry import InvalidDecision
from . import engine_test

class PlannerCompatibilityTests(TestCase):
    def test_observed_calculator(self):
        self.assertEqual(parse_decision('{"action":"calculator","arguments":{"expression":"25*12"}}'),
                         dict(action='tool',name='calculator',arguments={'expression':'25*12'}))
    def test_observed_knowledge(self):
        self.assertEqual(parse_decision('{"action":"knowledge_search","arguments":{"question":"Project Bluebird database and authentication service"}}')['name'], 'knowledge_search')
    def test_reject_unknown_or_extra(self):
        for obj in [dict(action='shell',arguments={}),dict(action='calculator',arguments={'expression':'2+2'},owner_sub='other'),dict(action='final',arguments={}),dict(action=[],arguments={})]:
            with self.subTest(obj=obj), self.assertRaises(InvalidDecision): parse_decision(json.dumps(obj))
    def test_reject_invalid_arguments(self):
        for args in [{'expression':'2+2','owner_sub':'other'}, {'question':'2+2'}, {'expression':' '}, {'expression':'x'*201}]:
            with self.subTest(args=args), self.assertRaises(InvalidDecision): parse_decision(json.dumps(dict(action='calculator',arguments=args)))
    def test_duplicate_alias_keys(self):
        with self.assertRaises(InvalidDecision): parse_decision('{"action":"calculator","arguments":{"expression":"2+2","expression":"3+3"}}')
    def test_schema_closed(self):
        schema=decision_schema()
        self.assertEqual(len(schema['oneOf']),3)
        for variant in schema['oneOf']:
            self.assertFalse(variant['additionalProperties'])
            self.assertEqual(set(variant['required']),set(variant['properties']))
            if 'arguments' in variant['properties']:
                self.assertFalse(variant['properties']['arguments']['additionalProperties'])
    def test_controller_compatibility(self):
        case=engine_test.EngineTests(); s=case.make(['{"action":"calculator","arguments":{"expression":"25*12"}}','{"action":"final"}'],tool=lambda n,a,o:'300')
        case.drive(s)
        self.assertEqual((s['status'],s['tool_call_count'],s['model_call_count']),('completed',1,3))
        self.assertEqual(s['tool_history'][0]['output'],'300')
