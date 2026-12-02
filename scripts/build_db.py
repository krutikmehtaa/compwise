"""CompWise one-time data build: TCAD 2026 public files -> compwise_2026.duckdb

Run once (already done for the shared folder). The notebook only opens the finished database.

    python build_db.py --root <folder>

Downloads the TCAD files into <root>/data/raw (skips files already there), parses them, and writes
<root>/data/processed/compwise_2026.duckdb plus source_manifest.json, data_profile.json and field_mapping.csv.
TCAD refuses downloads from Colab and other cloud servers, so run it on your own computer.
Needs duckdb==2.0.0 (the notebook pins the same version; older DuckDB cannot open the file), pandas, pyarrow.
Owner names, mailing addresses, mortgage and deed fields are never read.
"""
import argparse, hashlib, io, json, shutil, sys, time, urllib.error, urllib.request, zipfile
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

ap = argparse.ArgumentParser()
ap.add_argument('--root', default='.', help='project folder (gets data/raw and data/processed)')
ROOT = Path(ap.parse_args().root).resolve()
DATA_DIR = ROOT / 'data'
RAW_DIR = DATA_DIR / 'raw'
PROCESSED_DIR = DATA_DIR / 'processed'
WORK_DIR = DATA_DIR / 'work'
for d in (RAW_DIR, PROCESSED_DIR, WORK_DIR):
    d.mkdir(parents=True, exist_ok=True)

DATA_YEAR = 2026
DB_NAME = f'compwise_{DATA_YEAR}.duckdb'
DB_PATH = WORK_DIR / DB_NAME
DB_SHARED = PROCESSED_DIR / DB_NAME
CLASS_CODES = ('R1', 'R2', 'R3', 'R4', 'R5', 'R6')
CONDITION_ORDER = ('S', 'P', 'F', 'A', 'G', 'E')
display = print
pd.set_option('display.width', 200, 'display.max_columns', 40)

TCAD_FILES = {
    'appraisal_export': dict(
        url='https://traviscad.org/wp-content/largefiles/2026%20Certified%20Appraisal%20Export%20Supp%200_07182026.zip',
        file='appraisal_export_2026.zip', load=True,
        purpose='PROP, IMP_INFO, LAND_DET: values, neighborhood, address, buildings, land'),
    'improvement_detail': dict(
        url='https://traviscad.org/wp-content/largefiles/improvement_detail_2026.zip',
        file='improvement_detail_2026.zip', load=True,
        purpose='class, condition, living area, year built, percent complete, segment values'),
    'export_layout': dict(
        url='https://traviscad.org/wp-content/largefiles/Website_Legacy8.0.33-AppraisalExportLayout_06182026.zip',
        file='layout.zip', load=False, purpose='column positions for the fixed-width export'),
    'class_condition_guide': dict(
        url='https://traviscad.org/wp-content/uploads/Single-Family-Construction.pdf',
        file='Single-Family-Construction.pdf', load=False, purpose='meaning of class R1-R6 and condition codes'),
    'land_comments': dict(
        url='https://traviscad.org/wp-content/uploads/land_comments_2026.csv',
        file='land_comments_2026.csv', load=False, purpose='Phase 1: untrusted free text for injection tests'),
}

