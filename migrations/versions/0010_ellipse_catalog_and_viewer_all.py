"""Add master_kode_ellipse table and viewer_all role enum value.

Revision ID: 0010_ellipse_catalog_and_viewer_all
Revises: 0009_tdc_training_catalog
Create Date: 2026-12-23
"""

from alembic import op
import sqlalchemy as sa

revision = "0010_ellipse_catalog_and_viewer_all"
down_revision = "0009_tdc_training_catalog"
branch_labels = None
depends_on = None


_OLD_ROLES = ("admin", "staff", "manajemen", "viewer")
_NEW_ROLES = ("admin", "staff", "manajemen", "viewer", "viewer_all")


def _table_names(inspector, schema=None):
    try:
        return set(inspector.get_table_names(schema=schema))
    except Exception:
        return set()


def _idx_names(inspector, table_name, schema=None):
    try:
        return {i["name"] for i in inspector.get_indexes(table_name, schema=schema) if i.get("name")}
    except Exception:
        return set()


def _pg_enum_exists(bind, enum_name="user_role_enum") -> bool:
    row = bind.execute(
        sa.text(
            "SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace "
            "WHERE t.typname = :name AND n.nspname = 'public' LIMIT 1"
        ),
        {"name": enum_name},
    ).fetchone()
    return bool(row)


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    inspector = sa.inspect(bind)
    existing_tables = _table_names(inspector)

    if "master_kode_ellipse" not in existing_tables:
        op.create_table(
            "master_kode_ellipse",
            sa.Column("id_kode_ellipse", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("resource_code", sa.String(length=20), nullable=False),
            sa.Column("bidang_kode", sa.String(length=5), nullable=False),
            sa.Column("bidang_nama", sa.String(length=100), nullable=False),
            sa.Column("judul_kompetensi", sa.String(length=255), nullable=False),
            sa.Column("level_referensi", sa.SmallInteger(), nullable=True),
            sa.Column("jabatan", sa.String(length=200), nullable=True),
            sa.Column("kemungkinan_jabatan", sa.String(length=255), nullable=True),
            sa.Column("kode_mso010", sa.String(length=30), nullable=True),
            sa.Column("institute_code", sa.String(length=10), nullable=False, server_default="D002"),
            sa.Column("sumber", sa.String(length=40), nullable=False, server_default="KOMPARASI_NPS_0726"),
            sa.Column("is_active", sa.SmallInteger(), nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
            sa.UniqueConstraint("resource_code", name="uq_master_kode_ellipse_resource_code"),
        )

    inspector = sa.inspect(bind)
    existing_idx = _idx_names(inspector, "master_kode_ellipse")
    if "ix_master_kode_ellipse_resource_code" not in existing_idx:
        op.create_index(
            "ix_master_kode_ellipse_resource_code",
            "master_kode_ellipse",
            ["resource_code"],
            unique=True,
        )
    if "ix_master_kode_ellipse_bidang_kode" not in existing_idx:
        op.create_index(
            "ix_master_kode_ellipse_bidang_kode",
            "master_kode_ellipse",
            ["bidang_kode"],
        )
    if "ix_master_kode_ellipse_institute_code" not in existing_idx:
        op.create_index(
            "ix_master_kode_ellipse_institute_code",
            "master_kode_ellipse",
            ["institute_code"],
        )

    # Extend users.role enum with 'viewer_all'
    if is_pg:
        if _pg_enum_exists(bind, "user_role_enum"):
            with op.get_context().autocommit_block():
                op.execute("ALTER TYPE public.user_role_enum ADD VALUE IF NOT EXISTS 'viewer_all'")
    elif "users" in existing_tables:
        # SQLite stores ENUM with a CHECK constraint when defined via sa.Enum.
        # Recreate via batch_alter_table while keeping foreign keys intact.
        with op.batch_alter_table("users", recreate="always") as batch_op:
            batch_op.alter_column(
                "role",
                existing_type=sa.Enum(*_OLD_ROLES, name="user_role_enum"),
                type_=sa.Enum(*_NEW_ROLES, name="user_role_enum"),
                existing_nullable=False,
                server_default="viewer",
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    inspector = sa.inspect(bind)
    existing_tables = _table_names(inspector)

    if "users" in existing_tables:
        if is_pg:
            bind.execute(sa.text("UPDATE public.users SET role = 'viewer' WHERE role::text = 'viewer_all'"))
            if _pg_enum_exists(bind, "user_role_enum"):
                op.execute("ALTER TABLE public.users ALTER COLUMN role DROP DEFAULT")
                op.execute("ALTER TABLE public.users ALTER COLUMN role TYPE VARCHAR(20) USING role::text")
                op.execute("DROP TYPE public.user_role_enum")
                op.execute("CREATE TYPE public.user_role_enum AS ENUM ('admin', 'staff', 'manajemen', 'viewer')")
                op.execute("ALTER TABLE public.users ALTER COLUMN role TYPE public.user_role_enum USING role::public.user_role_enum")
                op.execute("ALTER TABLE public.users ALTER COLUMN role SET DEFAULT 'viewer'::public.user_role_enum")
        else:
            bind.execute(sa.text("UPDATE users SET role = 'viewer' WHERE role = 'viewer_all'"))
            with op.batch_alter_table("users", recreate="always") as batch_op:
                batch_op.alter_column(
                    "role",
                    existing_type=sa.Enum(*_NEW_ROLES, name="user_role_enum"),
                    type_=sa.Enum(*_OLD_ROLES, name="user_role_enum"),
                    existing_nullable=False,
                    server_default="viewer",
                )

    inspector = sa.inspect(bind)
    existing_tables = _table_names(inspector)
    if "master_kode_ellipse" in existing_tables:
        existing_idx = _idx_names(inspector, "master_kode_ellipse")
        for idx_name in (
            "ix_master_kode_ellipse_institute_code",
            "ix_master_kode_ellipse_bidang_kode",
            "ix_master_kode_ellipse_resource_code",
        ):
            if idx_name in existing_idx:
                op.drop_index(idx_name, table_name="master_kode_ellipse")
        op.drop_table("master_kode_ellipse")
