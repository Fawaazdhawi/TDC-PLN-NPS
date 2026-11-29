# ============================================================================
# KATEGORI        : DATABASE MIGRATION - ALEMBIC 0005 WAVE 11
# FUNGSI          : Revisi penambahan split field & TTD presensi, multi-media per
#                   peserta, kategori pemohon agenda, dan id_dokumen_ttd sertifikat.
# CARI            : [CARI: migrasi 0005, presensi_media, jenis_media, has_ttd, id_dokumen_ttd, kategori_pemohon]
# TITIK UBAH UTAMA: _build_sqlite_presensi_media_copy_table, upgrade, downgrade
# ============================================================================

"""Wave 11.0 — Presensi Split Field & TTD, Kategori Pemohon Agenda, & Sertifikat TTD Digital:
1. `reservasi.agenda`: + `kategori_pemohon` (indexed, default `'INTERNAL'`), + `agenda_pic_instansi`.
2. `reservasi.presensi_peserta`: + `unit_kerja`, `jabatan`, `asal_instansi`, `has_ttd`, `ttd_mime`, `ttd_size_bytes`.
3. `reservasi.presensi_media`: + `jenis_media` (default `'foto'`), drop `UNIQUE(presensi_id)` tunggal,
   pasang `uq_presensi_media_peserta_jenis` (`presensi_id`, `jenis_media`) + index `ix_presensi_media_presensi_id`.
4. `public.template_sertifikat_eksternal`: + `id_dokumen_ttd` (FK `dokumen.id_dokumen ON DELETE SET NULL`).
5. `public.sertifikat_eksternal`: + `id_dokumen_ttd` (indexed).
6. `public.pelatihan`: + `id_dokumen_ttd` (indexed).

Paritas penuh PostgreSQL 16 (skema `reservasi`) & SQLite (`render_as_batch=True` + `copy_from`),
idempoten & reversibel penuh (`upgrade` <-> `downgrade`).

Revision ID: 0005_wave11_presensi_sertifikat
Revises: 0004_enterprise_consolidation
Create Date: 2026-11-25
"""

from typing import Optional
from alembic import op
import sqlalchemy as sa

revision = "0005_wave11_presensi_sertifikat"
down_revision = "0004_enterprise_consolidation"
branch_labels = None
depends_on = None


def _bind():
    return op.get_bind()


def _is_pg() -> bool:
    return _bind().dialect.name == "postgresql"


def _is_sqlite() -> bool:
    return _bind().dialect.name == "sqlite"


def _res_schema() -> Optional[str]:
    return "reservasi" if _is_pg() else None


def _fk_ref(table: str, col: str, is_reservasi: bool = False) -> str:
    if is_reservasi and _is_pg():
        return f"reservasi.{table}.{col}"
    return f"{table}.{col}"


def _qtable(table: str, schema: Optional[str] = None) -> str:
    return f"{schema}.{table}" if schema else table


def _insp():
    return sa.inspect(_bind())


def _columns(table: str, schema: Optional[str] = None) -> dict:
    try:
        return {c["name"]: c for c in _insp().get_columns(table, schema=schema)}
    except Exception:
        return {}


def _indexes(table: str, schema: Optional[str] = None) -> list:
    try:
        return _insp().get_indexes(table, schema=schema)
    except Exception:
        return []


def _index_names(table: str, schema: Optional[str] = None) -> set:
    return {i["name"] for i in _indexes(table, schema=schema) if i.get("name")}


def _fks(table: str, schema: Optional[str] = None) -> list:
    try:
        return _insp().get_foreign_keys(table, schema=schema)
    except Exception:
        return []


def _uniques(table: str, schema: Optional[str] = None) -> list:
    try:
        return _insp().get_unique_constraints(table, schema=schema)
    except Exception:
        return []


def _has_fk_on_col(table: str, col: str, schema: Optional[str] = None) -> bool:
    for fk in _fks(table, schema=schema):
        if fk.get("constrained_columns") == [col]:
            return True
    return False


def _has_uq_on_cols(table: str, cols: list, schema: Optional[str] = None) -> bool:
    for uq in _uniques(table, schema=schema):
        if list(uq.get("column_names") or []) == cols:
            return True
    for idx in _indexes(table, schema=schema):
        if idx.get("unique") and list(idx.get("column_names") or []) == cols:
            return True
    return False


def _add_col(table: str, column: sa.Column, schema: Optional[str] = None) -> None:
    if column.name not in _columns(table, schema=schema):
        op.add_column(table, column, schema=schema)


def _create_idx(name: str, table: str, cols: list, schema: Optional[str] = None, **kw) -> None:
    if name not in _index_names(table, schema=schema):
        op.create_index(name, table, cols, schema=schema, **kw)


def _drop_idx(name: str, table: str, schema: Optional[str] = None) -> None:
    if name in _index_names(table, schema=schema):
        op.drop_index(name, table_name=table, schema=schema)


