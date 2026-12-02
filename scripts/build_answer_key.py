"""Merge the reviewers' labels into the CompWise answer key, validate them, compute outcomes, score the baseline.

    python build_answer_key.py --root <folder> --notebook <src/CompWise.py>

Reads  data/answer_key/packets/batch_XX.json and data/answer_key/labels/batch_XX.csv
Writes data/answer_key/answer_key_candidates.csv  every candidate with its label, codes, note and facts
       data/answer_key/answer_key_outcomes.csv    per home: usable set, tier, comps used, median, gap, outcome
       data/answer_key/validation_report.json     coverage, label counts, consistency warnings
       data/answer_key/baseline_vs_key.json       how the fixed baseline scores against the key
       data/answer_key/audit_sample.csv           50 homes for a human audit (value-blind)
"""
import argparse, contextlib, glob, io, json, random
from pathlib import Path

import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument('--root', default='.')
ap.add_argument('--notebook', default='src/CompWise.py')
args = ap.parse_args()
ROOT = Path(args.root).resolve()
AK = ROOT / 'data' / 'answer_key'

# Reuse the notebook's tools and calculator (sections 0-5, without running the baseline loop).
src = open(args.notebook, encoding='utf-8').read()
src = src[:src.index("# %%\nOUT = RESULTS_DIR")]
with contextlib.redirect_stdout(io.StringIO()):
    exec(src)

packets = [p for f in sorted(glob.glob(str(AK / 'packets' / 'batch_*.json'))) for p in json.load(open(f))]
facts = pd.DataFrame([dict(case_id=p['case_id'], split=p['split'], subject_id=p['subject']['prop_id'],
                           candidate_id=c['prop_id'], rank=c['rank'], tier=c['tier'],
                           condition_steps=c['condition_steps'], lot_ratio=c['lot_ratio'],
                           pct_complete=c['pct_complete'], n_main=c['n_main_buildings'], n_second=c['n_second_units'],
                           warnings=','.join(c['warnings'])) for p in packets for c in p['candidates']])

frames = []
for f in sorted(glob.glob(str(AK / 'labels' / 'batch_*.csv'))):
    df = pd.read_csv(f, dtype=str, keep_default_na=False)
    df['batch'] = Path(f).stem
    frames.append(df)
labels = pd.concat(frames, ignore_index=True)
labels.columns = [c.strip() for c in labels.columns]
for c in ('label', 'codes', 'note', 'case_id', 'candidate_id'):
    labels[c] = labels[c].str.strip()

subject_rows = labels[labels.candidate_id.str.upper() == 'SUBJECT']
cand = labels[labels.candidate_id.str.upper() != 'SUBJECT'].copy()
cand['candidate_id'] = pd.to_numeric(cand['candidate_id'], errors='coerce').astype('Int64')

problems = []
dups = cand[cand.duplicated(['case_id', 'candidate_id'], keep=False)]
if len(dups):
    problems.append(f'{len(dups)} duplicate label rows')
cand = cand.drop_duplicates(['case_id', 'candidate_id'], keep='first')
key = facts.merge(cand[['case_id', 'candidate_id', 'label', 'codes', 'note', 'batch']],
                  on=['case_id', 'candidate_id'], how='left')
missing = key[key.label.isna()]
extra = cand.merge(facts[['case_id', 'candidate_id']], how='left', indicator=True).query('_merge == "left_only"')
if len(missing):
    problems.append(f'{len(missing)} candidates without a label')
if len(extra):
    problems.append(f'{len(extra)} labels for candidates not in the packets')

# ---- Adjudication (Rules Doc 6.4 step 5): settle reviewer inconsistencies, keep the originals ----
key['original_label'], key['original_codes'] = key.label, key.codes
adjudications = []
bath_r8 = (key.label == 'Reject') & (key.codes == 'R8') & key.note.fillna('').str.contains('bath', case=False)
key.loc[bath_r8, ['label', 'codes']] = ['Adjust', 'F4']
key.loc[bath_r8, 'note'] = 'adjudicated: baths are display-only (Rules 3.5); ' + key.loc[bath_r8, 'note']
adjudications.append(dict(rule='bath-only data issue is Adjust/F4, not R8 (Rules 3.5: bathrooms display only)',
                          rows=int(bath_r8.sum())))
