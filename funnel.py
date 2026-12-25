"""Read a CSV of candidates and work out how the hiring funnel is doing."""

import argparse
import csv
import math
import sys
from datetime import date
from statistics import median

STAGES = ["applied", "screen", "interview", "offer", "hired"]
MOVES = list(zip(STAGES, STAGES[1:]))
MIN_SAMPLE = 5

STAGE_COLUMNS = ["applied_on", "screen_on", "interview_on", "offer_on", "hired_on"]
DATE_COLUMNS = STAGE_COLUMNS + ["closed_on"]
COLUMNS = ["candidate_id", "role", "team", "country", "source"] + STAGE_COLUMNS + ["status", "closed_on"]
STATUSES = ["active", "hired", "rejected", "withdrew", "declined"]


# Loading and checking the CSV

def load_candidates(path):
    candidates = []
    seen_ids = set()
    # utf-8-sig because Excel puts an invisible marker at the start of its CSV files.
    with open(path, newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        check_header(reader.fieldnames or [])
        for row in reader:
            line = reader.line_num
            candidate = parse_row(row, line)
            if candidate["candidate_id"] in seen_ids:
                raise ValueError(f"line {line}: duplicate candidate_id '{candidate['candidate_id']}'")
            seen_ids.add(candidate["candidate_id"])
            check_stage_dates(candidate, line)
            check_status(candidate, line)
            candidates.append(candidate)
    return candidates


def check_header(header):
    missing = [column for column in COLUMNS if column not in header]
    if missing:
        raise ValueError(f"line 1: missing column {', '.join(missing)}")


def parse_row(row, line):
    candidate = {column: (row[column] or "").strip() for column in COLUMNS}
    for column in DATE_COLUMNS:
        candidate[column] = parse_date(candidate[column], column, line)
    return candidate


def parse_date(text, column, line):
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"line {line}: {column} '{text}' is not a YYYY-MM-DD date") from None


def check_stage_dates(candidate, line):
    if candidate["applied_on"] is None:
        raise ValueError(f"line {line}: applied_on is missing")
    for earlier, later in zip(STAGE_COLUMNS, STAGE_COLUMNS[1:]):
        if candidate[later] is None:
            continue
        if candidate[earlier] is None:
            raise ValueError(f"line {line}: skipped stage, {later} is filled in but {earlier} is blank")
        if candidate[later] < candidate[earlier]:
            raise ValueError(f"line {line}: dates out of order, {later} is before {earlier}")


def check_status(candidate, line):
    status = candidate["status"]
    closed_on = candidate["closed_on"]
    if status not in STATUSES:
        raise ValueError(f"line {line}: unknown status '{status}'")

    if status == "hired":
        if candidate["hired_on"] is None:
            raise ValueError(f"line {line}: status is hired but hired_on is blank")
        if closed_on != candidate["hired_on"]:
            raise ValueError(f"line {line}: status is hired but closed_on is not the same as hired_on")
        return

    if candidate["hired_on"] is not None:
        raise ValueError(f"line {line}: status is {status} but hired_on is filled in")
    if status == "active":
        if closed_on is not None:
            raise ValueError(f"line {line}: status is active but closed_on is filled in")
        return

    if closed_on is None:
        raise ValueError(f"line {line}: status is {status} but closed_on is blank")
    if closed_on < candidate[furthest_stage(candidate) + "_on"]:
        raise ValueError(f"line {line}: dates out of order, closed_on is before the last stage date")
    if status == "declined" and candidate["offer_on"] is None:
        raise ValueError(f"line {line}: status is declined but offer_on is blank")


# Small questions about one candidate or a group

def reached(candidate, stage):
    return candidate[stage + "_on"] is not None


def furthest_stage(candidate):
    return [stage for stage in STAGES if reached(candidate, stage)][-1]


def is_active(candidate):
    return candidate["status"] == "active"


def days_between(candidate, start, end):
    return (candidate[end + "_on"] - candidate[start + "_on"]).days


def days_to_hire(candidates):
    return [days_between(c, "applied", "hired") for c in candidates if reached(c, "hired")]


def filter_candidates(candidates, team=None, country=None):
    return [
        c for c in candidates
        if (team is None or c["team"] == team) and (country is None or c["country"] == country)
    ]


# The metrics

def stage_conversion(candidates):
    results = []
    for start, end in MOVES:
        entered = [c for c in candidates if reached(c, start)]
        moved_on = [c for c in entered if reached(c, end)]
        not_moved = [c for c in entered if not reached(c, end)]
        waiting = [c for c in not_moved if is_active(c)]
        left = [c for c in not_moved if not is_active(c)]
        # People still waiting have no outcome yet. Counting them as losses would
        # make a stage look worse just because many people joined it recently.
        decided = len(moved_on) + len(left)
        results.append({
            "from": start,
            "to": end,
            "entered": len(entered),
            "moved_on": len(moved_on),
            "left": len(left),
            "waiting": len(waiting),
            "rate": len(moved_on) / decided if decided else None,
        })
    return results


def time_to_hire(candidates):
    days = sorted(days_to_hire(candidates))
    if not days:
        return {"hires": 0, "median_days": None, "p90_days": None}
    # Nearest rank: with 10 hires, the p90 is the 9th fastest, a real hire rather than an average.
    rank = math.ceil(len(days) * 90 / 100)
    return {"hires": len(days), "median_days": median(days), "p90_days": days[rank - 1]}


