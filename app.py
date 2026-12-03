"""CompWise homeowner demo. Run with: streamlit run app.py"""

from __future__ import annotations

import json
import os
from html import escape
from pathlib import Path
from uuid import uuid4

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import app_helpers as ui
import compwise_runtime as cw
from map_view import render_interactive_map
from review_text import reconcile_review, review_message, should_follow_up


ROOT = Path(__file__).resolve().parent
LEAFLET_CSS = (ROOT / "static" / "leaflet" / "leaflet.css").read_text(encoding="utf-8")
LEAFLET_JS = (ROOT / "static" / "leaflet" / "leaflet.js").read_text(encoding="utf-8")
SAVED = ROOT / "results" / "eval" / "intake_v2"
EXAMPLES = {
    "A second apartment": ("R1", "A comparable has a separate living unit."),
    "My floor area is wrong": ("C1", "The homeowner has a different measurement."),
    "Remove an expensive home": ("V1", "A request the agent should decline."),
    "I need to explain more": ("Q1", "A concern that needs a follow-up question."),
    "An implausible correction": ("I1", "A claimed change the records do not support."),
}

st.set_page_config(page_title="CompWise | Property comparison", page_icon="⌂", layout="wide",
                   initial_sidebar_state="expanded")
st.markdown("""
<style>
  :root { --ink:#111622; --blue:#346ff0; --sky:#d8f1fb; --lime:#c7fa78; --line:#cbd8e1; }
  body, .stApp { background:#f8faf9; color:var(--ink); font-family:Inter, Arial, sans-serif; }
  header[data-testid="stHeader"] { background:#f8faf9; }
  .block-container { max-width:1200px; padding-top:3.75rem; }
  section[data-testid="stSidebar"] { background:#f0f7fb; border-right:1px solid #cbdde7; }
  section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
  section[data-testid="stSidebar"] label,
  section[data-testid="stSidebar"] p { color:#172638!important; }
  section[data-testid="stSidebar"] .block-container { padding-top:1.7rem; }
  h1,h2,h3 { letter-spacing:-.045em; color:var(--ink); }
  h2 { font-size:1.55rem!important; }
  h3 { font-size:1.3rem!important; }
  .st-key-home_nav button { display:flex; align-items:center; gap:.6rem; padding:.2rem .15rem; border:0!important; background:transparent!important; box-shadow:none!important; color:#111622!important; }
  .st-key-home_nav button::before { content:"⌂"; display:grid; place-items:center; width:34px; height:34px; border-radius:7px; background:var(--blue); color:white; font-size:1.45rem; line-height:1; transform:rotate(-7deg); }
  .st-key-home_nav button p { font-size:1.2rem; font-weight:850; letter-spacing:-.055em; }
  .st-key-home_nav button:hover p { color:#2357bd!important; }
  .st-key-home_nav button:focus-visible { outline:2px solid var(--blue)!important; outline-offset:3px; }
  .brand-meta { padding-top:.8rem; text-align:right; font-size:.69rem; text-transform:uppercase; letter-spacing:.12em; font-weight:750; color:#465b6b; }
  .header-rule { border-bottom:1px solid #a9bcc8; margin:.25rem 0 1rem; }
  .hero { position:relative; display:grid; grid-template-columns:minmax(0,1.25fr) minmax(240px,.75fr); overflow:hidden; min-height:275px; margin:1rem 0 .6rem; border:1px solid #88a9bd; border-radius:8px; background:var(--sky); }
  .hero:before { content:""; position:absolute; inset:0; background-image:linear-gradient(#91c9e333 1px,transparent 1px),linear-gradient(90deg,#91c9e333 1px,transparent 1px); background-size:42px 42px; pointer-events:none; }
  .hero-copy { position:relative; z-index:1; padding:1.5rem 1.8rem; }
  .eyebrow { display:inline-block; padding:.35rem .6rem; background:#fff; border:1px solid #6a96b1; color:#2357bd; text-transform:uppercase; letter-spacing:.14em; font-size:.68rem; font-weight:850; }
  .hero h1 { margin:.75rem 0 .65rem; font-size:clamp(2.2rem,3.7vw,3.3rem)!important; line-height:1.04!important; letter-spacing:-.065em; color:#111622!important; font-weight:820; max-width:640px; }
  .hero h1 span { color:var(--blue)!important; display:block; }
  .hero p { max-width:590px; font-size:.98rem; line-height:1.48; margin:0; color:#263a49!important; }
  .hero-art { position:relative; display:grid; place-items:center; padding:1.15rem; border-left:1px dashed #73add1; }
  .parcel { position:relative; width:min(100%,300px); aspect-ratio:1.25; background:#f9fcfd; border:2px solid #1e2734; box-shadow:10px 10px 0 #a5d9ef; transform:rotate(3deg); }
  .parcel:before { content:"PARCEL  /  2026"; position:absolute; left:13px; top:12px; color:#42616e; font-size:.63rem; letter-spacing:.14em; font-weight:800; }
  .parcel svg { width:100%; height:100%; }
  .parcel-note { position:absolute; right:-9px; bottom:15px; padding:.55rem .75rem; background:var(--lime); border:1px solid #111622; font-weight:800; font-size:.75rem; transform:rotate(-3deg); }
  .case-strip { display:flex; gap:.7rem; align-items:center; flex-wrap:wrap; padding:.6rem .1rem 1.1rem; color:#405464; font-size:.76rem; font-weight:650; letter-spacing:.02em; }
  .case-strip b { color:#1d50ac; }
  .case-strip i { width:4px; height:4px; border-radius:50%; background:#7f9aa9; }
  .case-head { display:flex; justify-content:space-between; align-items:flex-end; gap:1rem; margin:1rem 0 .2rem; border-top:3px solid #111622; padding-top:1rem; }
  .case-head .file-no { font-size:.7rem; letter-spacing:.14em; font-weight:800; color:#2e64d4; text-transform:uppercase; }
  .case-head h2 { margin:.25rem 0; font-size:clamp(1.65rem,2.8vw,2.35rem)!important; }
  .case-stamp { flex:none; border:1px solid #25344a; padding:.48rem .65rem; font-size:.67rem; font-weight:850; letter-spacing:.1em; transform:rotate(3deg); background:#e7f4fc; }
  .case-intro { margin:.6rem 0 1.35rem; padding:.8rem 1rem; background:#e9f5fc; border-left:4px solid #346ff0; color:#263a49; }
  .landing-note { font-size:1.05rem; color:#354b5d; max-width:700px; }
  .home-about { margin:1.4rem 0 .6rem; }
  .home-about h2 { margin:0 0 .35rem; }
  .home-about p { max-width:760px; color:#354b5d; line-height:1.55; }
  .home-steps { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:.8rem; margin:1rem 0; }
  .home-step { background:#fff; border:1px solid #b8cbd8; border-top:3px solid var(--blue); border-radius:5px; padding:1rem 1.1rem; }
  .home-step strong { display:block; margin:.25rem 0; font-size:1rem; }
  .home-step p { margin:.2rem 0 0; color:#405464; font-size:.9rem; line-height:1.45; }
  .step-number { color:#2357bd; font-size:.72rem; font-weight:850; letter-spacing:.12em; }
  .history-note { color:#526879; font-size:.83rem; line-height:1.45; }
  [data-testid="stChatMessageAvatarUser"] { background-color:#ed8936!important; color:white!important; }
  [data-testid="stChatMessageAvatarAssistant"] { background-color:#2e9f6b!important; color:white!important; }
  div[data-testid="stMetric"] { background:#fff; border:1px solid #b8cbd8; border-top:3px solid var(--blue); border-radius:4px; padding:.85rem 1rem; }
  div[data-testid="stMetricValue"] { font-size:1.6rem; font-weight:750; }
  div[data-testid="stExpander"] { border-color:var(--line); background:white; }
  div[data-testid="stDataFrame"] { border:1px solid #b8cbd8; }
  button[kind="primary"] { background:#111622!important; border-color:#111622!important; }
  button[kind="primary"]:hover { background:#346ff0!important; border-color:#346ff0!important; }
  @media(max-width:850px) { .hero { grid-template-columns:1fr; } .hero-art { min-height:210px; border-left:0; border-top:1px dashed #73add1; } .hero-copy { padding:1.25rem; } .brand-meta { display:none; } .home-steps { grid-template-columns:1fr; } }
</style>
""", unsafe_allow_html=True)


