import json

from core import DomainError, json_text, transaction
from dictation.registry import get_dictation
from dispatch.device_client import DeviceUnavailable


PENDING = 'pending'


def _base(entry):
    return {
        'dictation_id': entry['dictation_id'],
        'policy': entry['policy'],
        'status': entry['result'] or PENDING,
    }


def read_dictation_status(connection, dictation_id):
    entry = get_dictation(connection, dictation_id)
    if entry is None:
        raise DomainError(404, 'dictation_not_found', f'no dictation {dictation_id}')
    return _base(entry)


def _verified_cue(entry, device_view):
    receipt = device_view.get('cue_receipt')
    expected = {
        'dictation_id': entry['dictation_id'],
        'seat': entry['seat'],
        'sequence': receipt['sequence'] if isinstance(receipt, dict) else None,
        'text': entry['cue_text'],
    }
    if not isinstance(receipt, dict) or json_text(receipt) != json_text(expected):
        return None
    return receipt


def _verified_answer(entry, device_view):
    receipt = device_view.get('answer_receipt')
    if not isinstance(receipt, dict):
        return None
    expected = {
        'dictation_id': entry['dictation_id'],
        'seat': entry['seat'],
        'answer_request_id': receipt.get('answer_request_id'),
        'answer': receipt.get('answer'),
    }
    if json_text(receipt) != json_text(expected):
        return None
    if not isinstance(receipt['answer_request_id'], str) or not receipt['answer_request_id'].strip():
        return None
    if receipt['answer'] is not None and (
        not isinstance(receipt['answer'], str) or not receipt['answer']
    ):
        return None
    return receipt


def _verified_reveal(entry, device_view, cue_receipt):
    receipt = device_view.get('reveal_receipt')
    if not isinstance(receipt, dict):
        return None
    if receipt.get('text') != entry['answer_text'] or receipt.get('seat') != entry['seat']:
        return None
    sequence = receipt.get('sequence')
    if type(sequence) is not int or sequence <= cue_receipt['sequence']:
        # 出题前的实播不构成揭晓：揭晓序号必须在题音之后。
        return None
    if not isinstance(receipt.get('request_id'), str) or not receipt['request_id'].strip():
        return None
    if not isinstance(receipt.get('receipt_id'), str) or receipt['receipt_id'] != f'{entry["seat"]}:{sequence}':
        return None
    return receipt


def collect_dictation(connection, client, dictation_id):
    entry = get_dictation(connection, dictation_id)
    if entry is None:
        raise DomainError(404, 'dictation_not_found', f'no dictation {dictation_id}')
    if entry['result'] is not None:
        return _final_response(entry)
    try:
        device_view = client.read_dictation(dictation_id)
    except DeviceUnavailable:
        return _base(entry)
    if not isinstance(device_view, dict):
        return _base(entry)

    cue_receipt = _verified_cue(entry, device_view)
    if cue_receipt is None:
        # 题音尚未实播或设备终局无法核实，保持待核。
        return _base(entry)
    reveal_receipt = _verified_reveal(entry, device_view, cue_receipt)
    if reveal_receipt is not None:
        status = 'spoiled'
        answer_receipt = None
    else:
        answer_receipt = _verified_answer(entry, device_view)
        if answer_receipt is None:
            return _base(entry)
        if answer_receipt['answer'] is None:
            status = 'blank'
        elif answer_receipt['answer'] == entry['answer_text']:
            status = 'correct'
        else:
            status = 'incorrect'

    with transaction(connection):
        connection.execute('''
            UPDATE dictations
            SET result = ?, cue_receipt = ?, answer_receipt = ?, reveal_receipt = ?
            WHERE dictation_id = ?
        ''', (
            status,
            json_text(cue_receipt),
            json_text(answer_receipt),
            json_text(reveal_receipt),
            dictation_id,
        ))
    return collect_dictation(connection, client, dictation_id)


def _final_response(entry):
    response = _base(entry)
    response['cue_receipt'] = entry['cue_receipt']
    if entry['result'] == 'spoiled':
        response['reveal_receipt'] = entry['reveal_receipt']
    else:
        response['answer_receipt'] = entry['answer_receipt']
    return response
