import unittest

from lab import ClassroomLab, load_example


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.sample = load_example()
        self.lab = self.enterContext(ClassroomLab(self.sample['seats']))

    def seed(self):
        for phrase in self.sample['materials']:
            self.lab.register(phrase)

    def test_seat_editions(self):
        self.seed()
        first = self.lab.freeze(self.sample['first_edition'])
        self.lab.register(self.sample['later_material'])
        second = self.lab.freeze(self.sample['later_edition'])
        self.assertEqual([(p['text'], p['segment'], p['position']) for p in first['seats']['A']],
                         [('早安', 1, 1), ('北坡', 2, 2)])
        self.assertEqual([(p['text'], p['language']) for p in first['seats']['B']],
                         [('請坐', '粤语'), ('慢慢講', '粤语')])
        self.assertEqual([(p['text'], p['segment'], p['position']) for p in second['seats']['A']],
                         [('南坡', 3, 1), ('早安', 1, 2)])
        self.assertEqual([p['phrase_id'] for p in second['seats']['B']], ['C2', 'C1'])
        self.assertEqual(self.lab.teacher('/edition', query={'edition_id': 'R1'}), first)
        self.assertEqual(self.lab.teacher('/edition', query={'edition_id': 'R2'}), second)

    def test_missing_phrase(self):
        self.seed()
        first = self.lab.freeze(self.sample['first_edition'])
        reply = self.lab.teacher('/freeze', {
            'edition_id': 'R2', 'seats': {'A': ['M2'], 'B': ['absent']},
        }, expect=422)
        self.assertEqual(reply['error'], 'missing_phrase')
        self.assertEqual(self.lab.teacher('/edition', query={'edition_id': 'R2'}, expect=404)['error'],
                         'edition_not_found')
        self.assertEqual(self.lab.send('invalid', 'M2', edition_id='R2', expect=404)['error'],
                         'edition_not_found')
        self.assertEqual(self.lab.send('invalid', 'C1', seat='B', edition_id='R2', expect=404)['error'],
                         'edition_not_found')
        self.assertEqual(self.lab.teacher('/edition', query={'edition_id': 'R1'}), first)
        self.assertEqual(self.lab.send('old', 'M2')['receipt']['text'], '北坡')
        second = self.lab.freeze({'edition_id': 'R2', 'seats': {'A': ['M2'], 'B': ['C1']}})
        self.assertEqual([second['seats'][seat][0]['phrase_id'] for seat in ('A', 'B')], ['M2', 'C1'])

    def test_proof_order_and_slot_conflict(self):
        self.assertFalse(self.lab.teacher('/proof', query={'language': '普通话'})['ready'])
        second, first = self.sample['materials'][:2]
        draft = self.lab.register(second)['proof']
        self.assertEqual(draft['missing_segments'], [[1, 1]])
        self.assertFalse(draft['ready'])
        self.assertEqual(self.lab.teacher('/freeze', {
            'edition_id': 'incomplete', 'seats': {'A': ['M2']},
        }, expect=422)['error'], 'proof_incomplete')
        proof = self.lab.register(first)['proof']
        self.assertTrue(proof['ready'])
        self.assertEqual(proof['missing_segments'], [])
        self.assertEqual([(p['phrase_id'], p['text']) for p in proof['phrases']], [('M1', '早安'), ('M2', '北坡')])
        conflict = {**first, 'phrase_id': 'H1', 'text': '晚安'}
        self.assertEqual(self.lab.teacher('/register', conflict, expect=409)['error'], 'phrase_conflict')
        blank = {**first, 'phrase_id': 'blank', 'segment': 3, 'text': '  '}
        self.assertEqual(self.lab.teacher('/register', blank, expect=400)['error'], 'invalid_input')
        self.assertEqual(self.lab.teacher('/proof', query={'language': '普通话'}), proof)

    def test_restart_preserves_teacher_changes(self):
        self.seed()
        extra = {'phrase_id': 'LOCAL', 'language': '普通话', 'segment': 3, 'text': ' 本班補語 '}
        self.lab.register(extra)
        first = self.lab.freeze({'edition_id': 'R1', 'seats': {'A': ['LOCAL', 'M1']}})
        self.lab.seats['A'] = '粤语'
        self.lab.restart()
        self.assertEqual(self.lab.teacher('/edition', query={'edition_id': 'R1'}), first)
        persisted = self.lab.teacher('/proof', query={'language': '普通话'})['phrases'][-1]
        self.assertEqual(persisted, extra)
        self.assertEqual(self.lab.send('old-edition', 'LOCAL')['receipt']['text'], extra['text'])
        later = self.lab.freeze({'edition_id': 'R2', 'seats': {'A': ['C2']}})
        self.assertEqual(later['seats']['A'][0]['language'], '粤语')
        for bad_seat, word, error in [('A', 'M1', 'language_mismatch'), ('Z', 'C2', 'unknown_seat')]:
            result = self.lab.teacher('/freeze', {
                'edition_id': 'R3', 'seats': {bad_seat: [word]},
            }, expect=422)
            self.assertEqual(result['error'], error)
