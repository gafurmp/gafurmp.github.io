import datetime as dt
import unittest

from scripts.update_running_events import (
    event_date,
    is_european_location,
    is_german_running_event,
    is_marathon_or_half,
    month_start,
    normalize_url,
    parse_icalendar,
    within_window,
)


class RunningEventsParserTests(unittest.TestCase):
    def test_unfolds_and_unescapes_event_properties(self):
        events = parse_icalendar(
            "BEGIN:VCALENDAR\r\n"
            "BEGIN:VEVENT\r\n"
            "DTSTART;VALUE=DATE:20270612\r\n"
            "SUMMARY:European Half Marathon\\,\r\n"
            "  Helsinki\r\n"
            "LOCATION:Helsinki\\, Finland\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["SUMMARY"], ["European Half Marathon, Helsinki"])
        self.assertEqual(events[0]["LOCATION"], ["Helsinki, Finland"])
        self.assertEqual(event_date(events[0]), dt.date(2027, 6, 12))

    def test_filters_european_marathons_and_german_running_events(self):
        self.assertTrue(is_european_location("Helsinki, Finland"))
        self.assertFalse(is_european_location("Boston, USA"))
        self.assertTrue(is_marathon_or_half("Copenhagen Half Marathon"))
        self.assertFalse(is_marathon_or_half("Copenhagen 10K"))
        self.assertTrue(
            is_german_running_event(
                {"CATEGORIES": ["Laufveranstaltung"], "SUMMARY": ["Tübinger Nikolauslauf"]}
            )
        )
        self.assertFalse(
            is_german_running_event(
                {"CATEGORIES": ["Stammtisch"], "SUMMARY": ["GRR Stammtisch"]}
            )
        )

    def test_normalizes_feed_urls_and_limits_event_dates(self):
        self.assertEqual(normalize_url("www.example.org/register"), "https://www.example.org/register")
        self.assertIsNone(normalize_url("javascript:alert(1)"))

        event = {"DTSTART": ["20270612T090000"]}
        self.assertEqual(event_date(event), dt.date(2027, 6, 12))
        self.assertEqual(
            within_window(event, dt.date(2027, 1, 1), dt.date(2027, 12, 31)),
            dt.date(2027, 6, 12),
        )
        self.assertEqual(month_start(dt.date(2026, 11, 30), 2), dt.date(2027, 1, 1))


if __name__ == "__main__":
    unittest.main()