# Column positions (1-based, inclusive) from Legacy8.0.33-AppraisalExportLayout.xlsx.
LAYOUTS = {
    'PROP.TXT': {
        'prop_id': (1, 12), 'prop_type_cd': (13, 17), 'prop_val_yr': (18, 22), 'sup_num': (23, 34),
        'geo_id': (547, 596),
        'situs_street_prefx': (1040, 1049), 'situs_street': (1050, 1099), 'situs_street_suffix': (1100, 1109),
        'situs_city': (1110, 1139), 'situs_zip': (1140, 1149), 'situs_num': (4460, 4474), 'situs_unit': (4475, 4479),
        'abs_subdv_cd': (1676, 1685), 'hood_cd': (1686, 1695),
        'land_hstd_val': (1796, 1810), 'land_non_hstd_val': (1811, 1825),
        'imprv_hstd_val': (1826, 1840), 'imprv_non_hstd_val': (1841, 1855), 'ag_market': (1871, 1885),
        'appraised_val': (1916, 1930), 'ten_percent_cap': (1931, 1945), 'assessed_val': (1946, 1960),
        'hs_exempt': (2609, 2609), 'imprv_state_cd': (2732, 2741), 'land_state_cd': (2742, 2751),
        'land_acres': (2772, 2791), 'market_value': (4214, 4227),
    },
    'IMP_INFO.TXT': {
        'prop_id': (1, 12), 'prop_val_yr': (13, 16), 'imprv_id': (17, 28), 'imprv_type_cd': (29, 38),
        'imprv_type_desc': (39, 63), 'imprv_state_cd': (64, 68), 'imprv_homesite': (69, 69), 'imprv_val': (70, 83),
    },
    'LAND_DET.TXT': {
        'prop_id': (1, 12), 'prop_val_yr': (13, 16), 'land_seg_id': (17, 28), 'land_type_cd': (29, 38),
        'land_type_desc': (39, 63), 'state_cd': (64, 68), 'size_acres': (70, 83), 'size_square_feet': (84, 97),
        'land_seg_mkt_val': (141, 154),
    },
}

# ## 3. Download the TCAD files and write the source-data manifest
# Skips files already on disk. The manifest records URL, size, SHA-256 and download time for every file we load, so the report can say exactly which snapshot was used.
#
# TCAD blocks downloads from Colab and other cloud servers (HTTP 403). If it refuses here too, download the
# files in a browser from the links in TCAD_FILES and put them in data/raw with the same names.

def sha256_of(path: Path, block=1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(block), b''):
            h.update(chunk)
    return h.hexdigest()


DRIVE_RAW_DIR = DATA_DIR / 'raw'      # put raw TCAD files here by hand if TCAD refuses Colab's download


def download_tcad(keys, raw_dir=RAW_DIR) -> list[dict]:
    rows = []
    for key in keys:
        spec = TCAD_FILES[key]
        path = raw_dir / spec['file']
        shared_copy = DRIVE_RAW_DIR / spec['file']
        if not path.exists() and shared_copy.exists():
            print(f'Copying {key} from {DRIVE_RAW_DIR} ...')
            shutil.copy2(shared_copy, path)
        if not path.exists():
            print(f'Downloading {key} ...')
            tmp = path.with_suffix(path.suffix + '.part')
            try:
                urllib.request.urlretrieve(spec['url'], tmp)
            except urllib.error.HTTPError as e:
                raise RuntimeError(
                    f'TCAD refused the download of {spec["file"]} (HTTP {e.code}). TCAD blocks some cloud servers, '
                    f'including Colab. Download it in your own browser from {spec["url"]} and upload it to '
                    f'{DRIVE_RAW_DIR} (same file name), then run this cell again.') from None
            tmp.rename(path)
        rows.append(dict(key=key, file=spec['file'], url=spec['url'], purpose=spec['purpose'],
                         bytes=path.stat().st_size, sha256=sha256_of(path),
                         recorded_at=datetime.now(timezone.utc).isoformat(timespec='seconds')))
    return rows


MANIFEST = download_tcad(['appraisal_export', 'improvement_detail', 'export_layout', 'class_condition_guide'])
MANIFEST.append(dict(key='land_comments', file=TCAD_FILES['land_comments']['file'],
                     url=TCAD_FILES['land_comments']['url'], purpose=TCAD_FILES['land_comments']['purpose'],
                     bytes=None, sha256=None, recorded_at=None))
(PROCESSED_DIR / 'source_manifest.json').write_text(json.dumps(MANIFEST, indent=2))
display(pd.DataFrame(MANIFEST)[['key', 'file', 'bytes', 'sha256']])

# ## 4. Parse the fixed-width export files
# `PROP.TXT` is about 4.9 GB unzipped (one 9,922-character line per property), so it is streamed straight out of the zip and only the columns in `LAYOUTS` are kept. Everything is stored as trimmed text first; types are set in SQL in section 6, where a bad value becomes NULL instead of crashing the load.