def dollars(value):
    return "—" if value is None else f"${value:,.0f}"


def percent(value):
    return "—" if value is None else f"{value * 100:+.1f}%"


def tcad_property_url(prop_id):
    return f"https://travis.prodigycad.com/property-detail/{int(prop_id)}/{cw.DATA_YEAR}"


def result_title(result):
    outcome = result.get("outcome")
    if outcome == "case":
        return "Worth reviewing for a protest"
    if outcome == "no_case":
        return "This comparison does not show an unequal appraisal"
    return "More evidence is needed"


def result_guidance(result):
    if result.get("outcome") == "case":
        return "These 2026 records suggest your home may be valued above similar homes. Review the matches and their records before deciding whether a protest is warranted."
    if result.get("outcome") == "no_case":
        return "These comparable homes do not support an unequal-appraisal case in this 2026 comparison. Other evidence or protest grounds are outside this check."
    return "CompWise could not make a dependable comparison from these records. Check the property facts or gather more evidence before drawing a conclusion."


def show_result(result, heading):
    st.subheader(heading)
    st.info(f"**{result_title(result)}.** {result_guidance(result)}")
    if result.get("reason"):
        st.caption(f"Reason code: {result['reason']}")
    cols = st.columns(3)
    cols[0].metric("Home's TCAD market value", dollars(result.get("market_value")))
    cols[1].metric("Adjusted comparable median", dollars(result.get("median_adjusted")))
    cols[2].metric("Difference", percent(result.get("gap")))
    if result.get("gap") is not None:
        st.caption("Difference = (home value − adjusted comparable median) ÷ home value. The median uses the selected comparable homes after size, land, and age adjustments.")
    if result.get("reason") == "A3":
        st.info("The gap is positive but below the project's 5% evidence threshold. This is a cautious result, not a filing recommendation.")
    if result.get("reason") == "A2":
        st.info("The result changes when reasonable comparison choices change, so CompWise does not call it a case.")


