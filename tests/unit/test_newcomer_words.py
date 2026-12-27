"""Words a newcomer read twice (judge 4): New's Where chip for General,
and Run the tests' Expect field."""

from backend.web.core import repo_guess
from backend.web.core.flight_kinds import test as test_kind


def test_general_says_it_has_no_project_folder():
    assert repo_guess.NOTHING_WHY == "no project folder"


def test_run_the_tests_says_when_it_is_done():
    fields = {f["name"]: f for f in test_kind.KIND.spec["fields"]}
    f = fields["expect"]
    assert f["label"] == "Done when the tests"
    assert list(f["options"]) == ["pass", "fail"]
    assert f["option_labels"] == {"pass": "pass", "fail": "fail (test written first)"}
