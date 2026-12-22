"""Seeded synthetic cross-sector datasets with known errors and ground truth.

Three fake custodians (health, social services, housing) hold records about
people drawn from one shared synthetic population. Each custodian uses its own
column names, date format, postal code style and sex coding, the way real
administrative systems do, so the config-driven standardization step has real
work to do.

Errors are injected at documented rates and every injected error is recorded
as a flag in the ground-truth file. That lets the evaluation step report
quality by subgroup (for example "records with a surname change") instead of
a single headline number.

Everything is driven by one integer seed. The same seed and sizes always give
byte-identical CSV files.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cache
from pathlib import Path

import pandas as pd
from faker import Faker

from linkage import refdata

# Letters Canada Post uses in the local delivery unit (no D, F, I, O, Q, U).
LDU_LETTERS = "ABCEGHJKLMNPRSTVWXYZ"


@dataclass(frozen=True)
class SourceSpec:
    """How one synthetic custodian records people."""

    name: str
    prefix: str
    coverage: float  # share of the population with at least one record here
    rows: int
    columns: dict[str, str]  # linkage field -> this source's column name
    dob_format: str
    postal_style: str  # "spaced", "compact_lower" or "compact"
    sex_codes: dict[str, str]
    p_missing_postal: float
    p_use_preferred: float  # chance a record uses the preferred name, if the person has one
    p_use_former_surname: float
    p_old_address: float
    p_notes: float = 0.0


@dataclass(frozen=True)
class ErrorRates:
    """Per-record error rates, applied independently in every source."""

    first_name_typo: float = 0.04
    last_name_typo: float = 0.04
    nickname: float = 0.12  # only applies when the first name has a nickname
    dob_digit_transposition: float = 0.03
    dob_day_month_swap: float = 0.02
    missing_dob: float = 0.01
    swapped_names: float = 0.02
    missing_sex: float = 0.01
    sex_miscoded: float = 0.005
    hyphen_part_only: float = 0.35  # only applies to hyphenated surnames


@dataclass(frozen=True)
class PopulationRates:
    """Life-history traits of the synthetic population."""

    preferred_name: float = 0.06
    surname_change: float = 0.08
    hyphenated_surname: float = 0.04
    moved: float = 0.25
    move_within_community: float = 0.5
    canonical_first_name: float = 0.5  # share drawn from the nickname table


@dataclass
class SynthConfig:
    seed: int = 42
    population: int = 30_000
    sources: list[SourceSpec] = field(default_factory=list)
    errors: ErrorRates = field(default_factory=ErrorRates)
    traits: PopulationRates = field(default_factory=PopulationRates)


def default_sources(scale: float = 1.0) -> list[SourceSpec]:
    """The three custodians described in the project brief, scaled by ``scale``."""
    return [
        SourceSpec(
            name="health_visits",
            prefix="HV",
            coverage=0.75,
            rows=int(50_000 * scale),
            columns={
                "first_name": "given_name",
                "last_name": "surname",
                "dob": "birth_date",
                "sex": "gender",
                "postal_code": "postal_code",
                "community": "community",
            },
            dob_format="%Y-%m-%d",
            postal_style="spaced",
            sex_codes={"M": "M", "F": "F"},
            p_missing_postal=0.05,
            p_use_preferred=0.2,
            p_use_former_surname=0.3,
            p_old_address=0.3,
        ),
        SourceSpec(
            name="social_services",
            prefix="SS",
            coverage=0.5,
            rows=int(20_000 * scale),
            columns={
                "first_name": "first_name",
                "last_name": "last_name",
                "dob": "dob",
                "sex": "sex",
                "postal_code": "postal",
                "community": "city",
                "notes": "notes",
            },
            dob_format="%d/%m/%Y",
            postal_style="compact_lower",
            sex_codes={"M": "Male", "F": "Female"},
            p_missing_postal=0.15,
            p_use_preferred=0.5,
            p_use_former_surname=0.4,
            p_old_address=0.35,
            p_notes=0.7,
        ),
        SourceSpec(
            name="housing_supports",
            prefix="HS",
            coverage=0.3,
            rows=int(10_000 * scale),
            columns={
                "first_name": "fname",
                "last_name": "lname",
                "dob": "date_of_birth",
                "sex": "sex_code",
                "postal_code": "postcode",
                "community": "municipality",
            },
            dob_format="%Y%m%d",
            postal_style="compact",
            sex_codes={"M": "1", "F": "2"},
            p_missing_postal=0.08,
            p_use_preferred=0.4,
            p_use_former_surname=0.3,
            p_old_address=0.3,
        ),
    ]


# --------------------------------------------------------------------------
# Population
# --------------------------------------------------------------------------


@dataclass
class Person:
    person_id: str
    sex: str
    first_name: str
    preferred_name: str | None
    last_name: str
    former_surname: str | None
    change_year: int | None
    dob: date
    community: str
    postal_code: str
    prev_community: str | None
    prev_postal_code: str | None
    move_year: int | None


def _postal(rng: random.Random, fsa: str) -> str:
    return f"{fsa}{rng.randint(0, 9)}{rng.choice(LDU_LETTERS)}{rng.randint(0, 9)}"


def _place(rng: random.Random) -> tuple[str, str]:
    places = refdata.places()
    place = rng.choices(places, weights=[p.weight for p in places], k=1)[0]
    return place.community, _postal(rng, rng.choice(place.fsas))


def build_population(cfg: SynthConfig, rng: random.Random, fake: Faker) -> list[Person]:
    nick_rows = refdata.nickname_rows()
    canon_by_sex = {s: sorted({c for c, _, sx in nick_rows if sx == s}) for s in ("M", "F")}
    preferred = refdata.preferred_names()
    t = cfg.traits
    people: list[Person] = []
    for i in range(cfg.population):
        sex = rng.choice("MF")
        if rng.random() < t.canonical_first_name:
            first = rng.choice(canon_by_sex[sex]).title()
        else:
            first = fake.first_name_male() if sex == "M" else fake.first_name_female()
        last = fake.last_name()
        if rng.random() < t.hyphenated_surname:
            other = fake.last_name()
            if other != last:
                last = f"{last}-{other}"
        dob = date(1935, 1, 1) + timedelta(days=rng.randint(0, 365 * 72))
        former = change_year = None
        # Surname changes are only given to adults, which keeps the stories plausible.
        if dob.year < 2000 and rng.random() < t.surname_change:
            former = fake.last_name()
            if former == last:
                former = None
            else:
                change_year = rng.randint(max(dob.year + 18, 1990), 2025)
        community, postal = _place(rng)
        prev_comm = prev_postal = move_year = None
        if rng.random() < t.moved:
            if rng.random() < t.move_within_community:
                # Most moves are across town: new postal code, same community.
                place = next(p for p in refdata.places() if p.community == community)
                prev_comm, prev_postal = community, _postal(rng, rng.choice(place.fsas))
            else:
                prev_comm, prev_postal = _place(rng)
            if prev_postal == postal:
                prev_comm = prev_postal = None
            else:
                move_year = rng.randint(2015, 2025)
        pref = rng.choice(preferred) if rng.random() < t.preferred_name else None
        people.append(
            Person(
                person_id=f"P{i + 1:06d}",
                sex=sex,
                first_name=first,
                preferred_name=pref,
                last_name=last,
                former_surname=former,
                change_year=change_year,
                dob=dob,
                community=community,
                postal_code=postal,
                prev_community=prev_comm,
                prev_postal_code=prev_postal,
                move_year=move_year,
            )
        )
    return people


# --------------------------------------------------------------------------
# Error injection
# --------------------------------------------------------------------------

_KEYBOARD_NEIGHBOURS = {
    "a": "qwsz",
    "b": "vghn",
    "c": "xdfv",
    "d": "serfcx",
    "e": "wsdr",
    "f": "drtgvc",
    "g": "ftyhbv",
    "h": "gyujnb",
    "i": "ujko",
    "j": "huikmn",
    "k": "jiolm",
    "l": "kop",
    "m": "njk",
    "n": "bhjm",
    "o": "iklp",
    "p": "ol",
    "q": "wa",
    "r": "edft",
    "s": "awedxz",
    "t": "rfgy",
    "u": "yhji",
    "v": "cfgb",
    "w": "qase",
    "x": "zsdc",
    "y": "tghu",
    "z": "asx",
}


def typo(name: str, rng: random.Random) -> str:
    """One realistic keying error: substitution, deletion, insertion or transposition."""
    if len(name) < 3:
        return name
    i = rng.randint(1, len(name) - 2)  # keep the first letter, as most keying errors do
    kind = rng.choice(("substitute", "delete", "insert", "transpose"))
    ch = name[i].lower()
    if kind == "substitute" and ch in _KEYBOARD_NEIGHBOURS:
        return name[:i] + rng.choice(_KEYBOARD_NEIGHBOURS[ch]) + name[i + 1 :]
    if kind == "delete":
        return name[:i] + name[i + 1 :]
    if kind == "insert":
        return name[:i] + name[i] + name[i:]  # doubled letter
    if name[i] != name[i + 1]:
        return name[:i] + name[i + 1] + name[i] + name[i + 2 :]
    return name[:i] + name[i + 1 :]


def transpose_dob_digits(dob: date, rng: random.Random) -> date:
    """Swap two adjacent digits in the day, month or year, keeping a valid date."""
    s = dob.strftime("%Y%m%d")
    # Positions where a swap stays inside one component: year tail, month, day.
    for _ in range(20):
        i = rng.choice((2, 4, 6))
        swapped = s[:i] + s[i + 1] + s[i] + s[i + 2 :]
        if swapped == s:
            continue
        try:
            new = date(int(swapped[:4]), int(swapped[4:6]), int(swapped[6:]))
        except ValueError:
            continue
        if new.year >= 1900 and new <= date(2025, 12, 31):
            return new
    return dob


@cache
def _nicknames_for(canonical: str, sex: str) -> tuple[str, ...]:
    return tuple(n for c, n, s in refdata.nickname_rows() if c == canonical and s == sex)


def _sample_alias_word(rng: random.Random) -> str:
    return rng.choice(("her", "him", "them"))


# --------------------------------------------------------------------------
# Notes
# --------------------------------------------------------------------------

_DISTRACTORS = (
    "Prefers Cree interpreter.",
    "Prefers French language services.",
    "Missed appointment on {date}.",
    "Lives with sister {other}.",
    "Referred by outreach worker {other}.",
    "Has two children in care of grandmother.",
    "Follow up in {month}.",
    "Requested bus tickets for medical travel.",
    "Phone number disconnected, use email.",
)


def _note(
    rng: random.Random,
    fake: Faker,
    person: Person,
    used_preferred: bool,
    used_former: bool,
    used_old_address: bool,
) -> tuple[str, str | None, str | None, str | None]:
    """Write a case note and return the facts it states.

    The facts (alias first name, alias surname, previous community) are written
    to ground truth so free-text extraction can be scored on its own.
    """
    sentences: list[str] = []
    alias_first = alias_last = prev_comm = None
    first_used = person.preferred_name if used_preferred else person.first_name
    if person.preferred_name and rng.random() < 0.8:
        if used_preferred:
            alias_first = person.first_name
            sentences.append(
                rng.choice(
                    (
                        "Legal first name is {x}.",
                        "ID shows first name {x}.",
                        "Name on health card: {x} {last}.",
                    )
                ).format(x=person.first_name, last=person.last_name)
            )
        else:
            alias_first = person.preferred_name
            sentences.append(
                rng.choice(
                    (
                        "Goes by {x}.",
                        "Prefers to be called {x}.",
                        "Client says friends call {pr} {x}.",
                        "Known as {x} in the community.",
                    )
                ).format(x=person.preferred_name, pr=_sample_alias_word(rng))
            )
    if person.former_surname and rng.random() < 0.8:
        if used_former:
            alias_last = person.last_name
            sentences.append(
                rng.choice(
                    (
                        "Now uses married name {x}.",
                        "Surname changed to {x} in {y}.",
                        "Has used the surname {x} since {y}.",
                    )
                ).format(x=person.last_name, y=person.change_year)
            )
        else:
            alias_last = person.former_surname
            sentences.append(
                rng.choice(
                    (
                        "Formerly {f} {x}.",
                        "Nee {x}.",
                        "Previously known as {f} {x}.",
                        "Maiden name {x}.",
                    )
                ).format(f=first_used, x=person.former_surname)
            )
    moved_town = person.prev_community and person.prev_community != person.community
    if moved_town and not used_old_address and rng.random() < 0.6:
        prev_comm = person.prev_community
        sentences.append(
            rng.choice(
                (
                    "Moved from {c} in {y}.",
                    "Previously lived in {c}.",
                    "Relocated from {c} after job loss.",
                )
            ).format(c=person.prev_community, y=person.move_year)
        )
    for _ in range(rng.randint(0, 2)):
        sentences.append(
            rng.choice(_DISTRACTORS).format(
                date=fake.date_between(date(2023, 1, 1), date(2025, 12, 31)).isoformat(),
                other=fake.first_name(),
                month=rng.choice(("January", "March", "June", "September")),
            )
        )
    rng.shuffle(sentences)
    return " ".join(sentences), alias_first, alias_last, prev_comm


# --------------------------------------------------------------------------
# Records
# --------------------------------------------------------------------------


def _format_postal(code: str, style: str) -> str:
    if style == "spaced":
        return f"{code[:3]} {code[3:]}"
    if style == "compact_lower":
        return code.lower()
    return code


def _community_variant(community: str, rng: random.Random) -> str:
    """Occasionally write the community the way a clerk might."""
    place = next(p for p in refdata.places() if p.community == community)
    r = rng.random()
    if place.aliases and r < 0.1:
        return rng.choice(place.aliases)
    if r < 0.15:
        return community.upper()
    return community


def _make_record(
    spec: SourceSpec,
    person: Person,
    rec_no: int,
    cfg: SynthConfig,
    rng: random.Random,
    fake: Faker,
) -> tuple[dict, dict]:
    e = cfg.errors
    flags: list[str] = []

    used_preferred = bool(person.preferred_name) and rng.random() < spec.p_use_preferred
    first = person.preferred_name if used_preferred else person.first_name
    if used_preferred:
        flags.append("preferred_name")
    else:
        nicks = _nicknames_for(first.lower(), person.sex)
        if nicks and rng.random() < e.nickname:
            first = rng.choice(nicks).title()
            flags.append("nickname")

    used_former = bool(person.former_surname) and rng.random() < spec.p_use_former_surname
    last = person.former_surname if used_former else person.last_name
    if used_former:
        flags.append("surname_change")
    elif "-" in last and rng.random() < e.hyphen_part_only:
        last = rng.choice(last.split("-"))
        flags.append("hyphen_part_only")

    if rng.random() < e.first_name_typo:
        first = typo(first, rng)
        flags.append("first_name_typo")
    if rng.random() < e.last_name_typo:
        last = typo(last, rng)
        flags.append("last_name_typo")
    if rng.random() < e.swapped_names:
        first, last = last, first
        flags.append("swapped_names")

    dob: date | None = person.dob
    r = rng.random()
    if r < e.missing_dob:
        dob = None
        flags.append("missing_dob")
    elif r < e.missing_dob + e.dob_digit_transposition:
        new = transpose_dob_digits(person.dob, rng)
        if new != person.dob:
            dob = new
            flags.append("dob_transposition")
    elif r < e.missing_dob + e.dob_digit_transposition + e.dob_day_month_swap:
        d = person.dob
        if d.day <= 12 and d.day != d.month:
            dob = date(d.year, d.day, d.month)
            flags.append("dob_day_month_swap")

    used_old = bool(person.prev_community) and rng.random() < spec.p_old_address
    community = person.prev_community if used_old else person.community
    postal = person.prev_postal_code if used_old else person.postal_code
    if used_old:
        flags.append("old_address")
    postal_out = _format_postal(postal, spec.postal_style)
    if rng.random() < spec.p_missing_postal:
        postal_out = ""
        flags.append("missing_postal")

    sex_out = spec.sex_codes[person.sex]
    r = rng.random()
    if r < e.missing_sex:
        sex_out = ""
        flags.append("missing_sex")
    elif r < e.missing_sex + e.sex_miscoded:
        sex_out = spec.sex_codes["F" if person.sex == "M" else "M"]
        flags.append("sex_miscoded")

    record_id = f"{spec.prefix}{rec_no:07d}"
    c = spec.columns
    row = {
        "record_id": record_id,
        c["first_name"]: first,
        c["last_name"]: last,
        c["dob"]: dob.strftime(spec.dob_format) if dob else "",
        c["sex"]: sex_out,
        c["postal_code"]: postal_out,
        c["community"]: _community_variant(community, rng),
    }
    alias_first = alias_last = prev_comm = None
    if "notes" in c:
        text = ""
        if rng.random() < spec.p_notes:
            text, alias_first, alias_last, prev_comm = _note(
                rng, fake, person, used_preferred, used_former, used_old
            )
        row[c["notes"]] = text
    row.update(_content_fields(spec.name, rng, fake))
    truth = {
        "source": spec.name,
        "record_id": record_id,
        "person_id": person.person_id,
        "error_flags": ";".join(flags),
        "notes_alias_first": alias_first or "",
        "notes_alias_last": alias_last or "",
        "notes_prev_community": prev_comm or "",
    }
    return row, truth


def _content_fields(source: str, rng: random.Random, fake: Faker) -> dict:
    """Non-identifying service data. Kept apart from identifiers during linkage."""
    when = fake.date_between(date(2022, 1, 1), date(2025, 12, 31)).isoformat()
    if source == "health_visits":
        return {
            "visit_date": when,
            "zone": rng.choice(("Calgary", "Edmonton", "Central", "North", "South")),
            "visit_type": rng.choice(("emergency", "primary_care", "specialist", "mental_health")),
        }
    if source == "social_services":
        return {
            "case_open_date": when,
            "program": rng.choice(
                ("income_support", "disability_support", "employment_training", "child_care")
            ),
        }
    return {
        "start_date": when,
        "support_type": rng.choice(
            ("rent_supplement", "emergency_shelter", "supportive_housing", "transitional")
        ),
    }


def generate(cfg: SynthConfig) -> tuple[dict[str, pd.DataFrame], pd.DataFrame, pd.DataFrame]:
    """Return (source tables, ground truth, population)."""
    rng = random.Random(cfg.seed)
    Faker.seed(cfg.seed)
    fake = Faker("en_CA")
    people = build_population(cfg, rng, fake)

    tables: dict[str, pd.DataFrame] = {}
    truth_rows: list[dict] = []
    for spec in cfg.sources:
        n_cover = min(int(len(people) * spec.coverage), spec.rows)
        covered = rng.sample(people, n_cover)
        # Everyone covered appears once; the remaining rows are repeat contacts,
        # which become within-source duplicates for entity resolution to find.
        draws = covered + [rng.choice(covered) for _ in range(spec.rows - n_cover)]
        rng.shuffle(draws)
        rows = []
        for i, person in enumerate(draws, start=1):
            row, truth = _make_record(spec, person, i, cfg, rng, fake)
            rows.append(row)
            truth_rows.append(truth)
        tables[spec.name] = pd.DataFrame(rows)

    population = pd.DataFrame([vars(p) for p in people])
    return tables, pd.DataFrame(truth_rows), population


def write(
    out_dir: str | Path,
    seed: int = 42,
    population: int = 30_000,
    scale: float = 1.0,
) -> dict[str, Path]:
    """Generate the datasets and write them as CSV. Returns the written paths."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cfg = SynthConfig(seed=seed, population=population, sources=default_sources(scale))
    tables, truth, _ = generate(cfg)
    paths: dict[str, Path] = {}
    for name, df in tables.items():
        p = out / f"{name}.csv"
        df.to_csv(p, index=False)
        paths[name] = p
    # Ground truth lives in its own file. In a real project this file would not
    # exist; here it is what makes honest quality measurement possible.
    p = out / "ground_truth.csv"
    truth.to_csv(p, index=False)
    paths["ground_truth"] = p
    return paths
