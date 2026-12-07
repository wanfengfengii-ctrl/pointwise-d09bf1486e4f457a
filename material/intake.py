from core import DomainError, integer, name, phrase_text, transaction
from material.catalog import Phrase, insert_phrase
from material.proof import build_proof


class PhraseInputError(DomainError):
    pass


def register_phrase(connection, body):
    try:
        phrase = Phrase(
            name(body.get('phrase_id'), 'phrase_id'),
            name(body.get('language'), 'language'),
            integer(body.get('segment'), 'segment'),
            phrase_text(body.get('text')),
        )
    except DomainError as exc:
        raise PhraseInputError(exc.status, exc.code, str(exc)) from exc
    with transaction(connection):
        insert_phrase(connection, phrase)
        proof = build_proof(connection, phrase.language)
    return {'phrase': phrase.to_dict(), 'proof': proof.to_dict()}
