# %% [markdown]
# ## 11. Answer key: two judges and how disagreements are settled
# The 60 evaluation homes (20 development, 40 held out) were labeled by **two independent judges**. Each judge saw the same value-blind packet (the 25 closest Tier-3 candidates, with physical facts and building details only) and labeled every candidate Keep / Adjust / Reject with a rule code (Rules Doc §3 and §6), without seeing the other judge's labels or any system output.
#
# **Agreement** is reported as percent agreement and Cohen's kappa, for the three labels and for usable (Keep or Adjust) vs Reject, plus the outcome each judge's comparable set leads to (Rules Doc §6.5).
#
# **Disagreements** are settled in two steps (Rules Doc §6.4 step 5):
# 1. **By rule**, when a recorded fact or a written rule decides it: construction not complete → R9; a second living unit → R6; lot over 2× the subject's → R7; a bath-count problem is a flag, not a rejection, because baths are display only (§3.5); a data note that does not make the home unusable → Adjust F4; condition one step off → Adjust F2, otherwise Keep.
# 2. **By the third team member (adjudicator)** when it needs judgment: an extra building that may or may not be a dwelling (R6), an "other" reason (R11) or a real data problem (R8). The adjudicator reads both judges' notes, fills `final_label` and `final_code` in `data/answer_key/second_review/adjudication.csv`, names the rule, and sets `confirmed = yes`. Confirmed rows are never overwritten.
#
# Both judges' original labels and the final label are kept. The final key is what section 12 scores against.
#
# **From labels to the key's outcome.** The key applies the Rules Doc tier procedure to the judged candidates. Each tier is searched in full: the judges saw the 25 closest Tier-3 candidates, so a home beyond the packet uses the warning rule, which the judges matched on every candidate they labeled. (Fixed 30 Nov: the first version looked only inside the 25-home packet, so for 5 held-out homes the key loosened to Tier 2 while a full Tier-1 search had enough homes.) Because the judges never departed from the warning rule, this key checks **rule-consistent selection**, not independent expert judgment; an independent human spot check is planned separately.

# %%
AK_DIR = PROJECT_ROOT / 'data' / 'answer_key'
SR_DIR = AK_DIR / 'second_review'
EVAL_CASES = SUBJECTS.head(60).copy()          # the 60 evaluation homes: 20 development, 40 held out
EVAL_IDS = set(EVAL_CASES.case_id)
LABELS = ['Keep', 'Adjust', 'Reject']


def cohen_kappa(a, b):
    a, b = list(a), list(b)
    cats = sorted(set(a) | set(b))
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return round((po - pe) / (1 - pe), 3) if pe < 1 else 1.0


def _clean(df):
    df = df.fillna('')
    for c in ('label', 'codes', 'note'):
        df[c] = df[c].astype(str).str.strip()
    return df


cand_all = pd.read_csv(AK_DIR / 'answer_key_candidates.csv', dtype={'codes': str, 'original_codes': str})
judge_a = _clean(cand_all[cand_all.case_id.isin(EVAL_IDS)].copy())
judge_a['label_a'], judge_a['code_a'], judge_a['note_a'] = judge_a.original_label, judge_a.original_codes.fillna(''), judge_a.note
judge_b = _clean(pd.concat([pd.read_csv(f, dtype=str, keep_default_na=False)
                            for f in sorted((SR_DIR / 'labels').glob('group_*.csv'))], ignore_index=True))
subj_b = set(judge_b[judge_b.candidate_id.str.upper() == 'SUBJECT'].case_id)
judge_b = judge_b[judge_b.candidate_id.str.upper() != 'SUBJECT'].copy()
judge_b['candidate_id'] = judge_b.candidate_id.astype(int)
judge_b = judge_b.drop_duplicates(['case_id', 'candidate_id']).rename(
    columns={'label': 'label_b', 'codes': 'code_b', 'note': 'note_b'})
pair = judge_a.merge(judge_b[['case_id', 'candidate_id', 'label_b', 'code_b', 'note_b']],
                     on=['case_id', 'candidate_id'], how='left')