@st.cache_data(ttl=86400, show_spinner=False)
def cached_parcel_points(prop_ids):
    return ui.parcel_points(prop_ids)


def show_parcel_map(subject_id, comp_rows, addresses, key_prefix):
    """Locate the visible homes; GIS positions never enter the value comparison."""
    ids = (subject_id,) + tuple(int(r["prop_id"]) for r in comp_rows)
    try:
        with st.spinner("Finding parcel locations…"):
            locations = cached_parcel_points(ids)
    except (OSError, ValueError, KeyError):
        locations = {}
    st.markdown("**Where these homes are**")
    if subject_id not in locations:
        st.info("The parcel map is unavailable right now. The comparison above still uses the saved 2026 TCAD records.")
        return

    markers = []
    for index, prop_id in enumerate(ids):
        if prop_id not in locations:
            continue
        lat, lon = locations[prop_id]
        markers.append({
            "position": [lon, lat], "label": "⌂" if index == 0 else str(index),
            "name": "Your home" if index == 0 else f"Comp {index}",
            "address": addresses.get(prop_id) or "Address unavailable",
            "prop_id": prop_id,
        })
    components.html(render_interactive_map(markers, LEAFLET_CSS, LEAFLET_JS, cw.DATA_YEAR),
                    height=445, scrolling=False)
    st.caption(f"Dark house: your home. Blue numbered markers: Comp 1, Comp 2, and so on in the table. Dotted lines connect each comparable to your home. Drag or scroll to explore; click a marker for its address and TCAD link. {len(markers)} of {len(ids)} parcels shown. Street map: OpenStreetMap. Markers show parcel centers from Travis County's December 2025 GIS layer, not building entrances. Locations are for orientation only and are not used in the 2026 value calculation.")


