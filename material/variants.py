from core import DomainError
from material.catalog import get_phrase


class PhraseSelectionError(DomainError):
    def __init__(self, code, message):
        super().__init__(422, code, message)


def resolve_phrase(connection, phrase_id, language):
    phrase = get_phrase(connection, phrase_id)
    if phrase is None:
        raise PhraseSelectionError('missing_phrase', f'no registered phrase {phrase_id}')
    if phrase.language != language:
        raise PhraseSelectionError('language_mismatch', f'{phrase_id} does not belong to {language}')
    return phrase
