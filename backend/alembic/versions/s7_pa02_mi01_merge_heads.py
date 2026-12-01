"""Merge the S7-PA02 preferences and S7-MI01 operational flags migrations.

Revision ID: s7pa02_mi01_merge
Revises: s7pa02_fx014, s7mi01_fx014
"""

from typing import Sequence, Union

revision: str = "s7pa02_mi01_merge"
down_revision: Union[str, Sequence[str], None] = ("s7pa02_fx014", "s7mi01_fx014")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Record that both independent Sprint 7 migrations are present."""
    pass


def downgrade() -> None:
    """Leave each parent migration's downgrade to its own revision."""
    pass
