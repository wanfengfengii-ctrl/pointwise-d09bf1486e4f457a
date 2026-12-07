from core import DomainError
from dispatch.device_client import DeviceUnavailable
from dispatch.requests import get_request
from dispatch.results import get_outcome, lookup_exercise, settle_reply


def cancel_exercise(connection, client, request_id):
    request = get_request(connection, request_id)
    if request is None:
        raise DomainError(404, 'exercise_not_found', f'no exercise {request_id}')
    known = get_outcome(connection, request_id)
    if known is not None:
        return known.to_dict()
    try:
        reply = client.cancel(request.use)
    except DeviceUnavailable:
        return lookup_exercise(connection, request_id)
    return settle_reply(connection, request.use, reply)
