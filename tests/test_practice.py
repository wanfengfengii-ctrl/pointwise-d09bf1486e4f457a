import unittest

from lab import ClassroomLab, load_example


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.sample = load_example()
        self.lab = self.enterContext(ClassroomLab(self.sample['seats']))
        for phrase in self.sample['materials']:
            self.lab.register(phrase)
        self.lab.freeze(self.sample['first_edition'])

    def test_normal_play(self):
        self.lab.control('A', hold_play=True)
        first = self.lab.send('north', 'M2')
        second = self.lab.send('morning', 'M1')
        self.assertEqual([first['status'], second['status']], ['pending', 'pending'])
        self.assertEqual([first['use']['code'], second['use']['code']], [0, 1])
        self.assertEqual(self.lab.events('A'), [])
        self.lab.control('A', hold_play=False)
        advanced = self.lab.step('A')
        self.assertEqual([(r['text'], r['sequence']) for r in advanced['played']], [('北坡', 1), ('早安', 2)])
        self.assertEqual(self.lab.teacher('/collect', {})['accepted'], ['north', 'morning'])
        self.assertEqual(self.lab.lookup('north')['receipt'], advanced['played'][0])
        self.assertEqual(self.lab.lookup('morning')['receipt'], advanced['played'][1])
        self.assertEqual(self.lab.events('A'), [
            {'seat': 'A', 'request_id': 'north', 'sequence': 1, 'text': '北坡'},
            {'seat': 'A', 'request_id': 'morning', 'sequence': 2, 'text': '早安'},
        ])

    def test_changed_request(self):
        played = self.lab.send('fixed', 'M1')
        self.assertEqual(played['status'], 'played')
        self.assertEqual(self.lab.send('fixed', 'M2', expect=409)['error'], 'request_conflict')
        self.assertEqual(self.lab.send('not-listed', 'C1', expect=422)['error'], 'outside_edition')
        self.assertEqual(self.lab.lookup('fixed'), played)
        self.assertEqual(self.lab.send('fixed', 'M1'), played)
        self.assertEqual([event['text'] for event in self.lab.events()], ['早安'])

    def test_lost_reply(self):
        self.lab.control('A', hold_reply=True)
        first = self.lab.send('lost', 'M2')
        self.assertEqual(first['status'], 'pending')
        self.assertIsNone(first['receipt'])
        actual = self.lab.events('A')
        self.assertEqual(actual, [{'seat': 'A', 'sequence': 1, 'text': '北坡', 'request_id': 'lost'}])
        self.assertEqual(self.lab.lookup('lost'), first)
        self.assertEqual(self.lab.teacher('/collect', {})['accepted'], [])
        self.lab.restart()
        self.assertEqual(self.lab.lookup('lost'), first)
        self.assertEqual(self.lab.send('lost', 'M1', expect=409)['error'], 'request_conflict')
        retried = self.lab.send('lost', 'M2')
        self.assertEqual((retried['status'], retried['receipt']['receipt_id'], retried['receipt']['text']),
                         ('played', 'A:1', '北坡'))
        self.lab.device('/release-report', {'request_id': 'lost'})
        self.assertEqual(self.lab.teacher('/collect', {})['accepted'], ['lost'])
        self.assertEqual(self.lab.lookup('lost'), retried)
        self.assertEqual(self.lab.events('A'), actual)

    def test_cancel_before_play(self):
        self.lab.control('A', hold_play=True)
        waiting = self.lab.send('stop', 'M2')
        self.assertEqual(waiting['status'], 'pending')
        cancelled = self.lab.cancel('stop')
        self.assertEqual(cancelled['status'], 'cancelled')
        self.assertIsNone(cancelled['receipt'])
        self.lab.restart()
        self.lab.control('A', hold_play=False)
        self.assertEqual(self.lab.step('A')['played'], [])
        late = self.lab.device('/device', {'action': 'send', 'seat': 'A', 'use': waiting['use']})
        self.assertEqual(late, cancelled)
        self.assertEqual(self.lab.send('stop', 'M2'), cancelled)
        self.assertEqual(self.lab.lookup('stop'), cancelled)
        self.assertEqual(self.lab.events(), [])

    def test_cancellation_before_device_acceptance(self):
        self.lab.control('A', hold_ingress=True)
        self.assertEqual(self.lab.send('in-transit', 'M1')['status'], 'pending')
        self.assertEqual(self.lab.cancel('in-transit')['status'], 'cancelled')
        self.lab.restart()
        advanced = self.lab.step('A', 'in-transit')
        self.assertEqual(advanced, {'delivered': ['in-transit'], 'played': []})
        self.assertEqual(self.lab.events('A'), [])

    def test_play_wins(self):
        self.lab.control('A', hold_reply=True)
        self.assertEqual(self.lab.send('first', 'M1')['status'], 'pending')
        outcome = self.lab.cancel('first')
        self.assertEqual((outcome['status'], outcome['receipt']['receipt_id']), ('played', 'A:1'))
        self.assertEqual(self.lab.cancel('first'), outcome)
        self.assertEqual(self.lab.lookup('first'), outcome)
        self.assertEqual(self.lab.send('first', 'M1'), outcome)
        self.assertEqual(len(self.lab.events('A')), 1)
        absent = self.lab.teacher('/cancel', {'request_id': 'absent'}, expect=404)
        self.assertEqual(absent['error'], 'exercise_not_found')

    def test_seat_eligibility(self):
        used = self.lab.send('valid', 'M1')['use']
        wrong = self.lab.device('/device', {'action': 'send', 'seat': 'B', 'use': used}, expect=422)
        self.assertEqual(wrong['error'], 'wrong_seat')
        stale = {**used, 'request_id': 'stale', 'phrase_id': 'M2', 'segment': 2, 'position': 2, 'text': '北坡'}
        rejected = self.lab.device('/device', {'action': 'send', 'seat': 'A', 'use': stale}, expect=409)
        self.assertEqual(rejected['error'], 'stale_use')
        self.assertEqual(self.lab.events('B'), [])
        self.assertEqual([event['request_id'] for event in self.lab.events('A')], ['valid'])

    def test_scoped_pause_leaves_other_work_executable(self):
        self.lab.control('A', hold_ingress=True)
        old = self.lab.send('paused', 'M2')
        other = self.lab.send('next-code', 'M1')
        self.assertEqual((old['use']['code'], other['use']['code']), (0, 1))
        self.assertEqual(self.lab.send('other-seat', 'C1', seat='B')['status'], 'played')
        self.lab.step('A', 'next-code')
        self.lab.teacher('/collect', {})
        self.assertEqual(self.lab.lookup('paused')['status'], 'pending')
        self.assertEqual(self.lab.lookup('next-code')['receipt']['text'], '早安')
        self.assertEqual([event['text'] for event in self.lab.events('A')], ['早安'])
