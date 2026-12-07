import unittest

from lab import ClassroomLab
from dictation_lab import CARDS, EDITION_ID, SEATS, seed


class DictationTestBase(unittest.TestCase):
    policy = 'defer'

    def setUp(self):
        self.lab = self.enterContext(ClassroomLab(SEATS, policy=self.policy))
        seed(self.lab)

    def install(self, dictation_id='D', *, cue_id='C', answer_id='M', seat='A',
                edition_id=EDITION_ID, expect=200):
        return self.lab.install_dictation({
            'dictation_id': dictation_id, 'edition_id': edition_id, 'seat': seat,
            'cue_id': cue_id, 'answer_id': answer_id,
        }, expect=expect)

    def start(self, dictation_id='D', body=None, *, expect=200):
        return self.lab.start_dictation(body or {'dictation_id': dictation_id}, expect=expect)

    def answer(self, dictation_id='D', answer_request_id='answer-D', answer='北坡', *, expect=200):
        return self.lab.answer_dictation({
            'dictation_id': dictation_id,
            'answer_request_id': answer_request_id,
            'answer': answer,
        }, expect=expect)

    def collect(self, dictation_id='D', *, expect=200):
        return self.lab.collect_dictation(dictation_id, expect=expect)

    def send(self, request_id, phrase_id, *, seat='A', edition_id=EDITION_ID):
        return self.lab.send(request_id, phrase_id, seat=seat, edition_id=edition_id)

    def freeze_two_seats(self):
        self.lab.register({'phrase_id': 'CB', 'language': '粤语', 'segment': 1, 'text': '請寫北坡'})
        self.lab.register({'phrase_id': 'MB', 'language': '粤语', 'segment': 2, 'text': '北坡'})
        self.lab.freeze({
            'edition_id': 'R2',
            'seats': {'A': [key for key, _ in CARDS], 'B': ['CB', 'MB']},
        })


class RegistrationTests(DictationTestBase):
    def test_install_returns_policy_and_installed(self):
        reply = self.install()
        self.assertEqual(reply, {'dictation_id': 'D', 'policy': 'defer', 'installed': True})
        self.assertEqual(self.lab.read_dictation('D'),
                         {'dictation_id': 'D', 'policy': 'defer', 'status': 'pending'})

    def test_cards_must_come_from_same_frozen_edition_and_seat(self):
        self.assertEqual(self.install('D1', edition_id='nope', expect=404)['error'],
                         'edition_not_found')
        self.assertEqual(self.install('D2', seat='Z', expect=404)['error'], 'seat_not_found')
        self.assertEqual(self.install('D3', cue_id='nope', expect=404)['error'], 'card_not_found')
        self.assertEqual(self.install('D4', answer_id='nope', expect=404)['error'], 'card_not_found')

    def test_cue_and_answer_text_must_differ_even_for_distinct_cards(self):
        reply = self.install('D5', cue_id='M', answer_id='N', expect=409)
        self.assertEqual(reply['error'], 'identical_text')

    def test_one_dictation_per_edition_and_seat(self):
        self.install()
        reply = self.install('D-other', expect=409)
        self.assertEqual(reply['error'], 'dictation_seat_taken')

    def test_same_id_same_params_is_idempotent_and_changed_params_conflict(self):
        first = self.install()
        self.assertEqual(self.install(), first)
        conflict = self.install(answer_id='U', expect=409)
        self.assertEqual(conflict['error'], 'dictation_conflict')

    def test_missing_fields_and_bad_types_are_400(self):
        reply = self.lab.install_dictation({'dictation_id': 'D9'}, expect=400)
        self.assertEqual(reply['error'], 'invalid_input')

    def test_separate_seats_of_same_edition_each_get_one_dictation(self):
        self.freeze_two_seats()
        self.lab.install_dictation({
            'dictation_id': 'DA', 'edition_id': 'R2', 'seat': 'A',
            'cue_id': 'C', 'answer_id': 'M',
        })
        self.assertEqual(
            self.lab.install_dictation({
                'dictation_id': 'DB', 'edition_id': 'R2', 'seat': 'B',
                'cue_id': 'CB', 'answer_id': 'MB',
            })['installed'], True,
        )


