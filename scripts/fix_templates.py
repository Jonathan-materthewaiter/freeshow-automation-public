import json, copy, pathlib
p = pathlib.Path('data/projects.json')
data = json.loads(p.read_text(encoding='utf-8'))
tpls = data.get('projectTemplates', {})
print(f"{len(tpls)} Vorlagen gefunden:")
for tid, t in tpls.items():
    print(f"  - '{t.get('name')}': {len(t.get('shows') or [])} Bausteine")
standard = None
for tid, t in tpls.items():
    if t.get('name') == 'Gottesdienst' and (t.get('shows') or []):
        standard = t
if standard is None:
    for tid, t in tpls.items():
        if t.get('shows') or []:
            standard = t
            break
fixed = []
if standard:
    for tid, t in tpls.items():
        if not (t.get('shows') or []):
            t['shows'] = copy.deepcopy(standard.get('shows') or [])
            fixed.append(t.get('name'))
if fixed:
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print('Repariert:', ', '.join(fixed))
else:
    print('Keine leeren Vorlagen gefunden.')
