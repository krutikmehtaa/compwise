"""A small, self-contained locator for the homes in a comparison."""

from html import escape
from math import cos, radians


def build_locator_html(homes):
    """Draw parcel points to scale without requiring browser map tiles or WebGL."""
    width, height = 920, 390
    plot_width, plot_height = 810, 285
    center_lat = sum(home["position"][1] for home in homes) / len(homes)
    longitude_factor = cos(radians(center_lat))
    eastings = [home["position"][0] * longitude_factor for home in homes]
    northings = [home["position"][1] for home in homes]
    center_east = (min(eastings) + max(eastings)) / 2
    center_north = (min(northings) + max(northings)) / 2
    span_east = max(max(eastings) - min(eastings), 0.003 * longitude_factor) * 1.4
    span_north = max(max(northings) - min(northings), 0.003) * 1.4
    scale = min(plot_width / span_east, plot_height / span_north)

    positioned = []
    for home, east, north in zip(homes, eastings, northings):
        positioned.append((home, width / 2 + (east - center_east) * scale,
                           height / 2 - (north - center_north) * scale))

    parts = [
        '<div style="width:100%;height:390px;overflow:hidden;border:1px solid #cbd8e1;'
        'border-radius:12px;background:#edf6f8">',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        'role="img" aria-label="Relative locations of your home and comparison homes" '
        'style="display:block;width:100%;height:100%;font-family:Arial,sans-serif">',
        '<rect width="920" height="390" fill="#edf6f8"/>',
    ]
    for x in range(0, width + 1, 46):
        parts.append(f'<path d="M{x} 0V390" stroke="#dbe9eb" stroke-width="1"/>')
    for y in range(0, height + 1, 46):
        parts.append(f'<path d="M0 {y}H920" stroke="#dbe9eb" stroke-width="1"/>')

    subject_x, subject_y = positioned[0][1:]
    for _, x, y in positioned[1:]:
        parts.append(f'<path d="M{subject_x:.1f} {subject_y:.1f}L{x:.1f} {y:.1f}" '
                     'stroke="#97b3c7" stroke-width="1.5" stroke-dasharray="5 6"/>')

    for index, (home, x, y) in enumerate(positioned):
        prop_id = int(home["prop_id"])
        name = escape(str(home["name"]))
        address = escape(str(home["address"]))
        fill = "#111622" if index == 0 else "#346ff0"
        radius = 23 if index == 0 else 20
        parts.append(
            f'<circle data-id="{prop_id}" cx="{x:.1f}" cy="{y:.1f}" r="{radius}" '
            f'fill="{fill}" stroke="white" stroke-width="3"><title>{name}: {address} '
            f'(TCAD {prop_id})</title></circle>'
        )
        if index == 0:
            parts.append(f'<path d="M{x-11:.1f} {y-1:.1f}L{x:.1f} {y-11:.1f}'
                         f'L{x+11:.1f} {y-1:.1f}M{x-8:.1f} {y-2:.1f}V{y+9:.1f}'
                         f'H{x+8:.1f}V{y-2:.1f}" fill="none" stroke="white" '
                         'stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>')
        else:
            parts.append(f'<text x="{x:.1f}" y="{y+6:.1f}" text-anchor="middle" '
                         f'font-size="17" font-weight="700" fill="white">{escape(str(home["label"]))}</text>')

    parts.extend([
        '<rect x="16" y="16" width="198" height="36" rx="5" fill="white" opacity="0.94"/>',
        '<text x="30" y="40" font-size="14" font-weight="700" fill="#1a3346">PARCEL LOCATIONS</text>',
        '<rect x="742" y="16" width="160" height="36" rx="5" fill="white" opacity="0.94"/>',
        '<text x="760" y="40" font-size="14" font-weight="700" fill="#1a3346">NORTH  ↑</text>',
        '<rect x="16" y="339" width="252" height="36" rx="5" fill="white" opacity="0.94"/>',
        '<circle cx="33" cy="357" r="8" fill="#111622"/>',
        '<text x="49" y="362" font-size="13" fill="#1a3346">Your home</text>',
        '<circle cx="145" cy="357" r="8" fill="#346ff0"/>',
        '<text x="161" y="362" font-size="13" fill="#1a3346">Comparables</text>',
        '</svg></div>',
    ])
    return "".join(parts)