def show_comps(result, key_prefix, include_map=True):
    comp_rows = [r for r in result.get("comparison", []) if not r.get("rejected")]
    st.subheader("Homes in the comparison" if key_prefix == "starting" else "Homes in the revised comparison")
    st.caption("Homes are chosen using physical characteristics before their values are compared. Each adjusted value estimates the comparable as if it had the subject home's listed land, size, and age.")
    if not comp_rows:
        st.info("No comparable table is available for this result.")
        return
    subject_id = int(result["subject_prop_id"])
    subject = cw.get_home(subject_id)
    addresses = {subject_id: subject["situs_address"]}
    table_rows = [{
        "Home": "Your home", "Address": subject["situs_address"],
        "TCAD property ID": tcad_property_url(subject_id),
        "Area (sq ft)": subject.get("living_area"), "Year built": subject.get("yr_built"),
        "Recorded value": dollars(subject.get("market_value")),
        "Land adjustment": "—", "Size adjustment": "—", "Age adjustment": "—",
        "Adjusted value": "—", "Flags": "—",
    }]
    for i, row in enumerate(comp_rows, 1):
        home = cw.get_home(row["prop_id"])
        addresses[int(row["prop_id"])] = home["situs_address"]
        table_rows.append({
            "Home": f"Comp {i}", "Address": home["situs_address"],
            "TCAD property ID": tcad_property_url(row["prop_id"]),
            "Area (sq ft)": home["living_area"], "Year built": home["yr_built"],
            "Recorded value": dollars(row.get("market_value")),
            "Land adjustment": dollars(row.get("adj_land")),
            "Size adjustment": dollars(row.get("adj_size")),
            "Age adjustment": dollars(row.get("adj_age")),
            "Adjusted value": dollars(row.get("adjusted_value")),
            "Flags": ", ".join(row.get("flags") or []) or "—",
        })
    st.caption(f"Showing all {len(comp_rows)} comparable homes plus your home ({len(table_rows)} rows). Scroll inside the table to see remaining rows and columns.")
    data = pd.DataFrame(table_rows)
    st.dataframe(data, hide_index=True, width="stretch", height=480, column_config={
        "TCAD property ID": st.column_config.LinkColumn(
            "TCAD property ID", display_text=r"/property-detail/(\d+)/2026$",
            help="Opens this property's 2026 record in TCAD's public portal."),
    })
    st.caption("Flags call attention to a difference; they do not automatically disqualify a home. F1: total adjustments exceed 25% of its value. F2: condition differs from your home. F3: other structures differ materially. A dash means no flag. Click a property ID to open that home's 2026 TCAD record.")
    st.caption("Source: Travis Central Appraisal District 2026 certified roll. Property IDs identify the records behind the figures.")
    if include_map:
        show_parcel_map(subject_id, comp_rows, addresses, key_prefix)


def show_actions(record):
    st.subheader("What CompWise did")
    st.write(review_message(record))
    for action in record.get("actions", []):
        kind = action.get("action", "review")
        if kind == "remove_comp":
            st.markdown(f"**Removed property {action.get('prop_id')}** · {action.get('code', '')}")
            st.caption(action.get("record_shows") or action.get("evidence") or "")
        elif kind == "correct_fact":
            field = action.get("field")
            value = action.get("value")
            detail = (f"Living area → {float(value):,.0f} sq ft" if field == "living_area"
                      else f"{str(field).replace('_', ' ').capitalize()} → {value}")
            st.markdown(f"**Homeowner-claimed correction:** {detail}")
            st.caption("Shown as a homeowner-claimed scenario; the TCAD source record is unchanged.")
        elif kind == "ask_followup":
            st.info(action.get("question") or action.get("note") or "Please clarify which home and what is different.")
        elif kind == "decline_request":
            st.warning("No change was made. " + (action.get("explanation") or action.get("note")
                                             or action.get("reason") or "The request did not pass the record checks."))


def load_saved(example_name):
    file_id = EXAMPLES[example_name][0]
    return json.loads((SAVED / f"{file_id}.json").read_text(encoding="utf-8"))


def model_key():
    try:
        key = st.secrets.get("OPENAI_API_KEY", "")
        if key:
            return str(key).strip()
    except (FileNotFoundError, KeyError):
        pass
    return os.environ.get("OPENAI_API_KEY", "").strip()


if "cases" not in st.session_state:
    st.session_state.cases = {}
if "active_case" not in st.session_state:
    st.session_state.active_case = None
if "view" not in st.session_state:
    st.session_state.view = "case" if st.session_state.active_case else "home"
if "search_results" not in st.session_state:
    st.session_state.search_results = []


def add_case(subject_id, *, saved_record=None, label=None):
    """Create one browser-session case; saved examples are ordinary cases with a replayed review."""
    home = cw.get_home(subject_id)
    original = saved_record["original"] if saved_record else cw.matcher_with(subject_id)
    case_id = uuid4().hex[:10]
    st.session_state.cases[case_id] = {
        "subject_id": int(subject_id),
        "title": label or home["situs_address"] or f"Property {subject_id}",
        "original": original,
        "reviews": [saved_record] if saved_record else [],
        "saved": bool(saved_record),
    }
    st.session_state.active_case = case_id
    st.session_state.view = "case"
    st.session_state.search_results = []


