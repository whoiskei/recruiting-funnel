import contextlib
import io
import os
import tempfile
import unittest
from datetime import date, timedelta

import funnel

HEADER = "candidate_id,role,team,country,source,applied_on,screen_on,interview_on,offer_on,hired_on,status,closed_on"
GOOD_1 = "C1,Account Executive,Sales,Singapore,Referral,2025-01-01,2025-01-05,,,,active,"
GOOD_2 = "C2,Account Executive,Sales,Japan,Agency,2025-01-01,,,,,rejected,2025-01-03"


def person(status, *days, team="Sales", country="Singapore", source="Referral"):
    """A candidate who entered each stage in turn on the given day numbers.

    person("active", 0, 4) applied on day 0, was screened on day 4, and is still waiting.
    """
    dates = [date(2025, 1, 1) + timedelta(days=day) for day in days]
    candidate = dict(zip(funnel.STAGE_COLUMNS, dates + [None] * 5))
    candidate.update(status=status, team=team, country=country, source=source)
    candidate["closed_on"] = None if status == "active" else dates[-1]
    return candidate


def hired_after(days, **details):
    return person("hired", 0, 0, 0, 0, days, **details)


class StageConversion(unittest.TestCase):
    def test_waiting_candidates_are_not_counted_as_drop_offs(self):
        # 1 moved on, 1 left, 2 still waiting: 1 of the 2 decided moved on, so 50%, not 25%.
        candidates = [person("rejected", 0, 1), person("rejected", 0), person("active", 0), person("active", 0)]
        self.assertEqual(funnel.stage_conversion(candidates)[0], {
            "from": "applied", "to": "screen", "entered": 4, "moved_on": 1, "left": 1, "waiting": 2, "rate": 0.5,
        })

    def test_active_candidate_counts_as_moved_on_from_stages_already_passed(self):
        applied, screen, interview, offer = funnel.stage_conversion([person("active", 0, 1, 2)])
        self.assertEqual((applied["rate"], screen["rate"]), (1.0, 1.0))
        self.assertEqual((interview["waiting"], interview["rate"]), (1, None))
        self.assertEqual((offer["entered"], offer["rate"]), (0, None))

    def test_rate_is_none_when_nobody_is_decided(self):
        first_move = funnel.stage_conversion([person("active", 0), person("active", 0)])[0]
        self.assertEqual(first_move["waiting"], 2)
        self.assertIsNone(first_move["rate"])

    def test_rate_is_zero_when_everyone_decided_has_left(self):
        self.assertEqual(funnel.stage_conversion([person("withdrew", 0)])[0]["rate"], 0)


class Timing(unittest.TestCase):
    def test_median_is_the_middle_hire_and_unhired_people_are_ignored(self):
        candidates = [hired_after(10), hired_after(90), hired_after(20), person("active", 0, 50)]
        result = funnel.time_to_hire(candidates)
        self.assertEqual((result["hires"], result["median_days"]), (3, 20))

    def test_median_of_an_even_number_of_hires_is_halfway_between_the_middle_two(self):
        self.assertEqual(funnel.time_to_hire([hired_after(10), hired_after(21)])["median_days"], 15.5)

    def test_p90_of_ten_hires_is_the_ninth_fastest(self):
        candidates = [hired_after(days) for days in (100, 90, 80, 70, 60, 50, 40, 30, 20, 10)]
        self.assertEqual(funnel.time_to_hire(candidates)["p90_days"], 90)

    def test_p90_of_three_hires_is_the_slowest(self):
        candidates = [hired_after(10), hired_after(20), hired_after(30)]
        self.assertEqual(funnel.time_to_hire(candidates)["p90_days"], 30)

    def test_time_to_hire_is_none_without_hires(self):
        self.assertEqual(funnel.time_to_hire([person("active", 0)]),
                         {"hires": 0, "median_days": None, "p90_days": None})

    def test_time_in_stage_uses_completed_moves_only(self):
        candidates = [person("active", 0, 2), person("active", 0, 6, 9), person("active", 0)]
        self.assertEqual(funnel.time_in_stage(candidates), [
            {"stage": "applied", "count": 2, "median_days": 4},
            {"stage": "screen", "count": 1, "median_days": 3},
            {"stage": "interview", "count": 0, "median_days": None},
            {"stage": "offer", "count": 0, "median_days": None},
        ])


