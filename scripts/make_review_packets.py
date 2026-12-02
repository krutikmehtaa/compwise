"""Build the 500-home answer-key review packets (value-blind) from the shared database.

    python make_review_packets.py --root <folder>

Writes <root>/data/answer_key/subjects_500.csv and <root>/data/answer_key/packets/batch_XX.json (25 homes each).
Each packet lists a subject home and its 25 closest Tier 3 candidates (Rules Doc 3.2 ranking) with every
rule-relevant fact. No market, land or appraised values are included (Rules Doc 3.4 / 6.4: value-blind labeling).
"""
import argparse, json
from pathlib import Path

import duckdb
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument('--root', default='.')
ap.add_argument('--n', type=int, default=500)
ap.add_argument('--per-batch', type=int, default=25)
ROOT = Path(ap.parse_args().root).resolve()
args = ap.parse_args()
DB = ROOT / 'data' / 'processed' / 'compwise_2026.duckdb'
OUT = ROOT / 'data' / 'answer_key'
(OUT / 'packets').mkdir(parents=True, exist_ok=True)
con = duckdb.connect(str(DB), read_only=True)

COND = ('S', 'P', 'F', 'A', 'G', 'E')
TIERS = ((0, 0.10, 5), (1, 0.15, 10), (1, 0.25, 20))
LIVING = ('1ST', '2ND', '3RD', '4TH', '5TH', '1/2', 'ADDL', 'FBSMT', 'RSBLW')

# ---- 1. Subjects: the 60 already proposed + random usable homes from neighborhoods with >= 40 usable homes ----
old = pd.read_csv(ROOT / 'data' / 'processed' / 'subjects_proposed.csv')
pool = con.execute("""SELECT prop_id, hood_cd, situs_address, class_cd FROM homes
                      WHERE eligible AND hood_cd IN (SELECT hood_cd FROM homes WHERE eligible GROUP BY 1 HAVING count(*) >= 40)
                      ORDER BY hash(prop_id + 2026)""").df()
new = pool[~pool.prop_id.isin(old.prop_id)].head(args.n - len(old)).copy()
n_new_dev = args.n // 5 - int((old.split == 'dev').sum())          # 20% development overall
new['split'] = ['dev'] * n_new_dev + ['heldout'] * (len(new) - n_new_dev)
subjects = pd.concat([old[['prop_id', 'hood_cd', 'situs_address', 'class_cd', 'split']], new], ignore_index=True)
subjects['case_id'] = [f'{"D" if s == "dev" else "H"}{i:03d}' for i, s in enumerate(subjects.split)]
subjects.to_csv(OUT / 'subjects_500.csv', index=False)
print(subjects.split.value_counts().to_dict(), '| neighborhoods:', subjects.hood_cd.nunique())

COLS = ('prop_id, situs_address, hood_cd, class_cd, condition_cd, living_area, yr_built, lot_sqft, baths, has_pool, '
        'stories, main_imprv_type, n_main_buildings, n_second_units, n_improvements, pct_complete, ineligible_codes, missing_fields')


def home(pid):
    return con.execute(f'SELECT {COLS} FROM homes WHERE prop_id = ?', [int(pid)]).df().iloc[0].to_dict()


def buildings(pid):
    df = con.execute(f"""SELECT imprv_id, any_value(imprv_type) type, any_value(imprv_desc) descr,
                                sum(area) FILTER (WHERE detail_type IN {LIVING}) living_area,
                                min(yr_built) yr_built, min(pct_complete) pct_complete,
                                string_agg(DISTINCT detail_desc, ', ') parts
                         FROM imp_detail WHERE prop_id = ? GROUP BY imprv_id ORDER BY imprv_id""", [int(pid)]).df()
    return [dict(type=r.type, description=r.descr, living_area=None if pd.isna(r.living_area) else round(r.living_area),
                 yr_built=None if pd.isna(r.yr_built) else int(r.yr_built), pct_complete=r.pct_complete,
                 parts=(r.parts or '')[:200]) for r in df.itertuples()]


def clean(d):
    out = {}
    for k, v in d.items():
        if hasattr(v, 'tolist'):
            v = v.tolist()
        if isinstance(v, float) and v != v:
            v = None
        out[k] = v
    return out


def strictest_tier(s, c):
    i = COND.index(s['condition_cd'])
    for t, (steps, band, years) in enumerate(TIERS, start=1):
        if (c['condition_cd'] in COND[max(0, i - steps): i + steps + 1]
                and abs(c['living_area'] - s['living_area']) <= band * s['living_area']
                and abs(c['yr_built'] - s['yr_built']) <= years):
            return t
    return None


