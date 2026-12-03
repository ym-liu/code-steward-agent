import hashlib
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.services.models.artifact import Artifact, ArtifactKind
from app.services.models.family import FamilyRelation
from app.services.rules.families import build_family, fingerprint, group_families, is_duplicate, is_variant

NOW = datetime(2026, 11, 29, 14, 3, tzinfo=UTC)
SCRIPT = "\n".join(f"step_{number} = run('task {number}')" for number in range(20)).encode()


def make_artifact(path, content=SCRIPT, **changes):
    artifact = Artifact(
        root=Path("/home/ana"),
        relative_path=Path(path),
        size=len(content),
        modified_at=NOW,
        hash=hashlib.sha256(content).hexdigest(),
        fingerprint=fingerprint(content),
        kind=ArtifactKind.SCRIPT,
        status_changed_at=NOW,
        first_seen=NOW,
    )
    return replace(artifact, **changes)


def edited(content, line):
    lines = content.splitlines()
    lines[line] = b"changed = True"
    return b"\n".join(lines)


def test_fingerprint_is_none_without_text():
    assert fingerprint(b"\x00\x01binary") is None
    assert fingerprint(b"\n  \n") is None


def test_fingerprint_ignores_spacing():
    assert fingerprint(b"a = 1\nb = 2\n") == fingerprint(b"a  =  1\n\n\nb = 2")


def test_same_hash_is_a_duplicate_whatever_the_name():
    assert is_duplicate(make_artifact("a/run.py"), make_artifact("b/copy of run.py"))


def test_edited_copy_with_the_same_name_is_a_variant():
    assert is_variant(make_artifact("a/run.py"), make_artifact("b/run.py", edited(SCRIPT, 3)))


def test_unrelated_file_with_the_same_name_is_not_a_variant():
    other = "\n".join(f"import module_{number}" for number in range(20)).encode()
    assert not is_variant(make_artifact("a/run.py"), make_artifact("b/run.py", other))


def test_similar_file_with_another_name_or_kind_is_not_a_variant():
    original = make_artifact("a/run.py")
    assert not is_variant(original, make_artifact("b/train.py", edited(SCRIPT, 3)))
    assert not is_variant(original, make_artifact("b/run.py", edited(SCRIPT, 3), kind=ArtifactKind.SOURCE))


def test_duplicate_is_not_a_variant():
    assert not is_variant(make_artifact("a/run.py"), make_artifact("b/run.py"))


def test_newest_copy_is_the_mainline():
    old = make_artifact("a/run.py", modified_at=NOW - timedelta(days=1))
    copy = make_artifact("b/run.py", modified_at=NOW - timedelta(days=2))
    newest = make_artifact("c/run.py", edited(SCRIPT, 3))

    family = build_family([old, copy, newest])

    assert family.mainline == newest
    relations = [(member.artifact.relative_path.parent.name, member.relation) for member in family.members]
    assert relations == [("c", FamilyRelation.MAINLINE), ("a", FamilyRelation.VARIANT), ("b", FamilyRelation.VARIANT)]


def test_copies_of_the_mainline_are_duplicates():
    mainline = make_artifact("a/run.py")
    copy = make_artifact("b/run.py", modified_at=NOW - timedelta(days=1))

    family = build_family([copy, mainline])

    assert [member.relation for member in family.members] == [FamilyRelation.MAINLINE, FamilyRelation.DUPLICATE]


def test_group_families_joins_copies_variants_and_theirs():
    original = make_artifact("a/report.py", modified_at=NOW + timedelta(days=1))
    copy = make_artifact("b/report_copy.py")
    edit = make_artifact("c/report.py", edited(SCRIPT, 3))
    other = make_artifact("d/other.py", b"print('something else entirely')")

    families = group_families([original, copy, edit, other])

    by_mainline = {family.mainline.id: [member.artifact.id for member in family.members] for family in families}
    assert by_mainline == {original.id: [original.id, copy.id, edit.id], other.id: [other.id]}