def time_in_stage(candidates):
    results = []
    for start, end in MOVES:
        days = [days_between(c, start, end) for c in candidates if reached(c, end)]
        results.append({
            "stage": start,
            "count": len(days),
            "median_days": median(days) if days else None,
        })
    return results


def source_summary(candidates):
    results = []
    for source in {c["source"] for c in candidates}:
        group = [c for c in candidates if c["source"] == source]
        days = days_to_hire(group)
        waiting = sum(is_active(c) for c in group)
        closed = len(group) - waiting
        results.append({
            "source": source,
            "applied": len(group),
            "interviewed": sum(reached(c, "interview") for c in group),
            "hired": len(days),
            "waiting": waiting,
            "hire_rate": len(days) / closed if closed else None,
            "median_days": median(days) if days else None,
            "small_sample": len(days) < MIN_SAMPLE,
        })
    return sorted(results, key=lambda row: (-row["hired"], row["source"]))


def exit_reasons(candidates):
    rows = {stage: {"stage": stage, "rejected": 0, "withdrew": 0, "declined": 0} for stage in STAGES[:-1]}
    for candidate in candidates:
        if candidate["status"] not in ("active", "hired"):
            rows[furthest_stage(candidate)][candidate["status"]] += 1
    return list(rows.values())


def summarise(candidates):
    return {
        "total": len(candidates),
        "active": sum(is_active(c) for c in candidates),
        "conversion": stage_conversion(candidates),
        "time_to_hire": time_to_hire(candidates),
        "time_in_stage": time_in_stage(candidates),
        "sources": source_summary(candidates),
        "exits": exit_reasons(candidates),
    }


# Printing

def percent(rate):
    return "-" if rate is None else f"{rate:.0%}"


def number(value):
    return "-" if value is None else f"{value:g}"


def print_table(title, headers, rows):
    print(f"\n{title}")
    table = [headers] + [[str(cell) for cell in row] for row in rows]
    widths = [max(len(cell) for cell in column) for column in zip(*table)]
    for row in table:
        first = row[0].ljust(widths[0])
        others = [cell.rjust(width) for cell, width in zip(row[1:], widths[1:])]
        print("  ".join([first] + others))


def print_summary(summary, title):
    hire = summary["time_to_hire"]
    print(title)
    print(f"{summary['total']} candidates, {summary['active']} still active, {hire['hires']} hired")
    print(f"Days to hire: median {number(hire['median_days'])}, 90th percentile {number(hire['p90_days'])}")

    print_table(
        "Stage conversion (rate leaves out people still waiting)",
        ["move", "entered", "moved on", "left", "waiting", "rate"],
        [[f"{r['from']} to {r['to']}", r["entered"], r["moved_on"], r["left"], r["waiting"], percent(r["rate"])]
         for r in summary["conversion"]],
    )
    print_table(
        "Days in stage (completed moves only)",
        ["stage", "moves", "median days"],
        [[r["stage"], r["count"], number(r["median_days"])] for r in summary["time_in_stage"]],
    )
    print_table(
        f"Sources (* = fewer than {MIN_SAMPLE} hires, too few to compare)",
        ["source", "applied", "interviewed", "hired", "waiting", "hire rate", "median days"],
        [[r["source"] + (" *" if r["small_sample"] else ""), r["applied"], r["interviewed"], r["hired"],
          r["waiting"], percent(r["hire_rate"]), number(r["median_days"])] for r in summary["sources"]],
    )
    print_table(
        "Exits by furthest stage reached",
        ["stage", "rejected", "withdrew", "declined"],
        [[r["stage"], r["rejected"], r["withdrew"], r["declined"]] for r in summary["exits"]],
    )


def main(args=None):
    parser = argparse.ArgumentParser(description="Summarise a recruiting funnel from a candidate CSV.")
    parser.add_argument("csv_path")
    parser.add_argument("--team", help="only this team, for example Sales")
    parser.add_argument("--country", help="only this country, for example Singapore")
    parser.add_argument("--html", metavar="FILE", help="also write an HTML report to this file")
    options = parser.parse_args(args)

    try:
        candidates = load_candidates(options.csv_path)
    except FileNotFoundError:
        print(f"Error: file not found: {options.csv_path}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Error: can't read {options.csv_path}: {error.strerror}", file=sys.stderr)
        return 1
    except UnicodeDecodeError:
        print("Error: the file isn't UTF-8. In Excel, save it as 'CSV UTF-8'.", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    candidates = filter_candidates(candidates, options.team, options.country)
    if not candidates:
        print("Error: no matching candidates", file=sys.stderr)
        return 1

    filters = [value for value in (options.team, options.country) if value]
    title = "Recruiting funnel" + (": " + ", ".join(filters) if filters else "")
    summary = summarise(candidates)
    print_summary(summary, title)
    if options.html:
        import report
        try:
            report.write_report(summary, options.html, title)
        except OSError as error:
            print(f"Error: can't write {options.html}: {error.strerror}", file=sys.stderr)
            return 1
        print(f"\nReport written to {options.html}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