class CueAndAnswerTests(DictationTestBase):
    def test_cue_uses_shared_seat_sequence_and_appears_in_events(self):
        self.install()
        receipt = self.start()['cue_receipt']
        self.assertEqual(receipt, {
            'dictation_id': 'D', 'seat': 'A', 'sequence': 1,
            'text': '请写与南坡相对的地名',
        })
        self.assertEqual(self.lab.events('A'), [{
            'dictation_id': 'D', 'seat': 'A', 'sequence': 1,
            'text': '请写与南坡相对的地名',
        }])
        # ordinary plays continue the same sequence
        played = self.send('plain', 'U')['receipt']
        self.assertEqual(played['sequence'], 2)

    def test_start_replay_returns_first_cue_receipt(self):
        self.install()
        first = self.start()
        self.lab.restart()
        self.assertEqual(self.start(), first)
        self.assertEqual(len(self.lab.events('A')), 1)

    def test_unknown_dictation_and_seat_mismatch(self):
        self.assertEqual(self.start('nope', expect=404)['error'], 'dictation_not_found')
        self.install()
        self.assertEqual(self.start(body={'dictation_id': 'D', 'seat': 'B'}, expect=409)['error'],
                         'seat_conflict')

    def test_device_rejects_seat_it_does_not_serve(self):
        self.install()
        reply = self.start(body={'dictation_id': 'D', 'seat': 'Z'}, expect=422)
        self.assertEqual(reply['error'], 'unknown_seat')

    def test_answer_requires_listening_first(self):
        self.install()
        reply = self.answer(expect=409)
        self.assertEqual(reply['error'], 'out_of_order')

    def test_first_answer_wins_and_replay_returns_its_receipt(self):
        self.install()
        self.start()
        receipt = self.answer()['answer_receipt']
        self.assertEqual(receipt, {
            'dictation_id': 'D', 'seat': 'A',
            'answer_request_id': 'answer-D', 'answer': '北坡',
        })
        self.assertEqual(self.answer(answer_request_id='other', answer='早安', expect=409)['error'],
                         'answer_conflict')
        # same answer request id replays the original first receipt verbatim
        self.assertEqual(self.answer(answer='changed text')['answer_receipt'], receipt)

    def test_blank_paper_uses_null_and_empty_string_is_rejected(self):
        self.install()
        self.start()
        self.assertEqual(self.answer(answer=None)['answer_receipt']['answer'], None)
        self.lab.freeze({
            'edition_id': 'RB',
            'seats': {'A': [key for key, _ in CARDS]},
        })
        self.lab.install_dictation({
            'dictation_id': 'D2', 'edition_id': 'RB', 'seat': 'A',
            'cue_id': 'C', 'answer_id': 'M',
        })
        self.start('D2')
        self.assertEqual(
            self.lab.answer_dictation(
                {'dictation_id': 'D2', 'answer_request_id': 'a2', 'answer': ''}, expect=400,
            )['error'], 'invalid_input')
        self.assertEqual(
            self.lab.answer_dictation(
                {'dictation_id': 'D2', 'answer_request_id': 'a2'}, expect=400,
            )['error'], 'invalid_input')

    def test_answer_keeps_original_text_without_trimming(self):
        self.install()
        self.start()
        receipt = self.answer(answer='  北坡  ')['answer_receipt']
        self.assertEqual(receipt['answer'], '  北坡  ')
        self.assertEqual(self.collect()['status'], 'incorrect')


