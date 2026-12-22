import random
from datetime import date

import jellyfish

from linkage import synth


def _small_cfg(seed=7):
    return synth.SynthConfig(seed=seed, population=400, sources=synth.default_sources(scale=0.02))


def test_generate_is_reproducible():
    a_tables, a_truth, _ = synth.generate(_small_cfg())
    b_tables, b_truth, _ = synth.generate(_small_cfg())
    assert a_truth.equals(b_truth)
    for name in a_tables:
        assert a_tables[name].equals(b_tables[name])


def test_different_seed_gives_different_data():
    _, a_truth, _ = synth.generate(_small_cfg(1))
    _, b_truth, _ = synth.generate(_small_cfg(2))
    assert not a_truth.equals(b_truth)


def test_row_counts_and_truth_alignment():
    cfg = _small_cfg()
    tables, truth, population = synth.generate(cfg)
    for spec in cfg.sources:
        assert len(tables[spec.name]) == spec.rows
        ids = set(truth.loc[truth.source == spec.name, "record_id"])
        assert ids == set(tables[spec.name]["record_id"])
    assert set(truth.person_id) <= set(population.person_id)


def test_sources_use_their_own_column_names():
    cfg = _small_cfg()
    tables, _, _ = synth.generate(cfg)
    for spec in cfg.sources:
        for col in spec.columns.values():
            assert col in tables[spec.name].columns


def test_typo_is_a_single_small_edit():
    rng = random.Random(0)
    for name in ["Margaret", "Robertson", "Nguyen", "Okafor"]:
        for _ in range(50):
            out = synth.typo(name, rng)
            assert out[0] == name[0]
            assert jellyfish.damerau_levenshtein_distance(name, out) <= 1


def test_transpose_dob_digits_returns_valid_different_date():
    rng = random.Random(0)
    d = date(1984, 3, 12)
    results = {synth.transpose_dob_digits(d, rng) for _ in range(30)}
    assert all(isinstance(r, date) for r in results)
    assert any(r != d for r in results)