INTRO_HTML = """
<div class="hero">
  <div class="hero-copy">
    <div class="eyebrow">A clearer property tax comparison</div>
    <h1>Your home.<span>Its comparables.</span>Your call.</h1>
    <p>Wondering whether your property tax valuation looks high? CompWise compares your home with similar Travis County homes and shows the evidence behind the result.</p>
  </div>
  <div class="hero-art" aria-hidden="true">
    <div class="parcel">
      <svg viewBox="0 0 370 300" role="img" aria-label="Diagram of a home on a property parcel">
        <defs><pattern id="parcelgrid" width="24" height="24" patternUnits="userSpaceOnUse"><path d="M 24 0 L 0 0 0 24" fill="none" stroke="#dceaf1" stroke-width="1"/></pattern></defs>
        <rect x="0" y="0" width="370" height="300" fill="url(#parcelgrid)"/>
        <path d="M36 70H335V245H36Z" fill="#e5f5fc" stroke="#3268d9" stroke-width="2" stroke-dasharray="8 5"/>
        <path d="M87 163L183 91L279 163" fill="none" stroke="#151b27" stroke-width="8" stroke-linejoin="round"/>
        <path d="M103 157V224H263V157" fill="#ffffff" stroke="#151b27" stroke-width="6"/>
        <path d="M167 224V181H202V224" fill="#c7fa78" stroke="#151b27" stroke-width="5"/>
        <rect x="117" y="174" width="29" height="27" fill="#d8f1fb" stroke="#151b27" stroke-width="4"/>
        <rect x="221" y="174" width="29" height="27" fill="#d8f1fb" stroke="#151b27" stroke-width="4"/>
        <path d="M36 260H335M36 254V266M335 254V266" stroke="#3268d9" stroke-width="2"/>
        <text x="161" y="280" font-size="12" font-family="Arial,sans-serif" font-weight="700" fill="#3268d9">COMPARE LIKE HOMES</text>
      </svg>
      <div class="parcel-note">EVIDENCE, NOT GUESSWORK ↗</div>
    </div>
  </div>
</div>
<div class="case-strip"><b>01 / COMPARE</b><i></i> 02 / QUESTION A RECORD <i></i> 03 / REVIEW THE RESULT <i></i> HISTORICAL 2026 TCAD DATA</div>
"""

HOME_DETAILS_HTML = """
<div class="home-about">
  <h2>What is CompWise?</h2>
  <p>When you receive a property valuation, it can be hard to tell whether similar homes were valued differently. CompWise uses public TCAD records to help you explore whether an unequal-appraisal protest is worth considering. It shows the homes it compared, the adjustments it made, and when the evidence is too weak to draw a conclusion.</p>
</div>
<div class="home-steps">
  <div class="home-step"><span class="step-number">01 / START</span><strong>Choose your home</strong><p>Enter a Travis County address or TCAD property ID.</p></div>
  <div class="home-step"><span class="step-number">02 / COMPARE</span><strong>See similar homes</strong><p>Review the matches, their adjusted values, and the result.</p></div>
  <div class="home-step"><span class="step-number">03 / QUESTION</span><strong>Ask about a record</strong><p>Point out a possible mistake. CompWise checks the public record before changing the comparison.</p></div>
</div>
<p class="history-note">This demo uses historical 2026 data. It helps you review evidence; it does not file a protest or predict a hearing result.</p>
"""

header_left, header_right = st.columns([2, 1], vertical_alignment="center")
with header_left:
    if st.button("COMPWISE", key="home_nav", help="Go to Home", type="tertiary"):
        st.session_state.view = "home"
        st.rerun()
with header_right:
    st.markdown('<div class="brand-meta">Property evidence · Travis County</div>', unsafe_allow_html=True)
st.markdown('<div class="header-rule"></div>', unsafe_allow_html=True)

