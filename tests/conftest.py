import pandas as pd
import pytest

from linkage.standardize import STANDARD_COLUMNS


def make_records(rows):
    """Build a standardized-records frame from a few hand-written dicts."""
    full = []
    for r in rows:
        base = {c: None for c in STANDARD_COLUMNS}
        base.update(r)
        base.setdefault("source_dataset", base["unique_id"].split("|")[0])
        base["record_id"] = base["unique_id"].split("|")[1]
        if base.get("dob"):
            base["birth_year"] = base["dob"][:4]
        if base.get("first_name"):
            base["first_initial"] = base["first_name"][0]
        full.append(base)
    return pd.DataFrame(full, columns=STANDARD_COLUMNS).astype(object)


@pytest.fixture
def records():
    return make_records(
        [
            # Ann Lee: exact duplicate across sources, plus a nickname-free typo record.
            {
                "unique_id": "a|1",
                "first_name": "ann",
                "first_name_canon": "ann",
                "last_name": "lee",
                "dob": "1980-03-05",
                "sex": "F",
                "dmeta_first": "AN",
                "dmeta_last": "L",
                "postal_code": "T2P1J9",
            },
            {
                "unique_id": "b|1",
                "first_name": "ann",
                "first_name_canon": "ann",
                "last_name": "lee",
                "dob": "1980-03-05",
                "sex": "F",
                "dmeta_first": "AN",
                "dmeta_last": "L",
                "postal_code": "T2P1J9",
            },
            # William Ng appears as Bill in source b: only the nickname rule links him.
            {
                "unique_id": "a|2",
                "first_name": "william",
                "first_name_canon": "william",
                "last_name": "ng",
                "dob": "1975-01-02",
                "sex": "M",
                "dmeta_first": "ALM",
                "dmeta_last": "NK",
            },
            {
                "unique_id": "b|2",
                "first_name": "bill",
                "first_name_canon": "william",
                "last_name": "ng",
                "dob": "1975-01-02",
                "sex": "M",
                "dmeta_first": "PL",
                "dmeta_last": "NK",
            },
            # Names swapped between fields.
            {
                "unique_id": "a|3",
                "first_name": "omar",
                "first_name_canon": "omar",
                "last_name": "haddad",
                "dob": "1990-07-07",
                "sex": "M",
            },
            {
                "unique_id": "b|3",
                "first_name": "haddad",
                "first_name_canon": "haddad",
                "last_name": "omar",
                "dob": "1990-07-07",
                "sex": "M",
            },
            # Missing date of birth: must not link to anyone through dob rules.
            {
                "unique_id": "a|4",
                "first_name": "ann",
                "first_name_canon": "ann",
                "last_name": "lee",
                "dob": None,
                "sex": "F",
            },
        ]
    )
