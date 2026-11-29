# ============================================================================
# KATEGORI        : SCRIPTS - GENERATOR TEMPLATE BASE64 SERTIFIKAT
# FUNGSI          : Mengonversi certificate_template_base.jpg menjadi modul
#                   Python base64 (services/assets/template_embedded.py).
# CARI            : [CARI: generate_embedded_template, base64 template sertifikat]
# TITIK UBAH UTAMA: jpg_path, out_path
# ============================================================================

import base64
import os

jpg_path = os.path.join(os.path.dirname(__file__), "..", "services", "assets", "certificate_template_base.jpg")
out_path = os.path.join(os.path.dirname(__file__), "..", "services", "assets", "template_embedded.py")

with open(jpg_path, "rb") as f:
    b64_str = base64.b64encode(f.read()).decode("ascii")

with open(out_path, "w", encoding="utf-8") as f:
    f.write("# Auto-generated embedded base64 template for Vercel serverless resilience\n")
    f.write(f'TEMPLATE_JPEG_B64 = "{b64_str}"\n')

print(f"Generated {out_path} with length {len(b64_str)}")

