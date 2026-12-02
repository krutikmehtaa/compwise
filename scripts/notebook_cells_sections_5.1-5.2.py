# %% [markdown]
# ### 5.1 One case, tool by tool
# The same tools the agent uses, called in order for one home, from the search for comparables to the sensitivity check, with what each tool was asked and what it answered. The default home is 9102 Atwater Cv (a development home): it looks like a Case at first, then the sensitivity check shows the result depends on one assumption, so the answer is Abstain (A2).

# %%
def walkthrough(subject_prop_id):
    """Run one home through the tools in order and print each call and its answer."""
    n = [0]

    def step(tool, args, answer):
        n[0] += 1
        print(f"\n[{n[0]}] {tool}({', '.join(f'{k}={v}' for k, v in args.items())})\n    -> {answer}")

    s = get_home(subject_prop_id)
    print(f"SUBJECT {s['prop_id']}  {s['situs_address']} | hood {s['hood_cd']}, class {s['class_cd']}, condition "
          f"{s['condition_cd']}, {s['living_area']:,.0f} sq ft, built {s['yr_built']}, lot {s['lot_sqft']:,.0f} sq ft | "
          f"TCAD market value ${s['market_value']:,.0f}")
    if s['ineligible_codes']:
        print(f"Subject has data problems {s['ineligible_codes']}: Abstain A4")
        return
    # 1. Find comparables: strictest tier first, loosen only if fewer than 8 usable homes.
    for tier in (1, 2, 3):
        found = search_roll(s['prop_id'], tier, limit=10_000)
        f, cands = found['filters'], found['candidates']
        usable = [c for c in cands if not c['warnings']]
        step('search_roll', dict(subject_prop_id=s['prop_id'], tier=tier),
             f"same hood and class, condition {'/'.join(f['conditions'])}, {f['area_min']:,}-{f['area_max']:,} sq ft, "
             f"built {f['year_min']}-{f['year_max']}: {found['n_found']} found, {len(usable)} without warnings "
             f"({'enough, stop here' if len(usable) >= RULES.min_candidates_before_loosening else 'fewer than 8, loosen'})")
        if len(usable) >= RULES.min_candidates_before_loosening:
            break
    # 2. Look into a flagged candidate (values are never shown to the matcher).
    warned = [c for c in cands[:RULES.max_candidates_kept + 10] if c['warnings']]
    if warned:
        w = warned[0]
        imp = get_improvements(w['prop_id'])
        buildings = {}
        for seg in imp['segments']:
            buildings.setdefault((seg['imprv_id'], seg['imprv_type'], seg['imprv_desc']), []).append(seg['detail_desc'])
        step('get_improvements', dict(prop_id=w['prop_id']),
             f"warnings {w['warnings']}; {len(buildings)} building(s): " +
             ' | '.join(f"{t} {d}: {', '.join(parts[:5])}" for (_, t, d), parts in buildings.items()) +
             '  -> left out of the comparable set')
    comps = [c['prop_id'] for c in usable[:RULES.max_candidates_kept]]
    print(f"\n    The {len(comps)} closest usable homes (ranked by size, then age; no values used):")
    display(pd.DataFrame(usable[:RULES.max_candidates_kept])[
        ['prop_id', 'situs_address', 'condition_cd', 'living_area', 'yr_built', 'lot_sqft']])
    # 3. Adjust each comparable to the subject and take the median.
    res = compute_comparison(s['prop_id'], comps)
    step('compute_comparison', dict(subject_prop_id=s['prop_id'], comp_prop_ids=f'[{len(comps)} ids]'),
         f"median adjusted value ${res['indicated_value']:,.0f} vs TCAD ${s['market_value']:,.0f}: "
         f"gap {100 * res['gap']:.1f}% -> {res['outcome']} {res['reason'] or ''}")
    display(pd.DataFrame(res['rows'])[['prop_id', 'market_value', 'adj_land', 'adj_size', 'adj_age',
                                       'adjusted_value', 'gross_pct', 'flags', 'rejected']])
    outcome, reason = res['outcome'], res['reason']
    # 4. A possible Case must survive small changes to the comparables and the adjustments.
    if outcome == 'case_pending_sensitivity':
        sens = sensitivity_check(s['prop_id'], res['kept'], tier)
        gaps = [g for _, g in sens['alternatives']]
        step('sensitivity_check', dict(subject_prop_id=s['prop_id'], comp_prop_ids=f'[{len(res["kept"])} ids]', tier=tier),
             f"{len(gaps)} re-runs, {100 * sens['share_holding']:.0f}% keep a gap of 5% or more (need 80%), "
             f"lowest {100 * min(gaps):.1f}% (must stay above 0) -> {'Case stands' if sens['case_stands'] else 'flips: Abstain A2'}")
        display(pd.DataFrame(sens['alternatives'], columns=['re-run', 'gap_pct']).assign(
            gap_pct=lambda d: (100 * d.gap_pct).round(1)))
        outcome, reason = ('case', None) if sens['case_stands'] else ('abstain', 'A2')
    # 5. The legal basis the packet cites.
    law = search_law('Sec. 41.43 unequal appraisal median appraised value comparable properties appropriately adjusted', k=1)
    hit = law['results'][0]
    step('search_law', dict(query='unequal appraisal, median of comparables'), f"{hit['cite']} ({hit['source']})")
    print(f"\nRESULT: {outcome.upper()} {reason or ''}")