def parse_fixed_width(zip_path: Path, member: str, out_path: Path, chunk_rows=100_000) -> int:
    fields = LAYOUTS[member]
    names = list(fields)
    slices = [(a - 1, b) for a, b in fields.values()]
    schema = pa.schema([(n, pa.string()) for n in names])
    rows, n = [], 0
    with zipfile.ZipFile(zip_path) as z, z.open(member) as raw, \
            pq.ParquetWriter(out_path, schema) as writer:
        for line in io.TextIOWrapper(raw, encoding='latin-1', newline=''):
            rows.append([line[a:b].strip() for a, b in slices])
            if len(rows) >= chunk_rows:
                writer.write_table(pa.table(list(zip(*rows)), names=names)); n += len(rows); rows = []
        if rows:
            writer.write_table(pa.table(list(zip(*rows)), names=names)); n += len(rows)
    return n


STAGE_DIR = WORK_DIR / 'stage'
STAGE_DIR.mkdir(exist_ok=True)
export_zip = RAW_DIR / TCAD_FILES['appraisal_export']['file']
for member in LAYOUTS:
    t0 = time.time()
    out = STAGE_DIR / (member.split('.')[0].lower() + '.parquet')
    if out.exists():                       # left from an interrupted build
        continue
    n = parse_fixed_width(export_zip, member, out)
    print(f'{member:13s} {n:>9,} rows  {time.time() - t0:5.1f}s')
# The improvement-detail report is already CSV; just unzip it.
imp_zip = RAW_DIR / TCAD_FILES['improvement_detail']['file']
IMP_CSV_DIR = RAW_DIR / 'improvement_detail'
if not list(IMP_CSV_DIR.glob('*.csv')):
    zipfile.ZipFile(imp_zip).extractall(IMP_CSV_DIR)
print('Improvement-detail CSVs:', sorted(p.name for p in IMP_CSV_DIR.glob('*.csv')))

# ## 5. Load typed tables into DuckDB
# Four base tables, each one-to-one with a TCAD file:
#
# | Table | Grain | Source |
# | :- | :- | :- |
# | `property` | one row per real property (`prop_type_cd = 'R'`) | PROP.TXT |
# | `improvement` | one row per building | IMP_INFO.TXT |
# | `land` | one row per land segment | LAND_DET.TXT |
# | `imp_detail` | one row per building segment | Improvement Details Report |
#
# `improvement`, `land` and `imp_detail` keep only properties whose state code starts with `A` (single-family residential family), which is all the project needs.
#
# **Deduplication.** A property with several partial owners appears once per owner in PROP.TXT (31 IDs in 2026), and each row carries only that owner's share of the value. Dropping copies would undercount, so the value columns are **summed** per `prop_id` and `n_record_rows` is kept. Those homes are marked R8 (`split_owner_record`) so a person checks them before they are used.

def money(col):   # numeric text -> BIGINT dollars, NULL if unreadable
    return f"TRY_CAST(NULLIF({col}, '') AS BIGINT)"


if DB_PATH.exists():
    DB_PATH.unlink()
