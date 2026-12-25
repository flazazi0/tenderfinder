import unittest
from types import SimpleNamespace
from unittest.mock import patch

import tf_geo


class GeoTests(unittest.TestCase):
    def test_nonpublic_addresses_never_reach_reader(self):
        with patch.object(tf_geo, "_reader") as reader:
            for ip in (
                None, "", "not an address", "8.8.8.8, 1.1.1.1", "127.0.0.1",
                "192.168.1.1", "100.64.1.1", "10.1.2.3", "224.0.0.1", "::1",
                "::ffff:10.1.2.3", "fe80::1%lo0", "2001:db8::1", "ff02::1",
            ):
                with self.subTest(ip=ip):
                    labels = tf_geo.describe(ip, "")
                    self.assertEqual(labels["country"], "Unknown")
                    self.assertIsNone(labels["lat"])
            reader.assert_not_called()

    def test_masking_and_restricted_output(self):
        with patch.object(tf_geo, "_reader") as reader:
            lookup = reader.return_value.lookup
            lookup.return_value = SimpleNamespace(
                country_name="United Kingdom", city_name="London (Clerkenwell)",
                coordinates=(51.5236, -0.1031), asn_organization="Example ISP",
            )
            for ip, prefix in [
                ("8.8.8.8", "8.8.8.0"),
                ("::ffff:8.8.8.8", "8.8.8.0"),
                ("2001:4860:4860:1234::8888", "2001:4860:4860::"),
            ]:
                with self.subTest(ip=ip):
                    labels = tf_geo.describe(ip, "Unique string Chrome/123 Safari/456 Edg/12")
                    lookup.assert_called_with(prefix, use_cache=False)
                    self.assertEqual(labels, {
                        "country": "United Kingdom", "city": "London", "lat": 51.5,
                        "lon": -0.1, "network": "Example ISP", "browser": "Edge",
                        "os": "Unknown",
                    })

    def test_database_unavailable(self):
        with patch.object(tf_geo, "_reader", side_effect=ImportError):
            labels = tf_geo.describe("1.1.1.1", "Windows NT Firefox/120")
        self.assertEqual(labels["network"], "Unknown")
        self.assertEqual(labels["browser"], "Firefox")
        self.assertEqual(labels["os"], "Windows")

    def test_coarse_browser_and_os_only(self):
        for agent, browser, os_family in [
            ("Linux Android 13 Chrome/10 Safari/1", "Chrome", "Android"),
            ("iPhone like Mac OS X CriOS/4 Safari/1", "Chrome", "iOS"),
            ("iPad FxiOS/15 Safari/2", "Firefox", "iOS"),
            ("Macintosh Safari/10", "Safari", "macOS"),
            ("Windows Chrome/10 Googlebot/2.1", "Bot", "Windows"),
            ("nonstandard", "Unknown", "Unknown"),
        ]:
            with self.subTest(agent=agent):
                labels = tf_geo.describe(None, agent)
                self.assertEqual((labels["browser"], labels["os"]), (browser, os_family))

    def test_bundled_database_needs_no_network(self):
        with patch("socket.gethostbyaddr", side_effect=AssertionError) as reverse_dns, \
             patch("socket.create_connection", side_effect=AssertionError) as connection:
            labels = tf_geo.describe("8.8.8.8", "")
        reverse_dns.assert_not_called()
        connection.assert_not_called()
        self.assertNotEqual(labels["country"], "Unknown")
        self.assertNotEqual(labels["city"], "Unknown")
        self.assertNotEqual(labels["network"], "Unknown")
        self.assertIsNotNone(labels["lat"])
        self.assertIsNotNone(labels["lon"])
