import copy
import tempfile
import unittest
from pathlib import Path

from report import DASH, count, number, percent, render_report, write_report

SUMMARY = {
    "total": 160,
    "active": 27,
    "conversion": [
        {"from": "applied", "to": "screen", "entered": 160, "moved_on": 88, "left": 60, "waiting": 12, "rate": 88 / 148},
        {"from": "screen", "to": "interview", "entered": 88, "moved_on": 47, "left": 34, "waiting": 7, "rate": 47 / 81},
        {"from": "interview", "to": "offer", "entered": 47, "moved_on": 22, "left": 19, "waiting": 6, "rate": 22 / 41},
        {"from": "offer", "to": "hired", "entered": 22, "moved_on": 17, "left": 3, "waiting": 2, "rate": 17 / 20},
    ],
    "time_to_hire": {"hires": 17, "median_days": 36, "p90_days": 58},
    "time_in_stage": [
        {"stage": "applied", "count": 88, "median_days": 6},
        {"stage": "screen", "count": 47, "median_days": 9.5},
        {"stage": "interview", "count": 22, "median_days": 16},
        {"stage": "offer", "count": 17, "median_days": 1},
    ],
    "sources": [
        {"source": "Referral", "applied": 28, "interviewed": 14, "hired": 7, "waiting": 4,
         "hire_rate": 7 / 24, "median_days": 31, "small_sample": False},
        {"source": "LinkedIn outreach", "applied": 46, "interviewed": 16, "hired": 5, "waiting": 9,
         "hire_rate": 5 / 37, "median_days": 36, "small_sample": False},
        {"source": "Agency", "applied": 18, "interviewed": 6, "hired": 2, "waiting": 3,
         "hire_rate": 2 / 15, "median_days": 29.5, "small_sample": True},
        {"source": "Careers page", "applied": 40, "interviewed": 8, "hired": 2, "waiting": 7,
         "hire_rate": 2 / 33, "median_days": 44, "small_sample": True},
        {"source": "Job board", "applied": 28, "interviewed": 3, "hired": 1, "waiting": 4,
         "hire_rate": 1 / 24, "median_days": 52, "small_sample": True},
    ],
    "exits": [
        {"stage": "applied", "rejected": 55, "withdrew": 5, "declined": 0},
        {"stage": "screen", "rejected": 27, "withdrew": 7, "declined": 0},
        {"stage": "interview", "rejected": 14, "withdrew": 5, "declined": 0},
        {"stage": "offer", "rejected": 0, "withdrew": 1, "declined": 2},
    ],
}

EMPTY = {
    "total": 0,
    "active": 0,
    "conversion": [],
    "time_to_hire": {"hires": 0, "median_days": None, "p90_days": None},
    "time_in_stage": [],
    "sources": [],
    "exits": [],
}


class FormatTests(unittest.TestCase):
    def test_none_is_a_dash(self):
        self.assertEqual([number(None), percent(None), count(None, "day")], [DASH] * 3)

    def test_numbers_drop_a_trailing_zero(self):
        self.assertEqual([number(12), number(12.0), number(12.5)], ["12", "12", "12.5"])

    def test_singular_and_plural(self):
        self.assertEqual([count(n, "day") for n in (0, 1, 2)], ["0 days", "1 day", "2 days"])


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.summary = copy.deepcopy(SUMMARY)

    def test_key_numbers_appear(self):
        page = render_report(self.summary, "Hiring review")
        self.assertIn("160 candidates, 27 still active", page)
        self.assertIn("took 36 days from application", page)
        self.assertIn("took 58 days or less", page)
        self.assertIn("Based on 17 hires", page)
        for rate in ("59%", "58%", "54%", "85%"):
            self.assertIn(f"<td>{rate}</td>", page)
        self.assertIn("<td>1 day</td>", page)

    def test_last_funnel_row_is_hires(self):
        page = render_report(self.summary, "Hiring review")
        self.assertIn('<th scope="row">Hired</th><td>17</td>', page)

    def test_sections_are_in_order(self):
        page = render_report(self.summary, "Hiring review")
        places = [page.index(f"<h2>{name}</h2>") for name in ("Funnel", "Time to hire", "Sources", "Exits by stage")]
        self.assertEqual(places, sorted(places))

    def test_small_samples_are_marked_in_words(self):
        page = render_report(self.summary, "Hiring review")
        self.assertIn("Agency (few hires)", page)
        self.assertNotIn("Referral (few hires)", page)

    def test_hostile_text_is_escaped(self):
        self.summary["sources"][0]["source"] = '<script>alert("x")</script>'
        page = render_report(self.summary, "Sales & <b>more</b>")
        self.assertNotIn("<script", page)
        self.assertIn("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;", page)
        self.assertNotIn("<b>", page)
        self.assertIn("<h1>Sales &amp; &lt;b&gt;more&lt;/b&gt;</h1>", page)

    def test_none_values_show_as_dashes(self):
        self.summary["conversion"][3]["rate"] = None
        self.summary["time_in_stage"][3]["median_days"] = None
        self.summary["sources"][4].update(hire_rate=None, median_days=None)
        page = render_report(self.summary, "Hiring review")
        self.assertNotIn("None", page)
        self.assertEqual(page.count(f"<td>{DASH}</td>"), 4)

    def test_empty_summary_still_makes_a_page(self):
        page = render_report(EMPTY, "Hiring review")
        self.assertIn("0 candidates, 0 still active", page)
        self.assertIn("No hires yet", page)
        self.assertNotIn("None", page)

    def test_no_applicants_does_not_divide_by_zero(self):
        for move in self.summary["conversion"]:
            move.update(entered=0, moved_on=0, left=0, waiting=0, rate=None)
        self.assertIn("width: 0.0%", render_report(self.summary, "Hiring review"))

    def test_write_report_saves_the_page(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "report.html"
            write_report(self.summary, path, "Hiring review")
            self.assertEqual(path.read_text(encoding="utf-8"), render_report(self.summary, "Hiring review"))

    def test_nine_in_ten_needs_at_least_ten_hires(self):
        self.summary["time_to_hire"]["hires"] = 10
        self.assertIn("Nine in ten", render_report(self.summary, "Hiring review"))
        self.summary["time_to_hire"]["hires"] = 9
        self.assertNotIn("Nine in ten", render_report(self.summary, "Hiring review"))


if __name__ == "__main__":
    unittest.main()
