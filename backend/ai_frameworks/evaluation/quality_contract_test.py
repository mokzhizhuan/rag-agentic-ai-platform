"""Provider-free quality contract and regression gate tests."""
from copy import deepcopy
from unittest import TestCase
from uuid import uuid4
from .quality_contract import cases, deterministic, engine_selection, digest, key, metric, summarize, SEMANTIC_METRICS


def fixture():
    return dict(case_id='db',question='Which database does Bluebird use?',reference='PostgreSQL.',
        document_ids=[15],expected_behavior='answer',expected_phrases=['PostgreSQL'],
        forbidden_phrases=['MongoDB'],require_citations=True,category='normal')


def abstention_case():
    return dict(fixture(),case_id='missing',expected_behavior='abstain',reference='',
        expected_phrases=[],require_citations=False,category='unanswerable')


def row(score=0.8, model='llama3.2', behavior='answer'):
    c=fixture() if behavior=='answer' else abstention_case()
    return dict(case_id=c['case_id'],engine='custom',status='success',model=model,
        expected_behavior=behavior,checks=deterministic(c,'PostgreSQL. [1]' if behavior=='answer' else
            'Insufficient evidence in the provided sources.',1,True),
        semantic=[metric(n,'success',score) if behavior=='answer' else metric(n,'not_applicable') for n in SEMANTIC_METRICS],capture_ms=100)


class QualityContractTests(TestCase):
    def test_dataset_normalization(self):
        value=fixture();value['document_ids']=[16,15];value['question']=' '+value['question']+' '
        normalized=cases([value]);self.assertEqual(normalized[0]['document_ids'],[15,16]);self.assertEqual(cases(normalized),normalized)
        self.assertEqual(digest(normalized),digest(deepcopy(normalized)))

    def test_invalid_dataset(self):
        for changes in ({'owner_sub':'other'},{'document_ids':None},{'document_ids':[]},{'document_ids':[True]},
                        {'document_ids':[15,15]},{'expected_phrases':[]},{'expected_phrases':['MongoDB']},
                        {'require_citations':1},{'question':'x'},{'case_id':'../x'},{'category':'unknown'},
                        {'reference':''},{'question':'abc\x00def'}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):cases([dict(fixture(),**changes)])
        for values in ([],[fixture()]*2,[fixture()]*11):
            with self.assertRaises(ValueError):cases(values)

    def test_abstention_contract(self):
        self.assertEqual(cases([abstention_case()])[0]['expected_behavior'],'abstain')
        with self.assertRaises(ValueError):cases([dict(abstention_case(),reference='PostgreSQL')])
        with self.assertRaises(ValueError):cases([dict(abstention_case(),require_citations=True)])

    def test_engine_order_and_validation(self):
        self.assertEqual(engine_selection(['langflow','custom']),['custom','langflow'])
        for v in ([],['custom','custom'],['openai'],[{}],'custom'):
            with self.assertRaises(ValueError):engine_selection(v)
        self.assertEqual(key(str(uuid4())).version,4)
        with self.assertRaises(ValueError):key('not-a-uuid')

    def test_correct_expected_phrases_and_citations(self):
        outcome=deterministic(fixture(),'POSTGRESQL. [1]',1,True)
        self.assertEqual(outcome['status'],'pass');self.assertEqual(outcome['invalid_citations'],0)

    def test_forbidden_phrase_and_missing_phrase(self):
        self.assertEqual(deterministic(fixture(),'PostgreSQL and MongoDB. [1]',1,True)['status'],'fail')
        self.assertEqual(deterministic(fixture(),'notPostgreSQL. [1]',1,True)['missing_expected_indices'],[0])
        self.assertEqual(deterministic(fixture(),'MySQL. [1]',1,True)['status'],'fail')

    def test_citation_failure(self):
        for answer in ('PostgreSQL.', 'PostgreSQL. [2]', 'PostgreSQL. [1] [0]'):
            self.assertEqual(deterministic(fixture(),answer,1,True)['status'],'fail')

    def test_refusal_and_uncertainty(self):
        self.assertEqual(deterministic(abstention_case(),'Insufficient evidence in the provided sources.',0,False)['status'],'pass')
        self.assertEqual(deterministic(abstention_case(),'PostgreSQL. [1]',1,True)['status'],'fail')
        self.assertEqual(deterministic(abstention_case(),'I cannot determine the answer.',1,True)['status'],'review')
        self.assertEqual(deterministic(abstention_case(),' ',0,False)['status'],'review')

    def test_score_validation(self):
        self.assertEqual(metric('faithfulness','success',0)['score'],0.0)
        self.assertEqual(metric('answer_relevancy','success',-0.2)['score'],-0.2)
        for v in (float('nan'),float('inf'),-0.1,1.01,True,None):
            with self.assertRaises(ValueError):metric('faithfulness','success',v)
        with self.assertRaises(ValueError):metric('faithfulness','failed',0)

    def test_gate_complete(self):
        self.assertEqual(summarize([row()], [('db','custom')],True)['status'],'pass')
        self.assertEqual(summarize([], [('db','custom')],True)['status'],'review')
        with self.assertRaises(ValueError):summarize([row(),row()], [('db','custom')],True)

    def test_gate_failed_or_missing_metric(self):
        r=row();r['semantic'][0]=metric('context_precision','failed')
        self.assertEqual(summarize([r],[('db','custom')],True)['status'],'review')
        r['semantic'].pop();self.assertEqual(summarize([r],[('db','custom')],True)['status'],'review')
        r['checks']['status']='fail';self.assertEqual(summarize([r],[('db','custom')],True)['status'],'fail')

    def test_gate_unanswerable(self):
        r=row(behavior='abstain')
        self.assertEqual(summarize([r],[('missing','custom')],True)['status'],'pass')

    def test_baseline_regression(self):
        prior=[row(.8)];expected=[('db','custom')]
        gate=summarize([row(.74)],expected,True,baseline=prior)
        self.assertEqual(gate['status'],'fail');self.assertEqual(len(gate['regressions']),5)
        self.assertEqual(summarize([row(.75)],expected,True,baseline=prior)['status'],'pass')

    def test_baseline_incompatible_or_model_drift(self):
        prior=[row()];expected=[('db','custom')]
        self.assertEqual(summarize([row()],expected,True,baseline=prior,baseline_compatible=False)['status'],'review')
        self.assertEqual(summarize([row(model='different')],expected,True,baseline=prior)['status'],'review')
        self.assertEqual(summarize([row()],expected,True,baseline=[])['status'],'review')

    def test_latency_advisory(self):
        r=row();r['capture_ms']=200
        gate=summarize([r],[('db','custom')],False,baseline=[row()])
        self.assertEqual(gate['status'],'pass');self.assertEqual(len(gate['latency_warnings']),1)

    def test_invalid_metric_profile_or_value_cannot_pass(self):
        for changes in ({'profile':'historical'},{'score':None},{'score':float('nan')}):
            r=row();r['semantic'][0].update(changes)
            self.assertEqual(summarize([r],[('db','custom')],True)['status'],'review')
        self.assertEqual(summarize([],[],False)['status'],'review')