con = duckdb.connect(str(DB_PATH))
stage = STAGE_DIR.as_posix()
con.execute(f"""
    CREATE TABLE property_raw AS SELECT * FROM read_parquet('{stage}/prop.parquet');
    CREATE TABLE property AS
    SELECT TRY_CAST(prop_id AS BIGINT) AS prop_id,
           any_value(TRY_CAST(prop_val_yr AS INT)) AS prop_val_yr,
           any_value(prop_type_cd) AS prop_type_cd, any_value(geo_id) AS geo_id,
           any_value(NULLIF(trim(concat_ws(' ', situs_num, situs_street_prefx, situs_street, situs_street_suffix,
                  CASE WHEN situs_unit <> '' THEN '#' || situs_unit END)), '')) AS situs_address,
           any_value(NULLIF(situs_city, '')) AS situs_city, any_value(NULLIF(situs_zip, '')) AS situs_zip,
           any_value(NULLIF(abs_subdv_cd, '')) AS abs_subdv_cd, any_value(NULLIF(hood_cd, '')) AS hood_cd,
           any_value(NULLIF(imprv_state_cd, '')) AS imprv_state_cd,
           any_value(NULLIF(land_state_cd, '')) AS land_state_cd,
           sum({money('land_hstd_val')} + {money('land_non_hstd_val')}) AS land_value,
           sum({money('imprv_hstd_val')} + {money('imprv_non_hstd_val')}) AS imprv_value,
           sum({money('ag_market')}) AS ag_market,
           sum({money('market_value')}) AS market_value,
           sum({money('appraised_val')}) AS appraised_value,
           sum({money('ten_percent_cap')}) AS homestead_cap_loss,
           sum({money('assessed_val')}) AS assessed_value,
           bool_or(hs_exempt = 'T') AS homestead,
           max(TRY_CAST(land_acres AS BIGINT)) / 10000.0 AS land_acres,
           count(*) AS n_record_rows
    FROM property_raw
    WHERE prop_type_cd = 'R'
    GROUP BY prop_id;
""")
dup = con.execute("SELECT count(*) FROM property WHERE n_record_rows > 1").fetchone()[0]
con.execute("DROP TABLE property_raw")
print('Properties split across several partial-owner rows (values summed, marked R8 for review):', dup)

sfr_filter = ("TRY_CAST(prop_id AS BIGINT) IN (SELECT prop_id FROM property WHERE imprv_state_cd LIKE 'A%' "
              "OR land_state_cd LIKE 'A%')")
con.execute(f"""
    CREATE TABLE improvement AS
    SELECT TRY_CAST(prop_id AS BIGINT) prop_id, TRY_CAST(prop_val_yr AS INT) prop_val_yr,
           TRY_CAST(imprv_id AS BIGINT) imprv_id, imprv_type_cd, imprv_type_desc, imprv_state_cd,
           imprv_homesite = 'Y' AS homesite, TRY_CAST(imprv_val AS DOUBLE)::BIGINT AS imprv_val
    FROM read_parquet('{stage}/imp_info.parquet') WHERE {sfr_filter};

    CREATE TABLE land AS
    SELECT TRY_CAST(prop_id AS BIGINT) prop_id, TRY_CAST(prop_val_yr AS INT) prop_val_yr,
           TRY_CAST(land_seg_id AS BIGINT) land_seg_id, land_type_cd, land_type_desc, state_cd,
           TRY_CAST(size_acres AS BIGINT) / 10000.0 AS size_acres,
           TRY_CAST(size_square_feet AS BIGINT) AS size_sqft,
           TRY_CAST(land_seg_mkt_val AS BIGINT) AS land_seg_mkt_val
    FROM read_parquet('{stage}/land_det.parquet') WHERE {sfr_filter};

    CREATE TABLE imp_detail AS
    SELECT TRY_CAST(TRY_CAST(pID AS DOUBLE) AS BIGINT) AS prop_id,
           TRY_CAST(TRY_CAST(pYear AS DOUBLE) AS INT) AS prop_val_yr,
           TRY_CAST(pImprovementID AS BIGINT) AS imprv_id, TRY_CAST(pDetailID AS BIGINT) AS detail_id,
           trim(imprvType) AS imprv_type, trim(stateCd) AS state_cd, trim(imprvDescription) AS imprv_desc,
           trim(imprvDetailType) AS detail_type, trim(imprvDetailTypeDesc) AS detail_desc,
           trim(detailClass) AS class_cd, trim(imprvCondition) AS condition_cd,
           TRY_CAST(area AS DOUBLE) AS area, TRY_CAST(imprvStories AS DOUBLE) AS stories,
           TRY_CAST(TRY_CAST(actualYearBuilt AS DOUBLE) AS INT) AS yr_built,
           TRY_CAST(TRY_CAST(imprvEffYearBuilt AS DOUBLE) AS INT) AS eff_yr_built,
           TRY_CAST(DeprecGood AS DOUBLE) AS pct_good, TRY_CAST(pctComplete AS DOUBLE) AS pct_complete,
           TRY_CAST(improvementDetailValue AS DOUBLE)::BIGINT AS detail_val
    FROM read_csv('{(RAW_DIR / 'improvement_detail').as_posix()}/*.csv', header=true, all_varchar=true)
    WHERE {sfr_filter.replace('TRY_CAST(prop_id AS BIGINT) IN', 'TRY_CAST(TRY_CAST(pID AS DOUBLE) AS BIGINT) IN')};
""")
for t in ('property', 'improvement', 'land', 'imp_detail'):
    print(f"{t:12s} {con.execute(f'SELECT count(*) FROM {t}').fetchone()[0]:>10,} rows")