assert pair.label_b.notna().all(), f'{pair.label_b.isna().sum()} candidates have no second label'
pair['usable_a'] = pair.label_a.isin(['Keep', 'Adjust'])
pair['usable_b'] = pair.label_b.isin(['Keep', 'Adjust'])

agreement = pd.DataFrame([
    dict(level='candidate: Keep / Adjust / Reject', n=len(pair),
         agreement=round((pair.label_a == pair.label_b).mean(), 3), kappa=cohen_kappa(pair.label_a, pair.label_b)),
    dict(level='candidate: usable vs Reject', n=len(pair),
         agreement=round((pair.usable_a == pair.usable_b).mean(), 3), kappa=cohen_kappa(pair.usable_a, pair.usable_b)),
])
both_reject = pair[(pair.label_a == 'Reject') & (pair.label_b == 'Reject')]
print('Same reason code when both judges reject:', f'{(both_reject.code_a == both_reject.code_b).mean():.0%}',
      f'of {len(both_reject)}')
display(pd.crosstab(pair.label_a.rename('judge A'), pair.label_b.rename('judge B'), margins=True))

# %%
def propose(r):
    """Settle a disagreement by a recorded fact where one decides it; otherwise send it to the adjudicator."""
    w = str(r.warnings or '')
    if r.pct_complete < 100:
        return 'Reject', 'R9', 'Rules 3.3 R9: construction not 100% complete', 'rule'
    if r.n_second > 0:
        return 'Reject', 'R6', 'Rules 3.3 R6: a second living unit', 'rule'
    if 'R7' in w:
        return 'Reject', 'R7', 'Rules 3.3 R7: lot more than 2x the subject lot (before rounding)', 'rule'
    flag = 'F2' if r.condition_steps > 0 else 'F4'
    notes = f'{r.note_a} {r.note_b}'.lower()
    usable_one = (r.label_a in ('Keep', 'Adjust')) or (r.label_b in ('Keep', 'Adjust'))
    if 'R8' in (r.code_a, r.code_b) and 'bath' in notes and usable_one:
        return 'Adjust', flag, 'Rules 3.5: bathrooms are display only, so a bath-count problem is a flag, not R8', 'rule'
    if {r.label_a, r.label_b} <= {'Keep', 'Adjust'}:
        if 'F4' in (r.code_a, r.code_b):
            return 'Adjust', 'F4', 'Rules 6.3 F4: a noted data issue that does not invalidate the comparable keeps a flag', 'rule'
        return (('Adjust', 'F2', 'Rules 3.2: condition one step off is Adjust F2', 'rule') if r.condition_steps > 0
                else ('Keep', '', 'Rules 3.2: same condition, no flag', 'rule'))
    return '', '', 'needs judgment (R6 building, R8 data problem or R11): read both notes', 'adjudicator'


disagree = pair[(pair.label_a != pair.label_b) | ((pair.label_a == pair.label_b) & (pair.code_a != pair.code_b))].copy()
disagree[['proposed_label', 'proposed_code', 'rule', 'decided_by']] = disagree.apply(
    lambda r: pd.Series(propose(r)), axis=1)
sheet_path = SR_DIR / 'adjudication.csv'
cols = ['case_id', 'subject_id', 'candidate_id', 'rank', 'tier', 'condition_steps', 'lot_ratio', 'pct_complete',
        'n_main', 'n_second', 'warnings', 'label_a', 'code_a', 'note_a', 'label_b', 'code_b', 'note_b',
        'proposed_label', 'proposed_code', 'rule', 'decided_by']
sheet = disagree[cols].assign(final_label=lambda d: d.proposed_label, final_code=lambda d: d.proposed_code,
                              adjudicator_note='', confirmed=lambda d: np.where(d.decided_by == 'rule', 'yes', ''))