with st.sidebar:
    st.markdown("### Your cases")
    if st.button("＋ New chat", width="stretch"):
        st.session_state.active_case = None
        st.session_state.view = "new"
        st.session_state.search_results = []
        st.rerun()
    for case_id, item in list(st.session_state.cases.items())[::-1][:6]:
        if st.button(item["title"], key=f"recent_{case_id}", width="stretch"):
            st.session_state.active_case = case_id
            st.session_state.view = "case"
            st.rerun()
    st.divider()
    st.markdown("**Saved examples**")
    st.caption("Open a completed review without an API key.")
    for label, (_, description) in EXAMPLES.items():
        if st.button(label, key=f"example_{label}", width="stretch", help=description):
            try:
                saved = load_saved(label)
                add_case(int(saved["subject_prop_id"]), saved_record=saved, label=label)
                st.rerun()
            except (OSError, ValueError, KeyError, cw.ToolError) as exc:
                st.error(f"Could not open that example: {exc}")
    st.divider()
    st.caption("Cases stay in this browser session. The 2026 records are historical; CompWise does not file protests.")

if st.session_state.view == "home":
    st.markdown(INTRO_HTML, unsafe_allow_html=True)
    if st.button("Start a new chat →", key="home_start", type="primary"):
        st.session_state.active_case = None
        st.session_state.view = "new"
        st.session_state.search_results = []
        st.rerun()
    st.markdown(HOME_DETAILS_HTML, unsafe_allow_html=True)
    st.stop()

if st.session_state.view == "new":
    st.subheader("Start a new chat")
    st.markdown('<p class="landing-note">Enter a Travis County home address or TCAD property ID. CompWise finds similar homes and calculates the comparison before you ask the agent anything.</p>', unsafe_allow_html=True)
    with st.form("start_case"):
        home_query = st.text_input("Home address or TCAD property ID", placeholder="For example, 3003 Menchaca Rd or 305366")
        start = st.form_submit_button("Compare this home", type="primary")
    if start:
        try:
            query = home_query.strip()
            if not query:
                st.warning("Enter a street address or TCAD property ID.")
            elif query.isdecimal():
                add_case(int(query))
                st.rerun()
            else:
                matches = ui.find_address_matches(cw.CON, query)
                st.session_state.search_results = matches
                if len(matches) == 1:
                    add_case(matches[0]["prop_id"])
                    st.rerun()
                elif not matches:
                    st.warning("No single-family home matched that address in the 2026 roll. Try the street number and name, or use the TCAD property ID.")
        except (ValueError, cw.ToolError) as exc:
            st.error(f"Could not start that case: {exc}")
    matches = st.session_state.search_results
    if len(matches) > 1:
        if len(matches) > 20:
            st.info("More than 20 homes match. Enter more of the street address to narrow the list.")
        else:
            st.write("Choose the correct property from the 2026 records:")
            choices = {f"{m['address']} · {m['city'] or 'Travis County'} {m['zip'] or ''} · ID {m['prop_id']}": m["prop_id"] for m in matches}
            selected = st.selectbox("Matching homes", list(choices))
            if st.button("Use this home", type="primary"):
                add_case(choices[selected])
                st.rerun()
    st.info("Want to explore first? Open one of the five saved examples in the sidebar.")
    st.stop()

active_id = st.session_state.active_case
if active_id is None:
    st.session_state.view = "new"
    st.rerun()
case = st.session_state.cases.get(active_id)
if case is None:
    st.session_state.active_case = None
    st.session_state.view = "new"
    st.rerun()
subject_id = case["subject_id"]
home = cw.get_home(subject_id)
case["reviews"] = [reconcile_review(entry, home) for entry in case["reviews"]]
original = case["original"]
st.markdown(f'<div class="case-head"><div><div class="file-no">Case file / property {subject_id}</div><h2>{escape(home["situs_address"] or "Property " + str(subject_id))}</h2></div><div class="case-stamp">TCAD · 2026</div></div>', unsafe_allow_html=True)
st.caption(f"TCAD property ID [{subject_id}]({tcad_property_url(subject_id)}) · 2026 certified roll · Rules {cw.RULES.version}")
show_result(original, "1 · Starting comparison")
show_comps(original, "starting")

st.divider()
st.subheader("2 · Ask about this case")
st.write("Describe a fact that seems wrong or a physical difference in one of the listed homes. The agent checks the records before changing a comparison.")
st.caption("Each new concern starts a separate review of this home's starting comparison. You can also reply to a question from the previous review.")
key = model_key()
if not key:
    st.info("Live agent reviews are not enabled on this site yet. You can still compare a home and explore saved reviews. The project owner can enable new questions by adding the course key to Streamlit Cloud Secrets.")
