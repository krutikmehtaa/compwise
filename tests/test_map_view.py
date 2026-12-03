import re
import unittest

from map_view import build_locator_html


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


if __name__ == "__main__":
    unittest.main()