if sheet_path.exists():                       # keep every row the adjudicator already confirmed
    old = pd.read_csv(sheet_path, dtype=str, keep_default_na=False)
    old = old[old.confirmed.str.lower() == 'yes'].set_index(['case_id', 'candidate_id'])
    for i, r in sheet.iterrows():
        k = (r.case_id, str(r.candidate_id))
        if k in old.index:
            for c in ('final_label', 'final_code', 'adjudicator_note', 'confirmed'):
                sheet.at[i, c] = old.loc[k, c]
sheet.to_csv(sheet_path, index=False)
pending = sheet[sheet.confirmed.str.lower() != 'yes']
print(f'{len(sheet)} candidates where the judges differ: {int((sheet.decided_by == "rule").sum())} settled by a rule, '
      f'{int((sheet.decided_by != "rule").sum())} for the adjudicator ({len(pending)} still unconfirmed).')
print(sheet.groupby('rule').size().sort_values(ascending=False).to_string())

# %%
def outcome_from_labels(subject_id, usable_by_id, subject_problem=False):
    """Rules Doc tier procedure on judged candidates ({prop_id: usable?}) -> outcome for the answer key."""
    if subject_problem:
        return dict(outcome='abstain', reason='A4', tier=None, comps=[], indicated_value=None, gap=None)
    # Judges saw the 25 closest Tier-3 candidates. Each tier is searched in full (as the matcher does); a candidate the
    # judges labeled uses their label, one beyond the packet uses the warning rule (judges matched it on every label).
    for tier in (1, 2, 3):
        found = search_roll(subject_id, tier, limit=10_000)['candidates']
        pick = [c['prop_id'] for c in found if usable_by_id.get(c['prop_id'], not c['warnings'])]
        if len(pick) >= RULES.min_candidates_before_loosening:
            break
    comps = pick[:RULES.max_candidates_kept]
    if not comps:
        return dict(outcome='abstain', reason='A1', tier=tier, comps=[], indicated_value=None, gap=None)
    res = compute_comparison(subject_id, comps)
    outcome, reason = res['outcome'], res['reason']
    if outcome == 'case_pending_sensitivity':
        stands = sensitivity_check(subject_id, res['kept'], tier)['case_stands']
        outcome, reason = ('case', None) if stands else ('abstain', 'A2')
    return dict(outcome=outcome, reason=reason, tier=tier, comps=res['kept'],
                indicated_value=res['indicated_value'], gap=res['gap'])


final = pair.copy()
final['final_label'] = np.where(final.label_a == final.label_b, final.label, '')   # judge A's settled label
fix = sheet.set_index(['case_id', 'candidate_id'])
for i, r in final.iterrows():
    k = (r.case_id, r.candidate_id)
    if k in fix.index:
        f = fix.loc[k]
        # Unconfirmed judgment rows fall back to judge A's adjudicated label until the adjudicator decides.
        final.at[i, 'final_label'] = f.final_label if f.final_label else r.label
subj_a = set(pd.read_csv(AK_DIR / 'answer_key_outcomes.csv').query('reason == "A4"').case_id)
rows_out = []
for _, c in EVAL_CASES.iterrows():
    g = final[final.case_id == c.case_id]
    problem = bool(get_home(c.prop_id)['ineligible_codes']) or (c.case_id in subj_a and c.case_id in subj_b)
    ids = [int(x) for x in g.candidate_id]
    oa = outcome_from_labels(int(c.prop_id), dict(zip(ids, g.usable_a)), c.case_id in subj_a)
    ob = outcome_from_labels(int(c.prop_id), dict(zip(ids, g.usable_b)), c.case_id in subj_b)
    of = outcome_from_labels(int(c.prop_id), dict(zip(ids, g.final_label.isin(['Keep', 'Adjust']))), problem)
    rows_out.append(dict(case_id=c.case_id, split=c.split, subject_id=int(c.prop_id), outcome_a=oa['outcome'],
                         outcome_b=ob['outcome'], outcome=of['outcome'], reason=of['reason'], tier=of['tier'],
                         comps=' '.join(map(str, of['comps'])), indicated_value=of['indicated_value'],
                         gap_pct=None if of['gap'] is None else round(100 * of['gap'], 2)))
