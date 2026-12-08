"""Generate simulation guides from live controls and ingest them through RAG APIs.

Run from the repository root. Auth uses HOMATE_ACCESS_TOKEN or an interactive PIN.
Existing identical documents are reused; changed generated guides are reported
unless --replace-generated is explicitly supplied.
"""
import argparse
import getpass
import hashlib
import json
import os
import re
from pathlib import Path
import httpx

GUIDE_PREFIX = 'HomeMate mô phỏng · '
KINDS = {'snowflake':'Điều hòa', 'bulb':'Đèn', 'fan':'Quạt', 'lock':'Khóa cửa',
    'curtain':'Rèm', 'camera':'Camera', 'speaker':'Loa', 'tv':'TV', 'plug':'Ổ cắm',
    'droplet':'Máy nước nóng', 'flame':'Máy sưởi'}


def number(value): return f'{value:g}' if isinstance(value, (float,int)) else str(value)


def reference_sections(device, identity):
    """Static guidance about HomeMate semantics, never invented hardware specs."""
    controls = {control['key']: control for control in device['controls']}
    paragraphs = [f'## Ý nghĩa trạng thái và hành động của {device["name"]}']
    meanings = {
        'power': 'power=true là bật nguồn trong mô phỏng, false là tắt. API dùng turn_on/turn_off. Tắt không có nghĩa mất kết nối; online/offline là trạng thái giao tiếp riêng.',
        'recording': 'recording=true/false là bật/dừng ghi hình mô phỏng; API dùng start_recording/stop_recording. Dừng ghi hình không phải tắt nguồn, ngắt mạng hoặc xóa video. Không suy ra có bản ghi thật từ trạng thái này.',
        'temperature': 'temperature là nhiệt độ cài đặt được lưu, không phải nhiệt độ phòng đo được. Thiết bị tắt vẫn có thể giữ mức cài đặt này; muốn biết mức hiện tại phải đọc backend mới.',
        'brightness': 'brightness là mức sáng điều khiển trong ứng dụng, không phải độ rọi lux đo được. Không suy ra công suất tiêu thụ hay màu ánh sáng từ mức sáng.',
        'volume': 'volume là mức âm lượng điều khiển, không phải độ ồn dB đo được. Bật nguồn hoặc tăng âm lượng không đồng nghĩa đã phát nhạc; chỉ điều khiển phát/dừng khi controls thực tế có chức năng tương ứng.',
        'position': 'position là phần trăm mở rèm: 0 đóng, 100 mở hết. Vị trí không phải góc motor, số giây chạy hoặc số centimet; không dùng turn_off thay cho close.',
        'speed': 'speed là mức tốc độ theo đúng controls của thiết bị; không phải vòng/phút hoặc phần trăm trừ khi cấu hình nói rõ. Với control level có mức 0, mức 0 là tắt.',
        'locked': 'locked là trạng thái khóa được lưu; khóa/mở khóa khác bật/tắt nguồn. Không suy ra cửa đang đóng/mở hoặc có người đi qua chỉ từ locked.',
        'mode': 'mode là mã chế độ trong các lựa chọn đã liệt kê. Chỉ chọn giá trị có trong controls; cùng tên loại thiết bị không bảo đảm có cùng chế độ.',
        'playing': 'playing là trạng thái phát mô phỏng. Tạm dừng khác tắt nguồn; không suy ra nội dung, nguồn nhạc hoặc dịch vụ streaming nếu chưa có thông tin đó.',
    }
    for key in controls:
        if key in meanings:
            paragraphs.append(f'{identity}: {meanings[key]}')
    if 'power' not in controls:
        paragraphs.append(f'{identity} không có control power trong cấu hình này. Không gửi turn_off/turn_on như một nút nguồn chung. '
            'Quạt có control level chứa mức 0 có thể bật/tắt qua mức tốc độ; các chức năng khác như dừng ghi hình, đóng rèm hoặc khóa cửa không tự tương đương tắt nguồn.')
    paragraphs.append(f'## Ví dụ yêu cầu cho {device["name"]}')
    if 'power' in controls:
        paragraphs.append(f'Với {identity}, ví dụ yêu cầu rõ: “Bật {device["name"]}”, “Tắt {device["name"]}”. Đây là ví dụ cách nói, không phải trạng thái hay yêu cầu cần tự thực hiện.')
    if 'recording' in controls:
        paragraphs.append(f'Với {identity}, nói “Bắt đầu ghi hình {device["name"]}” hoặc “Dừng ghi hình {device["name"]}”. Nếu chỉ nói “tắt camera”, cần làm rõ có muốn dừng ghi hình không; không tự thay ý nghĩa.')
    for key, control in controls.items():
        if control['type'] in {'range', 'step'}:
            paragraphs.append(f'Với {identity}, khi chỉnh {control["label"]}, nêu giá trị trong khoảng {number(control["min"])}–{number(control["max"])} {control.get("unit") or ""} và đúng bước đã liệt kê. '
                f'Ví dụ “Đặt {control["label"].lower()} {device["name"]} ở mức {number(control["min"])}”. Ví dụ là giá trị hợp lệ theo cấu hình, không phải mức khuyến nghị sử dụng thực tế.')
        elif control['type'] == 'enum':
            choices = ', '.join(option['label'] for option in control['options'])
            paragraphs.append(f'Với {identity}, khi chọn {control["label"]}, nói rõ một lựa chọn: {choices}. Không tự đoán lựa chọn cho câu “chỉnh hợp lý”.')
        elif control['type'] == 'level':
            paragraphs.append(f'Với {identity}, khi chỉnh {control["label"]}, chọn đúng mức {", ".join(map(str, control["levels"]))}. Không quy đổi tùy ý từ phần trăm sang mức rời rạc.')
    paragraphs += [f'## Kết nối và kiểm tra kết quả của {device["name"]}',
        f'{identity}: adapter simulator mô phỏng trong hệ thống; adapter MQTT gửi yêu cầu tới thiết bị MQTT tương ứng, có thể là container giả lập, không mặc nhiên là phần cứng thật. '
        'Xem adapter và trạng thái kết nối từ backend hiện tại; tài liệu không xác nhận thiết bị này đang dùng adapter nào.',
        f'{identity}: gửi yêu cầu, chuẩn bị kế hoạch hoặc chờ duyệt chưa phải thực thi thành công. Với MQTT, cần kết quả phản hồi/ACK và trạng thái backend; timeout hoặc mất kết nối không chứng minh thao tác đã thành công. '
        'Không tự gửi lặp liên tục khi chưa rõ kết quả; tra cứu trạng thái trước khi thử lại.',
        f'{identity}: nếu offline, kiểm tra service/thiết bị, broker MQTT và cấu hình kết nối tương ứng. Với simulator, kiểm tra backend và adapter. '
        'Nếu dữ liệu lần cuối còn lưu, phải nói đó là trạng thái đã lưu, không coi là số đo mới hoặc thiết bị đang online.',
        f'{identity}: mô hình 3D chỉ minh họa trạng thái đã đồng bộ. Hiệu ứng 3D không chứng minh thiết bị vật lý đã hoạt động, không thay thế kết quả backend. '
        'Nếu giao diện và mô hình khác nhau, đọc lại state backend rồi kiểm tra binding và luồng đồng bộ.',
        f'## Câu hỏi thường gặp về {device["name"]}',
        f'{identity}: vì sao lệnh bị từ chối? Đối chiếu control, giá trị, bước chỉnh, điều kiện thao tác, quyền và xung đột từ backend. '
        'Không tự vượt kiểm tra bằng đổi ID, chia nhỏ kế hoạch hay thay hành động khác nghĩa.',
        f'{identity}: vì sao phải xác nhận? Backend quyết định theo chính sách thực thi và phạm vi kế hoạch, không phải mọi lệnh đều cần duyệt. '
        'Nếu toàn bộ kế hoạch bị từ chối thì không nói phần còn lại đang chạy. Khi có phần không hỗ trợ, hỏi rõ phương án trước khi bỏ phần đó.',
        f'{identity}: hỏi trạng thái, điện năng hoặc có đang hoạt động không phải đọc backend mới. Hỏi giới hạn, ý nghĩa thông số và cách dùng có thể tra tài liệu này. '
        'Không lấy thông số giả định trong ví dụ làm trạng thái thực tế.',
        f'## Thông tin chưa được xác minh của {device["name"]}',
        f'{identity}: chưa có hãng, model phần cứng, serial, firmware, điện áp, công suất định mức, chuẩn Wi-Fi/Zigbee/Bluetooth, địa chỉ mạng, chứng nhận, bảo hành hoặc manual nhà sản xuất được xác minh. '
        'Không suy ra các thông tin đó từ tên thiết bị, adapter MQTT hay mô hình 3D. Muốn bổ sung cần tài liệu đúng hãng/model và liên kết với đúng device_id.']
    return paragraphs


