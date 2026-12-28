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
        @media (max-width: 768px) {
            .obrazac-naslov {
                font-size: 0.95rem;
            }
            div[data-testid="stVerticalBlockBorderWrapper"] {
                padding: 0.55rem !important;
            }
            div[data-testid="stVerticalBlockBorderWrapper"] a[data-testid="stBaseLinkButton-secondary"],
            div[data-testid="stVerticalBlockBorderWrapper"] button[data-testid="stBaseButton-secondary"] {
                font-size: 0.85rem !important;
                min-height: 2.35rem !important;
            }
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

PREVIEW_MAX_SIRINA = 520
PREVIEW_JPEG_KVALITET = 72


def ocisti_ime(tekst, max_len=60):
    cisto = re.sub(r"[^a-zA-Z0-9_-]", "_", str(tekst or "").strip())
    cisto = re.sub(r"_+", "_", cisto).strip("_")
    return (cisto or "obrazac")[:max_len]


def tip_fajla_labela(ime_fajla):
    ext = Path(ime_fajla or "").suffix.lower()
    if ext == ".pdf":
        return "📄 PDF"
    if ext in {".doc", ".docx"}:
        return "📝 Word"
    if ext in {".xls", ".xlsx"}:
        return "📊 Excel"
    if ext in {".png", ".jpg", ".jpeg", ".webp"}:
        return "🖼️ Slika"
    return f"📎 {ext.lstrip('.').upper() or 'Fajl'}"


def napravi_placeholder_preview(naslov, zaglavlje, naziv_fajla, max_sirina=PREVIEW_MAX_SIRINA):
    visina = int(max_sirina * 0.72)
    img = Image.new("RGB", (max_sirina, visina), color=(248, 250, 252))
    draw = ImageDraw.Draw(img)

    margina = 24
    draw.rectangle(
        [margina, margina, max_sirina - margina, visina - margina],
        outline=(203, 213, 225),
        width=2,
    )
    draw.rectangle(
        [margina + 2, margina + 2, max_sirina - margina - 2, margina + 42],
        fill=(30, 58, 138),
    )

    ext = Path(naziv_fajla or "").suffix.upper().lstrip(".") or "DOKUMENT"
    draw.text((margina + 14, margina + 13), f"OBRAZAC  •  {ext}", fill=(255, 255, 255))
    draw.text((margina + 18, margina + 72), (zaglavlje or "").strip()[:55], fill=(71, 85, 105))
    draw.text((margina + 18, margina + 100), (naslov or "").strip()[:55], fill=(15, 23, 42))
    draw.text((margina + 18, visina - margina - 32), f"Fajl: {naziv_fajla}", fill=(100, 116, 139))

    out = io.BytesIO()
    img.save(out, format="JPEG", quality=PREVIEW_JPEG_KVALITET, optimize=True)
    return out.getvalue()


def resize_slike_u_jpeg_bytes(img_bytes, max_sirina=PREVIEW_MAX_SIRINA, kvalitet=PREVIEW_JPEG_KVALITET):
    with Image.open(io.BytesIO(img_bytes)) as im:
        im = im.convert("RGB")
        if im.width > max_sirina:
            nova_visina = max(1, int(im.height * (max_sirina / im.width)))
            im = im.resize((max_sirina, nova_visina), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        im.save(out, format="JPEG", quality=kvalitet, optimize=True)
        return out.getvalue()


def generisi_automatski_preview_jpeg(fajl_bytes, ime_fajla, naslov, zaglavlje, max_sirina=PREVIEW_MAX_SIRINA):
    ext = Path(ime_fajla or "").suffix.lower()

    if ext in {".png", ".jpg", ".jpeg", ".webp"}:
        try:
            return resize_slike_u_jpeg_bytes(fajl_bytes, max_sirina=max_sirina)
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
                    return resize_slike_u_jpeg_bytes(renderovane[0].read_bytes(), max_sirina=max_sirina)
            except Exception:
                pass

    return napravi_placeholder_preview(naslov, zaglavlje, ime_fajla, max_sirina=max_sirina)


def normalizuj_fajlove_obrasca(obr):
    fajlovi = obr.get("fajlovi")
    if isinstance(fajlovi, list) and fajlovi:
        return [f for f in fajlovi if isinstance(f, dict) and f.get("link")]
    if obr.get("fajl_link"):
        return [
            {
                "naziv": obr.get("fajl_naziv") or "Dokument",
                "drive_id": obr.get("fajl_drive_id"),
                "link": obr.get("fajl_link"),
                "ext": Path(obr.get("fajl_naziv") or "").suffix.lower(),
            }
        ]
    return []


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
                ext = Path(item.get("slika_naziv", "preview.jpg")).suffix or ".jpg"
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

obrasci = ucitaj_obrasce(drive_service, obrasci_folder_id)

if is_admin:
    if "prikazi_formu_obrazac" not in st.session_state:
        st.session_state["prikazi_formu_obrazac"] = False
    if "edit_obrazac_id" not in st.session_state:
        st.session_state["edit_obrazac_id"] = None

    if st.button("➕ Dodaj obrazac", type="primary", key="btn_dodaj_obrazac_glavno"):
        st.session_state["edit_obrazac_id"] = None
        st.session_state["prikazi_formu_obrazac"] = not st.session_state["prikazi_formu_obrazac"]
        st.rerun()

    if st.session_state["prikazi_formu_obrazac"]:
        edit_id = st.session_state["edit_obrazac_id"]
        postojeci_obr = (
            next((x for x in obrasci if str(x.get("id")) == str(edit_id)), None)
            if edit_id is not None
            else None
        )
        je_izmena = postojeci_obr is not None
        postojeci_fajlovi = normalizuj_fajlove_obrasca(postojeci_obr) if je_izmena else []

        with st.form(f"forma_obrazac_{edit_id if je_izmena else 'novi'}", clear_on_submit=False):
            st.markdown(f"#### {'✏️ Izmena obrasca' if je_izmena else '📥 Novi obrazac'}")
            col_n, col_z = st.columns(2)
            naslov_val = col_n.text_input(
                "Naslov*",
                value=postojeci_obr.get("naslov", "") if je_izmena else "",
            )
            zaglavlje_val = col_z.text_input(
                "Zaglavlje*",
                value=postojeci_obr.get("zaglavlje", "") if je_izmena else "",
            )

            col_f, col_s = st.columns(2)
            fajlovi_upload = col_f.file_uploader(
                "Fajlovi (PDF, Word, Excel, slike — može više odjednom)" + ("" if je_izmena else "*"),
                type=["pdf", "doc", "docx", "xls", "xlsx", "png", "jpg", "jpeg", "webp"],
                accept_multiple_files=True,
            )
            slika_upload = col_s.file_uploader(
                "Slika preview (opciono — automatski se smanjuje)",
                type=["png", "jpg", "jpeg", "webp"],
            )

            zadrzi_postojece_fajlove = True
            if je_izmena and postojeci_fajlovi:
                nazivi_str = ", ".join(f.get("naziv", "fajl") for f in postojeci_fajlovi)
                st.caption(f"Trenutni fajlovi: **{nazivi_str}**")
                zadrzi_postojece_fajlove = st.checkbox(
                    "Zadrži postojeće fajlove i dodaj nove (ako isključiš, stari se brišu)",
                    value=True,
                )

            b_sacuvaj, b_otkazi = st.columns(2)
            sacuvano = b_sacuvaj.form_submit_button("💾 Sačuvaj", type="primary", use_container_width=True)
            otkazano = b_otkazi.form_submit_button("❌ Otkaži", use_container_width=True)

            if otkazano:
                st.session_state["prikazi_formu_obrazac"] = False
                st.session_state["edit_obrazac_id"] = None
                st.rerun()

            if sacuvano:
                if not naslov_val.strip() or not zaglavlje_val.strip():
                    st.error("Unesite naslov i zaglavlje.")
                elif not je_izmena and not fajlovi_upload:
                    st.error("Potrebno je da priložite barem jedan fajl obrasca.")
                elif not drive_service or not obrasci_folder_id:
                    st.error("Nije moguće otpremiti na Google Drive (proverite GOOGLE_TOKEN_JSON).")
                else:
                    with st.spinner("Čuvanje obrasca na Google Drive..."):
                        try:
                            trenutni_obrasci = list(obrasci)
                            stavka_id = (
                                str(postojeci_obr["id"])
                                if je_izmena
                                else str(
                                    max(
                                        [int(x.get("id", 0)) for x in trenutni_obrasci if str(x.get("id", "")).isdigit()]
                                        + [0]
                                    )
                                    + 1
                                )
                            )

                            baza_ime = f"{ocisti_ime(zaglavlje_val)}_{ocisti_ime(naslov_val)}"

                            if je_izmena and not zadrzi_postojece_fajlove:
                                for pf in postojeci_fajlovi:
                                    obrisi_sa_drive_ako_postoji(drive_service, pf.get("drive_id"))
                                konacni_fajlovi = []
                            else:
                                konacni_fajlovi = list(postojeci_fajlovi) if je_izmena else []

                            prvi_novi_bytes = None
                            prvi_novi_ime = None

                            if fajlovi_upload:
                                for idx_f, up_f in enumerate(fajlovi_upload, start=1):
                                    f_ext = Path(up_f.name).suffix.lower() or ".pdf"
                                    f_bytes = up_f.getvalue()
                                    if prvi_novi_bytes is None:
                                        prvi_novi_bytes = f_bytes
                                        prvi_novi_ime = up_f.name

                                    sufiks = f"_{idx_f}" if len(fajlovi_upload) > 1 or konacni_fajlovi else ""
                                    f_drive_ime = f"{baza_ime}{sufiks}{f_ext}"
                                    f_id, f_link = otpremi_fajl_na_drive(
                                        drive_service,
                                        obrasci_folder_id,
                                        f_bytes,
                                        f_drive_ime,
                                        up_f.type or "application/octet-stream",
                                    )
                                    konacni_fajlovi.append(
                                        {
                                            "naziv": f_drive_ime,
                                            "drive_id": f_id,
                                            "link": f_link,
                                            "ext": f_ext,
                                        }
                                    )

                            preview_bytes = None
                            if slika_upload is not None:
                                preview_bytes = resize_slike_u_jpeg_bytes(slika_upload.getvalue())
                            elif prvi_novi_bytes is not None and (not je_izmena or not postojeci_obr.get("slika_drive_id")):
                                preview_bytes = generisi_automatski_preview_jpeg(
                                    fajl_bytes=prvi_novi_bytes,
                                    ime_fajla=prvi_novi_ime,
                                    naslov=naslov_val.strip(),
                                    zaglavlje=zaglavlje_val.strip(),
                                )

                            kes_slika_ime = postojeci_obr.get("lokalna_slika") if je_izmena else ""
                            slika_drive_ime = postojeci_obr.get("slika_naziv", "") if je_izmena else ""
                            slika_id = postojeci_obr.get("slika_drive_id") if je_izmena else None
                            slika_link = postojeci_obr.get("slika_link", "") if je_izmena else ""

                            if preview_bytes is not None:
                                if je_izmena and postojeci_obr.get("slika_drive_id"):
                                    obrisi_sa_drive_ako_postoji(drive_service, postojeci_obr.get("slika_drive_id"))
                                slika_drive_ime = f"{baza_ime}_preview.jpg"
                                slika_id, slika_link = otpremi_fajl_na_drive(
                                    drive_service,
                                    obrasci_folder_id,
                                    preview_bytes,
                                    slika_drive_ime,
                                    "image/jpeg",
                                )
                                kes_slika_ime = f"{stavka_id}_preview.jpg"
                                (CACHE_DIR / kes_slika_ime).write_bytes(preview_bytes)

                            prvi_f = konacni_fajlovi[0] if konacni_fajlovi else {}

                            nova_stavka = {
                                "id": stavka_id,
                                "naslov": naslov_val.strip(),
                                "zaglavlje": zaglavlje_val.strip(),
                                "slika_naziv": slika_drive_ime,
                                "slika_drive_id": slika_id,
                                "slika_link": slika_link,
                                "lokalna_slika": kes_slika_ime,
                                "fajlovi": konacni_fajlovi,
                                "fajl_naziv": prvi_f.get("naziv", ""),
                                "fajl_drive_id": prvi_f.get("drive_id"),
                                "fajl_link": prvi_f.get("link", ""),
                            }

                            if je_izmena:
                                trenutni_obrasci = [
                                    nova_stavka if str(x.get("id")) == stavka_id else x
                                    for x in trenutni_obrasci
                                ]
                            else:
                                trenutni_obrasci.append(nova_stavka)

                            sacuvaj_meta_lokalno_i_drive(drive_service, obrasci_folder_id, trenutni_obrasci)
                            st.session_state["prikazi_formu_obrazac"] = False
                            st.session_state["edit_obrazac_id"] = None
                            st.success("Obrazac je uspešno sačuvan.")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Greška pri čuvanju obrasca: {e}")

st.markdown("---")

if not obrasci:
    st.info("Trenutno nema dodatih obrazaca.")
else:
    KOLONE_PO_REDU = 4
    for i in range(0, len(obrasci), KOLONE_PO_REDU):
        red = obrasci[i : i + KOLONE_PO_REDU]
        cols = st.columns(KOLONE_PO_REDU)
        for idx, obr in enumerate(red):
            obr_id = obr.get("id")
            fajlovi_lista = normalizuj_fajlove_obrasca(obr)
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

                    zaglavlje_tekst = (obr.get("zaglavlje") or "").strip()
                    natpis_dugmeta = f"👁️ {zaglavlje_tekst}" if zaglavlje_tekst else "👁️ Pregled"

                    if fajlovi_lista:
                        with st.popover(natpis_dugmeta, use_container_width=True):
                            st.caption("Izaberi format / fajl:")
                            for f_item in fajlovi_lista:
                                labela = f"{tip_fajla_labela(f_item.get('naziv'))} — {f_item.get('naziv', 'fajl')}"
                                st.link_button(
                                    labela,
                                    f_item["link"],
                                    use_container_width=True,
                                )
                            if obr.get("slika_link"):
                                st.link_button("🔗 Preview slika", obr["slika_link"], use_container_width=True)
                    elif obr.get("slika_link"):
                        st.link_button(natpis_dugmeta, obr["slika_link"], use_container_width=True)
                    else:
                        st.caption(zaglavlje_tekst or "Nema fajla")

                    if is_admin:
                        c_izmeni, c_obrisi = st.columns(2)
                        if c_izmeni.button(
                            "✏️ Izmeni",
                            key=f"izmeni_obr_{obr_id}",
                            use_container_width=True,
                        ):
                            st.session_state["edit_obrazac_id"] = obr_id
                            st.session_state["prikazi_formu_obrazac"] = True
                            st.rerun()

                        if c_obrisi.button(
                            "🗑️ Obriši",
                            key=f"obrisi_obr_{obr_id}",
                            use_container_width=True,
                        ):
                            obrisi_sa_drive_ako_postoji(drive_service, obr.get("slika_drive_id"))
                            for f_item in fajlovi_lista:
                                obrisi_sa_drive_ako_postoji(drive_service, f_item.get("drive_id"))
                            if putanja_slike.exists():
                                putanja_slike.unlink()
                            novi_spisak = [x for x in obrasci if str(x.get("id")) != str(obr_id)]
                            sacuvaj_meta_lokalno_i_drive(drive_service, obrasci_folder_id, novi_spisak)
                            if str(st.session_state.get("edit_obrazac_id")) == str(obr_id):
                                st.session_state["edit_obrazac_id"] = None
                                st.session_state["prikazi_formu_obrazac"] = False
                            st.rerun()