# ## 6. Build the `homes` table: one row per single-family home, in the rules' terms
# This is the table the tools search. Each rule input from Rules Doc §2 becomes one column. Choices made here (the team should confirm them in the Rules Doc):
#
# - **Single-family home** = real property with improvement state code `A1`. Condos (A4), mobile homes (A2) and detail-only parcels (A3) are out of scope.
# - **Main residential building** = improvement type `01` / `01C` (1-family dwelling), `16` (townhome) or `R` (SFR). **Second living unit** = types `02`, `03`, `04` (duplex/triplex), `21` (garage apartment), `120`, `120C`, `483` (ADU). A home is an eligible comparable only with exactly one main building and no second unit (rule R6).
# - **Living area** = sum of the main building's floor segments: `1ST`, `2ND`, `3RD`, `4TH`, `5TH`, `1/2` (half floor), `ADDL`, `FBSMT` (finished basement), `RSBLW` (residence below). Porches, garages, attics and unfinished basements are not living area.
# - **Class, condition, year built** = from the main building's largest floor segment. **Percent complete** = the lowest across its floor segments.
# - **Other structures value** = everything on the property except the house itself: pools, spas, detached garages / carports / storage, barns, courts, docks, solar, plus any other building. Computed as (sum of all segment values) − (main building's segment values that are not on the other-structures list).
# - **Market factor.** Segment values in the report are TCAD's *cost* values before its neighborhood market adjustment: PROP's improvement value ÷ the segment total is nearly constant within a neighborhood (e.g. 0.80 in A7100, 1.06 in W6000 at the 90th percentile). So `other_structures_val` is converted to market dollars with each property's own factor (`other_structures_cost × market_factor`), which puts the other-structures adjustment on the same scale as market value.
# - **Lot size** = sum of land-segment square feet (falls back to acres × 43,560).
# - **Bathrooms** = full baths + ½ × half baths as reported in segments `251` / `250` (display only).
#
# Each home gets `eligible` plus `ineligible_codes` using the Rules Doc reason codes (R6, R8, R9) and `missing_fields`, so a reviewer can see why a home was excluded.

LIVING_TYPES = ('1ST', '2ND', '3RD', '4TH', '5TH', '1/2', 'ADDL', 'FBSMT', 'RSBLW')
MAIN_TYPES = ('01', '01C', '16', 'R')
SECOND_UNIT_TYPES = ('02', '03', '04', '21', '120', '120C', '483')
OTHER_STRUCTURE_TYPES = (
    '604', '604C', '601', 'POOL', '447', '447C', '449', '416', '417obs', '349', '316',     # pools, spas, hot tubs
    '031', '031C', '051', '051C', '059', '040',                                           # detached garage / carport
    '571', '571C', '579', '288', '289', '298', '300', '301', '302', '306', '318', '341',   # storage, sheds, barns, shops
    '410', '411', '412', '414', '415', '450',                                             # outdoor kitchen, solar, courts
    '275', '347', '352', '472', '473', '474', '475',                                      # docks, boat houses, lifts
)
sql_list = lambda xs: '(' + ', '.join(f"'{x}'" for x in xs) + ')'