class DeferPolicyTests(DictationTestBase):
    policy = 'defer'

    def test_revealing_ordinary_item_is_deferred_until_answer(self):
        self.install()
        self.start()
        self.lab.control('A', hold_play=True)
        self.assertEqual(self.send('X', 'N')['status'], 'pending')
        self.assertEqual(self.send('Y', 'U')['status'], 'pending')
        self.lab.control('A', hold_play=False)
        first = self.lab.step('A')
        # only the unrelated Y may speak; X is held back
        self.assertEqual([r['request_id'] for r in first['played']], ['Y'])
        self.answer()
        second = self.lab.step('A')
        self.assertEqual([r['request_id'] for r in second['played']], ['X'])
        self.assertEqual(
            [(e.get('request_id') or e['dictation_id']) for e in self.lab.events('A')],
            ['D', 'Y', 'X'],
        )
        result = self.collect()
        self.assertEqual(result['status'], 'correct')

    def test_deferred_item_can_still_be_cancelled(self):
        self.install()
        self.start()
        self.lab.control('A', hold_play=True)
        self.send('X', 'N')
        self.send('Y', 'U')
        self.lab.control('A', hold_play=False)
        self.lab.step('A')
        self.assertEqual(self.lab.cancel('X')['status'], 'cancelled')
        self.answer()
        self.assertEqual(self.lab.step('A')['played'], [])

    def test_in_transit_delivery_is_deferred_once_it_reaches_the_queue(self):
        self.install()
        self.lab.control('A', hold_ingress=True, hold_play=True)
        self.assertEqual(self.send('X', 'N')['status'], 'pending')
        self.start()
        self.lab.control('A', hold_ingress=False, hold_play=False)
        self.assertEqual(self.lab.step('A')['played'], [])
        self.answer()
        self.assertEqual([r['request_id'] for r in self.lab.step('A')['played']], ['X'])
        self.assertEqual(self.collect()['status'], 'correct')

    def test_ordinary_play_before_cue_never_defers_or_reveals(self):
        self.install()
        self.assertEqual(self.send('early', 'N')['status'], 'played')
        self.start()
        self.answer()
        self.assertEqual(self.collect()['status'], 'correct')


class MultipleDictationsTests(DictationTestBase):
    policy = 'defer'

    def test_two_editions_on_one_seat_keep_independent_windows(self):
        self.install('D1')
        self.lab.freeze({
            'edition_id': 'R2',
            'seats': {'A': [key for key, _ in CARDS]},
        })
        self.lab.install_dictation({
            'dictation_id': 'D2', 'edition_id': 'R2', 'seat': 'A',
            'cue_id': 'C', 'answer_id': 'U',
        })
        self.start('D1')
        self.start('D2')
        self.lab.control('A', hold_play=True)
        self.send('reveal-M', 'N')
        self.send('reveal-U', 'U', edition_id='R2')
        self.lab.control('A', hold_play=False)
        self.assertEqual(self.lab.step('A')['played'], [])
        self.lab.answer_dictation({
            'dictation_id': 'D1', 'answer_request_id': 'a1', 'answer': '北坡',
        })
        # D1 is settled, so its revealing card speaks; D2's window still holds 早安 back
        self.assertEqual(
            [r['request_id'] for r in self.lab.step('A')['played']], ['reveal-M'])
        self.lab.answer_dictation({
            'dictation_id': 'D2', 'answer_request_id': 'a2', 'answer': None,
        })
        self.assertEqual(
            [r['request_id'] for r in self.lab.step('A')['played']], ['reveal-U'])
        self.assertEqual(self.collect('D1')['status'], 'correct')
        self.assertEqual(self.collect('D2')['status'], 'blank')
        self.lab.restart()
        self.assertEqual(self.collect('D1')['status'], 'correct')
        self.assertEqual(self.collect('D2')['status'], 'blank')
        self.assertEqual(len(self.lab.events('A')), 4)


class SpoilPolicyTests(DictationTestBase):
    policy = 'spoil'

    def test_first_matching_live_play_spoils_dictation_even_with_another_card_id(self):
        self.install()
        self.start()
        played = self.send('X', 'N')['receipt']  # N is a different card, same text
        self.assertEqual(played['text'], '北坡')
        self.assertEqual(self.answer(expect=409)['error'], 'dictation_spoiled')
        result = self.collect()
        self.assertEqual(result['status'], 'spoiled')
        self.assertEqual(result['cue_receipt']['sequence'], 1)
        self.assertEqual(result['reveal_receipt'], played)

    def test_unrelated_play_does_not_spoil(self):
        self.install()
        self.start()
        self.send('Y', 'U')
        self.answer()
        self.assertEqual(self.collect()['status'], 'correct')

    def test_valid_first_answer_beats_later_revealing_play(self):
        self.install()
        self.start()
        self.lab.control('A', hold_play=True)
        self.send('X', 'N')
        self.answer()
        self.lab.control('A', hold_play=False)
        self.lab.step('A')
        result = self.collect()
        self.assertEqual(result['status'], 'correct')
        self.assertNotIn('reveal_receipt', result)

    def test_other_seat_play_never_reveals(self):
        self.freeze_two_seats()
        self.lab.install_dictation({
            'dictation_id': 'DA', 'edition_id': 'R2', 'seat': 'A',
            'cue_id': 'C', 'answer_id': 'M',
        })
        self.start('DA')
        self.send('B1', 'MB', seat='B', edition_id='R2')
        self.assertEqual(
            self.lab.answer_dictation(
                {'dictation_id': 'DA', 'answer_request_id': 'a', 'answer': '北坡'},
            )['answer_receipt']['answer'], '北坡')
        self.assertEqual(self.collect('DA')['status'], 'correct')


