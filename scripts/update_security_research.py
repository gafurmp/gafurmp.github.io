#!/usr/bin/env python3
"""Refresh a static security and cryptography research digest."""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import email.utils
import html
import json
import re
import shutil
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "security-research.json"
USER_AGENT = "GafurmpSecurityResearch/1.0 (+https://github.com/gafurmp/gafurmp.github.io)"
CIRCL_URL = "https://vulnerability.circl.lu/api/vulnerability/last/cvelistv5/150"
CISA_KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
ARXIV_URL = "https://export.arxiv.org/api/query"
HN_API_URL = "https://hacker-news.firebaseio.com/v0"
ARXIV_DAILY_LIMIT = 25
KEV_LOOKBACK_DAYS = 45
HN_STORY_LIMIT = 50
ARTICLE_LIMIT = 8
DESCRIPTION_LIMIT = 520
RSS_FEEDS = {
    "The Hacker News": "https://feeds.feedburner.com/TheHackersNews",
    "BleepingComputer": "https://www.bleepingcomputer.com/feed/",
    "Schneier on Security": "https://www.schneier.com/feed/atom/",
}
SECURITY_TERMS = (
    "security",
    "cyber",
    "vulnerab",
    "cve-",
    "exploit",
    "breach",
    "ransomware",
    "malware",
    "phishing",
    "cryptograph",
    "cryptanal",
    "encryption",
    "post-quantum",
    "postquantum",
    "quantum-safe",
    "zero-day",
    "zero day",
    "zero-knowledge",
    "tls ",
    "protocol",
    "authentication",
    "certificate",
    "password",
    "key management",
    "supply chain",
    "privacy",
    "surveillance",
    "outage",
)
CRYPTOGRAPHY_TERMS = (
    "cryptograph",
    "cryptanal",
    "post-quantum",
    "postquantum",
    "quantum-safe",
    "lattice",
    "zero-knowledge",
    "key exchange",
    "digital signature",
    "cryptographic",
    "encryption scheme",
    "homomorphic encrypt",
    "secure multiparty",
    "secure multi-party",
    "tls",
    "protocol",
)


