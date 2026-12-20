"""Build installable simulation profiles from existing controls and curated manuals.

Run from the repository root. No network requests or production database writes.
"""
import hashlib
import json
from pathlib import Path
from homate.modules.home.domain.defaults import default_devices


def build(root):
    product_dir = root / 'docs/knowledge/products'
    products = json.loads((product_dir / 'catalog.json').read_text(encoding='utf-8'))['products']
    manifest = json.loads((product_dir / 'manifest.json').read_text(encoding='utf-8'))
    assignments = {d: m['product_id'] for m in manifest for d in m['device_ids']}
    profiles = {}
    for device in default_devices():
        controls = [c.model_dump(exclude_none=True) for c in device.controls]
        product = next(p for p in products if p['id'] == assignments[device.id])
        digest = hashlib.sha256(json.dumps(controls, sort_keys=True).encode()).hexdigest()[:10]
        identifier = product['id'] + '-' + digest
        if identifier not in profiles:
            state = dict(device.state)
            for control in controls:
                if control['type'] == 'toggle': state[control['key']] = False
                if control['type'] == 'level' and 0 in control['levels']: state[control['key']] = 0
            text = (product_dir / ('reference-' + product['id'] + '.md')).read_text(encoding='utf-8')
            profiles[identifier] = dict(id=identifier, name=product['brand'] + ' ' + product['model'],
                brand=product['brand'], model=product['model'], kind=device.kind,
                controls=controls, initial_state=state, document=text,
                document_version=hashlib.sha256(text.encode()).hexdigest(), template_ids=[])
        profiles[identifier]['template_ids'].append(device.id)
    # Explicit catalog policy, independent of household-specific overrides.
    for identifier, model in profiles.items():
        model['conflicts'] = []
        if identifier.startswith(('daikin-ftkf25zvmv-', 'xiaomi-space-heater-s-')):
            opposite = 'xiaomi-space-heater-s-' if identifier.startswith('daikin-ftkf25zvmv-') else 'daikin-ftkf25zvmv-'
            model['conflicts'] = [dict(model_id=other, scope='same_room', on_conflict='ask')
                                  for other in profiles if other.startswith(opposite)]
    return list(profiles.values())


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    output = root / 'apps/backend/src/homate/resources/device_models.json'
    output.write_text(json.dumps(build(root), ensure_ascii=False, indent=2), encoding='utf-8')
    print('Wrote', output.relative_to(root))
