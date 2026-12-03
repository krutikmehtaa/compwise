"""Small UI helpers. The comparison rules stay in the notebook-derived runtime."""

from __future__ import annotations

import json
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen


PARCEL_QUERY_URL = (
    "https://services1.arcgis.com/HGcSYZ5bvjRswoCb/ArcGIS/rest/services/"
    "TCAD_Parcels_Dec_2025/FeatureServer/0/query"
)

STREET_SUFFIXES = {
    "STREET": "ST", "ROAD": "RD", "DRIVE": "DR", "AVENUE": "AVE",
    "COURT": "CT", "LANE": "LN", "BOULEVARD": "BLVD", "CIRCLE": "CIR",
    "PLACE": "PL", "PARKWAY": "PKWY", "TRAIL": "TRL",
}


def tcad_property_url(prop_id: int, year: int = 2026) -> str:
    """Link to the selected property and appraisal year in TCAD's public portal."""
    return f"https://travis.prodigycad.com/property-detail/{int(prop_id)}/{int(year)}"


def normalize_address(text: str) -> str:
    """Use the street portion and TCAD-style suffixes for a predictable lookup."""
    street = text.split(",", 1)[0].upper()
    tokens = [STREET_SUFFIXES.get(t, t) for t in re.sub(r"[^A-Z0-9]+", " ", street).split()]
    # A pasted full address may include city, state, and ZIP without a comma.
    suffix_positions = [i for i, token in enumerate(tokens[2:], 2)
                        if token in STREET_SUFFIXES.values()]
    if suffix_positions:
        tokens = tokens[:suffix_positions[-1] + 1]
    return " ".join(tokens)


def find_address_matches(con, text: str, limit: int = 20) -> list[dict]:
    """Return candidates in the 2026 single-family roll, never a guessed match."""
    query = normalize_address(text)
    if len(query) < 5:
        return []
    sql = """
        SELECT prop_id, situs_address, situs_city, situs_zip
        FROM homes
        WHERE regexp_replace(upper(trim(situs_address)), '[^A-Z0-9]+', ' ', 'g') LIKE ?
        ORDER BY CASE WHEN regexp_replace(upper(trim(situs_address)),
                                   '[^A-Z0-9]+', ' ', 'g') = ? THEN 0 ELSE 1 END,
                 situs_address, prop_id
        LIMIT ?
    """
    rows = con.execute(sql, [query + "%", query, limit + 1]).fetchall()
    return [dict(prop_id=int(r[0]), address=r[1], city=r[2], zip=r[3]) for r in rows]


def _ring_centroid(ring):
    """Centroid of one GIS parcel ring in longitude/latitude coordinates."""
    if len(ring) < 3:
        return None
    cross_sum = x_sum = y_sum = 0.0
    for p, q in zip(ring, ring[1:] + ring[:1]):
        cross = p[0] * q[1] - q[0] * p[1]
        cross_sum += cross
        x_sum += (p[0] + q[0]) * cross
        y_sum += (p[1] + q[1]) * cross
    if abs(cross_sum) < 1e-12:
        return None
    return y_sum / (3 * cross_sum), x_sum / (3 * cross_sum)


def parcel_points(prop_ids: tuple[int, ...]) -> dict[int, tuple[float, float]]:
    """Look up only the visible homes; the map is a locator, not appraisal evidence."""
    ids = sorted({int(x) for x in prop_ids})
    if not ids:
        return {}
    params = urlencode({
        "where": f"PROP_ID IN ({','.join(map(str, ids))})",
        "outFields": "PROP_ID", "returnGeometry": "true",
        "outSR": "4326", "f": "json",
    })
    request = Request(f"{PARCEL_QUERY_URL}?{params}", headers={"User-Agent": "CompWise course demo"})
    with urlopen(request, timeout=8) as response:
        payload = json.load(response)
    if "error" in payload:
        raise ValueError("Parcel map service did not return locations")
    points = {}
    for feature in payload.get("features", []):
        prop_id = feature.get("attributes", {}).get("PROP_ID")
        rings = feature.get("geometry", {}).get("rings") or []
        if prop_id is None or not rings:
            continue
        ring = max(rings, key=lambda r: len(r))
        centroid = _ring_centroid(ring)
        if centroid:
            points[int(prop_id)] = centroid
    return points