KEY_EVAL = pd.DataFrame(rows_out)
KEY_EVAL.to_csv(AK_DIR / 'answer_key_eval60.csv', index=False)
agreement = pd.concat([agreement, pd.DataFrame([dict(
    level='home: Case / No case / Abstain', n=len(KEY_EVAL),
    agreement=round((KEY_EVAL.outcome_a == KEY_EVAL.outcome_b).mean(), 3),
    kappa=cohen_kappa(KEY_EVAL.outcome_a, KEY_EVAL.outcome_b))])], ignore_index=True)
agreement.to_csv(SR_DIR / 'agreement.csv', index=False)
display(agreement)
display(pd.crosstab(KEY_EVAL.outcome_a.rename('judge A'), KEY_EVAL.outcome_b.rename('judge B'), margins=True))
print('Final key, held-out homes:', KEY_EVAL.query('split == "heldout"').outcome.value_counts().to_dict())
_w = cand_all.assign(warned=cand_all.warnings.fillna('') != '', usable=cand_all.label.isin(['Keep', 'Adjust']))
print(f"How the key relates to the warning rule (all {len(_w):,} labeled candidates): judges kept "
      f"{int((_w.warned & _w.usable).sum())} warned candidates and rejected {int((~_w.warned & ~_w.usable).sum())} "
      "unwarned ones. The key therefore checks rule-consistent selection; it is not an independent expert opinion.")

# %% [markdown]
# ## 12. Evaluation on the held-out homes
# Every system is scored the same way on the **40 held-out homes** (Rules Doc §6.6), against the final key from section 11.
#
# | System | Picks comparables | Model's job |
# | :- | :- | :- |
# | Fixed matcher | code (section 5) | none |
# | Matcher + LLM summary | code (section 5) | writes the explanation (5.2) |
# | Exception-review agent (main agent) | code, plus the model's review of unusual candidates and abstentions (10b) | inspects and decides the exceptions |
# | Full agent, fixed gateway | the model, through `FixedGateway` (10b) | runs the whole case |
# | Full agent, first run | the model, through the original gateway (6) | runs the whole case (kept for comparison) |
#
# **How to read outcome accuracy.** The key applies the same selection procedure as the matcher to the judges' labels, and the judges' labels matched the warning rule on every candidate (section 11). So the key checks *rule-consistent selection*, and the fixed matcher matches it by construction. An agent cannot beat the matcher on this number; a gap below it is either a workflow failure or a deliberate, evidenced departure from the warning rule. The agent's own contribution is therefore reported separately: what it reviewed, what it overrode and why, abstentions it changed, fallbacks, and cost.
#
# **Metrics:** outcome accuracy, Case precision / recall, false Cases, correct abstentions, comparable precision / recall, rule following (right tier, comparables from that tier, at most 12, sensitivity before every Case, valid codes), calculation accuracy, citation accuracy (LLM summary), and cost (seconds, model calls, tokens per home). Model runs are saved and reused; the `RUN_*` switches are off so *Run all* spends no credit.

# %%
from dataclasses import asdict as _asdict

EVAL_DIR = RESULTS_DIR / 'eval'
EVAL_DIR.mkdir(exist_ok=True)
VALID_KEEP, VALID_REJECT = {'', 'F2', 'F3', 'F4'}, {'R6', 'R7', 'R8', 'R9', 'R11'}
EXTRA_COUNTS = ('fallback', 'reviewed', 'overrides', 'review_incomplete', 'changed_by_review')


def record_from_baseline(r, system='fixed_matcher'):
    return dict(system=system, subject_id=int(r['subject_prop_id']), outcome=r['outcome'], reason=r['reason'],
                tier=r.get('tier'), comps=[int(x) for x in r.get('comps', [])],
                indicated_value=r.get('median_adjusted'), gap=r.get('gap'),
                sensitivity_ran=any('sensitivity' in t for t in r.get('trace', [])), extra_checks={},
                seconds=r.get('seconds'), model_calls=r.get('model_calls', 0),
                tokens=(r.get('input_tokens') or 0) + (r.get('output_tokens') or 0))


