"""Workflow checks that observe the long-lived command's actual printed receipts."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
PY=[sys.executable,'-B']
CLI=[*PY,'-m','anchorrun']


def token(generation,batch):
    return sha256(json.dumps([generation,batch,'maybe','retry',200,False],separators=(',', ':')).encode()).hexdigest()


def event(op, batch, **payload):
    return dict(op=op,batch=batch,**payload)


def opening(batch, alias='prior'):
    return event('open',batch,workers=[{'id':'maybe','min':-9,'max':9}],anchors=[],rollback=alias,
                 probes=[{'worker':'maybe','sample':'retry','local':200,'shared':False}])


def offer(batch, route='primary'):
    return event('offer',batch,routes=[{'id':route,'worker':'maybe','score':21,'limit':21,'side':'high'}])


def run(rows):
    data=b''.join(x if isinstance(x,bytes) else json.dumps(x).encode('ascii')+b'\n' for x in rows)
    process=subprocess.run(CLI,input=data,capture_output=True,cwd=ROOT,timeout=15)
    return process,[json.loads(line) for line in process.stdout.splitlines()]


class TestRoundTrip(unittest.TestCase):
    def test_bad_reference_is_retryable_in_same_process(self):
        proof=token(1,'bay')
        cmd=[opening('bay'),offer('bay'),event('issue','bay'),
             event('complete','bay',token=proof,sample='retry',reference=211),
             event('issue','bay'),event('complete','bay',token=proof,sample='retry',reference=203),
             event('report','bay',routes=['primary']),event('complete','bay',token=proof,sample='retry',reference=203),
             event('close','bay')]
        process,rows=run(cmd)
        self.assertEqual(len(rows),len(cmd))
        self.assertEqual(process.returncode,2)
        self.assertFalse(process.stderr)
        self.assertEqual(rows[2]['probe']['token'],proof)
        self.assertEqual(rows[3]['error'],'reference')
        self.assertEqual(rows[4]['state'],'replay')
        self.assertEqual(rows[4]['probe'],rows[2]['probe'])
        self.assertEqual(rows[5]['state'],'completed')
        self.assertEqual(rows[6]['reports'],[{'route':'primary','worker':'maybe','state':'enable','low':24,'high':24}])
        self.assertEqual(rows[7]['state'],'replay')
        self.assertEqual(rows[-1]['rollback'],'prior')

    def test_batch_reuse_rejects_stale_completion(self):
        name='shadow'
        events=[]
        for gen in range(1,5):
            events.extend([opening(name),offer(name),event('issue',name),
                           event('complete',name,token=token(gen-1,name),sample='retry',reference=200),
                           event('complete',name,token=token(gen,name),sample='retry',reference=200),
                           event('close',name)])
        process,outputs=run(events)
        self.assertEqual(len(outputs),24)
        self.assertEqual(process.returncode,2)
        for gen in range(1,5):
            with self.subTest(gen=gen):
                a,b,c,d,e,f=outputs[(gen-1)*6:gen*6]
                self.assertEqual((a['generation'],f['generation']),(gen,gen))
                self.assertEqual(b['accepted'],1)
                self.assertEqual(c['probe']['token'],token(gen,name))
                self.assertEqual(d['error'],'stale')
                self.assertEqual(e['state'],'completed')
                self.assertEqual(f['counts'],{'enable':1,'hold':0,'unknown':0})

    def test_wrong_replay_id_preserves_live_rollback(self):
        name='shadow'
        process, rows=run([opening(name),offer(name),event('issue',name),
                           event('rollback',name,receipt='another'),event('status',name),
                           event('rollback',name,receipt='prior'),event('status',name),
                           event('issue',name),event('close',name)])
        self.assertEqual(process.returncode,2)
        self.assertEqual(rows[3]['error'],'receipt')
        self.assertEqual(rows[4]['rollback'],'prior')
        self.assertFalse(rows[4]['reverted'])
        self.assertEqual(rows[5]['state'],'restored')
        self.assertTrue(rows[6]['reverted'])
        self.assertEqual(rows[7]['error'],'reverted')
        self.assertEqual(rows[8]['counts'],{'enable':0,'hold':0,'unknown':0})

    def test_unavailable_rollback_does_not_discard_valid_receipt(self):
        name='escrow'
        start=opening(name,None)
        proof=token(1,name)
        process,rows=run([start,offer(name),event('issue',name),event('rollback',name,receipt='prior'),
                          event('complete',name,sample='retry',token=proof,reference=201),
                          event('report',name,routes=['primary'])])
        self.assertEqual(process.returncode,2)
        self.assertFalse(rows[2]['probe']['retained'])
        self.assertEqual(rows[3]['error'],'unavailable')
        self.assertEqual(rows[4]['state'],'completed')
        self.assertEqual(rows[5]['reports'][0]['low'],22)

    def test_bad_json_with_surrogates_and_trailing_record(self):
        name='after'
        bad=b'{"op":"open","batch":"bad\\ud800","workers":[],"anchors":[],"probes":[],"rollback":null}\n'
        problem=b'{"op":"close","batch":"after"} {"ignored": true}\n'
        process,rows=run([bad,opening(name),problem,event('close',name)])
        self.assertEqual(process.returncode,2)
        self.assertEqual(rows[0]['error'],'name')
        self.assertEqual(rows[1]['generation'],1)
        self.assertEqual(rows[2]['error'],'json')
        self.assertEqual(rows[3]['op'],'close')

    def test_delivered_spare_and_shared_preserve_request_shape(self):
        tools=[*PY,'tools/make-load.py']
        a=subprocess.check_output([*tools,'spare','--pairs','7','--bulk','2','--audit','4'],cwd=ROOT)
        b=subprocess.check_output([*tools,'shared','--pairs','7','--bulk','2','--audit','4'],cwd=ROOT)
        left=list(map(json.loads,a.splitlines()))
        right=list(map(json.loads,b.splitlines()))
        self.assertEqual(left[1:],right[1:])
        self.assertFalse(left[0]['probes'][0]['shared'])
        self.assertTrue(right[0]['probes'][0]['shared'])
        raw_a=subprocess.check_output(CLI,input=a,cwd=ROOT)
        raw_b=subprocess.check_output(CLI,input=b,cwd=ROOT)
        qa=list(map(json.loads,raw_a.splitlines()))
        qb=list(map(json.loads,raw_b.splitlines()))
        self.assertEqual(qa[-3]['probe']['worker'],'east-b')
        self.assertEqual(qb[-3]['probe']['worker'],'east-b')
        self.assertTrue(qa[-3]['probe']['retained'])
        self.assertFalse(qb[-3]['probe']['retained'])
        self.assertEqual(qa[-1]['rollback'],'last-good')
        self.assertIsNone(qb[-1]['rollback'])

    def test_packet_duplicate_does_not_replace_original_route(self):
        name='identity'
        good=offer(name)
        changed=offer(name)
        changed['routes'][0]['score']=1000
        process,rows=run([opening(name),good,changed,event('issue',name),
                          event('complete',name,token=token(1,name),sample='retry',reference=200),
                          event('report',name,routes=['primary'])])
        self.assertEqual(process.returncode,2)
        self.assertEqual(rows[2]['error'],'duplicate')
        self.assertEqual(rows[-1]['reports'][0]['low'],21)

    def test_close_reports_exact_zero_routes_without_opened_probe(self):
        process,rows=run([opening('small'),event('issue','small'),event('close','small')])
        self.assertEqual(process.returncode,0)
        self.assertEqual(rows[1]['state'],'no_probe')
        self.assertEqual(rows[2]['routes'],0)
        self.assertEqual(rows[2]['rollback'],'prior')
        self.assertEqual(rows[2]['counts'],{'enable':0,'hold':0,'unknown':0})

    def test_shadow_reports_exact_intervals_and_rejects_dominated_bulk(self):
        source=ROOT/'examples/shadow.ndjson'
        process=subprocess.run(CLI,input=source.read_bytes(),capture_output=True,cwd=ROOT,timeout=15)
        rows=[json.loads(line) for line in process.stdout.splitlines()]
        self.assertEqual(process.returncode,0)
        report={row['route']:row for row in rows[2]['reports']}
        self.assertEqual(report['east.00'],
                         {'route':'east.00','worker':'east','low':-1,'high':1,'state':'unknown'})
        self.assertTrue(all(row['state']=='unknown' for row in rows[2]['reports']))
        probe=rows[3]['probe']
        self.assertNotEqual(probe['worker'],'bulk')
        self.assertEqual(probe['guaranteed'],2)
        self.assertFalse(probe['retained'])

    def test_equal_cost_keeps_rollback_with_the_spare_east_probe(self):
        source=ROOT/'examples/equal-cost.ndjson'
        process=subprocess.run(CLI,input=source.read_bytes(),capture_output=True,cwd=ROOT,timeout=15)
        rows=[json.loads(line) for line in process.stdout.splitlines()]
        self.assertEqual(process.returncode,0)
        probe=rows[3]['probe']
        self.assertEqual((probe['worker'],probe['guaranteed'],probe['retained']),('east',1,True))

    def test_shadow_issue_then_complete_and_status_share_one_entry_point(self):
        name='shadow'
        events=[json.loads(line) for line in (ROOT/'examples/shadow.ndjson').read_bytes().splitlines()]
        probe=events[-1]  # issue request placeholder; real token comes from receipt
        process,rows=run(events)
        issued=rows[3]['probe']
        self.assertEqual(issued['worker'],'north')
        follow=[event('complete',name,token=issued['token'],sample=issued['sample'],reference=30),
                event('report',name,routes=['north.00','north.02']),
                event('status',name),event('close',name)]
        process,tail=run(events+follow)
        self.assertEqual(process.returncode,0)
        self.assertEqual(tail[4]['state'],'completed')
        states={row['route']:row['state'] for row in tail[5]['reports']}
        self.assertEqual(states,{'north.00':'hold','north.02':'enable'})
        self.assertEqual(tail[6]['counts'],{'enable':2,'hold':2,'unknown':7})
        self.assertIsNone(tail[6]['rollback'])
        self.assertEqual(tail[7]['rollback'],None)
