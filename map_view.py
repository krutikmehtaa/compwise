"""Interactive parcel map shown in a Streamlit HTML component."""

import json


def render_interactive_map(homes, leaflet_css, leaflet_js, data_year=2026):
    """Keep marker positions tied to GIS coordinates at every zoom level."""
    public_homes = [
        {
            "lat": float(home["position"][1]),
            "lon": float(home["position"][0]),
            "name": str(home["name"]),
            "address": str(home["address"]),
            "prop_id": int(home["prop_id"]),
        }
        for home in homes
    ]
    # JSON is placed inside a script tag, so HTML-significant characters must
    # stay escaped even when a property address contains unusual text.
    home_json = (json.dumps(public_homes, ensure_ascii=True)
                 .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
    css = leaflet_css.replace("</style", "<\\/style")
    js = leaflet_js.replace("</script", "<\\/script")
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <style>{css}</style>
  <style>
    html, body {{ margin: 0; width: 100%; height: 100%; font-family: Arial, sans-serif; }}
    #map {{ width: 100%; height: 440px; background: #e7f0f2; border-radius: 12px; }}
    .cw-marker {{ border-radius: 50%; border: 3px solid white; box-sizing: border-box;
      display: grid; place-items: center; font: 700 15px Arial, sans-serif; color: white;
      box-shadow: 0 2px 8px #1c355080; }}
    .cw-home {{ background: #111622; }}
    .cw-comp {{ background: #346ff0; }}
    .cw-hint, #map-status {{ position: absolute; z-index: 1000; left: 12px;
      background: #fffffff2; color: #213b4b; border-radius: 5px;
      padding: 7px 11px; font-size: 13px; box-shadow: 0 1px 4px #213b4b25; }}
    .cw-hint {{ top: 12px; pointer-events: none; }}
    #map-status {{ bottom: 12px; max-width: 330px; display: none; }}
    .leaflet-container {{ cursor: grab; }}
    .leaflet-container:active {{ cursor: grabbing; }}
  </style>
</head>
<body>
  <div id="map" role="region" aria-label="Map of your home and comparable homes"></div>
  <div class="cw-hint">Drag to move · scroll or use + / − to zoom</div>
  <div id="map-status" role="status">Street tiles are unavailable. Parcel markers still show the GIS locations.</div>
  <script>{js}</script>
  <script>
    const homes = {home_json};
    const map = L.map('map', {{ zoomControl: false, scrollWheelZoom: true }});
    L.control.zoom({{ position: 'topright' }}).addTo(map);
    L.control.scale({{ position: 'bottomleft', imperial: false }}).addTo(map);
    const streets = L.tileLayer('https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
      maxZoom: 19, keepBuffer: 0, updateWhenIdle: true,
      attribution: '© OpenStreetMap contributors'
    }}).addTo(map);
    streets.on('tileerror', () => {{
      document.getElementById('map-status').style.display = 'block';
    }});

    const subject = L.latLng(homes[0].lat, homes[0].lon);
    const points = homes.map(home => L.latLng(home.lat, home.lon));
    homes.forEach((home, index) => {{
      const point = L.latLng(home.lat, home.lon);
      if (index > 0) {{
        L.polyline([subject, point], {{
          color: '#4a718a', weight: 1.5, opacity: 0.75,
          dashArray: '4 7', interactive: false
        }}).addTo(map);
      }}
      const icon = L.divIcon({{
        className: 'cw-marker ' + (index === 0 ? 'cw-home' : 'cw-comp'),
        html: index === 0 ? '⌂' : String(index),
        iconSize: [34, 34], iconAnchor: [17, 17]
      }});
      const marker = L.marker(point, {{ icon, title: home.name + ': ' + home.address }}).addTo(map);
      const details = document.createElement('div');
      const heading = document.createElement('strong');
      heading.textContent = home.name;
      const address = document.createElement('div');
      address.textContent = home.address;
      const link = document.createElement('a');
      link.href = 'https://travis.prodigycad.com/property-detail/' + home.prop_id + '/{int(data_year)}';
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = 'View TCAD property ' + home.prop_id;
      details.append(heading, address, link);
      marker.bindPopup(details);
    }});
    map.fitBounds(L.latLngBounds(points), {{ padding: [42, 42], maxZoom: 16 }});
    setTimeout(() => map.invalidateSize(), 100);
  </script>
</body>
</html>"""