class GradingTests(DictationTestBase):
    def _grade(self, answer, expected, edition_id):
        self.lab.freeze({
            'edition_id': edition_id,
            'seats': {'A': [key for key, _ in CARDS]},
        })
        self.lab.install_dictation({
            'dictation_id': 'DG-' + edition_id, 'edition_id': edition_id, 'seat': 'A',
            'cue_id': 'C', 'answer_id': 'M',
        })
        self.start('DG-' + edition_id)
        self.lab.answer_dictation({
            'dictation_id': 'DG-' + edition_id,
            'answer_request_id': 'a-' + edition_id, 'answer': answer,
        })
        result = self.collect('DG-' + edition_id)
        self.assertEqual(result['status'], expected)
        return result

    def test_correct_incorrect_and_blank(self):
        correct = self._grade('北坡', 'correct', 'RG1')
        self.assertEqual(correct['answer_receipt']['answer'], '北坡')
        self._grade('南山', 'incorrect', 'RG2')
        blank = self._grade(None, 'blank', 'RG3')
        self.assertIsNone(blank['answer_receipt']['answer'])

    def test_collect_stays_pending_without_device_facts_and_repeats_after_settlement(self):
        self.install()
        self.assertEqual(self.collect()['status'], 'pending')
        self.start()
        self.assertEqual(self.collect()['status'], 'pending')  # no answer or reveal yet
        self.answer()
        settled = self.collect()
        self.lab.restart()
        self.assertEqual(self.collect(), settled)
        self.assertEqual(self.lab.read_dictation('D')['status'], 'correct')

    def test_query_is_read_only_and_unknown_id_is_404(self):
        self.install()
        self.start()
        self.answer()
        self.assertEqual(self.lab.read_dictation('D')['status'], 'pending')
        self.collect()
        self.assertEqual(self.lab.read_dictation('D')['status'], 'correct')
        self.assertEqual(self.lab.read_dictation('absent', expect=404)['error'],
                         'dictation_not_found')
        self.assertEqual(self.collect('absent', expect=404)['error'], 'dictation_not_found')


class OfflineTests(DictationTestBase):
    def test_device_serves_cue_and_answer_while_teacher_is_stopped(self):
        self.install()
        self.lab.control('A', hold_play=True)
        self.send('X', 'N')
        self.lab.restart_teacher()
        cue = self.start()
        answer = self.answer()
        self.lab.control('A', hold_play=False)
        self.lab.step('A')  # deferred X resumes after the first answer
        self.lab.restart()
        result = self.collect()
        self.assertEqual(result['status'], 'correct')
        self.assertEqual(result['cue_receipt'], cue['cue_receipt'])
        self.assertEqual(result['answer_receipt'], answer['answer_receipt'])

    def test_install_reports_unconfirmed_and_can_be_resumed(self):
        from contextlib import ExitStack

        from dispatch.http_service import create_teacher_server
        from lesson.drafts import SeatDirectory

        body = {
            'dictation_id': 'D', 'edition_id': EDITION_ID, 'seat': 'A',
            'cue_id': 'C', 'answer_id': 'M',
        }
        self.lab.teacher_stack.close()
        self.lab.teacher_stack = ExitStack()
        dead = create_teacher_server(
            self.lab.directory / 'teacher.sqlite', SeatDirectory(SEATS),
            'http://127.0.0.1:9', policy='defer',
        )
        self.lab.teacher_url = self.lab._run(dead, self.lab.teacher_stack)
        self.assertEqual(self.lab.install_dictation(body)['installed'], False)
        self.lab.restart()
        self.assertEqual(self.lab.install_dictation(body)['installed'], True)


if __name__ == '__main__':
    unittest.main()
