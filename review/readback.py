import json


def read_record(connection, record_id):
    row = connection.execute('SELECT document FROM sealed_records WHERE record_id = ?', (record_id,)).fetchone()
    if row is None:
        return None
    return json.loads(row['document'])
