import pandas as pd

from linkage.cluster import UnionFind, connected_components, master_person_index


def test_union_find_transitive():
    uf = UnionFind("abcde")
    uf.union("a", "b")
    uf.union("c", "b")
    uf.union("d", "e")
    assert uf.find("c") == uf.find("a") == "a"
    assert uf.find("e") == "d"


def test_connected_components_includes_singletons_and_is_stable():
    pairs = pd.DataFrame({"unique_id_l": ["x|2", "x|3"], "unique_id_r": ["x|3", "y|9"]})
    ids = ["x|1", "x|2", "x|3", "y|9"]
    cl = connected_components(ids, pairs).set_index("unique_id")["cluster_id"]
    assert cl["x|1"] == "x|1"
    assert cl["x|2"] == cl["x|3"] == cl["y|9"] == "x|2"
    # Edge order must not change the answer.
    cl2 = connected_components(ids, pairs.iloc[::-1]).set_index("unique_id")["cluster_id"]
    assert cl.equals(cl2)


def test_master_person_index_has_no_identifiers():
    cl = pd.DataFrame({"unique_id": ["a|1", "b|7", "a|2"], "cluster_id": ["a|1", "a|1", "a|2"]})
    mpi = master_person_index(cl)
    assert list(mpi.columns) == ["person_key", "source_dataset", "record_id"]
    assert mpi["person_key"].nunique() == 2
    assert set(mpi.loc[mpi.record_id == "7", "source_dataset"]) == {"b"}
    assert mpi["person_key"].iloc[0] == "MPI000001"