def _build_sqlite_presensi_media_copy_table(*, include_jenis_media: bool) -> sa.Table:
    """Bangun definisi Tabel SQLite bersih tanpa `UNIQUE(presensi_id)` bawaan 0004."""
    meta = sa.MetaData()
    cols = [
        sa.Column("media_id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "presensi_id",
            sa.Integer,
            sa.ForeignKey("presensi_peserta.presensi_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "agenda_id",
            sa.Integer,
            sa.ForeignKey("agenda.agenda_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("storage_backend", sa.String(40), nullable=False, server_default="database_bytea"),
        sa.Column("storage_key", sa.String(500), nullable=False),
        sa.Column("mime_type", sa.String(60), nullable=False, server_default="image/webp"),
        sa.Column("ukuran_bytes", sa.Integer, nullable=False, server_default="0"),
        sa.Column("isi", sa.LargeBinary, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    ]
    if include_jenis_media:
        cols.append(sa.Column("jenis_media", sa.String(20), nullable=False, server_default="foto"))
    tbl = sa.Table("presensi_media", meta, *cols)
    sa.Index("ix_presensi_media_agenda_id", tbl.c.agenda_id)
    return tbl


# Menambah kolom kategori_pemohon, split field/TTD presensi, UNIQUE (presensi_id, jenis_media), dan id_dokumen_ttd
def upgrade() -> None:
    rs = _res_schema()

    # 1. reservasi.agenda
    _add_col(
        "agenda",
        sa.Column("kategori_pemohon", sa.String(20), nullable=False, server_default="INTERNAL"),
        schema=rs,
    )
    _add_col("agenda", sa.Column("agenda_pic_instansi", sa.String(150), nullable=True), schema=rs)
    _create_idx("ix_agenda_kategori_pemohon", "agenda", ["kategori_pemohon"], schema=rs)

    # 2. reservasi.presensi_peserta
    _add_col("presensi_peserta", sa.Column("unit_kerja", sa.String(150), nullable=True), schema=rs)
    _add_col("presensi_peserta", sa.Column("jabatan", sa.String(150), nullable=True), schema=rs)
    _add_col("presensi_peserta", sa.Column("asal_instansi", sa.String(200), nullable=True), schema=rs)
    _add_col(
        "presensi_peserta",
        sa.Column("has_ttd", sa.SmallInteger, nullable=False, server_default="0"),
        schema=rs,
    )
    _add_col("presensi_peserta", sa.Column("ttd_mime", sa.String(60), nullable=True), schema=rs)
    _add_col(
        "presensi_peserta",
        sa.Column("ttd_size_bytes", sa.Integer, nullable=False, server_default="0"),
        schema=rs,
    )

    # 3. reservasi.presensi_media
    pm_cols = _columns("presensi_media", schema=rs)
    if _is_pg():
        _add_col(
            "presensi_media",
            sa.Column("jenis_media", sa.String(20), nullable=False, server_default="foto"),
            schema=rs,
        )
        for uq in _uniques("presensi_media", schema=rs):
            if list(uq.get("column_names") or []) == ["presensi_id"] and uq.get("name"):
                op.drop_constraint(uq["name"], "presensi_media", schema=rs, type_="unique")
        for idx in _indexes("presensi_media", schema=rs):
            if idx.get("unique") and list(idx.get("column_names") or []) == ["presensi_id"] and idx.get("name"):
                op.drop_index(idx["name"], table_name="presensi_media", schema=rs)
        if not _has_uq_on_cols("presensi_media", ["presensi_id", "jenis_media"], schema=rs):
            op.create_unique_constraint(
                "uq_presensi_media_peserta_jenis",
                "presensi_media",
                ["presensi_id", "jenis_media"],
                schema=rs,
            )
        _create_idx("ix_presensi_media_presensi_id", "presensi_media", ["presensi_id"], schema=rs)
    else:
        has_jenis = "jenis_media" in pm_cols
        if not has_jenis or not _has_uq_on_cols("presensi_media", ["presensi_id", "jenis_media"]):
            clean_tbl = _build_sqlite_presensi_media_copy_table(include_jenis_media=has_jenis)
            with op.batch_alter_table(
                "presensi_media",
                schema=None,
                recreate="always",
                copy_from=clean_tbl,
            ) as batch_op:
                if not has_jenis:
                    batch_op.add_column(
                        sa.Column("jenis_media", sa.String(20), nullable=False, server_default="foto")
                    )
                batch_op.create_unique_constraint(
                    "uq_presensi_media_peserta_jenis",
                    ["presensi_id", "jenis_media"],
                )
                batch_op.create_index("ix_presensi_media_presensi_id", ["presensi_id"])

    # 4. public.template_sertifikat_eksternal
    _add_col("template_sertifikat_eksternal", sa.Column("id_dokumen_ttd", sa.Integer, nullable=True))
    if not _has_fk_on_col("template_sertifikat_eksternal", "id_dokumen_ttd"):
        with op.batch_alter_table("template_sertifikat_eksternal") as batch_op:
            batch_op.create_foreign_key(
                "fk_tpl_sert_eks_id_dokumen_ttd",
                "dokumen",
                ["id_dokumen_ttd"],
                ["id_dokumen"],
                ondelete="SET NULL",
            )

    # 5. public.sertifikat_eksternal
    _add_col("sertifikat_eksternal", sa.Column("id_dokumen_ttd", sa.Integer, nullable=True))
    _create_idx("ix_sertifikat_eksternal_id_dokumen_ttd", "sertifikat_eksternal", ["id_dokumen_ttd"])

    # 6. public.pelatihan
    _add_col("pelatihan", sa.Column("id_dokumen_ttd", sa.Integer, nullable=True))
    _create_idx("ix_pelatihan_id_dokumen_ttd", "pelatihan", ["id_dokumen_ttd"])


# Mengembalikan skema Wave 11 secara bersih di PostgreSQL maupun SQLite (termasuk dedup non-foto)
def downgrade() -> None:
    bind = _bind()
    rs = _res_schema()

    # 6. public.pelatihan
    _drop_idx("ix_pelatihan_id_dokumen_ttd", "pelatihan")
    if "id_dokumen_ttd" in _columns("pelatihan"):
        with op.batch_alter_table("pelatihan") as batch_op:
            batch_op.drop_column("id_dokumen_ttd")

    # 5. public.sertifikat_eksternal
    _drop_idx("ix_sertifikat_eksternal_id_dokumen_ttd", "sertifikat_eksternal")
    if "id_dokumen_ttd" in _columns("sertifikat_eksternal"):
        with op.batch_alter_table("sertifikat_eksternal") as batch_op:
            batch_op.drop_column("id_dokumen_ttd")

    # 4. public.template_sertifikat_eksternal
    tpl_cols = _columns("template_sertifikat_eksternal")
    tpl_fks = [
        fk["name"]
        for fk in _fks("template_sertifikat_eksternal")
        if fk.get("constrained_columns") == ["id_dokumen_ttd"] and fk.get("name")
    ]
    if tpl_fks or "id_dokumen_ttd" in tpl_cols:
        with op.batch_alter_table("template_sertifikat_eksternal") as batch_op:
            for fk_name in tpl_fks:
                batch_op.drop_constraint(fk_name, type_="foreignkey")
            if "id_dokumen_ttd" in tpl_cols:
                batch_op.drop_column("id_dokumen_ttd")

    # 3. reservasi.presensi_media
    pm_cols = _columns("presensi_media", schema=rs)
    if "jenis_media" in pm_cols:
        q_pm = _qtable("presensi_media", rs)
        bind.execute(sa.text(f"DELETE FROM {q_pm} WHERE jenis_media IS NULL OR jenis_media != 'foto'"))

    if _is_pg():
        for uq in _uniques("presensi_media", schema=rs):
            if uq.get("name") == "uq_presensi_media_peserta_jenis":
                op.drop_constraint("uq_presensi_media_peserta_jenis", "presensi_media", schema=rs, type_="unique")
        _drop_idx("ix_presensi_media_presensi_id", "presensi_media", schema=rs)
        if "jenis_media" in _columns("presensi_media", schema=rs):
            op.drop_column("presensi_media", "jenis_media", schema=rs)
        if not _has_uq_on_cols("presensi_media", ["presensi_id"], schema=rs):
            op.create_unique_constraint("presensi_media_presensi_id_key", "presensi_media", ["presensi_id"], schema=rs)
    else:
        has_jenis = "jenis_media" in pm_cols
        if has_jenis or not _has_uq_on_cols("presensi_media", ["presensi_id"]):
            down_tbl = _build_sqlite_presensi_media_copy_table(include_jenis_media=has_jenis)
            with op.batch_alter_table(
                "presensi_media",
                schema=None,
                recreate="always",
                copy_from=down_tbl,
            ) as batch_op:
                if has_jenis:
                    batch_op.drop_column("jenis_media")
                batch_op.create_unique_constraint("uq_presensi_media_presensi_id", ["presensi_id"])

    # 2. reservasi.presensi_peserta
    pp_cols = _columns("presensi_peserta", schema=rs)
    drop_pp = [
        c
        for c in ("ttd_size_bytes", "ttd_mime", "has_ttd", "asal_instansi", "jabatan", "unit_kerja")
        if c in pp_cols
    ]
    if drop_pp:
        with op.batch_alter_table("presensi_peserta", schema=rs) as batch_op:
            for col_name in drop_pp:
                batch_op.drop_column(col_name)

    # 1. reservasi.agenda
    _drop_idx("ix_agenda_kategori_pemohon", "agenda", schema=rs)
    ag_cols = _columns("agenda", schema=rs)
    drop_ag = [c for c in ("agenda_pic_instansi", "kategori_pemohon") if c in ag_cols]
    if drop_ag:
        with op.batch_alter_table("agenda", schema=rs) as batch_op:
            for col_name in drop_ag:
                batch_op.drop_column(col_name)
