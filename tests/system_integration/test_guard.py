"""The junit guard itself: a plain skip, a missing test or a different xfail must not pass for the expected G-3 xfail."""
import importlib.util
import pathlib
import textwrap

G = pathlib.Path(__file__).resolve().parents[2] / "tools" / "system_integration" / "guard.py"
spec = importlib.util.spec_from_file_location("si_guard", G)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def junit(tmp_path, cases):
    body = "".join(f'<testcase name="{n}">{x}</testcase>' for n, x in cases)
    p = tmp_path / "j.xml"
    p.write_text(f'<testsuites><testsuite>{body}</testsuite></testsuites>')
    return str(p)


XF = '<skipped type="pytest.xfail" message="G-3"/>'
SK = '<skipped type="pytest.skip" message="no tree"/>'


def run(tmp_path, cases, total=4):
    return guard.check(junit(tmp_path, cases), total, ["g3"])[0]


def test_accepts_exactly_the_expected_xfail(tmp_path):
    assert run(tmp_path, [("a", ""), ("b", ""), ("c", ""), ("g3", XF)]) == []


def test_rejects_a_plain_skip_replacing_the_xfail(tmp_path):
    assert run(tmp_path, [("a", ""), ("b", ""), ("c", ""), ("g3", SK)])


def test_rejects_an_unrelated_skip_next_to_the_xfail(tmp_path):
    assert run(tmp_path, [("a", ""), ("b", SK), ("c", ""), ("g3", XF)])


def test_rejects_a_missing_g3_test(tmp_path):
    assert run(tmp_path, [("a", ""), ("b", ""), ("c", "")], total=3)


def test_rejects_g3_fixed_or_renamed(tmp_path):
    assert run(tmp_path, [("a", ""), ("b", ""), ("c", ""), ("g3", "")])               # passes -> not xfail -> must be noticed
    assert run(tmp_path, [("a", ""), ("b", ""), ("c", ""), ("other", XF)])


def test_rejects_a_failure_and_a_wrong_total(tmp_path):
    assert run(tmp_path, [("a", ""), ("b", '<failure message="x"/>'), ("c", ""), ("g3", XF)])
    assert run(tmp_path, [("a", ""), ("g3", XF)])


# ---- round 3: the expected-failure list is a file; an empty list is valid (no known defect) ---------------------------------
def test_xfail_file_with_comments_and_blank_lines(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("# known defects\n\ng3   # Gateway\n")
    assert guard.read_xfail_file(str(f)) == ["g3"]


def test_empty_expected_list_means_every_test_must_pass_and_a_skip_fails(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("# no known defect\n")
    assert guard.read_xfail_file(str(f)) == []
    assert guard.check(junit(tmp_path, [("a", ""), ("b", "")]), 2, [])[0] == []
    assert guard.check(junit(tmp_path, [("a", ""), ("b", SK)]), 2, [])[0] != []          # an unexpected skip is red
    assert guard.check(junit(tmp_path, [("a", ""), ("b", XF)]), 2, [])[0] != []          # an unexpected xfail too


def test_the_checked_in_expected_list_names_a_test_that_exists():
    f = str(G.parents[2] / "tests" / "system_integration" / "EXPECTED_XFAIL.txt")
    names = guard.read_xfail_file(f) + guard.read_optional_file(f)
    src = "".join(p.read_text(encoding="utf-8") for p in (G.parents[2] / "tests" / "system_integration").glob("test_*.py"))
    for n in names:
        assert f"def {n.split('[')[0]}(" in src, f"{n} is in EXPECTED_XFAIL.txt but no such test exists"


def test_an_optional_skip_is_tolerated_but_a_failure_or_unexpected_skip_is_not(tmp_path):
    assert guard.check(junit(tmp_path, [("a", ""), ("opt[69]", SK)]), 2, [], ["opt"])[0] == []
    assert guard.check(junit(tmp_path, [("a", ""), ("opt[69]", "")]), 2, [], ["opt"])[0] == []            # also fine when it ran
    assert guard.check(junit(tmp_path, [("a", ""), ("other", SK)]), 2, [], ["opt"])[0] != []
