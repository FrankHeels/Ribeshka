"""Keep compression confined to public files in each standalone Nginx config."""
import re
import unittest
from pathlib import Path


DEPLOY = Path(__file__).resolve().parents[1]
STATIC_LOCATION = re.compile(r"(?ms)^([ \t]*)location /static/ \{(.*?)^\1\}")


class StaticCompressionTests(unittest.TestCase):
    def test_only_static_locations_enable_gzip(self):
        for name, count in (
            ("nginx/default.conf", 1),
            ("production/bootstrap.conf", 1),
            ("production/https.conf.template", 2),
        ):
            with self.subTest(config=name):
                config = re.sub(r"#.*", "", (DEPLOY / name).read_text())
                # The precompressed delivery-addresses.json.gzip has no MIME
                # mapping and must not fall back to gzip-eligible text/plain.
                self.assertIn("default_type application/octet-stream;", config)
                locations = STATIC_LOCATION.findall(config)
                self.assertEqual(len(locations), count)
                self.assertNotRegex(STATIC_LOCATION.sub("", config), r"\bgzip\s+on\s*;")
                for _, block in locations:
                    self.assertIn("alias /usr/share/nginx/html/static/;", block)
                    self.assertNotIn("proxy_pass", block)
                    self.assertIn("gzip on;", block)
                    self.assertIn("gzip_vary on;", block)
                    self.assertIn("gzip_min_length 512;", block)
                    if name.startswith("production/"):
                        self.assertIn("limit_except GET { deny all; }", block)
                        self.assertIn("add_header X-Content-Type-Options nosniff always;", block)
                    else:
                        self.assertIn("expires 7d;", block)
                    types = re.search(r"gzip_types\s+([^;]+);", block)
                    self.assertIsNotNone(types)
                    self.assertEqual(set(types[1].split()), {
                        "text/css", "application/javascript", "text/javascript",
                        "image/svg+xml", "text/plain", "application/json", "application/xml",
                    })
