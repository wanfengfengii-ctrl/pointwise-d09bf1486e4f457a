from dataclasses import dataclass

from review.attribution import AttributedPlay


@dataclass(frozen=True, slots=True)
class SeatCoverage:
    language: str
    played: tuple[AttributedPlay, ...]
    covered: tuple[str, ...]
    missing: tuple[str, ...]

    def to_dict(self):
        return {
            'language': self.language,
            'played': [play.to_dict() for play in self.played],
            'covered': list(self.covered),
            'missing': list(self.missing),
        }


def calculate_coverage(snapshot, plays):
    by_seat = {}
    for play in plays:
        by_seat.setdefault(play.seat, []).append(play)
    result = {}
    for seat, practices in snapshot.by_seat().items():
        seat_plays = tuple(by_seat.get(seat, ()))
        heard = {(play.edition_id, play.seat, play.phrase_id) for play in seat_plays}
        covered = []
        missing = []
        for item in practices:
            identity = (snapshot.edition_id, seat, item.phrase_id)
            (covered if identity in heard else missing).append(item.phrase_id)
        result[seat] = SeatCoverage(practices[0].language, seat_plays, tuple(covered), tuple(missing))
    return result
