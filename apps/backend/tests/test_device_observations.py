from homate.application.device_observations import describe_state, snapshot_devices
from homate.modules.home.domain.device import Device


def device(**changes):
    return Device.model_validate({'id': 'any-ac', 'room': 'living', 'name': 'AC', 'kind': 'snowflake',
        'state': {'power': False, 'temperature': 23},
        'controls': [{'type': 'toggle', 'key': 'power', 'label': 'Nguồn'},
                     {'type': 'range', 'key': 'temperature', 'label': 'Nhiệt độ đặt',
                      'min': 16, 'max': 30, 'unit': '°C', 'when': {'power': True}}], **changes})


def test_power_off_does_not_erase_setting_or_treat_it_as_room_measurement():
    result = describe_state(device())
    assert result['state'] == {'power': False, 'temperature': 23}
    assert result['state_fields']['temperature']['category'] == 'setting'
    assert result['state_fields']['power']['category'] == 'operating_state'
    assert result['state_fields']['temperature']['unit'] == '°C'
    assert result['observation']['connection_status'] == 'unknown'


def test_offline_last_saved_and_connection_heartbeat_are_not_measurement_time():
    result = describe_state(device(), {'status': 'offline', 'adapter': 'mqtt',
        'state_saved_at': '2026-01-01T00:00:00Z', 'last_seen_at': 12345})
    assert result['observation']['connection_status'] == 'offline'
    assert result['observation']['state_saved_at'] == '2026-01-01T00:00:00Z'
    assert result['observation']['measured_at'] is None
    assert result['observation']['measurement_freshness'] == 'unknown'


def test_sensor_and_unknown_fields_do_not_become_settings_or_invent_values():
    result = snapshot_devices([device(state={'humidity': 51, 'vendor_field': 4})], {})
    assert result['snapshot_read_at']
    fields = result['devices'][0]['state_fields']
    assert fields['humidity']['category'] == 'measurement'
    assert fields['vendor_field']['category'] == 'unknown'
    assert 'temperature' not in fields
