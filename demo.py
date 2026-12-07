import json

from lab import ClassroomLab, load_example


def run_workday(lab, example):
    proofs = [lab.register(phrase)['proof'] for phrase in example['materials']]
    frozen = lab.freeze(example['first_edition'])
    rejected = lab.teacher('/freeze', {
        'edition_id': 'rejected', 'seats': {'A': ['M1'], 'B': ['absent']},
    }, expect=422)

    lab.control('A', hold_reply=True)
    delayed = lab.send('A-north', 'M2')
    lab.control('A', hold_reply=False)
    morning = lab.send('A-morning', 'M1')

    lab.control('B', hold_play=True)
    queued = lab.send('B-seat', 'C1', seat='B')
    stopped = lab.cancel('B-seat')
    lab.control('B', hold_play=False)
    lab.step('B')
    blocked = lab.seal()
    missing_record = lab.read(expect=404)
    held_lookup = lab.lookup('A-north')

    lab.restart()
    lab.device('/release-report', {'request_id': 'A-north'})
    collection = lab.teacher('/collect', {})
    north = lab.lookup('A-north')
    record = lab.seal()
    events = lab.events()

    lab.register(example['later_material'])
    later = lab.freeze(example['later_edition'])
    lab.restart()
    reread = lab.read()
    return {
        'proofs': proofs, 'frozen': frozen, 'rejected': rejected,
        'delayed': delayed, 'morning': morning, 'queued': queued, 'stopped': stopped,
        'blocked': blocked, 'missing_record': missing_record, 'held_lookup': held_lookup,
        'collection': collection, 'north': north, 'record': record, 'events': events,
        'later': later, 'reread': reread,
    }


def main():
    example = load_example()
    with ClassroomLab(example['seats']) as lab:
        result = run_workday(lab, example)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
