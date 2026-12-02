"""CompWise one-time build of the legal / guidance text corpus.

    python build_legal_corpus.py --root <folder>

Downloads the public documents below into <root>/data/raw/legal (skips files already there), extracts their
text, splits it into passages and writes:
    <root>/data/processed/legal_chunks.jsonl   one passage per line (id, source, locator, text)
    <root>/data/processed/legal_manifest.json  sources, sizes, SHA-256, passage counts, chunking settings

Chunking (same settings as Project 1):
  - Statutes: one passage per section ("Sec. 41.43."), so a citation is always a real section number.
    Sections longer than 180 words are split into 180-word windows with 30 words of overlap.
  - PDFs: text per page, split into 180-word windows with 30 words of overlap; the locator is the page.
  - Web pages and our Rules Doc: split by heading, then into the same windows.
Needs: pypdf.
"""
import argparse, hashlib, html, json, logging, re, urllib.error, urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

from pypdf import PdfReader

logging.getLogger('pypdf').setLevel(logging.ERROR)     # font-encoding notices from one TCAD PDF; text is unaffected

ap = argparse.ArgumentParser()
ap.add_argument('--root', default='.')
ROOT = Path(ap.parse_args().root).resolve()
RAW = ROOT / 'data' / 'raw' / 'legal'
OUT = ROOT / 'data' / 'processed'
RAW.mkdir(parents=True, exist_ok=True)
OUT.mkdir(parents=True, exist_ok=True)
WORDS, OVERLAP = 180, 30

SOURCES = [
    dict(id='tx_tax_code_ch1', kind='statute', title='Texas Tax Code, Chapter 1: General Provisions (definitions, e.g. market value)',
         url='https://tcss.legis.texas.gov/resources/TX/htm/TX.1.htm', file='TX.1.htm'),
    dict(id='tx_tax_code_ch23', kind='statute', title='Texas Tax Code, Chapter 23, Subchapter A: Appraisal Methods and Procedures',
         url='https://tcss.legis.texas.gov/resources/TX/htm/TX.23.htm', file='TX.23.htm', stop_at='SUBCHAPTER B'),
    dict(id='tx_tax_code_ch41', kind='statute', title='Texas Tax Code, Chapter 41: Local Review (protests, incl. 41.43 unequal appraisal)',
         url='https://tcss.legis.texas.gov/resources/TX/htm/TX.41.htm', file='TX.41.htm'),
    dict(id='tx_tax_code_ch42', kind='statute', title='Texas Tax Code, Chapter 42: Judicial Review (incl. 42.26 unequal appraisal remedy)',
         url='https://tcss.legis.texas.gov/resources/TX/htm/TX.42.htm', file='TX.42.htm'),
    dict(id='comptroller_arb_manual', kind='pdf', title='Texas Comptroller: Appraisal Review Board Manual (96-308)',
         url='https://comptroller.texas.gov/taxes/property-tax/docs/96-308.pdf', file='96-308.pdf'),
    dict(id='tcad_mass_appraisal_2026', kind='pdf', title='TCAD 2026 Mass Appraisal Report',
         url='https://traviscad.org/wp-content/uploads/2026_Mass-Appraisal-Report.pdf', file='2026_Mass-Appraisal-Report.pdf'),
    dict(id='tcad_class_condition', kind='pdf', title='TCAD Single-Family Residence Class and Condition Guidelines',
         url='https://traviscad.org/wp-content/uploads/Single-Family-Construction.pdf', file='Single-Family-Construction.pdf'),
    dict(id='tcad_protest_process', kind='web', title='TCAD: The Protest Process',
         url='https://traviscad.org/protests', file='tcad_protests.htm'),
    dict(id='compwise_rules_doc', kind='local', title='CompWise Comparable-Selection and Labeling Rules (team draft v0.1)',
         url='Project 2 working doc, "Rules Doc" tab', file='compwise_rules_doc.txt'),
]


class _Text(HTMLParser):
    """HTML -> plain text, one line per block element; skips scripts, styles and page chrome."""
    BLOCK = {'p', 'div', 'br', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'tr', 'section', 'article'}
    SKIP = {'script', 'style', 'nav', 'header', 'footer', 'noscript', 'form'}

    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(raw: str) -> str:
    p = _Text()
    p.feed(raw)
    text = html.unescape(''.join(p.parts)).replace('\xa0', ' ')
    lines = [re.sub(r'[ \t]+', ' ', ln).strip() for ln in text.splitlines()]
    return '\n'.join(ln for ln in lines if ln)