class Sources(unittest.TestCase):
    def test_hire_rate_leaves_out_people_still_waiting(self):
        candidates = [hired_after(30), person("rejected", 0, 1, 2), person("active", 0)]
        self.assertEqual(funnel.source_summary(candidates), [{
            "source": "Referral", "applied": 3, "interviewed": 2, "hired": 1, "waiting": 1,
            "hire_rate": 0.5, "median_days": 30, "small_sample": True,
        }])

    def test_hire_rate_is_none_when_nobody_has_closed(self):
        self.assertIsNone(funnel.source_summary([person("active", 0)])[0]["hire_rate"])

    def test_four_hires_is_a_small_sample_and_five_is_not(self):
        four = funnel.source_summary([hired_after(10)] * 4)[0]
        five = funnel.source_summary([hired_after(10)] * 5)[0]
        self.assertEqual((four["small_sample"], five["small_sample"]), (True, False))

    def test_sources_are_sorted_by_most_hires_then_name(self):
        candidates = [
            person("rejected", 0, source="Referral"),
            person("rejected", 0, source="Agency"),
            hired_after(10, source="Job board"),
        ]
        names = [row["source"] for row in funnel.source_summary(candidates)]
        self.assertEqual(names, ["Job board", "Agency", "Referral"])


class ExitsFiltersAndSummary(unittest.TestCase):
    def test_exits_are_counted_at_the_furthest_stage_reached(self):
        candidates = [
            person("rejected", 0), person("rejected", 0), person("withdrew", 0, 1),
            person("rejected", 0, 1, 2), person("declined", 0, 1, 2, 3),
            person("active", 0, 1), hired_after(5),
        ]
        self.assertEqual(funnel.exit_reasons(candidates), [
            {"stage": "applied", "rejected": 2, "withdrew": 0, "declined": 0},
            {"stage": "screen", "rejected": 0, "withdrew": 1, "declined": 0},
            {"stage": "interview", "rejected": 1, "withdrew": 0, "declined": 0},
            {"stage": "offer", "rejected": 0, "withdrew": 0, "declined": 1},
        ])

    def test_filters_by_team_country_or_both(self):
        a = person("active", 0, team="Sales", country="Singapore")
        b = person("active", 0, team="Sales", country="Japan")
        c = person("active", 0, team="Marketing", country="Japan")
        everyone = [a, b, c]
        self.assertEqual(funnel.filter_candidates(everyone), [a, b, c])
        self.assertEqual(funnel.filter_candidates(everyone, team="Sales"), [a, b])
        self.assertEqual(funnel.filter_candidates(everyone, country="Japan"), [b, c])
        self.assertEqual(funnel.filter_candidates(everyone, team="Sales", country="Japan"), [b])

    def test_summary_counts_total_and_active(self):
        summary = funnel.summarise([person("active", 0), person("rejected", 0), hired_after(5)])
        self.assertEqual((summary["total"], summary["active"]), (3, 1))
        self.assertEqual(set(summary), {
            "total", "active", "conversion", "time_to_hire", "time_in_stage", "sources", "exits",
        })


class CsvTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "candidates.csv")

    def write(self, *lines):
        with open(self.path, "w", encoding="utf-8") as file:
            file.write("\n".join(lines) + "\n")


