"""Write sample/candidates.csv: made-up candidates for trying out funnel.py.

The probabilities below are guesses chosen to look plausible. They are not taken from any real company.
"""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 19
CANDIDATES = 400
FIRST_DAY = date(2026, 3, 2)
AS_OF = date(2026, 11, 30)
OUTPUT = Path(__file__).parent / "sample" / "candidates.csv"

COLUMNS = ["candidate_id", "role", "team", "country", "source", "applied_on", "screen_on",
           "interview_on", "offer_on", "hired_on", "status", "closed_on"]
STAGES = ["applied", "screen", "interview", "offer", "hired"]

# role: (team, share of applicants)
ROLES = {
    "Account Executive": ("Sales", 18),
    "Business Development Representative": ("Sales", 20),
    "Enterprise Account Manager": ("Sales", 9),
    "Solutions Engineer": ("Solutions Engineering", 13),
    "Senior Solutions Architect": ("Solutions Engineering", 6),
    "Customer Success Manager": ("Customer Success", 13),
    "Technical Support Specialist": ("Customer Success", 8),
    "Field Marketing Manager": ("Marketing", 7),
    "Demand Generation Specialist": ("Marketing", 6),
}

COUNTRIES = {"Singapore": 38, "Australia": 24, "Japan": 16, "India": 22}

# Chance of moving on from each stage, and how long each step takes compared with STEP_DAYS.
SOURCES = {
    #                     share  applied  screen  interview  offer  pace
    "Referral":          (15,    0.60,    0.58,   0.45,      0.86,  0.9),
    "LinkedIn outreach": (25,    0.50,    0.52,   0.42,      0.78,  1.0),
    "Careers page":      (22,    0.40,    0.50,   0.40,      0.82,  1.0),
    "Agency":            (9,     0.58,    0.55,   0.42,      0.75,  0.7),
    "Job board":         (29,    0.29,    0.43,   0.35,      0.80,  1.1),
}

# Typical working days spent in a stage before the next decision.
STEP_DAYS = {"applied": 5, "screen": 7, "interview": 17, "offer": 5}

# Of the people who leave at a stage, the share who withdrew. The rest were rejected.
# Everyone who leaves at offer declined it.
WITHDREW = {"applied": 0.06, "screen": 0.20, "interview": 0.25}


def pick(rng, weights):
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def add_working_days(day, count):
    while count > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            count -= 1
    return day


def random_weekday(rng):
    while True:
        day = FIRST_DAY + timedelta(days=rng.randrange((AS_OF - FIRST_DAY).days + 1))
        if day.weekday() < 5:
            return day


def exit_status(rng, stage):
    if stage == "offer":
        return "declined"
    return "withdrew" if rng.random() < WITHDREW[stage] else "rejected"


def make_candidate(rng):
    role = pick(rng, {name: share for name, (_, share) in ROLES.items()})
    source = pick(rng, {name: row[0] for name, row in SOURCES.items()})
    _, *chances, pace = SOURCES[source]
    day = random_weekday(rng)
    candidate = {"role": role, "team": ROLES[role][0], "country": pick(rng, COUNTRIES),
                 "source": source, "applied_on": day, "status": "active"}

    for stage, next_stage, chance in zip(STAGES, STAGES[1:], chances):
        # Lognormal: most steps are near the typical time and a few drag on.
        wait = STEP_DAYS[stage] * pace * rng.lognormvariate(0, 0.5)
        day = add_working_days(day, max(1, round(wait)))
        if day > AS_OF:
            return candidate
        if rng.random() >= chance:
            candidate.update(status=exit_status(rng, stage), closed_on=day)
            return candidate
        candidate[f"{next_stage}_on"] = day

    candidate.update(status="hired", closed_on=day)
    return candidate


def main():
    rng = random.Random(SEED)
    candidates = [make_candidate(rng) for _ in range(CANDIDATES)]
    candidates.sort(key=lambda candidate: candidate["applied_on"])
    for number, candidate in enumerate(candidates, start=1):
        candidate["candidate_id"] = f"C{number:04d}"

    OUTPUT.parent.mkdir(exist_ok=True)
    with open(OUTPUT, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(candidates)
    print(f"Wrote {len(candidates)} candidates to {OUTPUT}")


if __name__ == "__main__":
    main()
