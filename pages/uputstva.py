import streamlit as st
import pandas as pd
import io
import re
from datetime import datetime
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
from db_utils import run_query, execute_db

st.set_page_config(page_title="Tehnička Uputstva - BV Sistem", layout="wide")

st.markdown("""
    <style>
        [data-testid="stSidebarNav"] ul { display: none; }
    </style>
""", unsafe_allow_html=True)

if 'ulogovan' not in st.session_state or not st.session_state['ulogovan']:
    st.switch_page("glavna.py")
    st.stop()

is_admin = int(st.session_state.get('is_premium', 0)) == 1
ime_korisnika = st.session_state.get('ime_korisnika', 'Korisnik')

st.sidebar.markdown(f"👤 Prijavljeni: **{ime_korisnika}**")
if st.sidebar.button("🏠 Početna strana", use_container_width=True):
    st.switch_page("pages/pocetna.py")
if st.sidebar.button("⚙️ Oprema", use_container_width=True):
    st.switch_page("pages/oprema.py")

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

ROOT_DRIVE_FOLDER_ID = "13NlAHUkiZDB3Lm-1W9TOiU6WqZ3pib9P"

def get_drive_service():
    creds_dict = dict(st.secrets["gcp_service_account"])
    creds = service_account.Credentials.from_service_account_info(
        creds_dict, scopes=['https://googleapis.com']
    )
    return build('drive', 'v3', credentials=creds)

def get_or_create_uputstva_folder(service):
    query = f"name='Uputstva' and '{ROOT_DRIVE_FOLDER_ID}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false"
    res = service.files().list(q=query, fields="files(id)").execute().get('files', [])
    if res:
        return res['id']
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

def izvuci_file_id(link):
    if not link:
        return None
    m = re.search(r'/d/([a-zA-Z0-9_-]+)', str(link))
    if m:
        return m.group(1)
    m2 = re.search(r'id=([a-zA-Z0-9_-]+)', str(link))
    return m2.group(1) if m2 else None

def napravi_download_link(link):
    file_id = izvuci_file_id(link)
    if file_id:
        return f"https://google.com{file_id}"
    return str(link) if link else ""
st.title("📖 Tehnička i radna uputstva za aparate")

df_up = run_query("SELECT * FROM uputstva_aparata ORDER BY naziv_proizvodjac ASC, id DESC")
df_oprema = run_query("SELECT DISTINCT naziv_proizvodjac FROM oprema WHERE naziv_proizvodjac IS NOT NULL AND TRIM(naziv_proizvodjac) != '' ORDER BY naziv_proizvodjac ASC")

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

            naziv_dok = st.text_input("Naziv fajla / uputstva * (npr. Korisničko uputstvo SRB, Kalibracija, Servisni priručnik):")
            fajl_up = st.file_uploader("Izaberi fajl uputstva * (PDF, DOCX, XLSX, JPG, PNG):", type=["pdf", "docx", "doc", "xlsx", "xls", "jpg", "jpeg", "png"])

            b1, b2 = st.columns(2)
            sacuvaj = b1.form_submit_button("💾 Sačuvaj i otpremi na Google Drive", type="primary", use_container_width=True)
            otkazi = b2.form_submit_button("❌ Otkaži", use_container_width=True)

            if otkazi:
                st.session_state["prikazi_novo_uputstvo"] = False
                st.rerun()

            if sacuvaj:
                konacna_vrsta = nova_vrsta.strip() if nova_vrsta.strip() else (izabrana_vrsta if izabrana_vrsta != "-- Izaberi postojeći aparat --" else "")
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
                                "INSERT INTO uputstva_aparata (naziv_proizvodjac, naziv_fajla, link_dokumenta, datum_unosa, uneo) VALUES (%s, %s, %s, %s, %s)",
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

# Priprema tabele za prikaz (bez kolone id)
df_prikaz = df_filtrirano.copy()
if "id" in df_prikaz.columns:
    df_prikaz = df_prikaz.drop(columns=["id"])

kolona_fajl = "naziv_fajla" if "naziv_fajla" in df_prikaz.columns else ("naziv_uputstva" if "naziv_uputstva" in df_prikaz.columns else None)
kolona_link = "link_dokumenta" if "link_dokumenta" in df_prikaz.columns else ("link_uputstva" if "link_uputstva" in df_prikaz.columns else None)

kolone_config = {}

if kolona_fajl and kolona_link:
    # U kolonu naziv_fajla upisujemo link za pregled, a kroz display_text_regex prikazujemo samo tekst naziva
    def napravi_pregled_url(row):
        url = str(row.get(kolona_link, "")).strip()
        tekst = str(row.get(kolona_fajl, "Pregledaj")).strip()
        if url.startswith("http"):
            sep = "&" if "?" in url else "?"
            return f"{url}{sep}naziv_prikaz={tekst}"
        return tekst

    df_prikaz[kolona_fajl] = df_prikaz.apply(napravi_pregled_url, axis=1)
    df_prikaz[kolona_link] = df_prikaz[kolona_link].apply(napravi_download_link)

    kolone_config[kolona_fajl] = st.column_config.LinkColumn(
        "naziv_fajla (Pregled)",
        display_text=r"naziv_prikaz=(.*)$"
    )
    kolone_config[kolona_link] = st.column_config.LinkColumn(
        "link_dokumenta (Download)",
        display_text="⬇️ Preuzmi"
    )

st.subheader(f"📖 Uputstva ({len(df_prikaz)})")

st.dataframe(
    df_prikaz,
    use_container_width=True,
    hide_index=True,
    column_config=kolone_config
)