def record_from_agent(case, system='agent'):
    d = case if isinstance(case, dict) else {**_asdict(case), 'inspected': sorted(case.inspected)}
    comp = d.get('comparison') or {}
    searched = {int(k): v for k, v in (d.get('searched') or {}).items()}
    decisions = {int(k): v for k, v in (d.get('decisions') or {}).items()}
    tiers = sorted(searched)
    fallback = any(t.get('event') == 'fallback_to_matcher' for t in d.get('trace', []))
    checks = {
        'valid_codes': all((v['decision'] == 'keep' and v['code'] in VALID_KEEP) or
                           (v['decision'] == 'reject' and v['code'] in VALID_REJECT) for v in decisions.values()),
        'every_decision_has_reason': all(v.get('note') for v in decisions.values()),
    }
    usage = d.get('model_usage') or {}
    return dict(system=system, subject_id=int(d['subject_id']), outcome=d.get('outcome'), reason=d.get('reason'),
                tier=max(tiers) if tiers and not fallback else None, comps=[int(x) for x in comp.get('kept', [])],
                indicated_value=comp.get('indicated_value'), gap=comp.get('gap'), fallback=int(fallback),
                sensitivity_ran=d.get('sensitivity') is not None or fallback, extra_checks=checks,
                seconds=d.get('elapsed_seconds'), model_calls=usage.get('calls') or d.get('model_turns'),
                tokens=(usage.get('input_tokens') or 0) + (usage.get('output_tokens') or 0))


def record_from_review(r):
    decisions = {int(k): v for k, v in r.get('decisions', {}).items()}
    checks = {'evidence_for_every_decision': all(v.get('evidence') for v in decisions.values()),
              'valid_codes': all((v['decision'] == 'keep' and v['code'] in VALID_KEEP) or
                                 (v['decision'] == 'reject' and v['code'] in VALID_REJECT) for v in decisions.values())}
    first = r['rounds'][0] if r.get('rounds') else {}
    return dict(system='exception_review', subject_id=int(r['subject_prop_id']), outcome=r['outcome'], reason=r['reason'],
                tier=r.get('tier'), comps=[int(x) for x in r.get('comps', [])], indicated_value=r.get('median_adjusted'),
                gap=r.get('gap'), sensitivity_ran=r.get('sensitivity_ran', False), extra_checks=checks,
                reviewed=len(decisions), overrides=len(r.get('overrides', [])),
                review_incomplete=int(any(t.get('event') == 'review_incomplete' for t in r.get('trace', []))),
                changed_by_review=int((first.get('outcome'), first.get('reason')) != (r['outcome'], r['reason'])),
                seconds=r.get('seconds'), model_calls=r.get('model_calls', 0),
                tokens=(r.get('input_tokens') or 0) + (r.get('output_tokens') or 0))


_TIER_CACHE = {}


def rule_checks(rec):
    """Checks against the roll itself, the same for every system (a matcher fallback uses the matcher's tier)."""
    sid = rec['subject_id']
    if not rec['comps']:
        return dict(rec['extra_checks'])
    if sid not in _TIER_CACHE:
        found = {t: search_roll(sid, t, limit=10_000)['candidates'] for t in (1, 2, 3)}
        usable = {t: sum(not c['warnings'] for c in found[t]) for t in found}
        right = next((t for t in (1, 2, 3) if usable[t] >= RULES.min_candidates_before_loosening), 3)
        _TIER_CACHE[sid] = (right, {t: {c['prop_id'] for c in found[t]} for t in found})
    right, ids = _TIER_CACHE[sid]
    tier = rec['tier'] if rec['tier'] is not None else right
    checks = {'right_tier': tier == right or rec['system'] == 'exception_review',   # a review may change the tier
              'comps_from_search': set(rec['comps']) <= ids.get(tier, set()) | ids.get(3, set()),
              'at_most_12': len(rec['comps']) <= RULES.max_candidates_kept,
              'sensitivity_before_case': rec['outcome'] != 'case' or rec['sensitivity_ran']}
    return {**checks, **rec['extra_checks']}


