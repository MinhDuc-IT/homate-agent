"""Read semantics for device state; independent of device IDs and utterances.

Saved state is not a physical measurement. Unknown fields remain unknown rather
than inheriting assumptions from a device's power switch or write conditions.
"""
from datetime import datetime, timezone


def describe_state(device, observation=None):
    observation = observation or {}
    fields = {}
    controls = {c.key: c for c in device.controls}
    for key in device.state:
        control = controls.get(key)
        category = 'unknown'
        meaning = 'Giá trị trạng thái được lưu; chưa khai báo ngữ nghĩa.'
        if key in {'power', 'locked', 'recording', 'playing', 'position'}:
            category, meaning = 'operating_state', 'Trạng thái hoạt động/vị trí được báo cáo gần nhất.'
        elif key in {'brightness', 'volume', 'mode', 'preset'} and control:
            category, meaning = 'setting', 'Cài đặt được lưu, không chứng minh thiết bị đang hoạt động.'
        elif key == 'temperature' and device.kind in {'snowflake', 'flame', 'droplet'} and control:
            category, meaning = 'setting', 'Nhiệt độ cài đặt được lưu; không phải nhiệt độ phòng hoặc số đo cảm biến.'
        elif key == 'speed' and device.kind == 'fan':
            category, meaning = 'operating_state', 'Cấp tốc độ được báo cáo; không phải số đo vòng quay thực tế.'
        elif key in {'ambient_temperature', 'humidity', 'measured_temperature'}:
            category, meaning = 'measurement', 'Giá trị cảm biến; chỉ gọi là hiện tại khi nguồn và độ mới được xác nhận.'
        fields[key] = {'category': category, 'meaning': meaning,
                       'label': control.label if control else key,
                       'unit': getattr(control, 'unit', None)}
    return {**device.model_dump(mode='json'), 'state_fields': fields,
            'observation': {'connection_status': observation.get('status', 'unknown'),
                'source': observation.get('adapter', 'unknown'),
                'state_saved_at': observation.get('state_saved_at'),
                'connection_last_seen_at': observation.get('last_seen_at'),
                'measured_at': None, 'measurement_freshness': 'unknown'}}


def snapshot_devices(devices, observations):
    return {'snapshot_read_at': datetime.now(timezone.utc).isoformat(),
            'devices': [describe_state(device, observations.get(device.id)) for device in devices]}