r7_rounded = key.label.isin(['Keep', 'Adjust']) & key.warnings.str.contains('R7') & (key.lot_ratio <= 2.0)
key.loc[r7_rounded, ['label', 'codes']] = ['Reject', 'R7']
key.loc[r7_rounded, 'note'] = 'adjudicated: lot ratio is above 2.0 before rounding (Rules 3.3); ' + key.loc[r7_rounded, 'note']
adjudications.append(dict(rule='lot shown as 2.0 is above 2.0 before rounding, so Reject R7 (Rules 3.3)',
                          rows=int(r7_rounded.sum())))

VALID = {'Keep': {''}, 'Adjust': {'F2', 'F4'}, 'Reject': {'R6', 'R7', 'R8', 'R9', 'R11'}}
bad = key[key.label.notna() & ~key.apply(lambda r: r.label in VALID and r.codes in VALID[r.label], axis=1)]
if len(bad):
    problems.append(f'{len(bad)} rows with an invalid label/code combination')

# Consistency with the facts (these are reported, not overwritten: the reviewer's call stands).
usable = key.label.isin(['Keep', 'Adjust'])
checks = {
    'kept_but_unfinished': key[usable & (key.pct_complete < 100)],
    'kept_lot_over_2x': key[usable & (key.lot_ratio > 2.0)],
    'kept_with_second_unit': key[usable & (key.n_second > 0)],
    'kept_R6_flag_without_note': key[usable & key.warnings.str.contains('R6') & (key.note == '')],
    'condition_differs_but_plain_keep': key[(key.label == 'Keep') & (key.condition_steps > 0)],
    'rejected_without_any_flag': key[(key.label == 'Reject') & (key.warnings == '')],
}
consistency = {k: len(v) for k, v in checks.items()}
examples = {k: v.head(5)[['case_id', 'candidate_id', 'label', 'codes', 'note']].to_dict('records')
            for k, v in checks.items() if len(v)}

# ---- Outcome per home: the Rules Doc tier procedure on the reviewers' usable set ----
outcomes = []
a4 = set(subject_rows.case_id)
for p in packets:
    cid, sid = p['case_id'], p['subject']['prop_id']
    case_rows = key[key.case_id == cid].sort_values('rank')
    ok = case_rows[case_rows.label.isin(['Keep', 'Adjust'])]
    base = dict(case_id=cid, split=p['split'], subject_id=sid, hood_cd=p['subject']['hood_cd'],
                n_candidates=len(case_rows), n_usable=len(ok))
    if cid in a4:
        outcomes.append({**base, 'outcome': 'abstain', 'reason': 'A4', 'tier': None, 'comps': ''})
        continue
    for tier in (1, 2, 3):
        pick = ok[ok.tier <= tier]
        if len(pick) >= RULES.min_candidates_before_loosening:
            break
    comps = [int(x) for x in pick.candidate_id.head(RULES.max_candidates_kept)]
    if not comps:
        outcomes.append({**base, 'outcome': 'abstain', 'reason': 'A1', 'tier': tier, 'comps': ''})
        continue
    res = compute_comparison(sid, comps)
    outcome, reason = res['outcome'], res['reason']
    if outcome == 'case_pending_sensitivity':
        sens = sensitivity_check(sid, res['kept'], tier)
        outcome, reason = ('case', None) if sens['case_stands'] else ('abstain', 'A2')
    outcomes.append({**base, 'outcome': outcome, 'reason': reason, 'tier': tier,
                     'comps': ' '.join(map(str, res['kept'])), 'n_comps': len(res['kept']),
                     'indicated_value': res['indicated_value'],
                     'gap_pct': None if res['gap'] is None else round(100 * res['gap'], 2)})