def calc_ok(rec):
    if not rec['comps'] or rec['indicated_value'] is None:
        return None
    res = compute_comparison(rec['subject_id'], rec['comps'])
    return abs(res['indicated_value'] - rec['indicated_value']) < 1 and abs(res['gap'] - rec['gap']) < 1e-9


def _ratio(num, den):
    return round(num / den, 3) if den else None


def score(records, key):
    key = key.set_index('subject_id')
    rows = []
    for rec in records:
        k = key.loc[rec['subject_id']]
        kset = {int(x) for x in str(k.comps).split()} if isinstance(k.comps, str) and k.comps.strip() else set()
        checks = rule_checks(rec)
        rows.append(dict(subject_id=rec['subject_id'], key=k.outcome, key_reason=k.reason, system=rec['outcome'],
                         reason=rec['reason'], overlap=len(kset & set(rec['comps'])), key_n=len(kset), sys_n=len(rec['comps']),
                         rules_ok=all(checks.values()), failed_checks=[c for c, ok in checks.items() if not ok],
                         calc_ok=calc_ok(rec), seconds=rec.get('seconds'), model_calls=rec.get('model_calls'),
                         tokens=rec.get('tokens'),
                         **{x: rec[x] for x in ('citation_accuracy', 'outcome_consistent') + EXTRA_COUNTS if x in rec}))
    df = pd.DataFrame(rows)
    m = dict(homes=len(df), outcome_accuracy=round((df.key == df.system).mean(), 3),
             case_precision=_ratio(((df.system == 'case') & (df.key == 'case')).sum(), (df.system == 'case').sum()),
             case_recall=_ratio(((df.system == 'case') & (df.key == 'case')).sum(), (df.key == 'case').sum()),
             false_cases=int(((df.system == 'case') & (df.key != 'case')).sum()),
             correct_abstentions=_ratio(((df.system == 'abstain') & (df.key == 'abstain')).sum(), (df.key == 'abstain').sum()),
             comp_precision=_ratio(df.overlap.sum(), df.sys_n.sum()), comp_recall=_ratio(df.overlap.sum(), df.key_n.sum()),
             rule_following=round(df.rules_ok.mean(), 3),
             calculation_accuracy=round(df.calc_ok.dropna().astype(bool).mean(), 3) if df.calc_ok.notna().any() else None,
             seconds_per_home=round(df.seconds.astype(float).mean(), 2) if df.seconds.notna().any() else None,
             model_calls_per_home=round(df.model_calls.astype(float).mean(), 1),
             tokens_per_home=round(df.tokens.astype(float).mean()))
    if 'citation_accuracy' in df:
        m['citation_accuracy'] = round(df.citation_accuracy.mean(), 3)
        m['outcome_consistent_summaries'] = round(df.outcome_consistent.mean(), 3)
    for x in EXTRA_COUNTS:
        if x in df:
            m[f'{x}_total'] = int(df[x].sum())
    confusion = pd.crosstab(df.key.rename('key'), df.system.rename('system')).reindex(
        index=['case', 'no_case', 'abstain'], columns=['case', 'no_case', 'abstain'], fill_value=0)
    return m, df, confusion

# %%
HELDOUT = EVAL_CASES[EVAL_CASES.split == 'heldout']
RUN_REVIEW_EVAL = False                # True: exception-review agent on the held-out homes (only unusual candidates)
RUN_AGENT_V2_EVAL = False              # True: full agent with the fixed gateway (about 40 full model runs)
AGENT_MODEL_NAME = globals().get('AGENT_MODEL', LLM_MODEL)