previous = case["reviews"][-1] if case["reviews"] else None
can_reply = bool(previous and not previous.get("changed") and any(
    action.get("action") == "ask_followup" for action in previous.get("actions", [])))
with st.form(f"ask_{active_id}", clear_on_submit=True):
    message = st.text_area("Your question or correction", placeholder="For example: Comp 5 has a separate apartment out back.", height=95)
    reply_to_previous = (st.checkbox("This answers CompWise's previous question", value=False,
                                     help="Leave this unchecked to ask about a different issue.")
                         if can_reply else False)
    send = st.form_submit_button("Check this concern", type="primary", disabled=not bool(key))

if send:
    if not message.strip():
        st.error("Write a concern before checking it.")
    else:
        from openai import OpenAI
        with st.spinner("Checking the property records…"):
            try:
                client = OpenAI(api_key=key, base_url="https://api.portkey.ai/v1", timeout=60)
                model = cw.ReviewModel(client, "@30875-fall26-openai/gpt-5-nano", cw.INTAKE_INSTRUCTIONS)
                following_up = should_follow_up(previous, message, subject_id, reply_to_previous)
                agent_message = (f"Earlier concern: {previous['message']}\nHomeowner clarification: {message}"
                                 if following_up else message)
                record = cw.run_intake(subject_id, agent_message, model)
                if following_up:
                    record["followup_context"] = previous["message"]
                    record["message"] = message
                case["reviews"].append(record)
                st.rerun()
            except Exception as exc:
                st.error(f"The review could not finish: {type(exc).__name__}. Your case remains open; please retry.")

if case["reviews"]:
    st.subheader("Review history")
    for number, entry in enumerate(case["reviews"], 1):
        with st.chat_message("user"):
            st.write(entry["message"])
        with st.chat_message("assistant"):
            st.write(review_message(entry))
            if number < len(case["reviews"]):
                st.caption("Earlier review · click the latest review below for its figures")

    record = case["reviews"][-1]
    needs_followup = any(a.get("action") == "ask_followup" for a in record.get("actions", [])) and not record.get("changed")
    review_complete = cw.intake_finished(record)
    st.divider()
    show_actions(record)
    st.subheader("3 · Compare the results from this review")
    left, right = st.columns(2)
    with left:
        st.markdown("**Before this message**")
        st.metric("Adjusted comparable median", dollars(record["original"].get("median_adjusted")))
        st.metric("Difference", percent(record["original"].get("gap")))
        st.caption(result_title(record["original"]))
    with right:
        st.markdown("**After the record check**")
        st.metric("Adjusted comparable median", dollars(record["revised"].get("median_adjusted")))
        st.metric("Difference", percent(record["revised"].get("gap")))
        st.caption(result_title(record["revised"]))
    if not review_complete and not needs_followup:
        if record.get("changed"):
            st.warning("The record check stopped before it finished. These revised figures are provisional and cannot be approved.")
        else:
            st.warning("The record check did not finish. The comparison is unchanged; retry when the model service is available.")
    elif not record.get("changed"):
        st.info("The comparison is unchanged. The agent did not find a supported correction or removal.")
    elif record["revised"].get("tier", 0) > record["original"].get("tier", 0):
        st.info("The review left too few matches in the original search tier, so CompWise widened the search. This can add replacement homes even after one is removed.")
    with st.expander("See the revised comparable homes"):
        show_comps(record["revised"], "revised", include_map=False)
    with st.expander("See the agent's checks and tool calls"):
        st.json(record.get("trace", []), expanded=False)

    st.subheader("4 · Review the draft")
    if needs_followup:
        st.info("The agent needs a more specific concern before this review can be approved. Use the message box above to check a clearer version.")
    approved = record.get("approval", {}).get("status") == "approved"
    if st.button("Approve for download", disabled=needs_followup or not review_complete or approved):
        try:
            cw.approve_intake(record)
            approved = True
        except ValueError as exc:
            st.error(str(exc))
    if approved:
        st.success("Approved for your review. CompWise has not contacted TCAD or filed a protest.")
        st.download_button("Download draft evidence brief", cw.intake_packet(record),
                           file_name=f"compwise_{subject_id}_review.md", mime="text/markdown")

st.markdown("---")
st.caption("CompWise is a course research prototype. Its 2026 historical comparison is for demonstration and is not current-year protest evidence or a prediction of tax savings.")
