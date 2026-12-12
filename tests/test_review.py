"""Run from the TruckMath repo with python path/to/check_backend.py -v.
No provider calls. All test data and caches are temporary or inside this review folder.
"""
import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch
from types import SimpleNamespace

sys.path.insert(0, str(Path.cwd()))
import app
import engine
import rules
import retrieval

PACK = Path(__file__).resolve().parent / 'review_fixtures'
DATA = json.loads((PACK / 'TruckMath-UI-Examples.json').read_text())
CASES = DATA['cases']
FIRST = CASES['change_menu']
EVENT = DATA['events']['events'][0]


def proof(item):
    return {"A": "\n".join(q["quote"] for q in item["evidence"]), "B": ""}


class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root/'data').mkdir()
        self.idx = root/'data'/'events.json'
        self.idx.write_text(json.dumps(DATA['events']))
        self.http = app.app.test_client()
        for p in (patch.object(app,'ROOT',root), patch.object(retrieval,'CACHE',root/'cache'),
                  patch.object(app,'CHECKS',{}), patch.object(app.app.logger,'disabled', True),
                  patch.object(retrieval,'_client',side_effect=AssertionError('unexpected Tavily call')),
                  patch('anthropic.Anthropic',side_effect=AssertionError('unexpected Claude call'))):
            p.start()
            self.addCleanup(p.stop)

    def post(self, item=None, req=None, sources=None):
        if item is None:
            item = FIRST['check']['response']
        if req is None:
            req = FIRST['check']['request']
        fetched = dict(sources=proof(item) if sources is None else sources,
                       mode='saved', fetched_at=item['checked_at'])
        with patch.object(retrieval,'fetch',return_value=fetched), patch.object(
                rules,'analyze',return_value=rules.Analysis.model_validate(item)):
            return self.http.post('/api/check',json=req)

    def test_event_index(self):
        self.assertEqual(self.http.get('/api/events').json, DATA['events'])

    def test_missing_index(self):
        self.idx.unlink()
        r = self.http.get('/api/events')
        self.assertEqual((r.status_code,r.is_json),(503,True))

    def test_corrupt_index(self):
        self.idx.write_text('bad json')
        r = self.http.post('/api/check',json=FIRST['check']['request'])
        self.assertEqual((r.status_code,r.is_json),(503,True))

    def test_contract_all_layouts(self):
        for name, case in CASES.items():
            with self.subTest(case=name):
                chk = case['check']
                result = self.post(chk['response'],chk['request'])
                self.assertEqual(result.status_code,200)
                val=result.json
                self.assertEqual(set(val),set(chk['response']))
                self.assertEqual(val['event_id'],chk['request']['event_id'])
                for field in ('status','addon_rule','fee_cents','deposit_cents'):
                    self.assertEqual(val[field],chk['response'][field])
                check_id=val['check_id']
                if not case['quotes']:
                    self.assertEqual(self.http.post('/api/quote',json={'check_id':check_id}).status_code,409)
                with patch.object(retrieval,'fetch') as f, patch.object(rules,'analyze') as a:
                    for pair in case['quotes']:
                        inp={**pair['request'],'check_id':check_id,'fee_cents':1}
                        r=self.http.post('/api/quote',json=inp)
                        self.assertEqual(r.status_code,200)
                        self.assertEqual(r.json,pair['response'])
                    a.assert_not_called()
                    f.assert_not_called()

    def test_wrong_cents(self):
        out=self.post({**FIRST['check']['response'],'fee_cents':650})
        self.assertEqual(out.json['status'],'verify')
        self.assertIsNone(out.json['fee_cents'])
        self.assertEqual(self.http.post('/api/quote',json={'check_id':out.json['check_id']}).status_code,409)

    def test_shortened_price(self):
        obj=deepcopy(FIRST['check']['response'])
        src=proof(obj)
        obj['evidence'][1]['quote']='Food Trailer/Truck | $65'
        obj['fee_cents']=6500
        self.assertEqual(self.post(obj,sources=src).json['status'],'verify')

    def test_incorrect_space(self):
        req={**FIRST['check']['request'],'length_ft':30}
        self.assertEqual(self.post(req=req).json['status'],'verify')

    def test_other_footprints(self):
        for size,fee in [(30,700),(40,800),(50,850)]:
            req={**FIRST['check']['request'],'length_ft':size}
            obj=deepcopy(FIRST['check']['response'])
            obj['evidence'][1]['quote']=f'Up to 10x{size} food truck ${fee}.00'
            obj['fee_cents']=fee*100
            result=self.post(obj,req).json
            self.assertEqual(result['status'],'change_menu')
            inp={**FIRST['quotes'][0]['request'],'check_id':result['check_id']}
            self.assertEqual(self.http.post('/api/quote',json=inp).json['needed_main'],fee//5)

    def test_explicit_zero_space_fee(self):
        obj=deepcopy(FIRST['check']['response'])
        obj['evidence'][1]['quote']='Food truck space $0.00'
        obj['fee_cents']=0
        self.assertEqual(self.post(obj).json['fee_cents'],0)

    def test_application_price_only(self):
        obj=deepcopy(FIRST['check']['response'])
        obj['evidence'][1]['quote']='Food truck application fee $0.00'
        obj['fee_cents']=0
        self.assertEqual(self.post(obj).json['status'],'verify')

    def test_deposit_mismatch(self):
        obj={**FIRST['check']['response'],'deposit_cents':100}
        self.assertIsNone(self.post(obj).json['deposit_cents'])

    def test_unverified_ban(self):
        val=self.post(sources={'A': FIRST['check']['response']['evidence'][1]['quote']}).json
        self.assertNotIn('cannot sell',val['reason'])
        self.assertEqual((val['status'],val['addon_rule']),('conditional','unknown'))
        self.assertEqual(val['conditions'],[])

    def test_bad_types(self):
        for k,v in [('event_id',[]),('length_ft',[]),('check_id',{}),('refresh','false')]:
            with self.subTest(key=k):
                url='/api/quote' if k=='check_id' else '/api/check'
                result=self.http.post(url,json={**FIRST['check']['request'],k:v})
                self.assertEqual((result.status_code,result.is_json),(400,True))

    def test_nonpositive_and_fractional(self):
        valid=self.post().json
        for k,v in [('main_cents',0),('main_count',-1),('addon_count',True),('main_count',0.5)]:
            body={**FIRST['quotes'][0]['request'], 'check_id':valid['check_id'],k:v}
            self.assertEqual(self.http.post('/api/quote',json=body).status_code,400)

    def test_expired_id(self):
        self.assertEqual(self.http.post('/api/quote',json={'check_id':'expired'}).status_code,404)

    def test_extract_when_search_incomplete(self):
        for raw in (True,False):
            client=Mock()
            app_result={'url':EVENT['application_url'],('raw_content' if raw else 'content'):'Truck application fee $0'}
            client.search.return_value={'results':[app_result,{'url':EVENT['event_url'],'raw_content':'$10 admission'}]}
            client.extract.return_value={'results':[{'url':EVENT['application_url'],'raw_content':'Vendor truck space $650'}]}
            with patch.object(retrieval,'_client',return_value=client):
                a=retrieval.fetch(EVENT,refresh=True)
                self.assertIn('$650',a['sources']['A'])
                self.assertEqual(retrieval.fetch(EVENT)['mode'],'saved')
                self.assertEqual(client.search.call_count,1)
                self.assertEqual(client.extract.call_count,1)

    def test_long_page(self):
        excerpt=retrieval.excerpt('booth details '*1200+'food truck $650',limit=12000)
        self.assertIn('$650',excerpt)
        self.assertLessEqual(len(excerpt),12000)

    def test_model_payload(self):
        client=Mock()
        client.messages.parse.return_value=SimpleNamespace(parsed_output=rules.Analysis.model_validate(FIRST['check']['response']))
        req=FIRST['check']['request']
        rules.analyze(EVENT,req,proof(FIRST['check']['response']),client=client)
        kwargs=client.messages.parse.call_args.kwargs
        self.assertIs(kwargs['output_format'],rules.Analysis)
        text=kwargs['messages'][0]['content']
        self.assertIn('Lemonade',text)
        self.assertIn('$650',text)
        self.assertNotIn('main_cents',text)
        self.assertNotIn('main_count',text)

    def test_outage(self):
        with patch.object(retrieval,'fetch',side_effect=retrieval.RetrievalError()):
            self.assertEqual(self.http.post('/api/check',json=FIRST['check']['request']).status_code,503)
        with patch.object(retrieval,'fetch',return_value={'sources':{}}),patch.object(rules,'analyze',side_effect=ValueError()):
            self.assertEqual(self.http.post('/api/check',json=FIRST['check']['request']).status_code,503)

if __name__ == '__main__':
    unittest.main()