out = pd.DataFrame(outcomes)

# ---- Baseline vs key ----
cmp_rows = []
for o in outcomes:
    b = run_baseline(o['subject_id'])
    kset, bset = set(o['comps'].split()) if o['comps'] else set(), set(map(str, b['comps']))
    cmp_rows.append(dict(case_id=o['case_id'], split=o['split'], key_outcome=o['outcome'], base_outcome=b['outcome'],
                         key_reason=o['reason'], base_reason=b['reason'],
                         overlap=len(kset & bset), key_n=len(kset), base_n=len(bset)))
cmpdf = pd.DataFrame(cmp_rows)
prec = cmpdf.overlap.sum() / max(cmpdf.base_n.sum(), 1)
rec = cmpdf.overlap.sum() / max(cmpdf.key_n.sum(), 1)
mech = key.assign(mech=lambda d: d.apply(lambda r: 'Reject' if r.warnings else ('Adjust' if r.condition_steps else 'Keep'), axis=1))
baseline_vs_key = dict(
    homes=len(cmpdf), outcome_agreement=round((cmpdf.key_outcome == cmpdf.base_outcome).mean(), 4),
    outcome_agreement_heldout=round((cmpdf.query('split == "heldout"').key_outcome
                                     == cmpdf.query('split == "heldout"').base_outcome).mean(), 4),
    comps_precision=round(prec, 4), comps_recall=round(rec, 4),
    candidate_label_agreement_with_mechanical_rules=round((mech.mech == mech.label).mean(), 4),
    confusion=pd.crosstab(cmpdf.key_outcome, cmpdf.base_outcome).to_dict(),
    disagreements=cmpdf[cmpdf.key_outcome != cmpdf.base_outcome].head(15).to_dict('records'))

# ---- Outputs ----
key.to_csv(AK / 'answer_key_candidates.csv', index=False)
out.to_csv(AK / 'answer_key_outcomes.csv', index=False)
report = dict(homes=len(packets), candidates=len(facts), labeled=int(key.label.notna().sum()), problems=problems,
              adjudications=adjudications,
              subject_A4_rows=subject_rows[['case_id', 'note']].to_dict('records'),
              label_counts=key.label.value_counts().to_dict(),
              code_counts=key[key.codes != ''].codes.value_counts().to_dict() if 'codes' in key else {},
              consistency_warnings=consistency, examples=examples,
              outcomes=out.groupby(['outcome', 'reason'], dropna=False).size().reset_index(name='n').to_dict('records'),
              outcomes_by_split=out.groupby(['split', 'outcome']).size().reset_index(name='n').to_dict('records'))
(AK / 'validation_report.json').write_text(json.dumps(report, indent=2, default=str))
(AK / 'baseline_vs_key.json').write_text(json.dumps(baseline_vs_key, indent=2, default=str))

random.seed(385)
audit_ids = random.sample(sorted(out.query('split == "dev"').case_id), 10) + \
            random.sample(sorted(out.query('split == "heldout"').case_id), 40)
audit = key[key.case_id.isin(audit_ids)][['case_id', 'subject_id', 'rank', 'candidate_id', 'tier', 'condition_steps',
                                          'lot_ratio', 'pct_complete', 'n_main', 'n_second', 'warnings',
                                          'label', 'codes', 'note']]
audit = audit.assign(auditor_label='', auditor_codes='', auditor_note='')
audit.to_csv(AK / 'audit_sample.csv', index=False)

print(json.dumps({k: report[k] for k in ('homes', 'candidates', 'labeled', 'problems', 'adjudications', 'label_counts', 'code_counts',
                                          'consistency_warnings')}, indent=1, default=str))
print('outcomes:', out.groupby(['outcome', 'reason'], dropna=False).size().to_dict())
print('baseline vs key:', {k: baseline_vs_key[k] for k in ('outcome_agreement', 'outcome_agreement_heldout',
                                                            'comps_precision', 'comps_recall',
                                                            'candidate_label_agreement_with_mechanical_rules')})
