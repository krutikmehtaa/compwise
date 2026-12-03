import re
import unittest
from math import hypot

from map_view import build_locator_html, plan_tiles


class LocatorTests(unittest.TestCase):
    def test_visible_markers_do_not_depend_on_map_tiles(self):
        homes = [
            {"position": [-97.78, 30.24], "label": "⌂", "name": "Your home",
             "address": "3003 Menchaca Rd", "prop_id": 305366},
            {"position": [-97.77, 30.25], "label": "1", "name": "Comp 1",
             "address": "123 Main <St>", "prop_id": 307678},
        ]
        html = build_locator_html(homes)
        self.assertIn('<svg', html)
        self.assertIn('data-id="305366"', html)
        self.assertIn('data-id="307678"', html)
        self.assertIn('123 Main &lt;St&gt;', html)
        self.assertNotIn('https://', html)

    def test_northern_home_is_drawn_above_subject(self):
        homes = [
            {"position": [-97.78, 30.24], "label": "⌂", "name": "Your home",
             "address": "Subject", "prop_id": 1},
            {"position": [-97.78, 30.25], "label": "1", "name": "Comp 1",
             "address": "North", "prop_id": 2},
        ]
        html = build_locator_html(homes)
        positions = {int(prop_id): float(y) for prop_id, y in
                     re.findall(r'data-id="(\d+)"[^>]*cy="([\d.]+)"', html)}
        self.assertLess(positions[2], positions[1])

    def test_street_tiles_are_embedded_beneath_the_markers(self):
        homes = [
            {"position": [-97.78, 30.24], "label": "⌂", "name": "Your home",
             "address": "Subject", "prop_id": 1},
            {"position": [-97.77, 30.25], "label": "1", "name": "Comp 1",
             "address": "North", "prop_id": 2},
        ]
        tiles = {tile[0]: b"test-png" for tile in plan_tiles(homes)}
        html = build_locator_html(homes, tiles)
        self.assertIn('data:image/png;base64,', html)
        self.assertIn('© OpenStreetMap contributors', html)
        self.assertLess(html.index('data:image/png;base64,'), html.index('data-id="1"'))

    def test_incomplete_street_background_uses_the_grid(self):
        homes = [{"position": [-97.78, 30.24], "label": "⌂", "name": "Your home",
                  "address": "Subject", "prop_id": 1}]
        tile = plan_tiles(homes)[0][0]
        html = build_locator_html(homes, {tile: b"test-png"})
        self.assertIn('PARCEL LOCATIONS', html)
        self.assertNotIn('data:image/png;base64,', html)

    def test_close_number_badges_do_not_hide_one_another(self):
        homes = [
            {"position": [-97.78, 30.24], "label": "⌂", "name": "Your home",
             "address": "Subject", "prop_id": 1},
            {"position": [-97.779, 30.239], "label": "1", "name": "Comp 1",
             "address": "First", "prop_id": 2},
            {"position": [-97.779, 30.239], "label": "2", "name": "Comp 2",
             "address": "Second", "prop_id": 3},
        ]
        html = build_locator_html(homes)
        points = [(float(x), float(y)) for x, y in
                  re.findall(r'data-id="[23]"[^>]*cx="([\d.]+)" cy="([\d.]+)"', html)]
        self.assertEqual(len(points), 2)
        self.assertGreater(hypot(points[0][0] - points[1][0],
                                 points[0][1] - points[1][1]), 42)
        self.assertIn('class="parcel-point"', html)


if __name__ == "__main__":
    unittest.main()