def windows(text: str):
    words = text.split()
    if len(words) <= WORDS:
        yield ' '.join(words)
        return
    step = WORDS - OVERLAP
    for start in range(0, len(words) - OVERLAP, step):
        yield ' '.join(words[start:start + WORDS])


def statute_sections(text: str, stop_at=None):
    if stop_at and stop_at in text:
        text = text[:text.index(stop_at)]
    pieces = re.split(r'\n(?=Sec\. \d+\.\d+[A-Z]?\. )', text)
    for piece in pieces:
        m = re.match(r"Sec\. (\d+\.\d+[A-Z]?)\. ([A-Z0-9][A-Z0-9 ,;:'()&-]*)\.", piece)
        if m:
            yield f'Sec. {m.group(1)}', m.group(2).strip().title(), piece


def heading_blocks(text: str):
    block, head = [], 'start'
    for line in text.splitlines():
        if len(line) < 90 and (line.isupper() or re.match(r'^(#+ |\d+(\.\d+)* [A-Z])', line)) and block:
            yield head, '\n'.join(block)
            block, head = [], line.strip('# ').strip()
        else:
            block.append(line)
    if block:
        yield head, '\n'.join(block)


def fetch(src) -> Path:
    path = RAW / src['file']
    if not path.exists() and src['kind'] != 'local':
        try:
            with urllib.request.urlopen(src['url'], timeout=120) as r:
                path.write_bytes(r.read())
        except urllib.error.HTTPError as e:
            print(f"  {src['url']} refused the download (HTTP {e.code}). Save it in a browser as {path}, then rerun.")
    return path


chunks, manifest = [], []
for src in SOURCES:
    path = fetch(src)
    if not path.exists():
        print('missing', path, '- skipped')
        continue
    made = []
    if src['kind'] == 'statute':
        text = html_to_text(path.read_text(encoding='utf-8', errors='replace'))
        for sec, heading, body in statute_sections(text, src.get('stop_at')):
            for i, w in enumerate(windows(body)):
                made.append(dict(locator=sec, heading=heading, part=i, text=w))
    elif src['kind'] == 'pdf':
        for page_no, page in enumerate(PdfReader(str(path)).pages, start=1):
            page_text = page.extract_text() or ''
            for i, w in enumerate(windows(page_text)):
                if len(w.split()) >= 15:                       # skip near-empty pages (covers, blank sides)
                    made.append(dict(locator=f'p. {page_no}', heading='', part=i, text=w))
    else:
        raw = path.read_text(encoding='utf-8', errors='replace')
        text = html_to_text(raw) if src['kind'] == 'web' else raw
        for head, body in heading_blocks(text):
            for i, w in enumerate(windows(body)):
                if len(w.split()) >= 15:
                    made.append(dict(locator=head[:80], heading=head[:120], part=i, text=w))
    for n, c in enumerate(made):
        c.update(chunk_id=f"{src['id']}:{n:04d}", source_id=src['id'], source_title=src['title'], words=len(c['text'].split()))
        chunks.append(c)
    manifest.append(dict(source_id=src['id'], title=src['title'], kind=src['kind'], url=src['url'], file=src['file'],
                         bytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                         passages=len(made), words=sum(c['words'] for c in made)))
    print(f"{src['id']:28s} {len(made):5d} passages  {sum(c['words'] for c in made):7,d} words")

with open(OUT / 'legal_chunks.jsonl', 'w', encoding='utf-8') as f:
    for c in chunks:
        f.write(json.dumps({k: c[k] for k in ('chunk_id', 'source_id', 'source_title', 'locator', 'heading', 'part',
                                               'words', 'text')}, ensure_ascii=False) + '\n')
(OUT / 'legal_manifest.json').write_text(json.dumps(dict(
    built_at=datetime.now(timezone.utc).isoformat(timespec='seconds'), chunk_words=WORDS, overlap_words=OVERLAP,
    chunking='statute section, or PDF page / web heading split into word windows',
    passages=len(chunks), words=sum(c['words'] for c in chunks), sources=manifest), indent=2))
print('total', len(chunks), 'passages,', sum(c['words'] for c in chunks), 'words')
