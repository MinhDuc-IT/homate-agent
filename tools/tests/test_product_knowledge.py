import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / 'seed_product_knowledge.py'
spec = importlib.util.spec_from_file_location('product_knowledge', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
catalog = json.loads((SCRIPT.parents[1] / 'docs/knowledge/products/catalog.json').read_text(encoding='utf-8'))


def test_roller_and_track_references_do_not_overlap():
    devices = [{'id': 'curtain-bed-roller', 'kind': 'curtain'},
               {'id': 'curtain-living', 'kind': 'curtain'}]
    matches = {p['id']: module.select_devices(p, devices) for p in catalog['products']
               if p['id'] in {'aqara-roller-e1', 'aqara-curtain-e1-track'}}
    assert matches['aqara-roller-e1'] == ['curtain-bed-roller']
    assert matches['aqara-curtain-e1-track'] == ['curtain-living']


def test_catalog_has_unique_profiles_and_sourced_facts():
    products = catalog['products']
    assert len({p['id'] for p in products}) == len(products) == 12
    for product in products:
        assert product['sources'] and all(url.startswith('https://') for url in product['sources'])
        assert len(product['sections']) >= 3
        assert product['brand'] and product['model'] and product['region']


def test_reference_does_not_claim_installed_hardware_or_expand_controls():
    product = next(p for p in catalog['products'] if p['id'] == 'tapo-c220-v2')
    text = module.render(product, [{'id': 'cam-bed', 'name': 'Camera phòng ngủ'}], catalog['verified_at'])
    assert 'cam-bed' in text and 'Camera phòng ngủ' in text
    assert 'không phải xác nhận đã lắp phần cứng này' in text
    assert 'không thay đổi hãng/model trong DB, adapter, controls' in text
    assert all(url in text for url in product['sources'])
