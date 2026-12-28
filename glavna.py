import io
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw
import streamlit as st
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload, MediaIoBaseUpload

from pristup import NIVO_ADMIN_NAJVISI, NIVO_SARADNIK, proveri_pristup

st.set_page_config(page_title="Obrasci - BV Sistem", layout="wide")

st.markdown(
    """
    <style>
        [data-testid="stSidebarNav"] ul { display: none; }
        .obrazac-naslov {
            font-weight: 700;
            font-size: 0.85rem;
            line-height: 1.25;
            text-align: center;
            margin-bottom: 0.35rem;
            word-break: break-word;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] a[data-testid="stBaseLinkButton-secondary"],
        div[data-testid="stVerticalBlockBorderWrapper"] button[data-testid="stBaseButton-secondary"] {
            font-size: 0.78rem !important;
            padding: 0.25rem 0.35rem !important;
            min-height: 2rem !important;
}
    </style>
    """,
    unsafe_allow_html=True,
)

nivo = proveri_pristup(NIVO_SARADNIK)
is_admin = nivo >= NIVO_ADMIN_NAJVISI
ime_korisnika = st.session_state.get("ime_korisnika", "Korisnik")

st.sidebar.markdown(f"👤 Prijavljeni: **{ime_korisnika}**")
if st.sidebar.button("🏠 Početna strana", use_container_width=True):
    st.switch_page("pages/pocetna.py")

GLAVNI_DRIVE_FOLDER_ID = os.getenv("GLAVNI_DRIVE_FOLDER_ID", "13NlAHUkiZDB3Lm-1W9TOiU6WqZ3pib9P")
OBRASCI_DRIVE_FOLDER_NAME = "Obrasci"
SCOPES = ["https://www." + "googleapis." + "com/auth/drive"]

CACHE_DIR = Path("obrasci_cache")
CACHE_DIR.mkdir(parents=True, exist_ok=True)
META_FILE = CACHE_DIR / "obrasci_katalog.json"
META_DRIVE_NAME = "obrasci_katalog.json"


def ocisti_ime(tekst, max_len=60):
    cisto = re.sub(r"[^a-zA-Z0-9_-]", "_", str(tekst or "").strip())
    cisto = re.sub(r"_+", "_", cisto).strip("_")
    return (cisto or "obrazac")[:max_len]


def napravi_placeholder_preview(naslov, zaglavlje, naziv_fajla, max_sirina=1000):
    visina = int(max_sirina * 0.72)
    img = Image.new("RGB", (max_sirina, visina), color=(248, 250, 252))
    draw = ImageDraw.Draw(img)

    margina = 48
    draw.rectangle(
        [margina, margina, max_sirina - margina, visina - margina],
        outline=(203, 213, 225),
        width=3,
    )
    draw.rectangle(
        [margina + 2, margina + 2, max_sirina - margina - 2, margina + 72],
        fill=(30, 58, 138),
    )

    ext = Path(naziv_fajla or "").suffix.upper().lstrip(".") or "DOKUMENT"
    draw.text((margina + 24, margina + 22), f"OBRAZAC  •  {ext}", fill=(255, 255, 255))
    draw.text((margina + 36, margina + 130), (zaglavlje or "").strip()[:80], fill=(71, 85, 105))
    draw.text((margina + 36, margina + 175), (naslov or "").strip()[:80], fill=(15, 23, 42))
    draw.text((margina + 36, visina - margina - 54), f"Fajl: {naziv_fajla}", fill=(100, 116, 139))

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def resize_slike_u_png_bytes(img_bytes, max_sirina=1000):
    with Image.open(io.BytesIO(img_bytes)) as im:
        im = im.convert("RGB")
        if im.width > max_sirina:
            nova_visina = max(1, int(im.height * (max_sirina / im.width)))
            im = im.resize((max_sirina, nova_visina), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        im.save(out, format="PNG", optimize=True)
        return out.getvalue()


def generisi_automatski_preview_png(fajl_bytes, ime_fajla, naslov, zaglavlje, max_sirina=1000):
    ext = Path(ime_fajla or "").suffix.lower()

    if ext in {".png", ".jpg", ".jpeg", ".webp"}:
        try:
            return resize_slike_u_png_bytes(fajl_bytes, max_sirina=max_sirina)
        except Exception:
            pass

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        ulaz_fajl = tmp_path / (ime_fajla or "dokument.pdf")
        ulaz_fajl.write_bytes(fajl_bytes)

        pdf_za_render = None
        if ext == ".pdf":
            pdf_za_render = ulaz_fajl
        elif ext in {".doc", ".docx", ".xls", ".xlsx"} and shutil.which("soffice"):
            try:
                subprocess.run(
                    ["soffice", "--headless", "--convert-to", "pdf", str(ulaz_fajl), "--outdir", str(tmp_path)],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=30,
                )
                kandidat_pdf = ulaz_fajl.with_suffix(".pdf")
                if kandidat_pdf.exists():
                    pdf_za_render = kandidat_pdf
            except Exception:
                pdf_za_render = None

        if pdf_za_render and pdf_za_render.exists() and shutil.which("pdftoppm"):
            prefiks_slike = tmp_path / "strana"
            try:
                subprocess.run(
                    [
                        "pdftoppm",
                        "-png",
                        "-f",
                        "1",
                        "-l",
                        "1",
                        "-scale-to-x",
                        str(max_sirina),
                        "-scale-to-y",
                        "-1",
                        str(pdf_za_render),
                        str(prefiks_slike),
                    ],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=30,
                )
                renderovane = sorted(tmp_path.glob("strana*.png"))
                if renderovane:
                    return resize_slike_u_png_bytes(renderovane[0].read_bytes(), max_sirina=max_sirina)
            except Exception:
                pass

    return napravi_placeholder_preview(naslov, zaglavlje, ime_fajla, max_sirina=max_sirina)


def get_drive_service():
    token_json_str = os.getenv("GOOGLE_TOKEN_JSON", "").strip()
    if not token_json_str:
        return None
    info = json.loads(token_json_str)
    creds = Credentials.from_authorized_user_info(info, SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return build("drive", "v3", credentials=creds)


def get_or_create_obrasci_folder(service):
    query = (
        f"name = '{OBRASCI_DRIVE_FOLDER_NAME}' and '{GLAVNI_DRIVE_FOLDER_ID}' in parents "
        f"and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    )
    res = service.files().list(q=query, fields="files(id, webViewLink)").execute().get("files", [])
    if res:
        prvi = next(iter(res))
        return prvi.get("id"), prvi.get("webViewLink")

    meta = {
        "name": OBRASCI_DRIVE_FOLDER_NAME,
        "mimeType": "application/vnd.google-apps.folder",
        "parents": [GLAVNI_DRIVE_FOLDER_ID],
    }
    folder =
