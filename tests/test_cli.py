from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
PY=[sys.executable,'-B']
ENTRY=[*PY,'-m','anchorrun']


def invoke(argv,data=None):
    return subprocess.run(argv,cwd=ROOT,input=data,capture_output=True,timeout=15)


class TestCli(unittest.TestCase):
    def test_pinned_example_from_stdin_and_path(self):
        sample=ROOT/'examples/pinned.ndjson'
        file=invoke([*ENTRY,str(sample)])
        pipe=invoke([*ENTRY,'-'],sample.read_bytes())
        no_arg=invoke(ENTRY,sample.read_bytes().rstrip(b'\n'))
        self.assertEqual([p.returncode for p in (file,pipe,no_arg)],[0,0,0])
        self.assertEqual(file.stdout,pipe.stdout)
        self.assertEqual(file.stdout,no_arg.stdout)
        before=list(map(json.loads,file.stdout.splitlines()))
        self.assertEqual(before[2]['reports'][0]['state'],'enable')
        self.assertEqual(before[2]['reports'][0]['low'],3)
        self.assertEqual(before[-1]['counts']['enable'],1)

    def test_cli_error_codes_and_recovery(self):
        result=invoke([*ENTRY,'examples/bad-anchor.ndjson'])
        self.assertEqual(result.returncode,2)
        self.assertFalse(result.stderr)
        lines=list(map(json.loads,result.stdout.splitlines()))
        self.assertEqual(lines[0]['error'],'anchors')
        self.assertEqual(lines[1]['generation'],1)
        self.assertEqual(lines[2]['op'],'close')
        failed=invoke([*ENTRY,'absent.ndjson'])
        self.assertEqual(failed.returncode,1)
        self.assertFalse(failed.stdout)
        self.assertTrue(failed.stderr)

    def test_help_and_empty_input(self):
        help_result=invoke([*ENTRY,'--help'])
        self.assertEqual(help_result.returncode,0)
        self.assertIn(b'newline-delimited',help_result.stdout)
        result=invoke(ENTRY,b'')
        self.assertEqual((result.returncode,result.stdout,result.stderr),(0,b'',b''))

    def test_load_tool_varies_packets_but_keeps_same_routes(self):
        calls=[[*PY,'tools/make-load.py','spare','--pairs','3','--bulk','5','--audit','4','--packet',i] for i in ('2','4')]
        outputs=[invoke(c) for c in calls]
        self.assertTrue(all(out.returncode==0 for out in outputs))
        decoded=[list(map(json.loads,out.stdout.splitlines())) for out in outputs]
        self.assertNotEqual(len(decoded[0]),len(decoded[1]))
        flattened=[[(r['id'],r['score']) for e in entries if e['op']=='offer' for r in e['routes']] for entries in decoded]
        self.assertEqual(flattened[0],flattened[1])
        run=[invoke(ENTRY,o.stdout) for o in outputs]
        self.assertEqual(run[0].stdout.splitlines()[-5:],run[1].stdout.splitlines()[-5:])

    def test_delivered_tool_hashes_and_checks_real_stream(self):
        source='examples/pinned.ndjson'
        delivered=invoke([*ENTRY,source])
        checked=invoke([*PY,'tools/check-receipts.py',source],delivered.stdout)
        self.assertEqual(checked.returncode,0,checked.stderr)
        summary=json.loads(checked.stdout)
        self.assertEqual(summary['total'],5)
        self.assertEqual(summary['operations']['close'],1)
        self.assertEqual(summary['sha256'],sha256(delivered.stdout).hexdigest())
        truncated=invoke([*PY,'tools/check-receipts.py',source],delivered.stdout[:-10])
        self.assertEqual(truncated.returncode,1)
        self.assertIn(b'incomplete',truncated.stderr)

    def test_delivered_tool_rejects_out_of_order_replies(self):
        source='examples/pinned.ndjson'
        raw=invoke([*ENTRY,source]).stdout.splitlines(keepends=True)
        content=b''.join(raw[1:2]+raw[0:1]+raw[2:])
        analyzed=invoke([*PY,'tools/check-receipts.py',source],content)
        self.assertEqual(analyzed.returncode,1)
        self.assertIn(b'operation',analyzed.stderr)
