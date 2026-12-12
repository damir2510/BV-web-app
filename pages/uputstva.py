import io
import json
import os
import re
from datetime import datetime
import pandas as pd
import streamlit as st
from google.auth.transport.requests import Request
from google.oauth2 import service_account
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

from db_utils import execute_db, run_query
from pristup import NIVO_ADMIN_NAJVISI, NIVO_SARADNIK, proveri_pristup

st.set_page_config(page_title="Tehnička Uputstva - BV Sistem", layout="wide")
st.markdown("""
    <style>
        [data-testid="stSidebarNav"] ul { display: none; }
    </style>
""", unsafe_allow_html=True)

nivo = proveri_pristup(NIVO_SARADNIK)
is_admin = nivo >= NIVO_ADMIN_NAJVISI

ime_korisnika = st.session_state.get('ime_korisnika', 'Korisnik')

st.sidebar.markdown(f"👤 Prijavljeni: **{ime_korisnika}**")
if st.sidebar.button("🏠 Početna strana", use_container_width=True):
    st.switch_page("pages/pocetna.py")

execute_db("""
    CREATE TABLE IF NOT EXISTS uputstva_aparata (
        id INT AUTO_INCREMENT PRIMARY KEY,
        naziv_proizvodjac VARCHAR(255),
        naziv_fajla VARCHAR(255),
        link_dokumenta TEXT,
        datum_unosa VARCHAR(50),
        uneo VARCHAR(150)
    )
""")

ROOT_DRIVE_FOLDER_ID = os.getenv("GLAVNI_DRIVE_FOLDER_ID", "13NlAHUkiZDB3Lm-1W9TOiU6WqZ3pib9P")
SCOPES = ["https://www." + "googleapis." + "com/auth/drive"]


def get_drive_service():
    token_json_str = os.getenv("GOOGLE_TOKEN_JSON", "").strip()
    if token_json_str:
        info = json.loads(token_json_str)
        creds = Credentials.from_authorized_user_info(info, SCOPES)
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        return build("drive", "v3", credentials=creds)

    if "gcp_service_account" in st.secrets:
        creds_dict = dict(st.secrets["gcp_service_account"])
        creds = service_account.Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
        return build("drive", "v3", credentials=creds)

    raise RuntimeError("Nisu podešeni kredencijali za Google Drive (GOOGLE_TOKEN_JSON ili gcp_service_account).")


def get_or_create_uputstva_folder(service):
    query = (
        f"name='Uputstva' and '{ROOT_DRIVE_FOLDER_ID}' in parents "
        f"and mimeType='application/vnd.google-apps.folder' and trashed=false"
    )
    res = service.files().list(q=query, fields="files(id)").execute().get('files', [])
    if res:
        return res[0]['id']
    meta = {
        'name': 'Uputstva',
        'mimeType': 'application/vnd.google-apps.folder',
        'parents': [ROOT_DRIVE_FOLDER_ID]
    }
    folder = service.files().create(body=meta, fields='id').execute()
    return folder.get('id')


def upload_uputstvo_na_drive(uploaded_file, model_aparata, naziv_dok):
    service = get_drive_service()
    folder_id = get_or_create_uputstva_folder(service)
    cist_model = re.sub(r'[^a-zA-Z0-9_-]', '_', str(model_aparata).strip())
    cist_naziv = re.sub(r'[^a-zA-Z0-9_-]', '_', str(naziv_dok).strip())
    ekst = uploaded_file.name.split('.')[-1] if '.' in uploaded_file.name else 'pdf'
    ime_fajla = f"Uputstvo_{cist_model}_{cist_naziv}.{ekst}"

    file_metadata = {'name': ime_fajla, 'parents': [folder_id]}
    media = MediaIoBaseUpload(io.BytesIO(uploaded_file.getvalue()), mimetype=uploaded_file.type, resumable=True)
    fajl = service.files().create(body=file_metadata, media_body=media, fields='id, webViewLink').execute()
    service.permissions().create(fileId=fajl['id'], body={'type': 'anyone', 'role': 'reader'}).execute()
    return fajl.get('webViewLink')


st.title("📖 Tehnička i radna uputstva za aparate")

df_up = run_query("SELECT * FROM uputstva_aparata ORDER BY naziv_proizvodjac ASC, id DESC")
df_oprema = run_query(
    "SELECT DISTINCT naziv_proizvodjac FROM oprema "
    "WHERE naziv_proizvodjac IS NOT NULL AND TRIM(naziv_proizvodjac) != '' ORDER BY naziv_proizvodjac ASC"
)

