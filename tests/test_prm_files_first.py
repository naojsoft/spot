from spot.util.target import prm_files_first


def test_prm_files_first_paths():
    paths = ["a.ope", "z.PRM", "b.csv", "c.prm ", "prm.ope"]
    assert prm_files_first(paths) == ["z.PRM", "c.prm ", "a.ope", "b.csv",
                                      "prm.ope"]
    # the argument is left alone
    assert paths[0] == "a.ope"


def test_prm_files_first_key():
    files = [dict(name="a.ope"), dict(name="b.prm")]
    res = prm_files_first(files, key=lambda f: f['name'])
    assert [f['name'] for f in res] == ["b.prm", "a.ope"]