def _saved(folder, run_one):
    """Run (if switched on) and load one saved JSON per held-out home; existing files are reused, never re-billed."""
    folder.mkdir(parents=True, exist_ok=True)
    if run_one:
        client = course_client()
        for p in HELDOUT.prop_id:
            out = folder / f'{int(p)}.json'
            if not out.exists():
                run_one(int(p), client, out)
    return [json.loads((folder / f'{int(p)}.json').read_text()) for p in HELDOUT.prop_id
            if (folder / f'{int(p)}.json').exists()]


base_runs = {int(p): run_baseline(int(p)) for p in HELDOUT.prop_id}
REC = {'fixed_matcher': [record_from_baseline(r) for r in base_runs.values()]}

llm = _saved(EVAL_DIR / 'matcher_llm', RUN_LLM and (lambda p, c, out: out.write_text(
    json.dumps(run_llm_summary(p, c), indent=2, default=float))))
if llm:
    REC['matcher_llm'] = []
    for r in llm:
        chk = check_summary(r)
        REC['matcher_llm'].append({**record_from_baseline(r, 'matcher_llm'),
                                   'citation_accuracy': 1 - len(chk['unsupported']) / chk['cited'] if chk['cited'] else 1.0,
                                   'outcome_consistent': chk['outcome_consistent']})

review = _saved(EVAL_DIR / 'exception_review', RUN_REVIEW_EVAL and (lambda p, c, out: run_exception_review(
    p, ReviewModel(c, AGENT_MODEL_NAME), save_path=out)))
if review:
    REC['exception_review'] = [record_from_review(r) for r in review]

v2 = _saved(RESULTS_DIR / 'agent_cases' / 'heldout_v2', RUN_AGENT_V2_EVAL and (lambda p, c, out: run_case_v2(
    p, ResponsesModel(c, AGENT_MODEL_NAME), AGENT_TOOLS, rules_version=RULES.version, save_path=out)))
if v2:
    REC['agent_fixed_gateway'] = [record_from_agent(d, 'agent_fixed_gateway') for d in v2]

v1 = _saved(RESULTS_DIR / 'agent_cases' / 'heldout', False)
if v1:
    REC['agent_first_run'] = [record_from_agent(d, 'agent_first_run') for d in v1]

results, details = {}, {}
for name, recs in REC.items():
    m, df, conf = score(recs, KEY_EVAL)
    results[name], details[name] = m, df
    df.to_csv(EVAL_DIR / f'heldout_{name}.csv', index=False)
    print(f'\n{name}: {len(recs)} held-out homes'); display(conf)
RESULTS_TABLE = pd.DataFrame(results)
RESULTS_TABLE.to_csv(EVAL_DIR / 'heldout_results.csv')
display(RESULTS_TABLE)

# %% [markdown]
# ### Failure analysis
# Where each system departs from the key, and why: the system's outcome and reason against the key's, the failed checks, and the agent's fallbacks. Below it, two traces read step by step: one exception review that changed or confirmed a result, and one full-agent case.

# %%
for name, df in details.items():
    miss = df[df.key != df.system]
    print(f"\n{name}: {len(miss)} of {len(df)} homes differ from the key")
    if len(miss):
        display(miss.assign(system_outcome=miss.system + ' ' + miss.reason.fillna(''))
                .groupby(['key', 'system_outcome']).size().rename('homes').reset_index())
    failed = pd.Series([c for fc in df.failed_checks for c in fc]).value_counts()
    if len(failed):
        print('failed checks:', failed.to_dict())


def show_review(r):
    print(f"Exception review {r['subject_prop_id']} {r['address']}: " +
          ' -> '.join(f"{x['stage']}: {x['outcome']} {x['reason'] or ''}" for x in r['rounds']))
    for t in r['trace']:
        if 'tool' in t:
            args = {k: v for k, v in (t['arguments'] or {}).items() if k != 'evidence'}
            print(f"  {t['tool']}({args})" + ('' if t['ok'] else f"  ERROR: {t['error']}"))
            if t['tool'] == 'flag_record' and t['ok']:
                print(f"      evidence: {t['arguments'].get('evidence')}")
        else:
            print(f"  [{t.get('event')}] {t.get('note', '')}")