class LoadingCsv(CsvTestCase):
    def assert_line_4_error(self, dates_and_status, expected):
        """Put one bad row after two good ones, so it sits on line 4 of the file."""
        self.write(HEADER, GOOD_1, GOOD_2, "C3,Recruiter,Sales,Japan,Agency," + dates_and_status)
        with self.assertRaises(ValueError) as caught:
            funnel.load_candidates(self.path)
        self.assertEqual(str(caught.exception), "line 4: " + expected)

    def test_good_file_loads_dates_and_blanks(self):
        self.write(HEADER, GOOD_1, GOOD_2)
        first, second = funnel.load_candidates(self.path)
        self.assertEqual(first["screen_on"], date(2025, 1, 5))
        self.assertIsNone(first["closed_on"])
        self.assertEqual((second["candidate_id"], second["status"]), ("C2", "rejected"))

    def test_missing_column(self):
        self.write(HEADER.replace(",source", ""), GOOD_1)
        with self.assertRaisesRegex(ValueError, "^line 1: missing column source$"):
            funnel.load_candidates(self.path)

    def test_bad_date(self):
        self.assert_line_4_error("2025-02-30,,,,,active,", "applied_on '2025-02-30' is not a YYYY-MM-DD date")

    def test_unknown_status(self):
        self.assert_line_4_error("2025-01-01,,,,,paused,", "unknown status 'paused'")

    def test_duplicate_candidate_id(self):
        self.write(HEADER, GOOD_1, GOOD_2, GOOD_1)
        with self.assertRaisesRegex(ValueError, "^line 4: duplicate candidate_id 'C1'$"):
            funnel.load_candidates(self.path)

    def test_missing_applied_on(self):
        self.assert_line_4_error(",,,,,active,", "applied_on is missing")

    def test_stage_dates_out_of_order(self):
        self.assert_line_4_error("2025-01-05,2025-01-04,,,,active,",
                                 "dates out of order, screen_on is before applied_on")

    def test_closed_before_last_stage(self):
        self.assert_line_4_error("2025-01-01,2025-01-09,,,,rejected,2025-01-08",
                                 "dates out of order, closed_on is before the last stage date")

    def test_skipped_stage(self):
        self.assert_line_4_error("2025-01-01,,2025-01-09,,,active,",
                                 "skipped stage, interview_on is filled in but screen_on is blank")

    def test_status_that_does_not_match_the_dates(self):
        all_stages = "2025-01-01,2025-01-02,2025-01-03,2025-01-04,2025-01-05,"
        cases = [
            ("2025-01-01,,,,,hired,2025-01-05", "status is hired but hired_on is blank"),
            (all_stages + "hired,2025-01-06", "status is hired but closed_on is not the same as hired_on"),
            (all_stages + "active,", "status is active but hired_on is filled in"),
            ("2025-01-01,,,,,active,2025-01-05", "status is active but closed_on is filled in"),
            ("2025-01-01,,,,,rejected,", "status is rejected but closed_on is blank"),
            ("2025-01-01,,,,,declined,2025-01-05", "status is declined but offer_on is blank"),
        ]
        for row, expected in cases:
            with self.subTest(expected):
                self.assert_line_4_error(row, expected)

    def test_line_number_still_matches_the_file_after_a_blank_line(self):
        self.write(HEADER, GOOD_1, "", GOOD_1)
        with self.assertRaisesRegex(ValueError, "^line 4: duplicate"):
            funnel.load_candidates(self.path)


class CommandLine(CsvTestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = funnel.main([self.path, *args])
        return code, out.getvalue(), err.getvalue()

    def test_good_file_prints_tables_and_exits_0(self):
        self.write(HEADER, GOOD_1, GOOD_2)
        code, out, err = self.run_cli()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("2 candidates, 1 still active, 0 hired", out)

    def test_bad_file_prints_one_line_and_exits_1(self):
        self.write(HEADER, GOOD_1.replace("active", "paused"))
        self.assertEqual(self.run_cli(), (1, "", "Error: line 2: unknown status 'paused'\n"))

    def test_missing_file_exits_1(self):
        self.assertEqual(self.run_cli(), (1, "", f"Error: file not found: {self.path}\n"))

    def test_no_matching_candidates_exits_1(self):
        self.write(HEADER, GOOD_1)
        self.assertEqual(self.run_cli("--team", "Marketing"), (1, "", "Error: no matching candidates\n"))

    def test_file_that_is_not_utf8_says_how_to_fix_it(self):
        with open(self.path, "wb") as file:
            file.write((HEADER + "\n" + GOOD_1.replace("Referral", "Café") + "\n").encode("latin-1"))
        code, out, err = self.run_cli()
        self.assertEqual((code, out), (1, ""))
        self.assertIn("CSV UTF-8", err)

    def test_folder_instead_of_a_file_exits_1(self):
        os.mkdir(self.path)
        code, out, err = self.run_cli()
        self.assertEqual((code, out, err.count("\n")), (1, "", 1))

    def test_report_to_a_missing_folder_exits_1(self):
        self.write(HEADER, GOOD_1)
        code, _, err = self.run_cli("--html", os.path.join(self.path + "-missing", "report.html"))
        self.assertEqual((code, err.count("\n")), (1, 1))
        self.assertIn("can't write", err)


if __name__ == "__main__":
    unittest.main()
