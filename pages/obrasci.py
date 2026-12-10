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
            font-size: 1rem;
            text-align: center;
            margin-bottom: 0.4rem;
        }
        .obrazac-zaglavlje {
            font-size: 0.88rem;
            opacity: 0.85;
            text-align: center;
            margin-top: 0.35rem;
            margin-bottom: 0.55rem;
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
    folder = service.files().create(body=meta, fields="id, webViewLink").execute()
    folder_id = folder.get("id")
    service.permissions().create(fileId=folder_id, body={"type": "anyone", "role": "reader"}).execute()
    return folder_id, folder.get("webViewLink")


def ucitaj_fajl_sa_drive_u_kes(service, file_id, ciljna_putanja):
    request = service.files().get_media(fileId=file_id)
    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    ciljna_putanja.write_bytes(buf.getvalue())


def sacuvaj_meta_lokalno_i_drive(service, folder_id, stavke):
    META_FILE.write_text(json.dumps(stavke, ensure_ascii=False, indent=2), encoding="utf-8")
    if service and folder_id:
        media = MediaIoBaseUpload(
            io.BytesIO(META_FILE.read_bytes()),
            mimetype="application/json",
            resumable=False,
        )
        postojeci = (
            service.files()
            .list(
                q=f"name = '{META_DRIVE_NAME}' and '{folder_id}' in parents and trashed = false",
                fields="files(id)",
            )
            .execute()
            .get("files", [])
        )
        if postojeci:
            service.files().update(fileId=postojeci[0]["id"], media_body=media).execute()
        else:
            novi_meta_fajl = service.files().create(
                body={"name": META_DRIVE_NAME, "parents": [folder_id]},
                media_body=media,
                fields="id",
            ).execute()
            service.permissions().create(
                fileId=novi_meta_fajl["id"], body={"type": "anyone", "role": "reader"}
            ).execute()


def ucitaj_obrasce(service, folder_id):
    stavke = []
    if META_FILE.exists():
        try:
            stavke = json.loads(META_FILE.read_text(encoding="utf-8"))
        except Exception:
            stavke = []

    if not stavke and service and folder_id:
        postojeci = (
            service.files()
            .list(
                q=f"name = '{META_DRIVE_NAME}' and '{folder_id}' in parents and trashed = false",
                fields="files(id)",
            )
            .execute()
            .get("files", [])
        )
        if postojeci:
            try:
                ucitaj_fajl_sa_drive_u_kes(service, postojeci[0]["id"], META_FILE)
                stavke = json.loads(META_FILE.read_text(encoding="utf-8"))
            except Exception:
                stavke = []

    osvezene_stavke = []
    for item in stavke:
        lokalna_slika = CACHE_DIR / item.get("lokalna_slika", "")
        slika_id = item.get("slika_drive_id")
        if (not lokalna_slika.name or not lokalna_slika.exists()) and service and slika_id:
            try:
                ext = Path(item.get("slika_naziv", "preview.png")).suffix or ".png"
                ime_kes = f"{item.get('id', 'obr')}_preview{ext}"
                lokalna_slika = CACHE_DIR / ime_kes
                ucitaj_fajl_sa_drive_u_kes(service, slika_id, lokalna_slika)
                item["lokalna_slika"] = ime_kes
            except Exception:
                pass
        osvezene_stavke.append(item)

    return osvezene_stavke


def otpremi_fajl_na_drive(service, folder_id, data_bytes, ime_fajla, mime_type):
    media = MediaIoBaseUpload(
        io.BytesIO(data_bytes),
        mimetype=mime_type or "application/octet-stream",
        resumable=False,
    )
    fajl = (
        service.files()
        .create(
            body={"name": ime_fajla, "parents": [folder_id]},
            media_body=media,
            fields="id, webViewLink",
        )
        .execute()
    )
    service.permissions().create(fileId=fajl["id"], body={"type": "anyone", "role": "reader"}).execute()
    return fajl.get("id"), fajl.get("webViewLink")


def obrisi_sa_drive_ako_postoji(service, file_id):
    if service and file_id:
        try:
            service.files().delete(fileId=file_id).execute()
        except Exception:
            pass


st.title("🗂️ Obrasci")

drive_service = None
obrasci_folder_id = None
try:
    drive_service = get_drive_service()
    if drive_service:
        obrasci_folder_id, _ = get_or_create_obrasci_folder(drive_service)
except Exception as e:
    st.warning(f"Google Drive nije trenutno dostupan: {e}")

if is_admin:
    if "prikazi_formu_obrazac" not in st.session_state:
        st.session_state["prikazi_formu_obrazac"] = False

    if st.button("➕ Dodaj obrazac", type="primary"):
        st.session_state["prikazi_formu_obrazac"] = not st.session_state["prikazi_formu_obrazac"]

    if st.session_state["prikazi_formu_obrazac"]:
        with st.form("forma_novi_obrazac", clear_on_submit=True):
            st.markdown("#### Novi obrazac")
            col_n, col_z = st.columns(2)
            naslov_val = col_n.text_input("Naslov*")
            zaglavlje_val = col_z.text_input("Zaglavlje*")

            col_f, col_s = st.columns(2)
            fajl_upload = col_f.file_uploader(
                "Fajl (originalna veličina za pregled i štampu)*",
                type=["pdf", "doc", "docx", "xls", "xlsx", "png", "jpg", "jpeg", "webp"],
            )
            slika_upload = col_s.file_uploader(
                "Slika preview (opciono — ako nije izabrana, generiše se automatski)",
                type=["png", "jpg", "jpeg", "webp"],
            )

            b_sacuvaj, b_otkazi = st.columns(2)
            sacuvano = b_sacuvaj.form_submit_button("💾 Sačuvaj obrazac", type="primary", use_container_width=True)
            otkazano = b_otkazi.form_submit_button("❌ Otkaži", use_container_width=True)

            if otkazano:
                st.session_state["prikazi_formu_obrazac"] = False
                st.rerun()

            if sacuvano:
                if not naslov_val.strip() or not zaglavlje_val.strip():
                    st.error("Unesite naslov i zaglavlje.")
                elif fajl_upload is None:
                    st.error("Potrebno je da priložite fajl obrasca.")
                elif not drive_service or not obrasci_folder_id:
                    st.error("Nije moguće otpremiti na Google Drive (proverite GOOGLE_TOKEN_JSON).")
                else:
                    with st.spinner("Priprema preview slike i otpremanje na Google Drive..."):
                        try:
                            trenutni_obrasci = ucitaj_obrasce(drive_service, obrasci_folder_id)
                            novi_id = str(max([int(x.get("id", 0)) for x in trenutni_obrasci] + [0]) + 1)

                            baza_ime = f"{ocisti_ime(zaglavlje_val)}_{ocisti_ime(naslov_val)}"
                            fajl_ext = Path(fajl_upload.name).suffix.lower() or ".pdf"
                            fajl_drive_ime = f"{baza_ime}{fajl_ext}"
                            fajl_bytes = fajl_upload.getvalue()

                            if slika_upload is not None:
                                preview_bytes = resize_slike_u_png_bytes(slika_upload.getvalue(), max_sirina=1000)
                            else:
                                preview_bytes = generisi_automatski_preview_png(
                                    fajl_bytes=fajl_bytes,
                                    ime_fajla=fajl_upload.name,
                                    naslov=naslov_val.strip(),
                                    zaglavlje=zaglavlje_val.strip(),
                                    max_sirina=1000,
                                )

                            slika_drive_ime = f"{baza_ime}_preview.png"
                            slika_id, slika_link = otpremi_fajl_na_drive(
                                drive_service,
                                obrasci_folder_id,
                                preview_bytes,
                                slika_drive_ime,
                                "image/png",
                            )
                            fajl_id, fajl_link = otpremi_fajl_na_drive(
                                drive_service,
                                obrasci_folder_id,
                                fajl_bytes,
                                fajl_drive_ime,
                                fajl_upload.type or "application/octet-stream",
                            )

                            kes_slika_ime = f"{novi_id}_preview.png"
                            (CACHE_DIR / kes_slika_ime).write_bytes(preview_bytes)

                            trenutni_obrasci.append(
                                {
                                    "id": novi_id,
                                    "naslov": naslov_val.strip(),
                                    "zaglavlje": zaglavlje_val.strip(),
                                    "slika_naziv": slika_drive_ime,
                                    "slika_drive_id": slika_id,
                                    "slika_link": slika_link,
                                    "lokalna_slika": kes_slika_ime,
                                    "fajl_naziv": fajl_drive_ime,
                                    "fajl_drive_id": fajl_id,
                                    "fajl_link": fajl_link,
                                }
                            )
                            sacuvaj_meta_lokalno_i_drive(drive_service, obrasci_folder_id, trenutni_obrasci)
                            st.session_state["prikazi_formu_obrazac"] = False
                            st.success("Obrazac je uspešno dodat.")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Greška pri čuvanju obrasca: {e}")

st.markdown("---")

obrasci = ucitaj_obrasce(drive_service, obrasci_folder_id)

if not obrasci:
    st.info("Trenutno nema dodatih obrazaca.")
else:
    KOLONE_PO_REDU = 3
    for i in range(0, len(obrasci), KOLONE_PO_REDU):
        red = obrasci[i : i + KOLONE_PO_REDU]
        cols = st.columns(KOLONE_PO_REDU)
        for idx, obr in enumerate(red):
            with cols[idx]:
                with st.container(border=True):
                    st.markdown(
                        f"<div class='obrazac-naslov'>{obr.get('naslov', '')}</div>",
                        unsafe_allow_html=True,
                    )

                    putanja_slike = CACHE_DIR / obr.get("lokalna_slika", "")
                    if putanja_slike.exists():
                        st.image(str(putanja_slike), use_container_width=True)
                    elif obr.get("slika_link"):
                        st.markdown(f"[Preview slika]({obr['slika_link']})")
                    else:
                        st.caption("Nema preview slike")

                    st.markdown(
                        f"<div class='obrazac-zaglavlje'>{obr.get('zaglavlje', '')}</div>",
                        unsafe_allow_html=True,
                    )

                    link_za_pregled = obr.get("fajl_link") or obr.get("slika_link") or ""
                    if link_za_pregled:
                        st.link_button(
                            "👁️ Preuzmi",
                            link_za_pregled,
                            help="Otvori obrazac u punoj veličini za pregled i štampu",
                            use_container_width=True,
                        )
                    else:
                        st.caption("Nema fajla")

                    if is_admin:
                        if st.button(
                            "🗑️ Ukloni",
                            key=f"ukloni_obr_{obr.get('id')}_{i}_{idx}",
                            use_container_width=True,
                        ):
                            obrisi_sa_drive_ako_postoji(drive_service, obr.get("slika_drive_id"))
                            obrisi_sa_drive_ako_postoji(drive_service, obr.get("fajl_drive_id"))
                            if putanja_slike.exists():
                                putanja_slike.unlink()
                            novi_spisak = [x for x in obrasci if str(x.get("id")) != str(obr.get("id"))]
                            sacuvaj_meta_lokalno_i_drive(drive_service, obrasci_folder_id, novi_spisak)
                            st.rerun()
