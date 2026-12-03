"""A small parcel map that remains readable if street tiles are unavailable."""

from base64 import b64encode
from html import escape
from math import asinh, cos, floor, hypot, pi, radians, sin, tan


WIDTH, HEIGHT, TILE_SIZE = 920, 390, 256


def _world_xy(home, zoom):
    lon, lat = home["position"]
    world_size = TILE_SIZE * 2 ** zoom
    mercator_y = asinh(tan(radians(max(-85, min(85, lat)))))
    return (lon + 180) / 360 * world_size, (1 - mercator_y / pi) / 2 * world_size


def _layout(homes):
    """Choose a street-map zoom that keeps every parcel inside the frame."""
    for zoom in range(16, 9, -1):
        world_points = [_world_xy(home, zoom) for home in homes]
        xs, ys = zip(*world_points)
        if max(xs) - min(xs) <= WIDTH - 160 and max(ys) - min(ys) <= HEIGHT - 110:
            break
    left = (min(xs) + max(xs)) / 2 - WIDTH / 2
    top = (min(ys) + max(ys)) / 2 - HEIGHT / 2
    positioned = [(home, x - left, y - top)
                  for home, (x, y) in zip(homes, world_points)]
    tile_boxes = []
    for tx in range(floor(left / TILE_SIZE), floor((left + WIDTH - 1) / TILE_SIZE) + 1):
        for ty in range(floor(top / TILE_SIZE), floor((top + HEIGHT - 1) / TILE_SIZE) + 1):
            if 0 <= ty < 2 ** zoom:
                tile_boxes.append(((zoom, tx % (2 ** zoom), ty),
                                   tx * TILE_SIZE - left, ty * TILE_SIZE - top))
    return positioned, tile_boxes


def plan_tiles(homes):
    """Return only the street tiles visible in this comparison's frame."""
    return _layout(homes)[1]


def _badge_positions(positioned):
    """Move crowded labels, never the parcel positions they refer to."""
    badges = []
    for _, x, y in positioned:
        choices = [(x, y)]
        for distance in (48, 72, 96, 120):
            choices.extend((x + distance * cos(step * pi / 4),
                            y + distance * sin(step * pi / 4)) for step in range(8))
        for bx, by in choices:
            if (25 <= bx <= WIDTH - 25 and 25 <= by <= HEIGHT - 25
                    and all(hypot(bx - px, by - py) > 44 for px, py in badges)):
                badges.append((bx, by))
                break
        else:
            badges.append((x, y))
    return badges


def build_locator_html(homes, tiles=None):
    """Embed fetched street tiles and parcel markers in a self-contained SVG."""
    positioned, tile_boxes = _layout(homes)
    tiles = tiles or {}
    has_streets = all(key in tiles for key, _, _ in tile_boxes)
    badges = _badge_positions(positioned)

    parts = [
        '<meta charset="utf-8">',
        '<div style="width:100%;height:390px;overflow:hidden;border:1px solid #cbd8e1;'
        'border-radius:12px;background:#edf6f8">',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
        f'role="img" aria-label="{"Street map" if has_streets else "Location diagram"} '
        'with your home and comparison homes" '
        'style="display:block;width:100%;height:100%;font-family:Arial,sans-serif">',
        '<rect width="920" height="390" fill="#edf6f8"/>',
    ]
    if has_streets:
        for key, x, y in tile_boxes:
            if image_bytes := tiles.get(key):
                encoded = b64encode(image_bytes).decode("ascii")
                parts.append(f'<image x="{x:.1f}" y="{y:.1f}" width="256" height="256" '
                             f'href="data:image/png;base64,{encoded}"/>')
    else:
        for x in range(0, WIDTH + 1, 46):
            parts.append(f'<path d="M{x} 0V390" stroke="#dbe9eb" stroke-width="1"/>')
        for y in range(0, HEIGHT + 1, 46):
            parts.append(f'<path d="M0 {y}H920" stroke="#dbe9eb" stroke-width="1"/>')

    if not has_streets:
        subject_x, subject_y = positioned[0][1:]
        for _, x, y in positioned[1:]:
            parts.append(f'<path d="M{subject_x:.1f} {subject_y:.1f}L{x:.1f} {y:.1f}" '
                         'stroke="#97b3c7" stroke-width="1.5" stroke-dasharray="5 6"/>')

    for index, (home, x, y) in enumerate(positioned):
        badge_x, badge_y = badges[index]
        prop_id = int(home["prop_id"])
        name = escape(str(home["name"]))
        address = escape(str(home["address"]))
        fill = "#111622" if index == 0 else "#346ff0"
        radius = 23 if index == 0 else 20
        if hypot(badge_x - x, badge_y - y) > 1:
            parts.append(f'<circle class="parcel-point" cx="{x:.1f}" cy="{y:.1f}" '
                         f'r="5" fill="{fill}" stroke="white" stroke-width="2"/>')
            parts.append(f'<path d="M{x:.1f} {y:.1f}L{badge_x:.1f} {badge_y:.1f}" '
                         'stroke="#1a3346" stroke-width="1.5"/>')
        parts.append(
            f'<circle data-id="{prop_id}" cx="{badge_x:.1f}" cy="{badge_y:.1f}" r="{radius}" '
            f'fill="{fill}" stroke="white" stroke-width="3" style="cursor:help">'
            f'<title>{name}: {address} '
            f'(TCAD {prop_id})</title></circle>'
        )
        if index == 0:
            parts.append(f'<path d="M{badge_x-11:.1f} {badge_y-1:.1f}L{badge_x:.1f} {badge_y-11:.1f}'
                         f'L{badge_x+11:.1f} {badge_y-1:.1f}M{badge_x-8:.1f} {badge_y-2:.1f}'
                         f'V{badge_y+9:.1f}H{badge_x+8:.1f}V{badge_y-2:.1f}" fill="none" stroke="white" '
                         'stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" '
                         'pointer-events="none"/>')
        else:
            parts.append(f'<text x="{badge_x:.1f}" y="{badge_y+6:.1f}" text-anchor="middle" '
                         f'font-size="17" font-weight="700" fill="white" '
                         f'pointer-events="none">{escape(str(home["label"]))}</text>')

    parts.extend([
        '<rect x="16" y="16" width="198" height="36" rx="5" fill="white" opacity="0.94"/>',
        f'<text x="30" y="40" font-size="14" font-weight="700" fill="#1a3346">'
        f'{"NEIGHBORHOOD MAP" if has_streets else "PARCEL LOCATIONS"}</text>',
        '<rect x="742" y="16" width="160" height="36" rx="5" fill="white" opacity="0.94"/>',
        '<text x="760" y="40" font-size="14" font-weight="700" fill="#1a3346">NORTH  ↑</text>',
        '<rect x="16" y="339" width="252" height="36" rx="5" fill="white" opacity="0.94"/>',
        '<circle cx="33" cy="357" r="8" fill="#111622"/>',
        '<text x="49" y="362" font-size="13" fill="#1a3346">Your home</text>',
        '<circle cx="145" cy="357" r="8" fill="#346ff0"/>',
        '<text x="161" y="362" font-size="13" fill="#1a3346">Comparables</text>',
    ])
    if has_streets:
        parts.extend([
            '<rect x="685" y="348" width="217" height="28" rx="4" fill="white" opacity="0.96"/>',
            '<a href="https://www.openstreetmap.org/copyright" target="_blank">'
            '<text x="695" y="367" font-size="12" fill="#1a3346">© OpenStreetMap contributors</text></a>',
        ])
    parts.append('</svg></div>')
    return "".join(parts)
