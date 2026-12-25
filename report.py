"""Turn the summary from funnel.py into a one-page HTML hiring review."""

from html import escape

DASH = "\u2013"

STYLE = """
:root { --ink: #22262a; --quiet: #5c646b; --rule: #d5d9dc; --accent: #1d5b79; }
body {
  margin: 0 auto; padding: 48px 32px 64px; max-width: 720px;
  background: #fcfcfb; color: var(--ink);
  font: 15px/1.5 -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}
h1 { margin: 0; font-size: 25px; line-height: 1.25; font-weight: 600; }
h2 { margin: 38px 0 6px; font-size: 17px; font-weight: 600; }
p { margin: 0 0 10px; max-width: 62ch; }
.counts, .note { color: var(--quiet); }
.note { margin-top: 10px; font-size: 13.5px; }
table { width: 100%; border-collapse: collapse; }
th, td { padding: 6px 0 6px 16px; border-bottom: 1px solid var(--rule); text-align: right; vertical-align: baseline; }
td { font-variant-numeric: tabular-nums; }
th { font-weight: 400; }
thead th { color: var(--quiet); font-size: 13px; line-height: 1.3; vertical-align: bottom; }
th:first-child { padding-left: 0; text-align: left; }
td.track { width: 45%; vertical-align: middle; }
.bar { height: 14px; background: var(--accent); }
@media (max-width: 520px) {
  body { padding: 24px 16px 40px; font-size: 14px; }
  h1 { font-size: 21px; }
  table { font-size: 13px; line-height: 1.35; }
  th, td { padding-left: 7px; }
  thead th { font-size: 12px; }
  td.track { width: 30%; }
}
@media print {
  @page { margin: 14mm; }
  body { padding: 0; max-width: none; background: #fff; font-size: 10pt; line-height: 1.35; }
  h2 { margin-top: 18px; break-after: avoid; }
  p { max-width: none; }
  th, td { padding-top: 3px; padding-bottom: 3px; }
  tr { break-inside: avoid; }
  /* Browsers drop background colours when printing, which would erase the bars. */
  .bar { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}
"""


def number(value):
    """12 -> 12, 12.0 -> 12, 12.5 -> 12.5, None -> dash."""
    return DASH if value is None else f"{value:g}"


def percent(rate):
    return DASH if rate is None else f"{rate:.0%}"


def count(value, singular, plural=None):
    if value is None:
        return DASH
    word = singular if value == 1 else plural or singular + "s"
    return f"{number(value)} {word}"


def table(headings, rows):
    """Plain table: the first column is the row label, the rest are numbers."""
    head = "".join(f'<th scope="col">{escape(text)}</th>' for text in headings)
    body = []
    for label, *cells in rows:
        numbers = "".join(f"<td>{escape(cell)}</td>" for cell in cells)
        body.append(f'<tr><th scope="row">{escape(label)}</th>{numbers}</tr>')
    return f"<table>\n<thead><tr>{head}</tr></thead>\n<tbody>\n" + "\n".join(body) + "\n</tbody>\n</table>"


def funnel_row(stage, reached, widest, rate, waiting):
    width = 100 * reached / widest if widest else 0
    return (
        f'<tr><th scope="row">{escape(stage.capitalize())}</th><td>{number(reached)}</td>'
        f'<td class="track"><div class="bar" style="width: {width:.1f}%"></div></td>'
        f"<td>{rate}</td><td>{waiting}</td></tr>"
    )


def funnel_section(moves):
    if not moves:
        return "<h2>Funnel</h2>\n<p>No candidates to show.</p>"
    widest = moves[0]["entered"]
    rows = [
        funnel_row(move["from"], move["entered"], widest, percent(move["rate"]), number(move["waiting"]))
        for move in moves
    ]
    # Hired is the end of the funnel: nobody waits there and there is no next stage.
    rows.append(funnel_row(moves[-1]["to"], moves[-1]["moved_on"], widest, "", ""))
    return (
        "<h2>Funnel</h2>\n<table>\n"
        '<thead><tr><th scope="col">Stage</th><th scope="col">Reached</th><td></td>'
        '<th scope="col">Went on to next stage</th><th scope="col">Still waiting</th></tr></thead>\n'
        "<tbody>\n" + "\n".join(rows) + "\n</tbody>\n</table>\n"
        '<p class="note">People still waiting are left out of the rates. A rate compares those who went on '
        "with those who left, so nobody counts as lost before a decision.</p>"
    )


def time_section(time_to_hire, stages):
    if time_to_hire["hires"]:
        text = f"The median hire took {count(time_to_hire['median_days'], 'day')} from application to accepted offer. "
        # "Nine in ten" means little with fewer than ten hires.
        if time_to_hire["hires"] >= 10:
            text += f"Nine in ten took {count(time_to_hire['p90_days'], 'day')} or less. "
        text += f"Based on {count(time_to_hire['hires'], 'hire')}."
    else:
        text = "No hires yet, so there is no time to hire to report."
    parts = ["<h2>Time to hire</h2>", f"<p>{escape(text)}</p>"]
    if stages:
        rows = [
            (row["stage"].capitalize(), number(row["count"]), count(row["median_days"], "day"))
            for row in stages
        ]
        parts.append(table(["Time in each stage", "People who went on", "Median time"], rows))
    return "\n".join(parts)


def source_section(sources):
    if not sources:
        return "<h2>Sources</h2>\n<p>No sources to show.</p>"
    rows = []
    for row in sources:
        label = row["source"] + (" (few hires)" if row["small_sample"] else "")
        rows.append((
            label, number(row["applied"]), number(row["interviewed"]), number(row["hired"]),
            number(row["waiting"]), percent(row["hire_rate"]), number(row["median_days"]),
        ))
    headings = ["Source", "Applied", "Interview", "Hired", "Still waiting", "Hire rate", "Median days"]
    section = "<h2>Sources</h2>\n" + table(headings, rows)
    note = (
        "Hire rate is hires out of candidates with a final result. "
        "Median days run from application to accepted offer."
    )
    if any(row["small_sample"] for row in sources):
        note += " Sources marked few hires are too small a sample to compare."
    return section + f'\n<p class="note">{note}</p>'


def exit_section(exits):
    if not exits:
        return "<h2>Exits by stage</h2>\n<p>No exits to show.</p>"
    rows = [
        (row["stage"].capitalize(), number(row["rejected"]), number(row["withdrew"]), number(row["declined"]))
        for row in exits
    ]
    headings = ["Furthest stage reached", "Rejected", "Withdrew", "Declined offer"]
    return "<h2>Exits by stage</h2>\n" + table(headings, rows)


def render_report(summary, title):
    counts = f"{count(summary['total'], 'candidate')}, {number(summary['active'])} still active"
    sections = [
        funnel_section(summary["conversion"]),
        time_section(summary["time_to_hire"], summary["time_in_stage"]),
        source_section(summary["sources"]),
        exit_section(summary["exits"]),
    ]
    body = "\n".join(sections)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>{STYLE}</style>
</head>
<body>
<h1>{escape(title)}</h1>
<p class="counts">{counts}</p>
{body}
</body>
</html>
"""


def write_report(summary, path, title):
    with open(path, "w", encoding="utf-8") as file:
        file.write(render_report(summary, title))
