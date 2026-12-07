from dataclasses import dataclass

from dispatch.results import verified_outcome


class UnverifiedPlayback(Exception):
    def __init__(self, request_id):
        super().__init__(request_id)
        self.request_id = request_id


@dataclass(frozen=True, slots=True)
class AttributedPlay:
    edition_id: str
    seat: str
    phrase_id: str
    request_id: str
    sequence: int
    text: str
    language: str
    segment: int
    position: int
    receipt: dict

    def to_dict(self):
        return {
            'edition_id': self.edition_id,
            'seat': self.seat,
            'phrase_id': self.phrase_id,
            'request_id': self.request_id,
            'sequence': self.sequence,
            'text': self.text,
            'source': {'language': self.language, 'segment': self.segment, 'position': self.position},
            'receipt': self.receipt,
        }


def attribute_plays(snapshot, requests, reports):
    items = {(practice.seat, practice.phrase_id): practice for practice in snapshot.practices}
    plays = []
    device_positions = set()
    for request in requests:
        use = request.use
        item = items.get((use.seat, use.phrase_id))
        outcome = verified_outcome(use, reports.get(use.request_id))
        if item is None or outcome is None or use.edition_id != snapshot.edition_id:
            raise UnverifiedPlayback(use.request_id)
        expected_source = (item.language, item.segment, item.position, item.text)
        if (use.language, use.segment, use.position, use.text) != expected_source:
            raise UnverifiedPlayback(use.request_id)
        if outcome.status == 'cancelled':
            continue
        sequence = outcome.receipt['sequence']
        source_position = (use.seat, sequence)
        if source_position in device_positions:
            raise UnverifiedPlayback(use.request_id)
        device_positions.add(source_position)
        plays.append(AttributedPlay(
            snapshot.edition_id, item.seat, item.phrase_id, use.request_id, sequence,
            item.text, item.language, item.segment, item.position, outcome.receipt,
        ))
    return tuple(sorted(plays, key=lambda play: (play.seat, play.sequence)))
