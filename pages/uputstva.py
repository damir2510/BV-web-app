import streamlit as st
import pandas as pd
import io
import re
from datetime import datetime
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload, MediaIoBaseDownload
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
        naziv_uputstva VARCHAR(255),
        link_uputstva TEXT,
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

def preuzmi_fajl_sa_drivea(file_id):
    service = get_drive_service()
    meta = service.files().get(fileId=file_id, fields="name, mimeType").execute()
    request = service.files().get_media(fileId=file_id)
    fh = io.BytesIO()
    downloader = MediaIoBaseDownload(fh, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    return fh.getvalue(), meta.get("name", "uputstvo.pdf"), meta.get("mimeType", "application/octet-stream")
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

            naziv_dok = st.text_input("Naziv dokumenta / uputstva * (npr. Korisničko uputstvo SRB, Kalibracija, Servisni priručnik):")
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
                    st.error("Naziv uputstva je obavezan!")
                elif fajl_up is None:
                    st.error("Moraš priložiti fajl uputstva!")
                else:
                    with st.spinner("Otpremanje uputstva na Google Drive..."):
                        try:
                            drive_link = upload_uputstvo_na_drive(fajl_up, konacna_vrsta, naziv_dok.strip())
                            danas = datetime.now().strftime("%d.%m.%Y.")
                            ok = execute_db(
                                "INSERT INTO uputstva_aparata (naziv_proizvodjac, naziv_uputstva, link_uputstva, datum_unosa, uneo) VALUES (%s, %s, %s, %s, %s)",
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

st.subheader(f"📋 Vrste aparata sa dostupnim uputstvima ({len(vrste_sa_uputstvima)})")

pregled_vrsta = (
    df_up.groupby('naziv_proizvodjac', dropna=False)
    .size()
    .reset_index(name='Broj uputstava')
    .rename(columns={'naziv_proizvodjac': 'Vrsta / Model aparata'})
)
st.dataframe(pregled_vrsta, use_container_width=True, hide_index=True)

col_f1, col_f2 = st.columns([2, 2])
izbor_filter_vrste = col_f1.selectbox(
    "🔍 Filtriraj po vrsti aparata:",
    ["Sve vrste aparata"] + vrste_sa_uputstvima
)
pretraga_tekst = col_f2.text_input("🔎 Pretraži po nazivu uputstva ili bilo kojoj koloni:", "").strip().lower()

df_filtrirano = df_up.copy()
if izbor_filter_vrste != "Sve vrste aparata":
    df_filtrirano = df_filtrirano[df_filtrirano['naziv_proizvodjac'] == izbor_filter_vrste]

if pretraga_tekst:
    df_filtrirano = df_filtrirano[
        df_filtrirano.astype(str).apply(lambda x: x.str.lower().str.contains(pretraga_tekst, na=False)).any(axis=1)
    ]

st.subheader(f"🗂️ Kompletna lista uputstava ({len(df_filtrirano)})")

kolone_config = {}
if "link_uputstva" in df_filtrirano.columns:
    kolone_config["link_uputstva"] = st.column_config.LinkColumn("Link ka dokumentu", display_text="🌐 Otvori na Drive-u")

st.dataframe(
    df_filtrirano,
    use_container_width=True,
    hide_index=True,
    column_config=kolone_config
)

st.subheader("👁️ Pregled i preuzimanje pojedinačnog uputstva")

for idx, red in df_filtrirano.iterrows():
    vrsta = red.get('naziv_proizvodjac', 'Nepoznato')
    naziv = red.get('naziv_uputstva', 'Uputstvo')
    link = red.get('link_uputstva', '')
    datum = red.get('datum_unosa', '')
    uneo = red.get('uneo', '')
    red_id = red.get('id')

    with st.container(border=True):
        c_info, c_view, c_dl, c_del = st.columns([4, 1.5, 1.8, 1.2] if is_admin else [4.5, 1.8, 2.2, 0.1])
        with c_info:
            st.markdown(f"**{vrsta}** — {naziv}")
            detalji = []
            if datum:
                detalji.append(f"Datum: {datum}")
            if uneo:
                detalji.append(f"Uneo: {uneo}")
            if detalji:
                st.caption(" | ".join(detalji))

        with c_view:
            if link and str(link).startswith("http"):
                st.link_button("👁️ Pregledaj", str(link), use_container_width=True)
            else:
                st.caption("Nema linka")

        with c_dl:
            file_id = izvuci_file_id(link)
            if file_id:
                dl_key = f"dl_ready_{red_id}_{idx}"
                if dl_key not in st.session_state:
                    if st.button("⬇️ Pripremi skidanje", key=f"prep_{red_id}_{idx}", use_container_width=True):
                        try:
                            with st.spinner("Preuzimanje sa Drive-a..."):
                                bajtovi, ime_f, mime_t = preuzmi_fajl_sa_drivea(file_id)
                                st.session_state[dl_key] = (bajtovi, ime_f, mime_t)
                                st.rerun()
                        except Exception as e:
                            st.error(f"Greška: {e}")
                else:
                    bajtovi, ime_f, mime_t = st.session_state[dl_key]
                    st.download_button(
                        label="💾 Preuzmi fajl",
                        data=bajtovi,
                        file_name=ime_f,
                        mime=mime_t,
                        key=f"save_{red_id}_{idx}",
                        type="primary",
                        use_container_width=True
                    )
            elif link and str(link).startswith("http"):
                st.link_button("⬇️ Preuzmi", str(link), use_container_width=True)

        if is_admin:
            with c_del:
                if st.button("🗑️ Obriši", key=f"del_up_{red_id}_{idx}", use_container_width=True):
                    if execute_db("DELETE FROM uputstva_aparata WHERE id = %s", (int(red_id),)):
                        st.success("Uputstvo je obrisano iz evidencije.")
                        st.rerun()