class PlainTextExtractor(HTMLParser):
    """Extract readable text from feed descriptions without keeping markup."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self.hidden_depth += 1
        elif tag in {"p", "br", "div", "li"}:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self.hidden_depth:
            self.hidden_depth -= 1
        elif tag in {"p", "div", "li"}:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self.hidden_depth:
            self.parts.append(data)


def clean_text(value: str, limit: int = DESCRIPTION_LIMIT) -> str:
    parser = PlainTextExtractor()
    parser.feed(value)
    parser.close()
    text = " ".join(parser.parts)
    text = re.sub(r"\s+", " ", html.unescape(text)).strip()
    if len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    return text


def normalize_url(value: str) -> str | None:
    value = html.unescape(value.strip())
    if value.startswith("//"):
        value = f"https:{value}"
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return value


def open_url(url: str, accept: str = "*/*") -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": accept},
    )

    def fetch_with_curl() -> bytes:
        curl = shutil.which("curl")
        if not curl:
            raise urllib.error.URLError("curl is required to retrieve a feed that returned HTTP 403.")
        try:
            result = subprocess.run(
                [
                    curl,
                    "--fail",
                    "--location",
                    "--silent",
                    "--show-error",
                    "--max-time",
                    "30",
                    "--user-agent",
                    USER_AGENT,
                    "--header",
                    f"Accept: {accept}",
                    url,
                ],
                check=True,
                capture_output=True,
                timeout=35,
            )
        except subprocess.CalledProcessError as curl_error:
            detail = curl_error.stderr.decode("utf-8", errors="replace").strip()
            raise urllib.error.URLError(detail or "curl could not retrieve a feed.") from curl_error
        return result.stdout

    try:
        response_context = urllib.request.urlopen(request, timeout=30)
    except urllib.error.HTTPError as error:
        if error.code != 403:
            raise
        return fetch_with_curl()
    except urllib.error.URLError as error:
        if not isinstance(error.reason, ssl.SSLCertVerificationError):
            raise
        try:
            import certifi
        except ImportError:
            raise error
        try:
            response_context = urllib.request.urlopen(
                request,
                context=ssl.create_default_context(cafile=certifi.where()),
                timeout=30,
            )
        except urllib.error.HTTPError as certifi_error:
            if certifi_error.code != 403:
                raise
            return fetch_with_curl()
    with response_context as response:
        return response.read()


def get_json(url: str) -> Any:
    return json.loads(open_url(url, "application/json").decode("utf-8-sig"))


def xml_local_name(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def child_text(element: ET.Element, *names: str) -> str:
    wanted = {name.casefold() for name in names}
    for child in element.iter():
        if child is element or xml_local_name(child).casefold() not in wanted:
            continue
        value = "".join(child.itertext()).strip()
        if value:
            return value
    return ""


def parse_date(value: str) -> dt.datetime | None:
    value = value.strip()
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = email.utils.parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def iso_timestamp(value: dt.datetime | None) -> str:
    if value is None:
        value = dt.datetime.now(dt.timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.astimezone(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def iter_cvss_scores(value: Any):
    if isinstance(value, dict):
        score = value.get("baseScore")
        severity = value.get("baseSeverity")
        if isinstance(score, (int, float)):
            yield float(score), str(severity or "").upper()
        else:
            for child in value.values():
                yield from iter_cvss_scores(child)
    elif isinstance(value, list):
        for child in value:
            yield from iter_cvss_scores(child)


def get_cve_records() -> list[dict[str, Any]]:
    payload = get_json(CIRCL_URL)
    if not isinstance(payload, list):
        raise ValueError("CIRCL Vulnerability-Lookup returned an unexpected CVE response.")

    results: list[dict[str, Any]] = []
    for record in payload:
        if not isinstance(record, dict):
            continue
        metadata = record.get("cveMetadata") or {}
        cve_id = metadata.get("cveId")
        if not isinstance(cve_id, str) or not re.fullmatch(r"CVE-\d{4}-\d+", cve_id):
            continue
        containers = record.get("containers") or {}
        cna = containers.get("cna") or {}
        adp = containers.get("adp") or []
        if isinstance(adp, dict):
            adp_metrics = adp.get("metrics")
        else:
            adp_metrics = adp[0].get("metrics") if adp and isinstance(adp[0], dict) else None
        scores = list(iter_cvss_scores([cna.get("metrics"), adp_metrics]))
        if not scores:
            continue
        score, severity = max(scores, key=lambda value: value[0])
        if score < 7.0:
            continue

        title = clean_text(str(cna.get("title") or cve_id), 220)
        references = cna.get("references") or []
        read_url = next(
            (
                url
                for item in references
                if isinstance(item, dict)
                and "vendor-advisory" in item.get("tags", [])
                and (url := normalize_url(str(item.get("url", ""))))
            ),
            f"https://nvd.nist.gov/vuln/detail/{cve_id}",
        )
        updated = parse_date(str(metadata.get("dateUpdated", "")))
        results.append(
            {
                "id": cve_id,
                "title": title,
                "summary": (
                    f"CIRCL rates this vulnerability {severity or 'HIGH'} "
                    f"(CVSS {score:.1f}). Review the advisory for affected versions and remediation."
                ),
                "date": iso_timestamp(updated),
                "severity": severity or ("CRITICAL" if score >= 9.0 else "HIGH"),
                "score": score,
                "url": read_url,
                "source": "CIRCL Vulnerability-Lookup",
            }
        )

    results.sort(key=lambda item: (item["score"], item["date"]), reverse=True)
    return results[:60]


def get_kev_records(today: dt.date) -> list[dict[str, Any]]:
    payload = get_json(CISA_KEV_URL)
    vulnerabilities = payload.get("vulnerabilities") if isinstance(payload, dict) else None
    if not isinstance(vulnerabilities, list):
        raise ValueError("CISA KEV feed returned an unexpected response.")

    cutoff = today - dt.timedelta(days=KEV_LOOKBACK_DAYS)
    results: list[dict[str, Any]] = []
    for record in vulnerabilities:
        if not isinstance(record, dict):
            continue
        try:
            added = dt.date.fromisoformat(str(record.get("dateAdded", "")))
        except ValueError:
            continue
        if added < cutoff:
            continue
        cve_id = str(record.get("cveID", ""))
        if not re.fullmatch(r"CVE-\d{4}-\d+", cve_id):
            continue
        due_date = str(record.get("dueDate", ""))
        vendor_url = next(
            (
                url
                for url in re.findall(r"https?://[^\s;]+", str(record.get("notes", "")))
                if "cisa.gov/" not in url and "nvd.nist.gov/" not in url
            ),
            "",
        )
        results.append(
            {
                "id": cve_id,
                "title": clean_text(str(record.get("vulnerabilityName") or cve_id), 220),
                "summary": (
                    f"CISA added this vulnerability to the Known Exploited Vulnerabilities catalog "
                    f"on {added.isoformat()}. Review vendor guidance"
                    f"{f' and apply mitigations by {due_date}' if due_date else ''}."
                ),
                "date": added.isoformat(),
                "due_date": due_date,
                "url": (
                    "https://www.cisa.gov/known-exploited-vulnerabilities-catalog?"
                    f"search_api_fulltext={cve_id}"
                ),
                "vendor_url": normalize_url(vendor_url) if vendor_url else "",
                "source": "CISA KEV",
            }
        )
    results.sort(key=lambda item: (item["date"], item["id"]), reverse=True)
    return results[:60]


def get_arxiv_records() -> list[dict[str, Any]]:
    query = urllib.parse.urlencode(
        {
            "search_query": "cat:cs.CR",
            "start": 0,
            "max_results": 100,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }
    )
    feed = ET.fromstring(open_url(f"{ARXIV_URL}?{query}", "application/atom+xml, application/xml").decode("utf-8"))
    records: list[dict[str, Any]] = []
    for entry in (node for node in feed.iter() if xml_local_name(node) == "entry"):
        title = clean_text(child_text(entry, "title"), 220)
        summary = clean_text(child_text(entry, "summary"))
        combined = f"{title} {summary}".casefold()
        if not any(term in combined for term in CRYPTOGRAPHY_TERMS):
            continue

        paper_url = ""
        for link in entry:
            if xml_local_name(link) == "link" and link.attrib.get("rel", "alternate") == "alternate":
                paper_url = link.attrib.get("href", "")
                break
        identifier = child_text(entry, "id")
        paper_url = normalize_url(paper_url or identifier)
        published = parse_date(child_text(entry, "published", "updated"))
        if not title or not paper_url:
            continue
        records.append(
            {
                "id": paper_url.rsplit("/", 1)[-1],
                "title": title,
                "summary": summary,
                "date": iso_timestamp(published),
                "url": paper_url,
                "source": "arXiv · cs.CR",
            }
        )
    return records[:ARXIV_DAILY_LIMIT]


def get_rss_records(source: str, url: str) -> list[dict[str, Any]]:
    root = ET.fromstring(open_url(url, "application/rss+xml, application/atom+xml, application/xml").decode("utf-8"))
    records: list[dict[str, Any]] = []
    entries = [node for node in root.iter() if xml_local_name(node) in {"item", "entry"}]

    for entry in entries:
        title = clean_text(child_text(entry, "title"), 220)
        description = child_text(entry, "description", "summary", "content")
        link = ""
        for node in entry:
            if xml_local_name(node) == "link":
                link = node.attrib.get("href") or "".join(node.itertext()).strip()
                if link:
                    break
        published = parse_date(child_text(entry, "pubDate", "published", "updated", "date"))
        if not title:
            continue
        if source == "Schneier on Security":
            if not any(term in title.casefold() for term in SECURITY_TERMS):
                continue
        article_url = normalize_url(link)
        if not article_url:
            continue
        records.append(
            {
                "id": article_url,
                "title": title,
                "summary": clean_text(description),
                "date": iso_timestamp(published),
                "url": article_url,
                "source": source,
            }
        )

    records.sort(key=lambda item: item["date"], reverse=True)
    return records[:ARTICLE_LIMIT]


def get_hacker_news_records() -> list[dict[str, Any]]:
    story_ids = get_json(f"{HN_API_URL}/topstories.json")
    if not isinstance(story_ids, list):
        raise ValueError("Hacker News returned an unexpected top-stories response.")
    records: list[dict[str, Any]] = []
    request_ids = story_ids[:HN_STORY_LIMIT]

    def load_story(story_id: int) -> dict[str, Any] | None:
        item = get_json(f"{HN_API_URL}/item/{story_id}.json")
        return item if isinstance(item, dict) else None

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        stories = list(executor.map(load_story, request_ids))

    for item in stories:
        if not item or item.get("type") != "story" or item.get("dead") or item.get("deleted"):
            continue
        title = clean_text(str(item.get("title", "")), 220)
        if not any(term in title.casefold() for term in SECURITY_TERMS):
            continue
        story_id = item.get("id")
        url = normalize_url(str(item.get("url", "")))
        if not url and isinstance(story_id, int):
            url = f"https://news.ycombinator.com/item?id={story_id}"
        if not url:
            continue
        published = dt.datetime.fromtimestamp(int(item.get("time", 0)), dt.timezone.utc)
        records.append(
            {
                "id": str(story_id),
                "title": title,
                "summary": "",
                "date": iso_timestamp(published),
                "url": url,
                "discussion_url": f"https://news.ycombinator.com/item?id={story_id}",
                "score": int(item.get("score", 0)),
                "source": "Hacker News",
            }
        )
    records.sort(key=lambda item: (item["score"], item["date"]), reverse=True)
    return records[:15]


def load_existing() -> dict[str, Any]:
    try:
        payload = json.loads(OUTPUT.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(payload, dict):
        raise ValueError(f"{OUTPUT} contains invalid data; refusing to overwrite it.")
    return payload


def refresh(now: dt.datetime | None = None) -> dict[str, Any]:
    now = now or dt.datetime.now(dt.timezone.utc)
    today = now.date()
    existing = load_existing()
    previous_items = existing.get("items", {}) if isinstance(existing.get("items"), dict) else {}
    status = existing.get("source_status", {}) if isinstance(existing.get("source_status"), dict) else {}
    items = dict(previous_items)
    failures: list[str] = []

    fetchers: dict[str, tuple[str, Callable[[], list[dict[str, Any]]]]] = {
        "circl": ("high_severity_cves", get_cve_records),
        "cisa_kev": ("kev_additions", lambda: get_kev_records(today)),
        "hacker_news": ("hacker_news", get_hacker_news_records),
        **{
            f"rss_{index}": (
                f"rss_{index}",
                lambda name=name, feed_url=feed_url: get_rss_records(name, feed_url),
            )
            for index, (name, feed_url) in enumerate(RSS_FEEDS.items())
        },
    }

    for source_id, (item_key, fetcher) in fetchers.items():
        try:
            fetched_items = fetcher()
            items[item_key] = fetched_items
            status[source_id] = {"fetched_at": iso_timestamp(now), "ok": True}
        except (
            OSError,
            ValueError,
            TypeError,
            ET.ParseError,
            urllib.error.URLError,
            subprocess.SubprocessError,
        ) as error:
            failures.append(f"{source_id}: {error}")
            status[source_id] = {
                "fetched_at": status.get(source_id, {}).get("fetched_at"),
                "ok": False,
                "error": str(error),
            }
            print(f"Unable to refresh {source_id}; retaining previous data: {error}", file=sys.stderr)

    arxiv_status = status.get("arxiv", {})
    arxiv_last_checked = parse_date(str(arxiv_status.get("fetched_at") or ""))
    if not arxiv_last_checked or arxiv_last_checked.date() < today:
        try:
            items["cryptography_papers"] = get_arxiv_records()
            status["arxiv"] = {"fetched_at": iso_timestamp(now), "ok": True}
        except (
            OSError,
            ValueError,
            TypeError,
            ET.ParseError,
            urllib.error.URLError,
            subprocess.SubprocessError,
        ) as error:
            failures.append(f"arxiv: {error}")
            status["arxiv"] = {
                "fetched_at": arxiv_status.get("fetched_at"),
                "ok": False,
                "error": str(error),
            }
            print(f"Unable to refresh arxiv; retaining previous data: {error}", file=sys.stderr)

    if not items:
        raise RuntimeError("No source could be refreshed and no previous security research data exists.")

    source_names = {
        "circl": "CIRCL Vulnerability-Lookup",
        "cisa_kev": "CISA KEV",
        "arxiv": "arXiv cs.CR",
        "hacker_news": "Hacker News API",
        **{f"rss_{index}": name for index, name in enumerate(RSS_FEEDS)},
    }
    payload = {
        "generated_at": iso_timestamp(now),
        "source_status": status,
        "sources": [
            {"id": source_id, "name": name, "url": source_url}
            for source_id, name, source_url in (
                ("circl", source_names["circl"], "https://vulnerability.circl.lu/"),
                ("cisa_kev", source_names["cisa_kev"], "https://www.cisa.gov/known-exploited-vulnerabilities-catalog"),
                ("arxiv", source_names["arxiv"], "https://arxiv.org/list/cs.CR/recent"),
                ("hacker_news", source_names["hacker_news"], "https://news.ycombinator.com/"),
                *(
                    (f"rss_{index}", name, feed_url)
                    for index, (name, feed_url) in enumerate(RSS_FEEDS.items())
                ),
            )
        ],
        "items": items,
    }
    if failures and not any(
        status.get(source_id, {}).get("ok")
        for source_id in fetchers
    ) and not status.get("arxiv", {}).get("ok"):
        raise RuntimeError("All sources failed; existing security research data was not updated.")
    return payload


def write_payload(payload: dict[str, Any]) -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = OUTPUT.with_suffix(".json.tmp")
    temporary_output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_output.replace(OUTPUT)


def main() -> int:
    try:
        payload = refresh()
        write_payload(payload)
    except (OSError, RuntimeError, ValueError, urllib.error.URLError) as error:
        print(f"Unable to refresh security research; existing JSON was not changed: {error}", file=sys.stderr)
        return 1

    counts = {key: len(value) for key, value in payload["items"].items()}
    print(f"Updated {OUTPUT.relative_to(ROOT)}: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
