import unittest

from anchorrun.fit import Anchor, Fit, Invalid, Route, Worker
from anchorrun.fit.model import Match


def workers(*items):
    return {name: Worker(name,lo,hi) for name,lo,hi in items}


class TestFit(unittest.TestCase):
    def test_pinned_chain_is_independent_of_input_order(self):
        # TRAP-31
        snapshot=workers(('ref',0,0),('a',-10,10),('b',-10,10),('c',-10,10))
        anchors=[Anchor('a','b',10,14),Anchor('c','b',19,18),Anchor('a','ref',13,10)]
        for order in (anchors,anchors[::-1],anchors[1:]+anchors[:1]):
            with self.subTest(order=order):
                fit=Fit(dict(reversed(list(snapshot.items()))),order)
                for worker,bias in {'ref':0,'a':3,'b':7,'c':8}.items():
                    row=fit.compare(Route(worker,worker,17+bias,17,True)).public()
                    self.assertEqual(row,{'route':worker,'worker':worker,'low':17,'high':17,'state':'enable'})

    def test_conflicting_cycle_rejects_snapshot(self):
        # TRAP-32
        snap=workers(('a',-20,20),('b',-20,20),('c',-20,20))
        cycle=[Anchor('a','b',10,11),Anchor('b','c',9,10),Anchor('c','a',0,0)]
        with self.assertRaises(Invalid) as out:
            Fit(snap,cycle)
        self.assertEqual(out.exception.code,'anchors')
        self.assertIn('conflicting',str(out.exception))
        with self.assertRaisesRegex(Invalid,'conflicting'):
            Fit(snap,[Anchor('a','a',8,9)])

    def test_anchor_with_nonexistent_worker(self):
        snap=workers(('a',-1,1))
        with self.assertRaises(Invalid) as out:
            Fit(snap,[Anchor('a','absent',2,7)])
        self.assertEqual(out.exception.code,'worker')
        fit=Fit(snap,[])
        with self.assertRaises(Invalid) as out:
            fit.coordinate('absent')
        self.assertEqual(out.exception.code,'worker')

    def test_outside_initial_bounds_cannot_commit(self):
        fit=Fit(workers(('a',-2,3),('b',3,10)),[Anchor('a','b',13,17)])
        root,relative=fit.coordinate('b')
        self.assertEqual((root.floor,root.ceiling,relative),(-1,3,4))
        with self.assertRaises(Invalid) as out:
            fit.constrain('b',10,15)
        self.assertEqual(out.exception.code,'reference')
        self.assertEqual(fit.coordinate('b'),(root,relative))
        fit.constrain('b',10,7)
        root,relative=fit.coordinate('b')
        self.assertEqual((root.floor,root.ceiling,relative),(-1,-1,4))
        self.assertEqual(fit.compare(Route('x','a',6,6,True)).low,7)

    def test_worker_bounds_can_pin_all_neighbors(self):
        snap=workers(('a',5,9),('b',1,3),('c',20,23))
        fit=Fit(snap,[Anchor('a','b',30,26),Anchor('b','c',6,24)])
        component,relative=fit.coordinate('c')
        self.assertEqual((component.floor,component.ceiling,relative),(6,7,14))
        fit.constrain('c',800,780)
        component,relative=fit.coordinate('a')
        self.assertEqual((component.floor,component.ceiling,relative),(6,6,0))

    def test_inconsistent_bounds_without_cycle(self):
        snap=workers(('a',-2,2),('b',40,50))
        with self.assertRaises(Invalid) as out:
            Fit(snap,[Anchor('a','b',1,2)])
        self.assertEqual(out.exception.code,'anchors')
        self.assertIn('bounds',str(out.exception))

    def test_gate_boundary_uses_exact_integer(self):
        # TRAP-33
        i64=(1<<63)-1
        fit=Fit(workers(('a',-1,-1)),[])
        high=fit.compare(Route('high','a',i64-1,i64,True))
        low=fit.compare(Route('low','a',i64-1,i64,False))
        overflow=fit.compare(Route('over','a',i64,i64,True))
        self.assertEqual((high.low,high.high,high.state),(i64,i64,'enable'))
        self.assertEqual((low.low,low.high,low.state),(i64,i64,'hold'))
        self.assertEqual((overflow.low,overflow.high,overflow.state),(i64+1,i64+1,'enable'))

    def test_compare_keeps_exact_origin_interval_not_midpoint(self):
        # canonical = local - origin for every admitted origin
        fit=Fit(workers(('a',-2,3),('b',3,10)),[Anchor('a','b',13,17)])
        part,relative=fit.coordinate('b')
        self.assertEqual((part.floor,part.ceiling,relative),(-1,3,4))
        span=fit.compare(Route('x','b',20,17,True))
        self.assertEqual((span.low,span.high),(13,17))
        self.assertEqual(span.state,'unknown')
        pinned=fit.compare(Route('y','a',6,6,True))
        self.assertEqual((pinned.low,pinned.high,pinned.state),(3,7,'unknown'))

    def test_interval_gate_states_at_each_boundary(self):
        fit=Fit(workers(('a',-1,1)),[])
        rows={
            'on':Route('on','a',0,0,True),       # canonical -1..1 around limit 0
            'under':Route('under','a',0,2,True),
            'over':Route('over','a',0,-2,True),
            'low-on':Route('low-on','a',0,0,False),
        }
        wanted={'on':'unknown','under':'hold','over':'enable','low-on':'unknown'}
        for name,route in rows.items():
            with self.subTest(name=name):
                match=fit.compare(route)
                self.assertEqual((match.low,match.high),(-1,1))
                self.assertEqual(match.state,wanted[name])

    def test_gate_bounds_preserve_strict_low_side(self):
        for high,lo,hi,state in [(True,-1,0,'unknown'),(False,-1,0,'unknown'),
                                  (True,0,1,'enable'),(False,0,1,'hold'),
                                  (True,-2,-1,'hold'),(False,-2,-1,'enable')]:
            with self.subTest(high=high,lo=lo,hi=hi):
                row=Match(Route('x','w',5,0,high),'w',lo,hi)
                self.assertEqual(row.state,state)
                self.assertEqual(row.public()['state'],state)