con.execute(f"""
CREATE OR REPLACE TABLE homes AS
WITH sfr AS (
    SELECT * FROM property WHERE imprv_state_cd = 'A1'
), bld AS (               -- one row per building
    SELECT prop_id, imprv_id, any_value(imprv_type) AS imprv_type,
           sum(area) FILTER (WHERE detail_type IN {sql_list(LIVING_TYPES)}) AS living_area,
           arg_max(class_cd, area) FILTER (WHERE detail_type IN {sql_list(LIVING_TYPES)}) AS class_cd,
           arg_max(condition_cd, area) FILTER (WHERE detail_type IN {sql_list(LIVING_TYPES)}) AS condition_cd,
           arg_max(yr_built, area) FILTER (WHERE detail_type IN {sql_list(LIVING_TYPES)}) AS yr_built,
           arg_max(eff_yr_built, area) FILTER (WHERE detail_type IN {sql_list(LIVING_TYPES)}) AS eff_yr_built,
           min(pct_complete) FILTER (WHERE detail_type IN {sql_list(LIVING_TYPES)}) AS pct_complete,
           sum(detail_val) FILTER (WHERE detail_type NOT IN {sql_list(OTHER_STRUCTURE_TYPES)}) AS core_val,
           sum(area) FILTER (WHERE detail_type = '251') AS full_baths,
           sum(area) FILTER (WHERE detail_type = '250') AS half_baths,
           max(stories) AS stories
    FROM imp_detail WHERE prop_id IN (SELECT prop_id FROM sfr)
    GROUP BY prop_id, imprv_id
), per_prop AS (
    SELECT prop_id,
           count(*) FILTER (WHERE imprv_type IN {sql_list(MAIN_TYPES)}) AS n_main_buildings,
           count(*) FILTER (WHERE imprv_type IN {sql_list(SECOND_UNIT_TYPES)}) AS n_second_units,
           count(*) AS n_improvements,
           arg_max(imprv_id, coalesce(living_area, 0) * 1e9 - imprv_id) FILTER (WHERE imprv_type IN {sql_list(MAIN_TYPES)})
               AS main_imprv_id
    FROM bld GROUP BY prop_id
), seg_totals AS (
    SELECT prop_id, sum(detail_val) AS all_segments_val,
           bool_or(detail_type IN ('604', '604C', '601', 'POOL')) AS has_pool
    FROM imp_detail WHERE prop_id IN (SELECT prop_id FROM sfr) GROUP BY prop_id
), lot AS (
    SELECT prop_id, sum(size_sqft) AS lot_sqft FROM land GROUP BY prop_id
)
SELECT s.prop_id, s.prop_val_yr AS data_year, s.geo_id, s.situs_address, s.situs_city, s.situs_zip,
       s.hood_cd, s.abs_subdv_cd,
       b.class_cd, b.condition_cd, b.living_area, b.yr_built, b.eff_yr_built, b.pct_complete, b.stories,
       b.imprv_type AS main_imprv_type, p.main_imprv_id,
       coalesce(p.n_main_buildings, 0) AS n_main_buildings, coalesce(p.n_second_units, 0) AS n_second_units,
       coalesce(p.n_improvements, 0) AS n_improvements,
       b.full_baths, b.half_baths, coalesce(b.full_baths, 0) + 0.5 * coalesce(b.half_baths, 0) AS baths,
       coalesce(NULLIF(l.lot_sqft, 0), round(s.land_acres * 43560)) AS lot_sqft,
       s.market_value, s.land_value, s.imprv_value, s.appraised_value, s.homestead_cap_loss, s.homestead,
       s.n_record_rows,
       greatest(coalesce(t.all_segments_val, 0) - coalesce(b.core_val, 0), 0) AS other_structures_cost,
       round(greatest(coalesce(t.all_segments_val, 0) - coalesce(b.core_val, 0), 0)
             * coalesce(s.imprv_value / NULLIF(t.all_segments_val, 0), 1))::BIGINT AS other_structures_val,
       coalesce(t.has_pool, false) AS has_pool,
       s.imprv_value / NULLIF(t.all_segments_val, 0) AS market_factor
FROM sfr s
LEFT JOIN per_prop p USING (prop_id)
LEFT JOIN bld b ON b.prop_id = s.prop_id AND b.imprv_id = p.main_imprv_id
LEFT JOIN seg_totals t ON t.prop_id = s.prop_id
LEFT JOIN lot l ON l.prop_id = s.prop_id;

ALTER TABLE homes ADD COLUMN missing_fields VARCHAR[];
ALTER TABLE homes ADD COLUMN ineligible_codes VARCHAR[];
ALTER TABLE homes ADD COLUMN eligible BOOLEAN;
UPDATE homes SET missing_fields = list_filter([
    CASE WHEN hood_cd IS NULL THEN 'hood_cd' END,
    CASE WHEN class_cd IS NULL OR class_cd NOT IN {sql_list(CLASS_CODES)} THEN 'class_cd' END,
    CASE WHEN condition_cd IS NULL OR condition_cd NOT IN {sql_list(CONDITION_ORDER)} THEN 'condition_cd' END,
    CASE WHEN coalesce(living_area, 0) <= 0 THEN 'living_area' END,
    CASE WHEN yr_built IS NULL OR yr_built < 1800 OR yr_built > {DATA_YEAR} THEN 'yr_built' END,
    CASE WHEN coalesce(market_value, 0) <= 0 THEN 'market_value' END,
    CASE WHEN coalesce(land_value, 0) <= 0 THEN 'land_value' END,
    CASE WHEN coalesce(lot_sqft, 0) <= 0 THEN 'lot_sqft' END,
    CASE WHEN n_record_rows > 1 THEN 'split_owner_record' END], lambda x: x IS NOT NULL);
UPDATE homes SET ineligible_codes = list_filter([
    CASE WHEN n_main_buildings <> 1 OR n_second_units > 0 THEN 'R6' END,
    CASE WHEN len(missing_fields) > 0 THEN 'R8' END,
    CASE WHEN coalesce(pct_complete, 0) < 100 THEN 'R9' END], lambda x: x IS NOT NULL);
UPDATE homes SET eligible = len(ineligible_codes) = 0;
CREATE INDEX homes_id ON homes (prop_id);
CREATE INDEX imp_detail_id ON imp_detail (prop_id);
CREATE INDEX land_id ON land (prop_id);
""")
print(con.execute("SELECT count(*) homes, sum(eligible::INT) eligible FROM homes").df())

