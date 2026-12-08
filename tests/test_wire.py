from io import BytesIO
import json
import unittest

from anchorrun.fit import Invalid
from anchorrun.wire import run
from anchorrun.wire.decode import MAX_LINE, decode, request_lines
from anchorrun.wire.session import Session


def message(op, **kw):
    return dict(op=op,batch='case',**kw)


def opening():
    return message('open',workers=[{'id':'a','min':-1,'max':1},{'id':'b','min':0,'max':0}],
                   anchors=[],probes=[{'worker':'a','sample':'red','local':10,'shared':False}],rollback='undo')


def route(name='first',worker='a'):
    return {'id':name,'worker':worker,'score':10,'limit':10,'side':'high'}


def wire(rows):
    return b''.join((json.dumps(row).encode()+b'\n' if isinstance(row,dict) else row) for row in rows)


class TestWire(unittest.TestCase):
    def session(self, rows):
        sink=BytesIO()
        code=run(BytesIO(wire(rows)),sink)
        return code,[json.loads(x) for x in sink.getvalue().splitlines()]

    def test_failed_offer_is_atomic(self):
        # TRAP-06
        code,rows=self.session([opening(),message('offer',routes=[route(),route('bad','missing')]),
                                message('status'),message('offer',routes=[route()]),
                                message('offer',routes=[route('new'),route()]),message('status')])
        self.assertEqual(code,2)
        self.assertEqual(rows[1]['error'],'worker')
        self.assertEqual(rows[2]['routes'],0)
        self.assertEqual(rows[3]['accepted'],1)
        self.assertEqual(rows[4]['error'],'duplicate')
        self.assertEqual(rows[5]['routes'],1)

    def test_open_is_validated_before_generation_changes(self):
        bad=opening();bad['workers'][0]['min']=4
        code,rows=self.session([bad,opening(),opening(),message('close'),opening()])
        self.assertEqual(code,2)
        self.assertEqual(rows[0]['error'],'range')
        self.assertEqual(rows[1]['generation'],1)
        self.assertEqual(rows[2]['error'],'busy')
        self.assertEqual(rows[3]['generation'],1)
        self.assertEqual(rows[4]['generation'],2)

    def test_line_failures_do_not_consume_next_message(self):
        code,rows=self.session([opening(),b'{' + b' '*(MAX_LINE+17)+b'\n', b'\xfe\n',
                                b'{"op":"bad","op":"bad"}\n',message('status')])
        self.assertEqual(code,2)
        self.assertEqual([r['error'] for r in rows[1:-1]],['length','json','duplicate'])
        self.assertEqual([r['line'] for r in rows[1:-1]],[2,3,4])
        self.assertEqual(rows[-1]['generation'],1)
        self.assertEqual(rows[-1]['routes'],0)

    def test_exact_line_limit_with_crlf_and_eof(self):
        row=b'{}'+b' '*(MAX_LINE-2)
        for suffix in (b'',b'\n',b'\r\n'):
            with self.subTest(suffix=suffix):
                self.assertEqual(list(request_lines(BytesIO(row+suffix))),[row])
                self.assertEqual(list(request_lines(BytesIO(row+b' '+suffix))),[None])
        self.assertEqual(decode(row),{})

    def test_unsupported_shapes_remain_rejected(self):
        bad_generations=message('complete',token='z',sample='red',reference=True)
        code,rows=self.session([opening(),b'null\n',message('missing'),bad_generations,
                                dict(message('issue'),extra=1),message('close')])
        self.assertEqual(code,2)
        self.assertEqual([r['error'] for r in rows[1:-1]],['shape','op','integer','shape'])
        self.assertEqual(rows[-1]['op'],'close')

    def test_report_order_and_repeated_selection(self):
        code,rows=self.session([opening(),message('offer',routes=[route('one','b'),route('two','b')]),
                                message('report',routes=['two','one','two'])])
        self.assertEqual(code,0)
        self.assertEqual([r['route'] for r in rows[-1]['reports']],['two','one','two'])
        self.assertTrue(all(r['state']=='enable' for r in rows[-1]['reports']))

    def test_unrecognized_batch_cannot_inject_result(self):
        s=Session()
        s.handle(opening())
        with self.assertRaises(Invalid) as out:
            s.handle({'op':'close','batch':'ignored'})
        self.assertEqual(out.exception.code,'batch')
        self.assertEqual(s.handle(message('status'))['batch'],'case')