def render(device, room):
    name, identifier = device['name'], device['id']
    controls = device['controls']
    keys = {control['key'] for control in controls}
    location = name if room.casefold() in name.casefold() else f'{name} tại {room}'
    identity = f'{location} ({identifier})'
    definition = {'id':identifier,'name':name,'room':room,'kind':device['kind'],'controls':controls}
    digest = hashlib.sha256(json.dumps(definition,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    paragraphs = [f'# Hướng dẫn mô phỏng: {name}',
        f'{identity} nằm tại {room}, nhóm {KINDS.get(device["kind"],device["kind"])} trong HomeMate. '
        'Tài liệu được sinh từ cấu hình controls của ứng dụng, không phải manual nhà sản xuất. '
        'Chưa có hãng/model, thông số phần cứng hay mã lỗi thực tế được xác minh.',
        f'## Các chức năng của {name}']
    for control in controls:
        key, label, kind = control['key'],control['label'],control['type']
        if kind == 'toggle':
            description = 'bật/tắt nguồn' if key == 'power' else 'bật/tắt ghi hình mô phỏng' if key == 'recording' else 'chuyển giữa bật và tắt'
        elif kind in {'range','step'}:
            description = f'giá trị từ {number(control["min"])} đến {number(control["max"])} {control.get("unit") or ""}'.strip()
            if control.get('step') is not None: description += f', bước {number(control["step"])}'
        elif kind == 'enum':
            description = 'chọn một trong: ' + '; '.join(f'{option["label"]} ({option["value"]})' for option in control['options'])
        elif kind == 'level':
            description = 'các mức rời rạc: ' + '; '.join(f'{level} = {label}' for level,label in zip(control['levels'],control['labels']))
        else:
            description = 'thực hiện thao tác ' + label.lower()
        detail = f'{identity}: {label} [{key}] hỗ trợ {description}.'
        if control.get('when'):
            conditions = ', '.join(f'{condition}={str(value).lower()}' for condition,value in control['when'].items())
            detail += f' Khi thao tác trực tiếp trên giao diện, cần thỏa điều kiện {conditions}.'
        if control.get('sensitive'): detail += ' Đây là thao tác được đánh dấu nhạy cảm trong cấu hình.'
        paragraphs.append(detail)
    if device['kind'] == 'snowflake':
        paragraphs += [f'{identity}: chế độ cool được ứng dụng đặt nhãn Làm lạnh; dry là Hút ẩm; fan là Quạt. '
            'Đây là các lựa chọn chế độ trong mô phỏng, không phải xác nhận hiệu năng của điều hòa thực tế.']
        if 'speed' not in keys:
            paragraphs.append(f'{identity} không có control thay đổi tốc độ quạt riêng. Chế độ fan (Quạt) trong mục Chế độ không đồng nghĩa có nút điều chỉnh tốc độ quạt.')
    if device['kind'] == 'bulb' and 'brightness' not in keys:
        paragraphs.append(f'{identity} chỉ có bật/tắt nguồn, chưa có control chỉnh độ sáng. Không áp dụng hướng dẫn dimming của đèn khác cho thiết bị này.')
    if device['kind'] == 'fan':
        paragraphs.append(f'{identity}: mức speed=0 là tắt. Lệnh bật quạt được ánh xạ tới mức dương thấp nhất được hỗ trợ; lệnh tắt về mức 0. Muốn tốc độ cụ thể, chọn đúng một mức đã liệt kê, không dùng giá trị trung gian.')
        levels = next(control['levels'] for control in controls if control['type']=='level' and control['key']=='speed')
        paragraphs.append(f'{identity} có những mức điều khiển nào? Các mức tốc độ quạt được hỗ trợ là {", ".join(str(level) for level in levels)}. '
            f'Mức 0 tắt quạt; các mức {", ".join(str(level) for level in levels if level > 0)} bật quạt với tốc độ tương ứng. Đây là mức của đúng thiết bị {location}, không phải số mức của quạt ở phòng khác.')
    if device['kind'] == 'curtain':
        paragraphs.append(f'{identity}: position=0% là đóng, position=100% là mở hết; vị trí ở giữa tương ứng mở hé. Dùng phần trăm vị trí để chỉ định mức mở cụ thể; không suy ra thời gian chạy motor hoặc kích thước rèm từ giá trị này.')
    if device['kind'] == 'camera':
        paragraphs.append(f'{identity}: control recording chỉ thay đổi trạng thái ghi hình mô phỏng. Camera hiện dùng dữ liệu minh họa; bật recording không chứng minh đã có video thật được lưu. Chưa có tài liệu thời hạn lưu, thẻ nhớ, độ phân giải hay kết nối camera vật lý.')
    automatic_power = [control['label'] for control in controls if control['key'] in {'brightness','temperature','volume'}]
    agent_hint = (f' Qua agent, điều chỉnh {", ".join(automatic_power)} có thể kèm bật nguồn; cần kiểm tra nội dung đề xuất.'
        if automatic_power and 'power' in keys else '')
    paragraphs += [f'## Cách thao tác với {name}',
        f'Với {identity}, mở danh sách Thiết bị, chọn đúng tên và dùng các control đã liệt kê. '
        'Nếu control yêu cầu nguồn bật, hãy bật thiết bị trước khi chỉnh trực tiếp.' + agent_hint,
        f'Khi gửi yêu cầu cho trợ lý về {identity}, nêu rõ tên/phòng và giá trị muốn đặt. '
        'Thao tác thông thường có thể thực hiện ngay khi yêu cầu đã rõ và hợp lệ. '
        'Với thao tác cần xác nhận hoặc có xung đột, kiểm tra đề xuất trước khi đồng ý; có thể từ chối nếu sai thiết bị hoặc giá trị. '
        'Nếu đề xuất hết hạn, hãy gửi yêu cầu mới.',
        f'## Xử lý yêu cầu không được hỗ trợ cho {name}',
        f'Với {identity}, nếu giá trị ngoài giới hạn hoặc chức năng không nằm trong controls, không cố dùng tham số của thiết bị khác. '
        'Kiểm tra lại dữ liệu backend và điều kiện nguồn; nếu cấu hình đã đổi, tài liệu này cần được sinh/nạp lại. '
        'Mã lỗi, tháo lắp, vệ sinh phần cứng và lịch bảo trì nhà sản xuất chưa có trong tài liệu mô phỏng này.',
        f'Tài liệu {identity} không lưu trạng thái đang bật/tắt, nhiệt độ đang đặt, vị trí hiện tại hoặc điện năng hôm nay. '
        'Các thông tin thay đổi theo thời gian phải tra cứu qua backend tools.',
        f'Nguồn biên soạn: snapshot backend HomeMate (tên, phòng, loại, controls) và quy tắc điều khiển trong mã nguồn ứng dụng. Mã cấu hình: {digest}.']
    paragraphs += reference_sections(device, identity)
    return '\n\n'.join(paragraphs)+'\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url',default='http://127.0.0.1:5173')
    parser.add_argument('--user',default='minh-duc')
    parser.add_argument('--output',default='docs/knowledge/devices')
    parser.add_argument('--replace-generated',action='store_true')
    args = parser.parse_args()
    output = Path(args.output); output.mkdir(parents=True,exist_ok=True)
    with httpx.Client(base_url=args.url.rstrip('/'),timeout=180) as client:
        token = os.environ.get('HOMATE_ACCESS_TOKEN')
        if not token:
            login=client.post('/api/dashboard/auth/login',json={'user_id':args.user,'pin':getpass.getpass('PIN: ')})
            login.raise_for_status(); token=login.json()['access_token']
        headers={'Authorization':'Bearer '+token}
        from uuid import uuid4
        response=client.post('/api/dashboard/agent/tools',headers=headers,json={'request_id':str(uuid4()),'tool':'get_home_snapshot','arguments':{}})
        response.raise_for_status(); snapshot=response.json()
        rooms={room['id']:room['label'] for room in snapshot['rooms']}
        response=client.get('/api/rag/documents',headers=headers); response.raise_for_status()
        existing=response.json()['documents']
        manifest=[]
        for device in snapshot['devices']:
            if not re.fullmatch(r'[A-Za-z0-9_-]+',device['id']): raise ValueError('Device ID is not a safe filename')
            filename=device['id']+'.md'; title=GUIDE_PREFIX+device['name']
            content=render(device,rooms.get(device['room'],device['room']))
            (output/filename).write_text(content,encoding='utf-8')
            # A renamed device still owns the same generated guide. Do not leave
            # the old title indexed alongside the replacement.
            matches=[d for d in existing if d['filename']==filename and d['title'].startswith(GUIDE_PREFIX) and d['device_ids']==[device['id']]]
            unchanged=None
            for document in matches:
                source=client.get(f'/api/rag/documents/{document["id"]}/source',headers=headers); source.raise_for_status()
                if source.text==content.strip(): unchanged=document; break
            if unchanged:
                identifier=unchanged['id']; status='reused'
            else:
                if matches and not args.replace_generated:
                    raise SystemExit(f'{filename} changed: review the file, then use --replace-generated to replace generated entries')
                response=client.post('/api/rag/documents',headers=headers,json={'title':title,'filename':filename,'content':content,'device_ids':[device['id']]})
                response.raise_for_status(); identifier=response.json()['id']; status='created'
                for document in matches:
                    deleted=client.delete(f'/api/rag/documents/{document["id"]}',headers=headers); deleted.raise_for_status()
            manifest.append({'device_id':device['id'],'filename':filename,'title':title,'document_id':identifier})
            print(f'{device["id"]}: {status}',flush=True)
        # Keep repository metadata portable; document UUIDs belong to this database only.
        portable=[{key:value for key,value in item.items() if key!='document_id'} for item in manifest]
        (output/'manifest.json').write_text(json.dumps(portable,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(f'Documents ready: {len(manifest)}',flush=True)


if __name__=='__main__': main()