if is_admin:
    if "prikazi_novo_uputstvo" not in st.session_state:
        st.session_state["prikazi_novo_uputstvo"] = False

    if st.button("➕ Dodaj novo uputstvo za aparat", type="primary"):
        st.session_state["prikazi_novo_uputstvo"] = not st.session_state["prikazi_novo_uputstvo"]

    if st.session_state["prikazi_novo_uputstvo"]:
        with st.form("form_novo_uputstvo"):
            st.markdown("#### 📤 Otpremanje novog korisničkog / tehničkog uputstva")
            postojece_vrste = df_oprema['naziv_proizvodjac'].dropna().tolist() if not df_oprema.empty else []
            if not df_up.empty and 'naziv_proizvodjac' in df_up.columns:
                for v in df_up['naziv_proizvodjac'].dropna().unique():
                    if v not in postojece_vrste:
                        postojece_vrste.append(v)
            postojece_vrste = sorted(list(set(postojece_vrste)))

            c1, c2 = st.columns(2)
            izabrana_vrsta = c1.selectbox(
                "Izaberi vrstu / model aparata iz baze:",
                ["-- Izaberi postojeći aparat --"] + postojece_vrste
            )
            nova_vrsta = c2.text_input("Ili upiši novu vrstu / model aparata (ako nije na listi):")

            naziv_dok = st.text_input(
                "Naziv fajla / uputstva * (npr. Korisničko uputstvo SRB, Kalibracija, Servisni priručnik):"
            )
            fajl_up = st.file_uploader(
                "Izaberi fajl uputstva * (PDF, DOCX, XLSX, JPG, PNG):",
                type=["pdf", "docx", "doc", "xlsx", "xls", "jpg", "jpeg", "png"]
            )

            b1, b2 = st.columns(2)
            sacuvaj = b1.form_submit_button("💾 Sačuvaj i otpremi na Google Drive", type="primary", use_container_width=True)
            otkazi = b2.form_submit_button("❌ Otkaži", use_container_width=True)

            if otkazi:
                st.session_state["prikazi_novo_uputstvo"] = False
                st.rerun()

            if sacuvaj:
                konacna_vrsta = (
                    nova_vrsta.strip()
                    if nova_vrsta.strip()
                    else (izabrana_vrsta if izabrana_vrsta != "-- Izaberi postojeći aparat --" else "")
                )
                if not konacna_vrsta:
                    st.error("Moraš izabrati postojeću vrstu aparata ili upisati novu!")
                elif not naziv_dok.strip():
                    st.error("Naziv fajla je obavezan!")
                elif fajl_up is None:
                    st.error("Moraš priložiti fajl uputstva!")
                else:
                    with st.spinner("Otpremanje uputstva na Google Drive..."):
                        try:
                            drive_link = upload_uputstvo_na_drive(fajl_up, konacna_vrsta, naziv_dok.strip())
                            danas = datetime.now().strftime("%d.%m.%Y.")
                            ok = execute_db(
                                "INSERT INTO uputstva_aparata (naziv_proizvodjac, naziv_fajla, link_dokumenta, datum_unosa, uneo) "
                                "VALUES (%s, %s, %s, %s, %s)",
                                (konacna_vrsta, naziv_dok.strip(), drive_link, danas, ime_korisnika)
                            )
                            if ok:
                                st.session_state["prikazi_novo_uputstvo"] = False
                                st.success(f"Uputstvo '{naziv_dok.strip()}' za aparat '{konacna_vrsta}' je uspešno sačuvano!")
                                st.rerun()
                        except Exception as e:
                            st.error(f"Greška pri otpremanju na Google Drive: {e}")

st.markdown("---")
if df_up.empty:
    st.info("Trenutno nema unetih uputstava u bazi podataka.")
    st.stop()

vrste_sa_uputstvima = sorted(df_up['naziv_proizvodjac'].dropna().unique().tolist())

col_f1, col_f2 = st.columns(2)
izbor_filter_vrste = col_f1.selectbox(
    "🔍 Filtriraj po vrsti aparata:",
    ["Sve vrste aparata"] + vrste_sa_uputstvima
)
pretraga_tekst = col_f2.text_input("🔎 Pretraži uputstva:", "").strip().lower()

df_filtrirano = df_up.copy()
if izbor_filter_vrste != "Sve vrste aparata":
    df_filtrirano = df_filtrirano[df_filtrirano['naziv_proizvodjac'] == izbor_filter_vrste]

if pretraga_tekst:
    df_filtrirano = df_filtrirano[
        df_filtrirano.astype(str).apply(lambda x: x.str.lower().str.contains(pretraga_tekst, na=False)).any(axis=1)
    ]

# Priprema tabele za prikaz (bez kolone id, datuma dodavanja i download kolone)
df_prikaz = df_filtrirano.copy()
kolone_za_izbaciti = ["id", "datum_unosa", "datum_dodavanja", "datum", "naziv_fajla"]
df_prikaz = df_prikaz.drop(columns=[c for c in kolone_za_izbaciti if c in df_prikaz.columns])

kolona_fajl = (
    "naziv_fajla"
    if "naziv_fajla" in df_prikaz.columns
    else ("naziv_uputstva" if "naziv_uputstva" in df_prikaz.columns else None)
)
kolona_link = (
    "link_dokumenta"
    if "link_dokumenta" in df_prikaz.columns
    else ("link_uputstva" if "link_uputstva" in df_prikaz.columns else None)
)

