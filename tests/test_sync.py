"""Pulling new course files from the Syncthing study tree."""

from __future__ import annotations

import pytest

from learn import sync


@pytest.fixture()
def tree(tmp_path):
    sync_root = tmp_path / "Sync"
    sem = sync_root / "WS2026"
    ct = sem / "computational topology"
    (ct / "vorlesung").mkdir(parents=True)
    (ct / "uebung").mkdir(parents=True)
    (ct / "abgaben" / "blatt2").mkdir(parents=True)
    (sem / "principles of deep learning" / "slides").mkdir(parents=True)
    (sem / "MA-INF 3310 - Introduction to Sensor Data Fusion - Methods and Applications" / "Lecture slides").mkdir(parents=True)
    (sem / "SS2026").mkdir()
    (sem / "WS2025").mkdir()

    (ct / "vorlesung" / "lecture11_pers_hom_apps.pdf").write_bytes(b"lecture 11")
    (ct / "uebung" / "01Topology.pdf").write_bytes(b"sheet 1")
    (ct / "abgaben" / "blatt2" / "my-work.pdf").write_bytes(b"handin")
    (sem / "principles of deep learning" / "slides" / "dl.pdf").write_bytes(b"dl")
    (sem / "MA-INF 3310 - Introduction to Sensor Data Fusion - Methods and Applications" / "Lecture slides" / "sensor 1.pdf").write_bytes(b"sensor1")
    (sem / "Stundenplan.pdf").write_bytes(b"timetable")
    (sem / "bundle.zip").write_bytes(b"zip")

    sources = tmp_path / "sources"
    # course with content identical to a file in the sync tree
    (sources / "topology" / "ma-inf-1323-computational-topology" / "lectures").mkdir(parents=True)
    (sources / "topology" / "ma-inf-1323-computational-topology" / "lectures" / "01Topology.pdf").write_bytes(b"sheet 1")
    # same slot, different content -> revised
    (sources / "topology" / "ma-inf-1323-computational-topology" / "lectures" / "lecture11_pers_hom_apps.pdf").write_bytes(b"old lecture 11")
    return sync_root, sources


def courses():
    return sync.courses_from_rows([
        {"topic": "topology", "course": "ma-inf-1323-computational-topology"},
        {"topic": "machine learning", "course": "ma-inf-4111-principles-of-machine-learning"},
        {"topic": "sensor data fusion", "course": "ma-inf-3310-introduction-to-sensor-data-fusion"},
    ])


def test_semester_autodetect_prefers_winter(tmp_path, tree):
    root, _ = tree
    assert sync.newest_semester(root) == "WS2026"


def test_module_code_and_topic_matching():
    cs = courses()
    ct, how, _ = sync.match_course("computational topology", cs, {})
    assert ct.slug.endswith("computational-topology") and how == "title"
    sdf, how, _ = sync.match_course(
        "MA-INF 3310 - Introduction to Sensor Data Fusion - Methods and Applications", cs, {})
    assert sdf.slug.startswith("ma-inf-3310") and how == "module code"


def test_deep_learning_does_not_land_in_machine_learning():
    _, how, options = sync.match_course("principles of deep learning", courses(), {})
    assert how == "none" and options == []


def test_remembered_mapping_beats_everything():
    cs = courses()
    course, how, _ = sync.match_course("Computational Topology", cs,
                                       {"ma-inf-4111-principles-of-machine-learning": "computational topology"})
    assert how == "remembered"
    assert course.slug.startswith("ma-inf-4111")


def test_plan_actions(tree):
    root, sources = tree
    plan = sync.build_plan(root, "WS2026", sources, courses(), {}, skip_dirs=["abgaben"])
    actions = {(i.rel, i.action) for i in plan.items}
    assert ("computational topology/uebung/01Topology.pdf", "imported") in actions
    assert ("computational topology/vorlesung/lecture11_pers_hom_apps.pdf", "revised") in actions
    assert ("computational topology/abgaben/blatt2/my-work.pdf", "skipped_dir") in actions
    assert ("Stundenplan.pdf", "unscoped") in actions
    assert ("bundle.zip", "skipped_type") in actions
    assert ("principles of deep learning/slides/dl.pdf", "no_course") in actions


def test_new_file_gets_canonical_destination(tree):
    root, sources = tree
    (root / "WS2026" / "computational topology" / "uebung" / "02Topology.pdf").write_bytes(b"sheet 2")
    plan = sync.build_plan(root, "WS2026", sources, courses(), {}, skip_dirs=["abgaben"])
    item = next(i for i in plan.items if i.rel.endswith("02Topology.pdf"))
    assert item.action == "new" and item.kind == "exercise" and item.slot == "2"
    assert item.dest.as_posix().endswith(
        "topology/ma-inf-1323-computational-topology/exercises/02Topology.pdf")


def test_apply_copies_new_and_respects_revisions(tree):
    root, sources = tree
    (root / "WS2026" / "computational topology" / "uebung" / "02Topology.pdf").write_bytes(b"sheet 2")
    plan = sync.build_plan(root, "WS2026", sources, courses(), {}, skip_dirs=["abgaben"])
    copied, skipped = sync.apply(plan, interactive=False)
    assert copied == 2 and skipped == 0   # the new sheet and the sensor slide
    assert (sources / "topology" / "ma-inf-1323-computational-topology" / "exercises" / "02Topology.pdf").exists()
    # the revised file was not touched without confirmation
    old = sources / "topology" / "ma-inf-1323-computational-topology" / "lectures" / "lecture11_pers_hom_apps.pdf"
    assert old.read_bytes() == b"old lecture 11"


def test_mirror_to_config_is_idempotent(tmp_path):
    cfg = tmp_path / "sources.toml"
    cfg.write_text('[courses."ma-inf-1323-computational-topology"]\ncode = "ct"\n')
    assert sync.mirror_to_config("ma-inf-1323-computational-topology", "computational topology", cfg)
    text = cfg.read_text()
    assert 'sync_dir = "computational topology"' in text
    assert not sync.mirror_to_config("ma-inf-1323-computational-topology", "computational topology", cfg)
    assert text.count("sync_dir") == 1


def test_unscoped_and_unsupported_never_copied(tree):
    root, sources = tree
    plan = sync.build_plan(root, "WS2026", sources, courses(), {}, skip_dirs=["abgaben"])
    sync.apply(plan, interactive=False)
    assert not (sources / "Stundenplan.pdf").exists()
    assert not list(sources.rglob("bundle.zip"))
    assert not list(sources.rglob("my-work.pdf"))
