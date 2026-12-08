import unittest

from anchorrun.fit import Anchor, Invalid, Route, Worker
from anchorrun.release import Batch, Probe


def live(shared=False, rollback='old', generation=1):
    workers={'open':Worker('open',-10,10), 'fixed':Worker('fixed',0,0)}
    return Batch('batch',generation,workers,[],[Probe('open','sample',40,shared)],rollback)


def trial(batch):
    batch.add([Route('x','open',20,20,True),Route('y','open',20,20,False)])
    return batch


class TestRelease(unittest.TestCase):
    def test_repeat_issue_and_completion(self):
        # TRAP-35
        batch=trial(live())
        first=batch.issue()
        self.assertEqual(first['state'],'issued')
        self.assertEqual(first['probe']['worker'],'open')
        self.assertTrue(first['probe']['retained'])
        replay=batch.issue()
        self.assertEqual(replay,dict(first,state='replay'))
        token=first['probe']['token']
        self.assertEqual(batch.complete(token,'sample',42),'completed')
        self.assertEqual(batch.complete(token,'sample',42),'replay')
        self.assertEqual(batch.report(['y','x'])[1]['state'],'enable')
        self.assertEqual(batch.report(['y','x'])[0]['state'],'hold')
        with self.assertRaises(Invalid) as out:
            batch.complete(token,'sample',43)
        self.assertEqual(out.exception.code,'conflict')

    def test_failed_completion_leaves_pending(self):
        batch=trial(live())
        probe=batch.issue()['probe']
        token=probe['token']
        states=[('0'*64,'sample',40,'stale'),(token,'other',40,'sample'),(token,'sample',99,'reference')]
        for code,sample,score,wanted in states:
            with self.subTest(wanted=wanted),self.assertRaises(Invalid) as out:
                batch.complete(code,sample,score)
            self.assertEqual(out.exception.code,wanted)
            self.assertIsNone(batch.resolved)
            self.assertEqual(batch.issue()['probe'],probe)
        self.assertEqual(batch.complete(token,'sample',50),'completed')
        self.assertEqual(batch.report(['x'])[0]['low'],30)

    def test_shared_check_consumes_rollback_before_reply(self):
        batch=trial(live(shared=True))
        self.assertEqual(batch.tally()['rollback'],'old')
        probe=batch.issue()['probe']
        self.assertFalse(probe['retained'])
        self.assertIsNone(batch.tally()['rollback'])
        with self.assertRaises(Invalid) as out:
            batch.restore('old')
        self.assertEqual(out.exception.code,'unavailable')
        self.assertEqual(batch.complete(probe['token'],'sample',40),'completed')

    def test_restored_batch_cannot_be_resurrected(self):
        batch=trial(live())
        probe=batch.issue()['probe']
        with self.assertRaises(Invalid) as out:
            batch.restore('wrong-old')
        self.assertEqual(out.exception.code,'receipt')
        self.assertEqual(batch.restore('old'),'restored')
        with self.assertRaises(Invalid) as out:
            batch.complete(probe['token'],'sample',40)
        self.assertEqual(out.exception.code,'stale')
        self.assertEqual(batch.tally(),{'routes':2,'counts':{'enable':0,'hold':0,'unknown':0},
                                       'rollback':None,'reverted':True})
        with self.assertRaises(Invalid) as out:
            batch.report(['x'])
        self.assertEqual(out.exception.code,'reverted')

    def test_generation_binds_repeated_names(self):
        a,b=trial(live(generation=4)),trial(live(generation=5))
        earlier=a.issue()['probe']['token']
        later=b.issue()['probe']['token']
        self.assertNotEqual(earlier,later)
        with self.assertRaises(Invalid) as out:
            b.complete(earlier,'sample',40)
        self.assertEqual(out.exception.code,'stale')
        self.assertEqual(b.complete(later,'sample',40),'completed')

    def test_missing_candidate_keeps_batch_open(self):
        batch=live()
        batch.add([Route('known','fixed',13,13,True)])
        self.assertEqual(batch.issue(),{'state':'no_probe','probe':None})
        self.assertIsNone(batch.issued)
        self.assertEqual(batch.tally()['rollback'],'old')
        batch.add([Route('new','open',13,13,True)])
        self.assertEqual(batch.issue()['state'],'issued')
        with self.assertRaises(Invalid) as out:
            batch.add([Route('late','open',15,10,True)])
        self.assertEqual(out.exception.code,'closed')

    def test_pinned_samples_are_not_available(self):
        snap={'a':Worker('a',-3,6),'b':Worker('b',0,0)}
        batch=Batch('name',3,snap,[Anchor('a','b',10,7)],[Probe('a','sample',5,True)],None)
        batch.add([Route('route','a',8,5,True)])
        self.assertEqual(batch.tally()['counts'],{'enable':1,'hold':0,'unknown':0})
        self.assertEqual(batch.issue(),{'state':'no_probe','probe':None})
