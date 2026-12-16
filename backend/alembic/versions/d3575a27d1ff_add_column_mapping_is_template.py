"""add_column_mapping_is_template

Revision ID: d3575a27d1ff
Revises: 39e6754e0330
Create Date: 2026-12-16 20:18:50.207750
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd3575a27d1ff'
down_revision: str | Sequence[str] | None = '39e6754e0330'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply migration."""
    op.add_column(
        "column_mappings",
        sa.Column(
            "is_template",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    # Existing rows had non-null template names; preserve them as templates.
    op.execute(sa.text("UPDATE column_mappings SET is_template = true WHERE name IS NOT NULL"))
    op.alter_column(
        "column_mappings",
        "name",
        existing_type=sa.VARCHAR(length=120),
        nullable=True,
    )
    op.create_check_constraint(
        "ck_column_mappings_template_requires_name",
        "column_mappings",
        "(is_template = false) OR (name IS NOT NULL AND char_length(btrim(name)) > 0)",
    )
    op.create_check_constraint(
        "ck_column_mappings_default_requires_template",
        "column_mappings",
        "(is_default = false) OR (is_template = true)",
    )
    op.create_index(
        "ix_column_mappings_workspace_doc_template",
        "column_mappings",
        ["workspace_id", "document_type", "is_template"],
        unique=False,
    )


def downgrade() -> None:
    """Revert migration."""
    op.drop_index(
        "ix_column_mappings_workspace_doc_template",
        table_name="column_mappings",
    )
    op.drop_constraint(
        "ck_column_mappings_default_requires_template",
        "column_mappings",
        type_="check",
    )
    op.drop_constraint(
        "ck_column_mappings_template_requires_name",
        "column_mappings",
        type_="check",
    )
    op.execute(
        sa.text(
            "UPDATE column_mappings SET name = 'mapping-' || id::text WHERE name IS NULL"
        )
    )
    op.alter_column(
        "column_mappings",
        "name",
        existing_type=sa.VARCHAR(length=120),
        nullable=False,
    )
    op.drop_column("column_mappings", "is_template")
