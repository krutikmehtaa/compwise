"""Split the 60 evaluation homes (first 60 rows of subjects.csv: 20 dev, 40 held-out) into 6 packets of 10
for an independent second reviewer. Reuses the value-blind text of the first-round packets, unchanged.

    python make_second_review_packets.py --root <folder>
Writes data/answer_key/second_review/packets/group_1.txt ... group_6.txt and eval_cases.csv
"""
import argparse, glob, re
from pathlib import Path

import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument('--root', default='.')
ROOT = Path(ap.parse_args().root).resolve()
AK = ROOT / 'data' / 'answer_key'
OUT = AK / 'second_review' / 'packets'
OUT.mkdir(parents=True, exist_ok=True)

subjects = pd.read_csv(ROOT / 'data' / 'processed' / 'subjects.csv').head(60)
blocks = {}
for f in sorted(glob.glob(str(AK / 'packets' / 'batch_*.txt'))):
    for block in re.split(r'(?m)^(?=### CASE )', Path(f).read_text(encoding='utf-8')):
        m = re.match(r'### CASE (\S+)', block)
        if m:
            blocks[m.group(1)] = block.rstrip() + '\n'
missing = [c for c in subjects.case_id if c not in blocks]
assert not missing, f'no packet text for {missing}'

for g in range(6):
    ids = list(subjects.case_id[g * 10:(g + 1) * 10])
    (OUT / f'group_{g + 1}.txt').write_text('\n'.join(blocks[c] for c in ids), encoding='utf-8')
subjects.assign(group=[i // 10 + 1 for i in range(60)]).to_csv(AK / 'second_review' / 'eval_cases.csv', index=False)
print('wrote 6 packets for', len(subjects), 'homes:', subjects.split.value_counts().to_dict())
