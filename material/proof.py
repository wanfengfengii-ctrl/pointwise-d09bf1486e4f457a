from dataclasses import dataclass

from material.catalog import Phrase, list_language_phrases


@dataclass(frozen=True, slots=True)
class ProofSheet:
    language: str
    phrases: tuple[Phrase, ...]
    missing_segments: tuple[tuple[int, int], ...]

    @property
    def ready(self):
        return bool(self.phrases) and not self.missing_segments

    def to_dict(self):
        return {
            'language': self.language,
            'ready': self.ready,
            'phrases': [phrase.to_dict() for phrase in self.phrases],
            'missing_segments': [list(interval) for interval in self.missing_segments],
        }


def build_proof(connection, language):
    phrases = list_language_phrases(connection, language)
    next_segment = 1
    gaps = []
    for phrase in phrases:
        if next_segment < phrase.segment:
            gaps.append((next_segment, phrase.segment - 1))
        next_segment = phrase.segment + 1
    return ProofSheet(language, phrases, tuple(gaps))