kolone_config = {}

if kolona_fajl and kolona_link:
    df_prikaz["Pregled"] = df_prikaz[kolona_link].apply(
        lambda u: str(u).strip() if str(u).strip().startswith("http") else ""
    )
    df_prikaz = df_prikaz.drop(columns=[kolona_link])
    kolone_config["Pregled"] = st.column_config.LinkColumn(
        "Pregled",
        display_text="👁️"
    )

st.subheader(f"📖 Uputstva ({len(df_prikaz)})")

st.dataframe(
    df_prikaz,
    use_container_width=True,
    hide_index=True,
    column_config=kolone_config
)

if is_admin and not df_filtrirano.empty:
    st.markdown("---")
    st.subheader("✏️ Izmena / Zamena fajla i Brisanje uputstva (Admin)")

    opcije_uputstva = {}
    mapa_redova = {}
    for _, r in df_filtrirano.iterrows():
        uid = int(r["id"])
        model_txt = str(r.get("naziv_proizvodjac") or "-")
        naziv_txt = str(r.get("naziv_uputstva") or r.get("naziv_fajla") or "-")
        kljuc = f"ID {uid} | {model_txt} — {naziv_txt}"
        opcije_uputstva[kljuc] = uid
        mapa_redova[uid] = r

    izabrano_kljuc = st.selectbox(
        "Izaberi uputstvo za izmenu ili brisanje:",
        list(opcije_uputstva.keys()),
        key="sel_edit_uputstva"
    )
    izabrani_uid = opcije_uputstva[izabrano_kljuc]
    stari_red = mapa_redova[izabrani_uid]

    stari_model = str(stari_red.get("naziv_proizvodjac") or "")
    stari_naziv = str(stari_red.get("naziv_uputstva") or stari_red.get("naziv_fajla") or "")
    stari_link = str(stari_red.get("link_dokumenta") or stari_red.get("link_uputstva") or "")

    with st.form("form_izmena_uputstva_admin"):
        c_ed1, c_ed2 = st.columns(2)
        novi_model_edit = c_ed1.text_input("Vrsta / model aparata *:", value=stari_model)
        novi_naziv_edit = c_ed2.text_input("Naziv uputstva *:", value=stari_naziv)

        novi_fajl_edit = st.file_uploader(
            "Zameni fajl novim (opciono — ostavi prazno ako zadržavaš postojeći fajl):",
            type=["pdf", "docx", "doc", "xlsx", "xls", "jpg", "jpeg", "png"]
        )

        potvrda_brisanja = st.checkbox("⚠️ Potvrđujem trajno brisanje ovog uputstva iz baze")

        b_ed1, b_ed2 = st.columns(2)
        sacuvaj_izmenu_up = b_ed1.form_submit_button("💾 Sačuvaj izmene", type="primary", use_container_width=True)
        obrisi_up_btn = b_ed2.form_submit_button("🗑️ Obriši uputstvo", use_container_width=True)

        if sacuvaj_izmenu_up:
            if not novi_model_edit.strip() or not novi_naziv_edit.strip():
                st.error("Aparat i naziv uputstva su obavezni!")
            else:
                konacni_link = stari_link
                if novi_fajl_edit is not None:
                    with st.spinner("Otpremanje novog fajla na Google Drive..."):
                        try:
                            konacni_link = upload_uputstvo_na_drive(
                                novi_fajl_edit, novi_model_edit.strip(), novi_naziv_edit.strip()
                            )
                        except Exception as e:
                            st.error(f"Greška pri slanju novog fajla na Drive: {e}")
                            st.stop()

                if "naziv_uputstva" in df_filtrirano.columns:
                    ok = execute_db(
                        "UPDATE uputstva_aparata SET naziv_proizvodjac=%s, naziv_uputstva=%s, link_dokumenta=%s WHERE id=%s",
                        (novi_model_edit.strip(), novi_naziv_edit.strip(), konacni_link, izabrani_uid)
                    )
                else:
                    ok = execute_db(
                        "UPDATE uputstva_aparata SET naziv_proizvodjac=%s, naziv_fajla=%s, link_dokumenta=%s WHERE id=%s",
                        (novi_model_edit.strip(), novi_naziv_edit.strip(), konacni_link, izabrani_uid)
                    )

                if ok:
                    st.success("✅ Uputstvo je uspešno ažurirano!")
                    st.rerun()
                else:
                    st.error("Greška pri upisu u bazu.")

        if obrisi_up_btn:
            if not potvrda_brisanja:
                st.warning("Prvo štikliraj potvrdu brisanja iznad!")
            else:
                ok = execute_db("DELETE FROM uputstva_aparata WHERE id = %s", (izabrani_uid,))
                if ok:
                    st.success("✅ Uputstvo je obrisano!")
                    st.rerun()
                else:
                    st.error("Greška pri brisanju iz baze.")
