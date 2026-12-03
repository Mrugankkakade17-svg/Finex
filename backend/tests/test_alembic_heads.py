"""Test Alembic migration graph integrity and single-head invariant."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def test_alembic_has_exactly_one_head() -> None:
    """Ensure the Alembic migration tree contains no unmerged split heads."""
    backend_dir = Path(__file__).resolve().parent.parent
    alembic_ini_path = backend_dir / "alembic.ini"
    config = Config(str(alembic_ini_path))
    config.set_main_option("script_location", str(backend_dir / "alembic"))

    script_dir = ScriptDirectory.from_config(config)
    heads = script_dir.get_heads()

    assert len(heads) == 1, (
        f"Alembic must have exactly one head revision, found {len(heads)}: {heads}. "
        "Create an Alembic merge migration to resolve parallel branch heads."
    )
    assert heads[0] == "s7pa02_mi01_merge"

    s7_mi01 = script_dir.get_revision("s7mi01_fx014")
    assert s7_mi01 is not None
    assert s7_mi01.down_revision == "s7mr01_fx013"

    s7_pa02 = script_dir.get_revision("s7pa02_fx014")
    assert s7_pa02 is not None
    assert s7_pa02.down_revision == "s7mr01_fx013"

    sprint_7_merge = script_dir.get_revision("s7pa02_mi01_merge")
    assert sprint_7_merge is not None
    assert set(sprint_7_merge.down_revision or ()) == {"s7mi01_fx014", "s7pa02_fx014"}

    s7_mr01 = script_dir.get_revision("s7mr01_fx013")
    assert s7_mr01 is not None
    assert s7_mr01.down_revision == "s6mr01_s5mr02_merge"

    # Sprint 5 learning tables and Sprint 6 news/fraud tables branched from
    # the same prior head; both must remain in the single migration graph.
    sprint_merge = script_dir.get_revision("s6mr01_s5mr02_merge")
    assert sprint_merge is not None
    assert set(sprint_merge.down_revision or ()) == {
        "s6mr01_fx012",
        "s5mr02_fx012",
    }

    # Verify the merge revision parents
    merge_revision = script_dir.get_revision("s3_merge_fx006_heads")
    assert merge_revision is not None
    assert set(merge_revision.down_revision or ()) == {
        "s1li02_auth_persistence",
        "s2mr02_fx007_merge",
    }

    # Verify intermediate merge revision joining allocation and paper orders
    s2mr02_merge = script_dir.get_revision("s2mr02_fx007_merge")
    assert s2mr02_merge is not None
    assert set(s2mr02_merge.down_revision or ()) == {
        "s3mr01_fx006",
        "s2pa04_fx006",
    }

    # Verify checkpoint revision points to merge revision
    checkpoint_revision = script_dir.get_revision("s3_fx006_checkpoint")
    assert checkpoint_revision is not None
    assert checkpoint_revision.down_revision == "s3_merge_fx006_heads"
