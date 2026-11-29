"""Merge Sprint 5 learning and Sprint 6 market/fraud migration heads.

Revision ID: s6mr01_s5mr02_merge
Revises: s6mr01_fx012, s5mr02_fx012
"""

from typing import Sequence, Union

revision: str = "s6mr01_s5mr02_merge"
down_revision: Union[str, Sequence[str], None] = ("s6mr01_fx012", "s5mr02_fx012")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