packets = []
for row in subjects.itertuples():
    s = clean(home(row.prop_id))
    i = COND.index(s['condition_cd'])
    steps, band, years = TIERS[2]
    cands = con.execute(f"""SELECT {COLS} FROM homes
        WHERE prop_id <> ? AND hood_cd = ? AND class_cd = ? AND list_contains(?, condition_cd)
          AND living_area BETWEEN ? AND ? AND yr_built BETWEEN ? AND ?
        ORDER BY abs(living_area - ?) / ?, abs(yr_built - ?), prop_id""",
        [s['prop_id'], s['hood_cd'], s['class_cd'], list(COND[max(0, i - steps): i + steps + 1]),
         s['living_area'] * (1 - band), s['living_area'] * (1 + band), s['yr_built'] - years, s['yr_built'] + years,
         s['living_area'], s['living_area'], s['yr_built']]).df()
    total = len(cands)
    items = []
    for rank, c in enumerate(cands.head(25).to_dict('records'), start=1):
        c = clean(c)
        warn = list(c.pop('ineligible_codes') or [])
        if c['lot_sqft'] and s['lot_sqft'] and c['lot_sqft'] > 2 * s['lot_sqft']:
            warn.append('R7')
        c.update(rank=rank, tier=strictest_tier(s, c), warnings=warn,
                 condition_steps=abs(COND.index(c['condition_cd']) - i),
                 area_diff_pct=round(100 * (c['living_area'] - s['living_area']) / s['living_area'], 1),
                 year_diff=c['yr_built'] - s['yr_built'],
                 lot_ratio=round(c['lot_sqft'] / s['lot_sqft'], 2) if c['lot_sqft'] and s['lot_sqft'] else None)
        if warn or c['n_improvements'] > 1 or c['missing_fields']:
            c['buildings'] = buildings(c['prop_id'])
        items.append(c)
    s.pop('ineligible_codes')
    packets.append(dict(case_id=row.case_id, split=row.split, subject=s, subject_buildings=buildings(s['prop_id']),
                        tier3_total=total, candidates=items))

def bld_text(bs):
    return ' | '.join(f"{b['type']} {b['description'] or ''} living={b['living_area']} yr={b['yr_built']} "
                      f"done={b['pct_complete']}% [{b['parts'][:90]}]" for b in bs)


def render(p):
    s = p['subject']
    lines = [f"### CASE {p['case_id']}  subject {s['prop_id']}  {s['situs_address']}  hood {s['hood_cd']}",
             f"SUBJECT: class {s['class_cd']} cond {s['condition_cd']} area {s['living_area']:.0f} yr {s['yr_built']} "
             f"lot {s['lot_sqft']:.0f} baths {s['baths']} pool {s['has_pool']} stories {s['stories']} type {s['main_imprv_type']} "
             f"main_bldgs {s['n_main_buildings']} second_units {s['n_second_units']}",
             f"SUBJECT BUILDINGS: {bld_text(p['subject_buildings'])}",
             f"Tier 3 matches in total: {p['tier3_total']} (closest 25 listed)",
             'rank|cand_id|tier|type|cond(steps)|area(diff%)|yr(diff)|lot_ratio|baths|pool|stories|main|2nd_units|done%|warnings|address']
    for c in p['candidates']:
        lines.append(f"{c['rank']}|{c['prop_id']}|T{c['tier']}|{c['main_imprv_type']}|{c['condition_cd']}({c['condition_steps']})|"
                     f"{c['living_area']:.0f}({c['area_diff_pct']:+})|{c['yr_built']}({c['year_diff']:+})|{c['lot_ratio']}|"
                     f"{c['baths']}|{int(bool(c['has_pool']))}|{c['stories']}|{c['n_main_buildings']}|{c['n_second_units']}|"
                     f"{c['pct_complete']}|{','.join(c['warnings']) or '-'}|{c['situs_address']}")
        if 'buildings' in c:
            lines.append(f"    buildings of {c['prop_id']}: {bld_text(c['buildings'])}"
                         + (f"  missing={c['missing_fields']}" if c['missing_fields'] else ''))
    return '\n'.join(lines)


for b in range(0, len(packets), args.per_batch):
    n = b // args.per_batch + 1
    (OUT / 'packets' / f'batch_{n:02d}.json').write_text(json.dumps(packets[b:b + args.per_batch], default=str))
    (OUT / 'packets' / f'batch_{n:02d}.txt').write_text('\n\n'.join(render(p) for p in packets[b:b + args.per_batch]),
                                                         encoding='utf-8')
n_c = sum(len(p['candidates']) for p in packets)
print('homes', len(packets), '| candidates', n_c, '| batches', (len(packets) + args.per_batch - 1) // args.per_batch,
      '| flagged', sum(bool(c['warnings']) for p in packets for c in p['candidates']))
