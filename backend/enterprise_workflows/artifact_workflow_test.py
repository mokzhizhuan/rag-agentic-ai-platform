"""Offline schema 5 compiler and real deterministic format tests."""
import copy
import csv
import io
import json
from unittest import TestCase
from .governed_tools_test import definition_four
from .execution_contracts import canonical_definition, execution_selection, approval_target, operations
from .artifact_workflow import FORMATS, MAX_BYTES
from .artifact_render import render, validate_payload


def definition_five(engine='langchain', fmt='json', transport='native', names=('calculator',), evaluate=True):
    spec = definition_four(engine, transport, names=names, evaluate=evaluate)
    spec['schema'] = 5
    synth = next(s for s in spec['steps'] if s['type']=='synthesize')
    spec['steps'].append({'id':'export_result','type':'artifact','format':fmt,
                         'inputs':{'answer':synth['id']+'.answer','approval':spec['steps'][1]['id']+'.approval'}})
    return spec


class ArtifactContractTests(TestCase):
    def test_all_frameworks_and_formats(self):
        for engine in ('custom','langchain','llamaindex','langgraph'):
            for fmt in FORMATS:
                with self.subTest(engine=engine,format=fmt):
                    spec=definition_five(engine,fmt,names=('calculator','knowledge_search','document_metadata'))
                    self.assertEqual(canonical_definition(spec),spec)
                    self.assertEqual(execution_selection(spec),{'engine':engine,'provider':'ollama'})
                    self.assertEqual(len(spec['steps']),8)
                    self.assertEqual(operations(spec)[-1],'artifact')
    def test_zero_tools_allowed_but_approval_mandatory(self):
        spec=definition_five(names=(),evaluate=False)
        self.assertEqual(operations(spec),('retrieve','approve','synthesize','artifact'))
        self.assertEqual(approval_target(spec,1)['workflow']['tools'],[])
        self.assertEqual(execution_selection(spec)['engine'],'langchain')
        spec['steps'].pop(1)
        with self.assertRaises(ValueError): canonical_definition(spec)

    def test_unsupported_formats(self):
        for fmt in ('auto','zip','html','python','video','image','../../etc/passwd',None,True,[]):
            with self.subTest(fmt=fmt), self.assertRaises(ValueError):
                canonical_definition(definition_five(fmt=fmt))
    def test_reject_extra_fields(self):
        spec=definition_five(); spec['steps'][-1]['filename']='../../escape.json'
        with self.assertRaises(ValueError): canonical_definition(spec)
    def test_reject_wrong_reference(self):
        spec=definition_five(); spec['steps'][-1]['inputs']['answer']='workflow.question'
        with self.assertRaises(ValueError): canonical_definition(spec)
    def test_reject_duplicate_step(self):
        spec=definition_five(); spec['steps'][-1]['id']=spec['steps'][0]['id']
        with self.assertRaises(ValueError): canonical_definition(spec)
    def test_reject_duplicate_export(self):
        spec=definition_five(); spec['steps'].append(copy.deepcopy(spec['steps'][-1]))
        with self.assertRaises(ValueError): canonical_definition(spec)
    def test_reject_unapproved_export(self):
        spec=definition_five(); spec['steps'].pop(1)
        with self.assertRaises(ValueError): canonical_definition(spec)
    def test_binding_changes_with_format(self):
        self.assertNotEqual(approval_target(definition_five(fmt='json'),1),approval_target(definition_five(fmt='word'),1))
    def test_legacy_schema_four_unchanged(self):
        spec=definition_four(); self.assertEqual(canonical_definition(spec),spec)


class ArtifactRenderTests(TestCase):
    data = {'question':'What is the authentication service?', 'answer':'Keycloak [1]',
            'sources':[{'document_id':1,'filename':'sample.txt'}], 'unicode':'测试 é',
            'formula':'=1+1','multiline':'one\ntwo'}
    def test_all_formats_render(self):
        for fmt in FORMATS:
            with self.subTest(fmt=fmt):
                payload=render(fmt,self.data); validate_payload(fmt,payload)
                self.assertLessEqual(len(payload),MAX_BYTES)
    def test_json_exact_source(self):
        self.assertEqual(json.loads(render('json',self.data)),self.data)
    def test_csv_formula_inert(self):
        cells=list(csv.reader(io.StringIO(render('csv',self.data).decode('utf-8-sig'))))
        self.assertIn(['formula',"'=1+1"],cells)
        from .artifact_render import spreadsheet_safe
        self.assertTrue(spreadsheet_safe('\ufeff=1+1').startswith("'"))
        self.assertTrue(spreadsheet_safe('＝1+1').startswith("'"))
    def test_excel_formula_inert(self):
        from openpyxl import load_workbook
        wb=load_workbook(io.BytesIO(render('excel',self.data)),read_only=True,data_only=False)
        try:
            self.assertFalse(any(c.data_type=='f' for row in wb.active.iter_rows() for c in row))
            self.assertIn(('formula','=1+1'),list(wb.active.values))
        finally: wb.close()
    def test_markdown_inert_indentation(self):
        result=render('markdown',{'answer':'<script>alert(1)</script>\n```'}).decode()
        self.assertTrue(all(line.startswith('    ') for line in result.splitlines()[2:]))
    def test_pdf_unicode_escapes(self):
        from pypdf import PdfReader
        text=''.join(p.extract_text() for p in PdfReader(io.BytesIO(render('pdf',self.data))).pages)
        self.assertIn(r'\u6d4b\u8bd5',text)
    def test_oversized_source_rejected(self):
        with self.assertRaises(ValueError): render('json',{'answer':'a'*50000})
    def test_oversized_payload_rejected(self):
        with self.assertRaises(ValueError): validate_payload('json',b'a'*(MAX_BYTES+1))
    def test_invalid_office_rejected(self):
        from zipfile import BadZipFile
        with self.assertRaises((ValueError,BadZipFile)): validate_payload('word',b'not office')
