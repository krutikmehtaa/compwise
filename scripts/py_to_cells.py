"""Turn percent-format .py files (# %% / # %% [markdown]) into one .ipynb, in order.
    python py_to_cells.py out.ipynb a.py b.py ..."""
import json, re, sys

cells = []
for path in sys.argv[2:]:
    src = open(path, encoding='utf-8').read()
    for m in re.finditer(r'(?ms)^# %%( \[markdown\])?[^\n]*\n(.*?)(?=^# %%|\Z)', src):
        body = m.group(2).strip('\n')
        if m.group(1):
            body = '\n'.join(l[2:] if l.startswith('# ') else l.lstrip('#') for l in body.splitlines())
            cells.append({'cell_type': 'markdown', 'metadata': {}, 'source': body.splitlines(True)})
        else:
            cells.append({'cell_type': 'code', 'metadata': {}, 'execution_count': None, 'outputs': [],
                          'source': body.splitlines(True)})
nb = {'nbformat': 4, 'nbformat_minor': 0, 'cells': cells,
      'metadata': {'colab': {'provenance': []}, 'kernelspec': {'name': 'python3', 'display_name': 'Python 3'},
                   'language_info': {'name': 'python'}}}
json.dump(nb, open(sys.argv[1], 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
print(len(cells), 'cells:', [c['cell_type'][0] for c in cells])