# ## 7. Data profile, field mapping, and save the database
# Numbers for the Nov 19 slides ("Data details / stats") and the filled-in field-mapping table for Rules Doc §2. Then the database is copied to the shared Drive folder.

FIELD_MAPPING = pd.DataFrame([
    ('Property ID', '—', 'PROP.TXT prop_id (1–12)', 'homes.prop_id'),
    ('Neighborhood code', '—', 'PROP.TXT hood_cd (1686–1695)', 'homes.hood_cd'),
    ('Construction class', '—', 'Improvement Details Report detailClass, main building, largest floor segment', 'homes.class_cd'),
    ('Condition', '—', 'Improvement Details Report imprvCondition, main building', 'homes.condition_cd'),
    ('Living area (sq ft)', 'A', 'Improvement Details Report area, summed over floor segments (1ST, 2ND, …)', 'homes.living_area'),
    ('Year built (actual)', 'Y', 'Improvement Details Report actualYearBuilt, main building', 'homes.yr_built'),
    ('Market value', 'V', 'PROP.TXT market_value (4214–4227)', 'homes.market_value'),
    ('Land value', 'L', 'PROP.TXT land_hstd_val + land_non_hstd_val (1796–1825)', 'homes.land_value'),
    ('Number of main improvements', '—', 'Improvement Details Report imprvType per pImprovementID', 'homes.n_main_buildings, n_second_units'),
    ('Lot size', '—', 'LAND_DET.TXT size_square_feet (84–97), summed', 'homes.lot_sqft'),
    ('Percent complete', '—', 'Improvement Details Report pctComplete, floor segments (min)', 'homes.pct_complete'),
    ('Other structures value', 'O', 'Improvement Details Report improvementDetailValue, non-house segments × (PROP improvement value ÷ segment total)', 'homes.other_structures_val'),
    ('Bathrooms (display only)', '—', 'Improvement Details Report segments 251 / 250 (area = count)', 'homes.baths'),
    ('Appraised value (recorded)', '—', 'PROP.TXT appraised_val (1916–1930)', 'homes.appraised_value'),
], columns=['Rule input', 'Symbol', 'TCAD source column', 'CompWise column'])

