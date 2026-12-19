import os
import unittest
import urllib.error
from unittest.mock import patch

import twitter_scan_api as scan


class ScanTest(unittest.TestCase):
    @patch.dict(os.environ, {"BLIPBIRD_API_KEY": "new", "TWITTERAPI_IO_KEY": "old"})
    @patch.object(scan, "_write_scan_tweets_record")
    @patch.object(scan, "_write_sidecar")
    @patch.object(scan, "_api_key", side_effect=AssertionError("legacy keychain accessed"))
    @patch("urllib.request.urlopen")
    def test_scan_and_sidecar_agree(self, request, legacy, sidecar, record):
        request.return_value.__enter__.return_value.read.return_value = b'{"data":{"tweets":[]}}'
        self.assertEqual(scan.scan("a & b", "project", "topic"), [])
        req = request.call_args.args[0]
        self.assertEqual(req.full_url, sidecar.call_args.args[0]["url"])
        self.assertTrue(req.full_url.startswith("https://api.blipbird.com/"))
        self.assertEqual(req.unredirected_hdrs["X-api-key"], "new")
        self.assertNotIn("new", req.full_url)

    @patch("urllib.request.urlopen")
    def test_legacy_410(self, request):
        request.side_effect = urllib.error.HTTPError(scan._API_BASE, 410, "Gone", {}, None)
        with self.assertRaisesRegex(RuntimeError, "410"):
            scan._search("news", "old")

    @patch("urllib.request.urlopen")
    def test_error_envelope_is_not_zero_results(self, request):
        request.return_value.__enter__.return_value.read.return_value = b'{"status":"error","tweets":[]}'
        with self.assertRaises(RuntimeError):
            scan._search("news", "old")
