import unittest

from lab import ClassroomLab, load_example


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.sample = load_example()
        self.lab = self.enterContext(ClassroomLab(self.sample['seats']))
        for phrase in self.sample['materials']:
            self.lab.register(phrase)
        self.lab.freeze(self.sample['first_edition'])

    def test_unsettled(self):
        self.assertEqual(self.lab.send('confirmed', 'M1')['status'], 'played')
        self.lab.control('B', hold_ingress=True)
        self.assertEqual(self.lab.send('unknown', 'C2', seat='B')['status'], 'pending')
        pending = self.lab.seal()
        self.assertEqual(pending, {
            'record_id': 'close-R1', 'edition_id': 'R1', 'status': 'pending', 'unsettled': ['unknown'],
        })
        self.assertEqual(self.lab.read(expect=404)['error'], 'record_not_found')
        self.lab.control('B', hold_ingress=False)
        self.lab.step('B')
        self.lab.teacher('/collect', {})
        record = self.lab.seal()
        self.assertEqual(record['status'], 'sealed')
        self.assertEqual(record['seats']['B']['covered'], ['C2'])
        self.assertEqual(record['seats']['B']['missing'], ['C1'])
        self.assertEqual(self.lab.read(), record)

    def test_coverage_and_readback(self):
        previous = self.lab.freeze({'edition_id': 'R0', 'seats': {'A': ['M1']}})
        self.assertEqual(previous['edition_id'], 'R0')
        self.assertEqual(self.lab.send('previous', 'M1', edition_id='R0')['receipt']['sequence'], 1)
        first = self.lab.send('north', 'M2')
        second = self.lab.send('morning', 'M1')
        repeated = self.lab.send('north-again', 'M2')
        self.lab.control('B', hold_play=True)
        self.lab.send('stop', 'C1', seat='B')
        self.assertEqual(self.lab.cancel('stop')['status'], 'cancelled')
        self.lab.control('B', hold_play=False)
        self.assertEqual(self.lab.step('B')['played'], [])
        record = self.lab.seal()
        seats = record['seats']
        self.assertEqual(seats['A']['covered'], ['M1', 'M2'])
        self.assertEqual(seats['A']['missing'], [])
        self.assertEqual(seats['B'], {'language': '粤语', 'played': [], 'covered': [], 'missing': ['C1', 'C2']})
        actual = seats['A']['played']
        self.assertEqual([(play['text'], play['sequence'], play['source']['segment']) for play in actual],
                         [('北坡', 2, 2), ('早安', 3, 1), ('北坡', 4, 2)])
        self.assertEqual([play['receipt'] for play in actual],
                         [reply['receipt'] for reply in (first, second, repeated)])
        self.assertEqual(self.lab.events('B'), [])
        self.lab.register(self.sample['later_material'])
        self.lab.freeze(self.sample['later_edition'])
        self.lab.restart()
        self.assertEqual(self.lab.read(), record)
        later = self.lab.send('south', 'M3', edition_id='R2')
        self.assertEqual((later['use']['code'], later['receipt']['text'], later['receipt']['sequence']),
                         (0, '南坡', 5))
        self.assertEqual(self.lab.read(), record)
        self.assertEqual(self.lab.seal(), record)
        conflict = self.lab.teacher('/seal', {'record_id': 'close-R1', 'edition_id': 'R2'}, expect=409)
        self.assertEqual(conflict['error'], 'record_conflict')