walkthrough(495433)     # 9102 Atwater Cv

# %% [markdown]
# ### 5.2 Second baseline: fixed matcher + LLM summary
# The fixed matcher picks the comparables and does the math exactly as above; a language model (the course's gpt-5-nano through Portkey) only **writes the explanation** for the homeowner. Its outcome is therefore the matcher's outcome. What we score is the writing:
# - **citation accuracy:** every dollar figure, percentage and property ID in the summary must appear in the facts the model was given;
# - **outcome consistency:** the summary must state the same outcome the calculator reached.
#
# This tells us how much a model adds, or gets wrong, when it only explains a fixed result, compared with the full agent that also chooses and checks comparables. `RUN_LLM` is off so that *Run all* spends no model credit; turn it on to (re)write the summaries. They are saved under `results/eval/matcher_llm/` and reused.

# %%
import re as _re

LLM_MODEL = '@30875-fall26-openai/gpt-5-nano'
RUN_LLM = False

REASON_TEXT = {'A1': 'fewer than 5 usable comparables', 'A2': 'the result changes under the sensitivity check',
               'A3': 'the gap is under 5%', 'A4': 'the subject record has a data problem',
               'A5': 'most comparables needed heavy or condition adjustments', 'A6': 'the run hit its limits'}

SUMMARY_INSTRUCTIONS = """You explain a finished CompWise unequal-appraisal comparison to a homeowner in plain English.
Use ONLY the facts in the JSON input. Every dollar amount, percentage and property ID you write must appear in the input.
State the outcome exactly as given: "case" (the home's value is out of line with similar homes), "no_case", or "abstain"
(with its reason). Never change the outcome, never promise a tax reduction or a hearing result, and say the figures come
from 2026 TCAD records. Mention the median adjusted value, the gap and two or three comparables by property ID.
Reply with JSON only: {"outcome": "case" | "no_case" | "abstain", "summary": "<120 to 200 words>"}"""


def course_client():
    """OpenAI client for the course gateway; the key stays in Colab Secrets."""
    from google.colab import userdata
    from openai import OpenAI
    key = userdata.get('OPENAI_API_KEY')
    if not key:
        raise RuntimeError('Add OPENAI_API_KEY to Colab Secrets and allow notebook access.')
    return OpenAI(api_key=key, base_url='https://api.portkey.ai/v1', timeout=60)


