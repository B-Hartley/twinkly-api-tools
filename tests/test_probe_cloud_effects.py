import unittest
from unittest.mock import patch
from probe_cloud_effects import describe, fetch, paths

class CloudEffectProbeTests(unittest.TestCase):
    def test_paths(self):
        self.assertEqual(list(paths(None)), ["/v4/effects/source"])
        self.assertEqual(list(paths("A075C39E-18D5-469E-A4C1-DD2CCF3F7075"))[-1],
                         "/v3/effects/compiled/a075c39e-18d5-469e-a4c1-dd2ccf3f7075")
        with self.assertRaises(ValueError):
            list(paths("../../users/me"))

    def test_schema_does_not_reveal_values(self):
        value=describe({"url":"https://example.com/token","token":"secret","items":[{"name":"private"}]})
        self.assertNotIn("secret", str(value))
        self.assertNotIn("private", str(value))
        self.assertNotIn("example.com", str(value))

    @patch("probe_cloud_effects.urllib.request.build_opener")
    def test_get_only(self, opener):
        response=opener.return_value.open.return_value.__enter__.return_value
        response.status=200
        response.headers.get_content_type.return_value="application/json"
        response.read.return_value=b"{}"
        self.assertEqual(fetch("/v4/effects/source","secret",10),(200,"application/json",b"{}"))
        request=opener.return_value.open.call_args.args[0]
        self.assertEqual(request.get_method(),"GET")
        self.assertEqual(request.full_url,"https://api.twinkly.com/v4/effects/source")
        with self.assertRaises(ValueError):
            fetch("/v3/objects","secret",10)
