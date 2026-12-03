import unittest

import duckdb

from app_helpers import _ring_centroid, find_address_matches, normalize_address, tcad_property_url


class AddressLookupTests(unittest.TestCase):
    def setUp(self):
        self.con = duckdb.connect(":memory:")
        self.con.execute("""CREATE TABLE homes (
            prop_id INTEGER, situs_address VARCHAR, situs_city VARCHAR, situs_zip VARCHAR
        )""")
        self.con.executemany("INSERT INTO homes VALUES (?, ?, ?, ?)", [
            (305366, "3003  MENCHACA RD", "AUSTIN", "78704"),
            (305367, "3003  MENCHACA RD UNIT B", "AUSTIN", "78704"),
            (305200, "3014  PIN OAK CT", "AUSTIN", "78704"),
        ])

    def tearDown(self):
        self.con.close()

    def test_full_address_normalizes_to_street(self):
        self.assertEqual(normalize_address("3003 Menchaca Road Austin TX 78704"),
                         "3003 MENCHACA RD")

    def test_multiple_matches_are_returned_for_user_choice(self):
        matches = find_address_matches(self.con, "3003 Menchaca Rd, Austin TX")
        self.assertEqual([m["prop_id"] for m in matches], [305366, 305367])

    def test_address_input_cannot_change_query(self):
        self.assertEqual(find_address_matches(self.con, "%' OR 1=1 --"), [])

    def test_parcel_centroid(self):
        lat, lon = _ring_centroid([
            [-97.1, 30.1], [-97.0, 30.1], [-97.0, 30.2], [-97.1, 30.2]
        ])
        self.assertAlmostEqual(lat, 30.15, places=5)
        self.assertAlmostEqual(lon, -97.05, places=5)

    def test_tcad_link_targets_the_property_and_year(self):
        self.assertEqual(tcad_property_url(305366, 2026),
                         "https://travis.prodigycad.com/property-detail/305366/2026")


if __name__ == "__main__":
    unittest.main()