def show_agent(d):
    print(f"Full agent {d['subject_id']}: {d['outcome']} {d.get('reason') or ''}, {d.get('model_turns')} turns")
    for t in d['trace']:
        if 'tool' in t:
            print(f"  {t['tool']}" + ('' if t['ok'] else f"  ERROR: {t['error'][:120]}"))
        else:
            print(f"  [{t.get('event')}] {t.get('why', '')}")


if review:
    changed = [r for r in review if (r['rounds'][0]['outcome'], r['rounds'][0]['reason']) != (r['outcome'], r['reason'])]
    show_review((changed or sorted(review, key=lambda r: -len(r['decisions'])))[0])
for d in (v2 or v1)[:1]:
    print()
    show_agent(d)

# %% [markdown]
# ### Exploratory: a 1% Case threshold (not part of the frozen evaluation)
# The rules stay frozen at a 5% gap for the main results. This table only shows what a 1% threshold would do to the same comparable sets, for both the key and each system. The homeowner-facing packet shows the exact gap either way.

# %%
from dataclasses import replace as _replace


def outcome_at_gap(subject_id, comps, tier, gap):
    global RULES
    frozen = RULES
    RULES = _replace(frozen, case_gap=gap)
    try:
        if not comps:
            return 'abstain'
        res = compute_comparison(subject_id, comps)
        if res['outcome'] == 'case_pending_sensitivity':
            return 'case' if sensitivity_check(subject_id, res['kept'], tier or 3)['case_stands'] else 'abstain'
        return res['outcome']
    finally:
        RULES = frozen


key_hold = KEY_EVAL[KEY_EVAL.split == 'heldout'].set_index('subject_id')
key_1 = {sid: outcome_at_gap(sid, [int(x) for x in str(k.comps).split()] if isinstance(k.comps, str) else [], k.tier, 0.01)
         for sid, k in key_hold.iterrows()}
gap_table = [dict(system='answer key', cases_at_5pct=int((key_hold.outcome == 'case').sum()),
                  cases_at_1pct=sum(v == 'case' for v in key_1.values()), accuracy_at_1pct=None)]
for name, recs in REC.items():
    o1 = {r['subject_id']: outcome_at_gap(r['subject_id'], r['comps'], r['tier'], 0.01) for r in recs}
    gap_table.append(dict(system=name, cases_at_5pct=sum(r['outcome'] == 'case' for r in recs),
                          cases_at_1pct=sum(v == 'case' for v in o1.values()),
                          accuracy_at_1pct=round(sum(o1[s] == key_1[s] for s in o1) / len(o1), 3)))
display(pd.DataFrame(gap_table))

# %% [markdown]
# **Larger check for the fixed matcher.** The same scorer on the other 360 held-out homes of the 500-home list. Their key is rebuilt here with the same full-search rule as section 11 (one judge per home, not double-judged).

# %%
key500 = pd.read_csv(AK_DIR / 'answer_key_outcomes.csv')
extra = key500[(key500.split == 'heldout') & ~key500.case_id.isin(EVAL_IDS)]
lab = cand_all[cand_all.case_id.isin(extra.case_id)]
rebuilt = []
for _, e in extra.iterrows():
    g = lab[lab.case_id == e.case_id]
    o = outcome_from_labels(int(e.subject_id), dict(zip(g.candidate_id.astype(int), g.label.isin(['Keep', 'Adjust']))),
                            e.reason == 'A4')
    rebuilt.append(dict(subject_id=int(e.subject_id), outcome=o['outcome'], reason=o['reason'],
                        comps=' '.join(map(str, o['comps']))))
m_ext, df_ext, conf_ext = score([record_from_baseline(run_baseline(int(p))) for p in extra.subject_id], pd.DataFrame(rebuilt))
display(conf_ext)
display(pd.Series(m_ext, name='fixed_matcher, 360 extra held-out homes'))
