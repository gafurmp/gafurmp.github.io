import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import update_security_research as updater


class SecurityResearchTests(unittest.TestCase):
    def test_extracts_high_cvss_and_ignores_lower_scores(self):
        payload = [
            {
                "cveMetadata": {"cveId": "CVE-2026-1234", "dateUpdated": "2026-11-30T12:00:00Z"},
                "containers": {
                    "cna": {
                        "title": "Example high impact flaw",
                        "descriptions": [{"lang": "en", "value": "A detailed exploit description not shown in the digest."}],
                        "metrics": [{"cvssV3_1": {"baseScore": 8.1, "baseSeverity": "HIGH"}}],
                        "references": [{"url": "https://vendor.example/advisory", "tags": ["vendor-advisory"]}],
                    }
                },
            },
            {
                "cveMetadata": {"cveId": "CVE-2026-5678"},
                "containers": {"cna": {"metrics": [{"cvssV4_0": {"baseScore": 6.9, "baseSeverity": "MEDIUM"}}]}},
            },
        ]

        with patch.object(updater, "get_json", return_value=payload):
            events = updater.get_cve_records()

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["id"], "CVE-2026-1234")
        self.assertEqual(events[0]["url"], "https://vendor.example/advisory")
        self.assertNotIn("exploit description", events[0]["summary"])

    def test_parses_rss_and_arxiv_entries_as_plain_summaries(self):
        rss = b"""<rss><channel><item><title>Security update</title>
        <description><![CDATA[<p>A <b>short</b> report.</p><script>hidden</script>]]></description>
        <link>https://news.example/security</link><pubDate>Mon, 30 Nov 2026 10:00:00 GMT</pubDate>
        </item></channel></rss>"""
        with patch.object(updater, "open_url", return_value=rss):
            articles = updater.get_rss_records("Example News", "https://feed.example/rss")
        self.assertEqual(articles[0]["summary"], "A short report.")

        arxiv = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <id>https://arxiv.org/abs/2611.12345</id><title>Post-quantum protocol</title>
        <summary>A new cryptographic protocol.</summary><published>2026-11-30T09:00:00Z</published>
        <link href="https://arxiv.org/abs/2611.12345" rel="alternate" />
        </entry></feed>"""
        with patch.object(updater, "open_url", return_value=arxiv):
            papers = updater.get_arxiv_records()
        self.assertEqual(papers[0]["id"], "2611.12345")
        self.assertIn("cryptographic protocol", papers[0]["summary"])

    def test_retains_stale_source_data_when_refresh_fails(self):
        existing = {
            "items": {"high_severity_cves": [{"id": "CVE-2026-1234"}]},
            "source_status": {"circl": {"fetched_at": "2026-11-29T12:00:00Z", "ok": True}},
        }
        with (
            patch.object(updater, "load_existing", return_value=existing),
            patch.object(updater, "get_cve_records", side_effect=OSError("offline")),
            patch.object(updater, "get_kev_records", return_value=[]),
            patch.object(updater, "get_hacker_news_records", return_value=[]),
            patch.object(updater, "get_rss_records", return_value=[]),
            patch.object(updater, "get_arxiv_records", return_value=[]),
        ):
            payload = updater.refresh(dt.datetime(2026, 11, 30, 12, tzinfo=dt.timezone.utc))

        self.assertEqual(payload["items"]["high_severity_cves"], existing["items"]["high_severity_cves"])
        self.assertFalse(payload["source_status"]["circl"]["ok"])
        self.assertEqual(payload["items"]["kev_additions"], [])

    def test_write_payload_atomically_publishes_json(self):
        payload = {"generated_at": "2026-11-30T12:00:00Z", "items": {"papers": []}}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "security-research.json"
            with patch.object(updater, "OUTPUT", output):
                updater.write_payload(payload)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), payload)
            self.assertFalse(output.with_suffix(".json.tmp").exists())

    def test_retries_feed_403_with_curl(self):
        forbidden = HTTPError("https://feed.example/atom", 403, "Forbidden", {}, None)
        with (
            patch.object(updater.urllib.request, "urlopen", side_effect=forbidden),
            patch.object(updater.shutil, "which", return_value="/usr/bin/curl"),
            patch.object(
                updater.subprocess,
                "run",
                return_value=CompletedProcess(args=["curl"], returncode=0, stdout=b"<feed/>", stderr=b""),
            ) as curl,
        ):
            result = updater.open_url("https://feed.example/atom", "application/atom+xml")

        self.assertEqual(result, b"<feed/>")
        self.assertIn("https://feed.example/atom", curl.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
