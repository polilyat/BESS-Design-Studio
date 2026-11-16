import pytest

from bess_core.integrations.concept_motion import execute, verify


def _case(blocker, *, kind="slide"):
    return {
        "revisionId": "rev", "draftHash": "a" * 64,
        "joint": {"partId": "drawer", "kind": kind, "pivotM": [0, 1, 0], "axis": [1, 0, 0],
                  "travel": .30},
        "colliders": [{"partId": "drawer", "shape": "box", "centerM": [0, 1, 0],
                       "sizeM": [.1, .1, .1], "moving": True},
                      {"partId": "obstacle", "shape": "box", "centerM": [blocker, 1, 0],
                       "sizeM": [.1, .1, .1], "moving": False}],
    }


@pytest.mark.parametrize(("blocker", "expected"), [(1.0, "pass"), (.22, "fail")])
def test_mujoco_measures_travel_and_new_contacts(tmp_path, blocker, expected):
    pytest.importorskip("mujoco")
    case = _case(blocker)
    trace = execute(None, case, tmp_path)["runtime"]
    validated = verify(case, trace)
    assert validated["checks"][0]["status"] == expected
    assert validated["motion"]["movingPartIds"] == ["drawer"]
    assert (tmp_path / "motion.mjcf").is_file()


def test_mujoco_rejects_unrelated_obstacle():
    with pytest.raises(ValueError):
        verify(_case(1.0), {"solverVersion": "test", "positions": [0.] * 121, "contacts": ["unknown"]})
