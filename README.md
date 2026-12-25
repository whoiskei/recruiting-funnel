# recruiting-funnel

Reads a CSV of candidates and shows where a hiring funnel slows down or loses people. It prints a summary in the terminal and can write a one-page HTML report to bring to a hiring manager meeting.

The sample data is made up. `make_sample_data.py` generates it from probabilities that are guesses, so the results say nothing about any real company or source.

## Run it

Needs Python 3.10 or later. There is nothing to install.

```
python3 funnel.py sample/candidates.csv
python3 funnel.py sample/candidates.csv --team Sales --country Singapore
python3 funnel.py sample/candidates.csv --html report.html
```

Part of the output:

```
Stage conversion (rate leaves out people still waiting)
move                 entered  moved on  left  waiting  rate
applied to screen        400       171   218       11   44%
screen to interview      171        79    82       10   49%
interview to offer        79        40    32        7   56%
offer to hired            40        31     7        2   82%
```

## How it counts

- **People still waiting are not drop-offs.** Seven people in the sample are at interview with no decision yet. Counting them as losses would show 51% moving on to offer instead of 56%, and the gap grows when many people have just applied.
- **Medians, not averages.** One hire that took five months would pull an average up and hide the usual experience. The 90th percentile shows the slow end.
- **Small groups are marked.** A source with fewer than five hires is flagged, because one more hire would change its rate a lot.
- **Bad data stops the run.** A skipped stage, dates out of order or a status that doesn't match the dates gives an error with the line number.

## What it can't tell you

- Time to hire only covers people who were hired. Searches that are still open don't show up in it.
- It measures from application to accepted offer. It doesn't know when a role was opened, so it can't give time to fill.
- A source's hire rate doesn't adjust for which roles it was used for. An agency used only for senior roles will look different for that reason alone.

## Your own data

Use the same columns as `sample/candidates.csv`. Dates are written as YYYY-MM-DD. Each stage date is the day the candidate entered that stage. For people you sourced, use the day they agreed to be considered as `applied_on`. `status` is `active`, `hired`, `rejected`, `withdrew` or `declined`.

Leave names and contact details out; the tool doesn't need them. `.gitignore` skips every CSV except the sample, so real candidate data isn't committed by accident.

## Tests

```
python3 -m unittest discover tests
```

Written with Claude Code.