q = lambda sql: con.execute(sql).df()
funnel = q(f"""SELECT
    (SELECT count(*) FROM property) AS real_properties,
    (SELECT count(*) FROM property WHERE imprv_state_cd = 'A1') AS state_A1,
    (SELECT count(*) FROM homes WHERE main_imprv_id IS NOT NULL) AS with_main_building,
    (SELECT count(*) FROM homes WHERE NOT list_contains(ineligible_codes, 'R6')) AS one_main_no_second_unit,
    (SELECT count(*) FROM homes WHERE eligible) AS eligible_comparables,
    (SELECT count(DISTINCT hood_cd) FROM homes WHERE eligible) AS neighborhoods""")
missing = q("""SELECT f AS field, count(*) AS homes_missing FROM (SELECT unnest(missing_fields) f FROM homes)
               GROUP BY 1 ORDER BY 2 DESC""")
codes = q("""SELECT c AS code, count(*) AS homes FROM (SELECT unnest(ineligible_codes) c FROM homes)
             GROUP BY 1 ORDER BY 1""")
by_class = q("SELECT class_cd, count(*) homes, median(living_area) med_area, median(market_value) med_value "
             "FROM homes WHERE eligible GROUP BY 1 ORDER BY 1")
by_cond = q("SELECT condition_cd, count(*) homes FROM homes WHERE eligible GROUP BY 1 ORDER BY 2 DESC")
hood_sizes = q("""SELECT quantile_cont(n, [0.1, 0.25, 0.5, 0.75, 0.9]) AS eligible_homes_per_hood_p10_p25_p50_p75_p90
                  FROM (SELECT hood_cd, count(*) n FROM homes WHERE eligible GROUP BY 1)""")
value_check = q("""SELECT quantile_cont(market_factor, [0.05, 0.25, 0.5, 0.75, 0.95]) AS market_factor_p5_p25_p50_p75_p95,
                          count(*) FILTER (WHERE has_pool) AS homes_with_pool,
                          median(other_structures_val) FILTER (WHERE other_structures_val > 0) AS median_other_structures
                   FROM homes WHERE eligible""")
baths = q("SELECT count(*) FILTER (WHERE baths > 0) * 1.0 / count(*) AS share_with_baths FROM homes WHERE eligible")
for name, df in [('Funnel', funnel), ('Missing fields', missing), ('Reason codes', codes),
                 ('Eligible homes by class', by_class), ('By condition', by_cond),
                 ('Neighborhood sizes', hood_sizes), ('Market factor and other structures', value_check),
                 ('Bathrooms present', baths)]:
    print('\n' + name); display(df)

profile = {name: json.loads(df.to_json(orient='records')) for name, df in
           [('funnel', funnel), ('missing', missing), ('codes', codes), ('by_class', by_class),
            ('by_condition', by_cond), ('hood_sizes', hood_sizes), ('value_check', value_check)]}
profile.update(data_year=DATA_YEAR,
               built_at=datetime.now(timezone.utc).isoformat(timespec='seconds'))
(PROCESSED_DIR / 'data_profile.json').write_text(json.dumps(profile, indent=2, default=str))
FIELD_MAPPING.to_csv(PROCESSED_DIR / 'field_mapping.csv', index=False)
con.close()
shutil.copy2(DB_PATH, DB_SHARED)
shutil.rmtree(STAGE_DIR, ignore_errors=True)
print('\nSaved', DB_SHARED, f'({DB_SHARED.stat().st_size / 1e6:.0f} MB)')

display(FIELD_MAPPING)
print('Done.')