def summary_facts(r):
    """The only facts the summary model sees: the matcher's finished result."""
    s = get_home(r['subject_prop_id'])
    facts = dict(subject_prop_id=s['prop_id'], address=s['situs_address'], neighborhood=s['hood_cd'],
                 living_area_sqft=s['living_area'], year_built=s['yr_built'], tcad_market_value=s['market_value'],
                 outcome=r['outcome'], reason=r['reason'], reason_meaning=REASON_TEXT.get(r['reason']),
                 rules={'case_gap_pct': 5, 'min_comparables': 5, 'sensitivity_agreement_pct': 80})
    if r.get('comparison'):
        facts.update(search_tier=r['tier'], median_adjusted_value=r['median_adjusted'],
                     gap_pct=round(100 * r['gap'], 1), comparables=[
                         {k: row[k] for k in ('prop_id', 'market_value', 'adj_land', 'adj_size', 'adj_age',
                                              'adjusted_value', 'gross_pct', 'flags')}
                         for row in r['comparison'] if not row['rejected']])
        if r['outcome'] == 'case' or r['reason'] == 'A2':
            sens = sensitivity_check(r['subject_prop_id'], r['comps'], r['tier'])
            facts['sensitivity'] = dict(reruns=len(sens['alternatives']),
                                        pct_keeping_5pct_gap=round(100 * sens['share_holding']),
                                        lowest_gap_pct=round(100 * min(g for _, g in sens['alternatives']), 1))
    return facts


def run_llm_summary(subject_prop_id, client, model=LLM_MODEL):
    t0 = time.time()
    r = run_baseline(subject_prop_id)
    facts = summary_facts(r)
    resp = client.responses.create(model=model, instructions=SUMMARY_INSTRUCTIONS,
                                   input=json.dumps(facts, default=float))
    text = resp.output_text or ''
    try:
        out = json.loads(text[text.index('{'): text.rindex('}') + 1])
    except ValueError:
        out = {'outcome': None, 'summary': text}
    usage = getattr(resp, 'usage', None)
    return {**r, 'system': 'matcher_llm', 'facts': facts, 'summary': out.get('summary', ''),
            'summary_outcome': out.get('outcome'), 'model_calls': 1,
            'input_tokens': getattr(usage, 'input_tokens', None), 'output_tokens': getattr(usage, 'output_tokens', None),
            'seconds': round(time.time() - t0, 2)}


def _numbers(obj, out):
    if isinstance(obj, dict):
        for v in obj.values():
            _numbers(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _numbers(v, out)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        out.append(float(obj))
    return out


def check_summary(rec):
    """Every number in the summary (dollars, %, property IDs, in any format) must trace to the facts the model got."""
    facts = rec['facts']
    text = _re.sub(r'\b%s\b' % (_re.match(r'\s*(\d*)', str(facts.get('address', ''))).group(1) or 'x^'), ' ', rec.get('summary') or '')     # street numbers are not figures
    known = _numbers(facts, []) + [DATA_YEAR]
    targets = [abs(x) for x in known] + [abs(a - b) for a in known for b in known if a > 10_000 and b > 10_000]
    scale = {'k': 1e3, 'K': 1e3, 'thousand': 1e3, 'million': 1e6, 'M': 1e6}
    cited, bad = 0, []
    for m in _re.finditer(r'(\$\s?)?(?<![\w.])(-?\d[\d,]*(?:\.\d+)?)\s*(%|percent|k\b|K\b|thousand|million|M\b)?', text):
        v, unit = abs(float(m.group(2).replace(',', '').rstrip('.') or 0)), m.group(3)
        if unit in ('%', 'percent'):
            ok = any(abs(v - abs(x)) <= 0.15 for x in known)
        else:
            v *= scale.get(unit, 1)
            if v < 100 and not m.group(1):      # small counts ("12 comparables", "Tier 2") are not figures
                continue
            ok = any(abs(v - t) <= max(1, min(1_000, 0.005 * t)) for t in targets)
        cited += 1
        if not ok:
            bad.append(m.group(0).strip())
    return dict(cited=cited, unsupported=bad, outcome_consistent=rec.get('summary_outcome') == rec['outcome'])
