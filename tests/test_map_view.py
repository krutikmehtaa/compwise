import unittest

from map_view import render_interactive_map


HOMES = [
    {"position": [-97.78185, 30.24144], "label": "⌂", "name": "Your home",
     "address": "3003 Menchaca Rd", "prop_id": 305366},
    {"position": [-97.77607, 30.23709], "label": "1", "name": "Comp 1",
     "address": "3303 South Oak Dr", "prop_id": 307678},
]


class InteractiveMapTests(unittest.TestCase):
    def test_map_pans_zooms_and_connects_exact_parcel_points(self):
        html = render_interactive_map(HOMES, "/* css */", "/* js */")
        self.assertIn('scrollWheelZoom: true', html)
        self.assertIn('L.polyline', html)
        self.assertIn('dashArray:', html)
        self.assertIn('L.latLng(home.lat, home.lon)', html)
        self.assertIn('30.24144', html)
        self.assertIn('-97.78185', html)
        self.assertNotIn('badge_positions', html)

    def test_street_tiles_and_library_are_loaded_in_the_map(self):
        html = render_interactive_map(HOMES, "/* CSS_MARKER */", "/* JS_MARKER */")
        self.assertIn('CSS_MARKER', html)
        self.assertIn('JS_MARKER', html)
        self.assertIn('https://tile.openstreetmap.org/{z}/{x}/{y}.png', html)
        self.assertIn('© OpenStreetMap contributors', html)
        self.assertIn('L.control.zoom', html)

    def test_address_text_cannot_inject_html_or_script(self):
        homes = [dict(HOMES[0], address='</script><img src=x onerror=alert(1)>')]
        html = render_interactive_map(homes, "/* css */", "/* js */")
        self.assertNotIn('</script><img', html)
        self.assertIn('\\u003c/script\\u003e', html)
        self.assertIn('textContent', html)


if __name__ == "__main__":
    unittest.main()
