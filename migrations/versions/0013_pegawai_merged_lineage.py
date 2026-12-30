"""Add merged_into_pegawai_id lineage column to pegawai.

Revision ID: 0013_pegawai_merged_lineage
Revises: 0012_profile_change_requests
Create Date: 2026-12-30
"""

from alembic import op
import sqlalchemy as sa

revision = "0013_pegawai_merged_lineage"
down_revision = "0012_profile_change_requests"
branch_labels = None
depends_on = None

FK_NAME = "fk_pegawai_merged_into_pegawai_id"
IDX_NAME = "ix_pegawai_merged_into_pegawai_id"
COL_NAME = "merged_into_pegawai_id"


def _col_names(inspector, table_name):
    try:
        return {c["name"] for c in inspector.get_columns(table_name) if c.get("name")}
    except Exception:
        return set()


def _idx_names(inspector, table_name):
    try:
        return {i["name"] for i in inspector.get_indexes(table_name) if i.get("name")}
    except Exception:
        return set()


def _fk_names(inspector, table_name):
    try:
        return {fk["name"] for fk in inspector.get_foreign_keys(table_name) if fk.get("name")}
    except Exception:
        return set()


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = _col_names(inspector, "pegawai")
    fks = _fk_names(inspector, "pegawai")

    if COL_NAME not in cols or FK_NAME not in fks:
        with op.batch_alter_table("pegawai", recreate="auto") as batch_op:
            if COL_NAME not in cols:
                batch_op.add_column(sa.Column(COL_NAME, sa.Integer(), nullable=True))
            if FK_NAME not in fks:
                batch_op.create_foreign_key(
                    FK_NAME,
                    "pegawai",
                    [COL_NAME],
                    ["id_pegawai"],
                    ondelete="SET NULL",
                )

    inspector = sa.inspect(bind)
    if IDX_NAME not in _idx_names(inspector, "pegawai"):
        op.create_index(IDX_NAME, "pegawai", [COL_NAME])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if IDX_NAME in _idx_names(inspector, "pegawai"):
        op.drop_index(IDX_NAME, table_name="pegawai")

    cols = _col_names(inspector, "pegawai")
    fks = _fk_names(inspector, "pegawai")
    if FK_NAME in fks or COL_NAME in cols:
        with op.batch_alter_table("pegawai", recreate="auto") as batch_op:
            if FK_NAME in fks:
                batch_op.drop_constraint(FK_NAME, type_="foreignkey")
            if COL_NAME in cols:
                batch_op.drop_column(COL_NAME)
