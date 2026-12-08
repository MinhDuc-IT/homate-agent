"""Render and optionally ingest sourced product references, without changing devices.

Auth: HOMATE_ACCESS_TOKEN or interactive PIN. Default only writes local guides.
Existing matching references are reused; --ingest updates this catalog's own files.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
PREFIX = 'HomeMate tham chiếu · '


def select_devices(product, devices):
    explicit = product.get('device_ids')
    excluded = set(product.get('exclude_device_ids', []))
    return sorted(d['id'] for d in devices if d['id'] not in excluded and
                  (d['id'] in explicit if explicit is not None else d['kind'] == product['kind']))


def render(product, devices, verified_at):
    model = f'{product["brand"]} {product["model"]}'
    names = ', '.join(f'{d["name"]} ({d["id"]})' for d in devices)
    parts = [f'# Model tham chiếu: {model}',
        f'{model} là sản phẩm thật được chọn làm MODEL THAM CHIẾU cho mô phỏng HomeMate, không phải xác nhận đã lắp phần cứng này. '
        f'Khu vực/biến thể: {product["region"]}. Nguồn được kiểm tra ngày {verified_at}.',
        f'Liên kết tham chiếu {model}: {names}. Liên kết tài liệu không thay đổi hãng/model trong DB, adapter, controls, tham số hay quyền thực thi.',
        f'Với {model}, thông số và chức năng nhà sản xuất dưới đây chỉ dùng giải đáp kiến thức. '
        'Muốn thao tác hoặc đọc trạng thái hiện tại phải gọi backend. Không coi tính năng của model tham chiếu là API đã tích hợp.']
    for heading, content in product['sections'].items():
        parts += [f'## {heading}', f'Model tham chiếu {model} — {content}']
    parts += ['## Nguồn chính thức và phạm vi xác minh',
        f'{model}: bản tóm tắt tự biên soạn, không sao chép toàn bộ manual. Thông tin khác vùng/phiên bản không tự áp dụng. '
        'Chưa có số serial, ngày mua, firmware đang cài, bảo hành theo hóa đơn, mã lỗi và lịch bảo dưỡng được xác minh cho thiết bị trong nhà. '
        'Không tự tạo mã lỗi, lịch thay phụ kiện hoặc hướng dẫn sửa chữa điện/nước.',
        *[f'Nguồn chính thức của {model}: {url}' for url in product['sources']]]
    return '\n\n'.join(parts) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:5173')
    parser.add_argument('--user', default='minh-duc')
    parser.add_argument('--ingest', action='store_true')
    args = parser.parse_args()
    directory = ROOT / 'docs/knowledge/products'
    catalog = json.loads((directory / 'catalog.json').read_text(encoding='utf-8'))
    with httpx.Client(base_url=args.url.rstrip('/'), timeout=180) as client:
        token = os.environ.get('HOMATE_ACCESS_TOKEN')
        if not token:
            result = client.post('/api/dashboard/auth/login', json={
                'user_id': args.user, 'pin': getpass.getpass('PIN: ')})
            result.raise_for_status()
            token = result.json()['access_token']
        headers = {'Authorization': 'Bearer ' + token}
        result = client.post('/api/dashboard/agent/tools', headers=headers, json={
            'request_id': str(uuid4()), 'tool': 'get_home_snapshot', 'arguments': {}})
        result.raise_for_status()
        devices = result.json()['devices']
        existing = []
        if args.ingest:
            result = client.get('/api/rag/documents', headers=headers)
            result.raise_for_status()
            existing = result.json()['documents']
        manifest = []
        for product in catalog['products']:
            identifiers = select_devices(product, devices)
            if not identifiers:
                print(f'{product["id"]}: no matching devices; skipped', flush=True)
                continue
            filename = 'reference-' + product['id'] + '.md'
            title = PREFIX + product['brand'] + ' ' + product['model']
            content = render(product, [d for d in devices if d['id'] in identifiers], catalog['verified_at'])
            (directory / filename).write_text(content, encoding='utf-8')
            matches = [d for d in existing if d['filename'] == filename and d['title'].startswith(PREFIX)]
            status = 'rendered'
            if args.ingest:
                unchanged = None
                for document in matches:
                    source = client.get(f'/api/rag/documents/{document["id"]}/source', headers=headers)
                    source.raise_for_status()
                    if source.text == content.strip() and sorted(document['device_ids']) == identifiers:
                        unchanged = document
                        break
                if unchanged:
                    status = 'reused'
                else:
                    result = client.post('/api/rag/documents', headers=headers, json={
                        'title': title, 'filename': filename, 'content': content, 'device_ids': identifiers})
                    result.raise_for_status()
                    # Publish replacement before removing only this generated reference.
                    for document in matches:
                        result = client.delete(f'/api/rag/documents/{document["id"]}', headers=headers)
                        result.raise_for_status()
                    status = 'indexed'
            manifest.append({'product_id': product['id'], 'filename': filename,
                'brand': product['brand'], 'model': product['model'],
                'assignment_type': 'simulation_reference', 'verified_at': catalog['verified_at'],
                'source_urls': product['sources'], 'device_ids': identifiers})
            print(f'{product["id"]}: {status} ({len(identifiers)} devices)', flush=True)
        (directory / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        covered = {identifier for item in manifest for identifier in item['device_ids']}
        print(f'References: {len(manifest)}; devices: {len(covered)}/{len(devices)}', flush=True)
        missing = sorted(d['id'] for d in devices if d['id'] not in covered)
        if missing:
            raise SystemExit('Unmapped devices: ' + ', '.join(missing))


if __name__ == '__main__':
    main()
