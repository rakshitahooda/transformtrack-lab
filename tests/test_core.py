import unittest
import numpy as np
from core import Instance, build_demo, build_catalog, infer_transition, make_mask

class TrackerTests(unittest.TestCase):
    def test_demo_exercises_one_split_and_merge(self):
        d=build_demo()
        self.assertEqual(d['summary']['splits'],1)
        self.assertEqual(d['summary']['merges'],1)
        self.assertEqual([e['kind'] for e in d['events']],['split','merge'])

    def test_catalog_includes_remote_and_usb_component_cases(self):
        cases={c['id']:c for c in build_catalog()['scenarios']}
        self.assertEqual(set(cases),{'mug','remote','usb'})
        self.assertTrue(any('AAA battery' in o['label'] for state in cases['remote']['states'] for o in state['objects']))
        self.assertTrue(any(o['label']=='Protective cap' for state in cases['usb']['states'] for o in state['objects']))
        for key in ('remote','usb'):
            self.assertEqual(len(cases[key]['states']),8)
            self.assertTrue(any(e['kind']=='split' for e in cases[key]['events']))
            self.assertTrue(any(e['kind']=='merge' for e in cases[key]['events']))

    def test_split_iou_is_mean_pair_iou(self):
        old=np.zeros((10,10),bool);old[2:8,2:8]=1
        a=np.zeros_like(old);a[2:8,2:5]=1
        b=np.zeros_like(old);b[2:8,5:8]=1
        e=infer_transition([Instance('whole','whole',old)],[Instance('a','a',a),Instance('b','b',b)])
        self.assertEqual(e[0]['kind'],'split')
        self.assertEqual(e[0]['score'],0.5)

    def test_merge_overlap(self):
        a=np.zeros((10,10),bool);a[2:8,2:5]=1
        b=np.zeros_like(a);b[2:8,5:8]=1
        e=infer_transition([Instance('a','a',a),Instance('b','b',b)],[Instance('whole','whole',a|b)])
        self.assertEqual(e[0]['kind'],'merge')
        self.assertEqual(len(e[0]['from']),2)

    def test_demo_has_temporal_track_ids_and_branch_alternatives(self):
        d=build_demo();states=d['states']
        self.assertEqual([o['id'] for o in states[0]['objects']],['T01'])
        self.assertEqual({o['id'] for o in states[3]['objects']},{'T01','T02'})
        self.assertEqual([o['id'] for o in states[7]['objects']],['T03'])
        branches=d['graph']['branches']
        self.assertEqual(sum(b['kind']=='split' and b['selected'] for b in branches),1)
        self.assertEqual(sum(b['kind']=='merge' and b['selected'] for b in branches),1)
        self.assertEqual(sum(not b['selected'] for b in branches),2)
        self.assertTrue(all(n['x'] is not None and n['y'] is not None for n in d['graph']['nodes']))

    def test_event_evidence_names_linked_tracks(self):
        d=build_demo()
        split=next(e for e in d['events'] if e['kind']=='split')
        self.assertEqual({x['to'] for x in split['evidence']},{'T01','T02'})
        self.assertTrue(all(x['pixels']>0 and 0<=x['iou']<=1 for x in split['evidence']))

    def test_masks(self):
        self.assertEqual(set(np.unique(make_mask(0))),{0,1})
        self.assertEqual(set(np.unique(make_mask(4))),{0,1})
        self.assertEqual(len(np.unique(make_mask(4))),2)

    def test_bad_frame(self):
        with self.assertRaises(ValueError):make_mask(8)
        with self.assertRaises(ValueError):make_mask(True)
        with self.assertRaises(ValueError):make_mask(1.5)
        with self.assertRaises(ValueError):make_mask("1")

    def test_infer_transition_rejects_bad_coverage_and_shapes(self):
        with self.assertRaises(ValueError):infer_transition([],[],min_coverage=-0.1)
        with self.assertRaises(ValueError):infer_transition([],[],min_coverage=1.1)
        with self.assertRaises(ValueError):infer_transition([],[],min_coverage=float('nan'))
        with self.assertRaises(ValueError):infer_transition([],[],min_coverage=True)
        a=np.zeros((4,4),bool); b=np.zeros((5,5),bool)
        with self.assertRaises(ValueError):infer_transition([Instance('a','a',a)],[Instance('b','b',b)])
        self.assertEqual(infer_transition([],[],min_coverage=0),[])
        self.assertEqual(infer_transition([],[],min_coverage=1),[])

    def test_infer_transition_rejects_duplicate_keys_and_non_2d_masks(self):
        a=np.zeros((4,4),bool); b=np.zeros((4,4),bool)
        with self.assertRaises(ValueError):infer_transition([Instance('a','a',a),Instance('a','again',b)],[Instance('c','c',b)])
        with self.assertRaises(ValueError):infer_transition([Instance('a','a',a)],[Instance('c','c',b),Instance('c','again',b)])
        volume=np.zeros((2,4,4),bool)
        with self.assertRaises(ValueError):infer_transition([Instance('a','a',volume)],[Instance('b','b',volume)])
        # The same key continuing across frames is a normal track, not a duplicate.
        a[0:2,:]=True
        self.assertEqual(infer_transition([Instance('a','a',a)],[Instance('a','a',a)]),[])

    def test_infer_transition_rejects_non_boolean_masks(self):
        good=np.zeros((4,4),bool); good[0:2,:]=True
        as_bytes=np.zeros((4,4),np.uint8); as_bytes[0:2,:]=1
        as_float=np.zeros((4,4),float); as_float[0:2,:]=1.0
        as_int=np.zeros((4,4),int); as_int[0:2,:]=1
        for bad in (as_bytes, as_float, as_int):
            with self.assertRaisesRegex(ValueError,"boolean arrays"):infer_transition([Instance('a','a',bad)],[Instance('b','b',good)])
            with self.assertRaisesRegex(ValueError,"boolean arrays"):infer_transition([Instance('a','a',good)],[Instance('b','b',bad)])
        self.assertEqual(infer_transition([Instance('a','a',good)],[Instance('a','a',good)]),[])

    def test_infer_transition_rejects_non_iterable_instance_groups(self):
        a=np.zeros((4,4),bool); inst=Instance('a','a',a)
        for bad in (None,42,"a-again",inst):
            with self.assertRaisesRegex(ValueError,"iterable of instances"):infer_transition(bad,[inst])
            with self.assertRaisesRegex(ValueError,"iterable of instances"):infer_transition([inst],bad)
        # One-shot iterables are consumed once and still work.
        self.assertEqual(infer_transition(iter([inst]),iter([inst])),[])

    def test_infer_transition_rejects_blank_keys_and_labels(self):
        a=np.zeros((4,4),bool); b=np.zeros((4,4),bool)
        # Blank or wrong-typed keys and labels now fail at construction.
        for key,label in ((' ','a'),('', 'a'),(1,'a'),(None,'a'),('a',' '),('a',''),('a',2)):
            with self.assertRaises(ValueError): Instance(key,label,a)
        # infer_transition still guards duck-typed objects that bypass Instance.
        class Fake:
            key=' '; label='a'; mask=a
        with self.assertRaises(ValueError): infer_transition([Fake()],[Instance('b','b',b)])
    def test_instance_rejects_bad_masks_at_construction(self):
        with self.assertRaisesRegex(ValueError,"boolean arrays"): Instance('a','a',np.zeros((4,4),np.uint8))
        with self.assertRaisesRegex(ValueError,"boolean arrays"): Instance('a','a',[[True,False],[False,True]])
        with self.assertRaises(ValueError): Instance('a','a',np.zeros((2,2,2),bool))
        good=Instance('a','a',np.zeros((4,4),bool))
        self.assertEqual(good.key,'a')

if __name__=='__main__':unittest.main()
