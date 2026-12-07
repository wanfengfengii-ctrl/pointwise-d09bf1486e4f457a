import json
import unittest

from demo import run_workday
from lab import ClassroomLab, load_example


class WorkdayTests(unittest.TestCase):
    def test_workday(self):
        example = load_example()
        with ClassroomLab(example['seats']) as lab:
            result = run_workday(lab, example)
        proof = result['proofs'][1]
        self.assertEqual(result['proofs'][0]['missing_segments'], [[1, 1]])
        self.assertTrue(proof['ready'])
        self.assertEqual([p['phrase_id'] for p in proof['phrases']], ['M1', 'M2'])
        self.assertEqual(result['rejected']['error'], 'missing_phrase')
        self.assertEqual(result['delayed']['status'], 'pending')
        self.assertEqual(result['held_lookup']['status'], 'pending')
        self.assertEqual(result['queued']['status'], 'pending')
        self.assertEqual(result['stopped']['status'], 'cancelled')
        self.assertEqual(result['blocked']['unsettled'], ['A-north'])
        self.assertEqual(result['missing_record']['error'], 'record_not_found')
        self.assertIn('A-north', result['collection']['accepted'])
        self.assertEqual(result['north']['receipt']['receipt_id'], 'A:1')
        self.assertEqual(result['morning']['receipt']['receipt_id'], 'A:2')
        self.assertEqual(result['later']['seats']['A'][0]['text'], '南坡')
        self.assertEqual(result['record'], result['reread'])
        expected_events = [
            {'seat': 'A', 'request_id': 'A-north', 'sequence': 1, 'text': '北坡'},
            {'seat': 'A', 'request_id': 'A-morning', 'sequence': 2, 'text': '早安'},
        ]
        expected_review = {
            'A': {'covered': ['M1', 'M2'], 'missing': [], 'receipts': ['A:1', 'A:2']},
            'B': {'covered': [], 'missing': ['C1', 'C2'], 'receipts': []},
        }
        actual_review = {
            seat: {
                'covered': summary['covered'], 'missing': summary['missing'],
                'receipts': [play['receipt']['receipt_id'] for play in summary['played']],
            }
            for seat, summary in result['reread']['seats'].items()
        }
        self.assertEqual(result['events'], expected_events)
        self.assertEqual(actual_review, expected_review)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'p8',
            'input': {'edition': example['first_edition'], 'submitted': ['A-north', 'A-morning', 'B-seat'],
                      'cancelled': 'B-seat'},
            'expected': expected_events,
            'actual': result['events'],
            'downstream_expected': expected_review,
            'downstream_actual': actual_review,
            'code_paths': ['playout/execution.py', 'dispatch/results.py', 'review/attribution.py',
                           'review/coverage.py', 'review/seal.py', 'review/readback.py'],
            'oracle': '按设备推进次序手列甲席两次输出。乙席首词取消且次词未派，按原冻结次序手列两条缺播。',
        }, ensure_ascii=False, sort_keys=True))
