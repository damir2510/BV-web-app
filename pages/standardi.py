import streamlit as st
import pandas as pd
import io
import re
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
from db_utils import run_query, execute_db

st.set_page_config(page_title="Standardi i Norme - BV Sistem", layout="wide")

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

kolone_check = run_query("SHOW COLUMNS FROM Dokumenti LIKE 'Link_dokumenta'")
if kolone_check.empty:
    execute_db("ALTER TABLE Dokumenti ADD COLUMN Link_dokumenta TEXT")

ROOT_DRIVE_FOLDER_ID = "13NlAHUkiZDB3Lm-1W9TOiU6WqZ3pib9P"

def get_drive_service():
    creds_dict = dict(st.secrets["gcp_service_account"])
    creds = service_account.Credentials.from_service_account_info(
        creds_dict, scopes=['https://googleapis.com']
    )
    return build('drive', 'v3', credentials=creds)

def odredi_ciljni_folder_i_dozvole(vrsta_dokumenta):
    v = str(vrsta_dokumenta).strip().lower()
    if "pravilnik" in v:
        return "Pravilnici", True
    elif "asocijacij" in v:
        return "Asocijacije", True
    else:
        return "Standardi", False

def get_or_create_folder(service, folder_name):
    query = f"name='{folder_name}' and '{ROOT_DRIVE_FOLDER_ID}' in parents and mimeType='application/vnd.google-apps.folder' and trashed=false"
    res = service.files().list(q=query, fields="files(id)").execute().get('files', [])
    if res:
        return res[0]['id']
    meta = {
        'name': folder_name,
        'mimeType': 'application/vnd.google-apps.folder',
        'parents': [ROOT_DRIVE_FOLDER_ID]
    }
    folder = service.files().create(body=meta, fields='id').execute()
    return folder.get('id')

def upload_dokument_na_drive(uploaded_file, vrsta_dok, broj_ime, naziv_dok):
    service = get_drive_service()
    folder_naziv, dozvoljen_download = odredi_ciljni_folder_i_dozvole(vrsta_dok)
    folder_id = get_or_create_folder(service, folder_naziv)

    cist_broj = re.sub(r'[^a-zA-Z0-9_-]', '_', str(broj_ime).strip())
    cist_naziv = re.sub(r'[^a-zA-Z0-9_-]', '_', str(naziv_dok).strip())[:50]
    ekst = uploaded_file.name.split('.')[-1] if '.' in uploaded_file.name else 'pdf'
    ime_fajla = f"{cist_broj}_{cist_naziv}.{ekst}"

    file_metadata = {
        'name': ime_fajla,
        'parents': [folder_id],
        'copyRequiresWriterPermission': not dozvoljen_download
    }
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

def normalizuj_tekst(tekst):
    if tekst is None or (isinstance(tekst, float) and pd.isna(tekst)):
        return ""
    s = str(tekst).lower().strip()
    zamene = {'č': 'c', 'ć': 'c', 'ž': 'z', 'š': 's', 'đ': 'dj'}
    for k, v in zamene.items():
        s = s.replace(k, v)
    return re.sub(r'[^a-z0-9]', '', s)
st.title("📜 Važeći standardi i norme")

df_dok = run_query("SELECT * FROM Dokumenti ORDER BY id DESC")
df_kul = run_query("SELECT * FROM Kulture ORDER BY Naziv_kulture ASC")
df_dk = run_query("SELECT * FROM Dokumenti_Kulture")

for key in ["f_kultura_naziv", "f_primena"]:
    if key not in st.session_state:
        st.session_state[key] = "Sve"
if "slobodna_pretraga_txt" not in st.session_state:
    st.session_state["slobodna_pretraga_txt"] = ""

def reset_filter(k):
    st.session_state[k] = "Sve"

def reset_all_filters():
    st.session_state["f_kultura_naziv"] = "Sve"
    st.session_state["f_primena"] = "Sve"
    st.session_state["slobodna_pretraga_txt"] = ""

def on_slobodna_pretraga_change():
    if st.session_state["slobodna_pretraga_txt"].strip():
        st.session_state["f_kultura_naziv"] = "Sve"
        st.session_state["f_primena"] = "Sve"

dok_kulture_mapa = {}
if not df_dk.empty and "dokument_id" in df_dk.columns:
    for dok_id, grupa in df_dk.groupby("dokument_id"):
        lista_k = sorted([str(x).strip() for x in grupa["Naziv_Kulture"].dropna().unique() if str(x).strip()])
        dok_kulture_mapa[int(dok_id)] = lista_k

if not df_dok.empty:
    df_dok["Broj_i_Naziv"] = (
        df_dok["Broj_Ime"].fillna("").astype(str).str.strip()
        + " — "
        + df_dok["Naziv"].fillna("").astype(str).str.strip()
    ).str.strip(" —")
    df_dok["Povezane_Kulture"] = df_dok["id"].apply(lambda x: dok_kulture_mapa.get(int(x), []))
    df_dok["Norm_Sve"] = df_dok.apply(
        lambda r: normalizuj_tekst(
            f"{r.get('Broj_Ime', '')} {r.get('Naziv', '')} {' '.join(r['Povezane_Kulture'])} {r.get('Primena', '')} {r.get('Obim', '')} {r.get('Opis_svrha', '')}"
        ),
        axis=1
    )

def primeni_ostale_filtere(df_ulaz, izuzmi_filter):
    if df_ulaz.empty:
        return df_ulaz
    res = df_ulaz.copy()
    if izuzmi_filter != "f_kultura_naziv" and st.session_state["f_kultura_naziv"] != "Sve":
        izbor = st.session_state["f_kultura_naziv"]
        if izbor.startswith("🌾 Kultura: "):
            k_trazeno = izbor.replace("🌾 Kultura: ", "", 1)
            res = res[res["Povezane_Kulture"].apply(lambda lst: k_trazeno in lst)]
        elif izbor.startswith("🔖 Dokument: "):
            d_trazeno = izbor.replace("🔖 Dokument: ", "", 1)
            res = res[res["Broj_i_Naziv"] == d_trazeno]
    if izuzmi_filter != "f_primena" and st.session_state["f_primena"] != "Sve":
        res = res[res["Primena"].fillna("").astype(str) == st.session_state["f_primena"]]
    return res
if is_admin:
    if "prikazi_formu_standard" not in st.session_state:
        st.session_state["prikazi_formu_standard"] = False
    if "edit_standard_id" not in st.session_state:
        st.session_state["edit_standard_id"] = None

    c_adm1, c_adm2 = st.columns([1.6, 4])
    if c_adm1.button("➕ Dodaj novi dokument / standard", type="primary", use_container_width=True):
        st.session_state["edit_standard_id"] = None
        st.session_state["prikazi_formu_standard"] = not st.session_state["prikazi_formu_standard"]

    if st.session_state["prikazi_formu_standard"]:
        edit_id = st.session_state["edit_standard_id"]
        postojeci_red = None
        postojece_kulture_dok = []

        if edit_id is not None and not df_dok.empty:
            match = df_dok[df_dok["id"] == edit_id]
            if not match.empty:
                postojeci_red = match.iloc[0]
                postojece_kulture_dok = dok_kulture_mapa.get(int(edit_id), [])

        postojece_obim_lista = sorted([str(x).strip() for x in df_dok["Obim"].dropna().unique() if str(x).strip()]) if not df_dok.empty and "Obim" in df_dok.columns else []
        postojece_primena_lista = sorted([str(x).strip() for x in df_dok["Primena"].dropna().unique() if str(x).strip()]) if not df_dok.empty and "Primena" in df_dok.columns else []

        with st.form("forma_standard_sve_tabele"):
            st.markdown(f"#### {'✏️ Izmena dokumenta' if postojeci_red is not None else '📥 Unos novog dokumenta (Standard / Pravilnik / Asocijacija)'}")
            st.caption("📁 **Standardi** -> folder *Standardi* (samo pregled) | **Pravilnici** -> folder *Pravilnici* (pregled + download) | **Asocijacije** -> folder *Asocijacije* (pregled + download)")

            r1_c1, r1_c2, r1_c3 = st.columns([1.5, 1.5, 2.5])
            vrste_predlozi = ["Standard", "Pravilnik", "Asocijacije"]
            if not df_dok.empty and "Vrsta_dokumenta" in df_dok.columns:
                for v in df_dok["Vrsta_dokumenta"].dropna().unique():
                    if str(v).strip() and str(v).strip() not in vrste_predlozi:
                        vrste_predlozi.append(str(v).strip())

            trenutna_vrsta = str(postojeci_red["Vrsta_dokumenta"]).strip() if postojeci_red is not None and pd.notna(postojeci_red["Vrsta_dokumenta"]) else "Standard"
            if trenutna_vrsta and trenutna_vrsta not in vrste_predlozi:
                vrste_predlozi.append(trenutna_vrsta)

            vrsta_val = r1_c1.selectbox(
                "Vrsta dokumenta *:",
                vrste_predlozi,
                index=vrste_predlozi.index(trenutna_vrsta) if trenutna_vrsta in vrste_predlozi else 0
            )
            broj_val = r1_c2.text_input("Broj / Oznaka * (Broj_Ime):", value=str(postojeci_red["Broj_Ime"]) if postojeci_red is not None and pd.notna(postojeci_red["Broj_Ime"]) else "")
            naziv_val = r1_c3.text_input("Naziv dokumenta *:", value=str(postojeci_red["Naziv"]) if postojeci_red is not None and pd.notna(postojeci_red["Naziv"]) else "")

            r2_c1, r2_c2, r2_c3, r2_c4 = st.columns([1, 1.2, 1.8, 1.8])
            verzija_val = r2_c1.text_input("Verzija:", value=str(postojeci_red["Verzija"]) if postojeci_red is not None and pd.notna(postojeci_red["Verzija"]) else "")
            status_opcije = ["Važeći", "Nevažeći"]
            trenutni_status = str(postojeci_red["Vazeci_Nevazeci"]) if postojeci_red is not None and pd.notna(postojeci_red["Vazeci_Nevazeci"]) else "Važeći"
            if trenutni_status not in status_opcije and trenutni_status.strip():
                status_opcije.append(trenutni_status)
            status_val = r2_c2.selectbox("Status:", status_opcije, index=status_opcije.index(trenutni_status) if trenutni_status in status_opcije else 0)

            trenutni_obim = str(postojeci_red["Obim"]).strip() if postojeci_red is not None and pd.notna(postojeci_red["Obim"]) else ""
            opcije_obim_form = ["-- Izaberi postojeći obim --"] + postojece_obim_lista
            idx_obim = opcije_obim_form.index(trenutni_obim) if trenutni_obim in opcije_obim_form else 0
            obim_sel = r2_c3.selectbox("Obim (iz postojećih):", opcije_obim_form, index=idx_obim)
            obim_novi = r2_c3.text_input("Ili upiši novi obim:", value="" if idx_obim > 0 else trenutni_obim)

            trenutna_primena = str(postojeci_red["Primena"]).strip() if postojeci_red is not None and pd.notna(postojeci_red["Primena"]) else ""
            opcije_primena_form = ["-- Izaberi postojeću primenu --"] + postojece_primena_lista
            idx_primena = opcije_primena_form.index(trenutna_primena) if trenutna_primena in opcije_primena_form else 0
            primena_sel = r2_c4.selectbox("Primena (iz postojećih):", opcije_primena_form, index=idx_primena)
            primena_nova = r2_c4.text_input("Ili upiši novu primenu:", value="" if idx_primena > 0 else trenutna_primena)

            r3_c1, r3_c2 = st.columns([1.5, 3.5])
            akr_opcije = ["Akreditovano", "Nije akreditovano"]
            trenutni_akr = str(postojeci_red["Akreditovan"]).strip() if postojeci_red is not None and pd.notna(postojeci_red["Akreditovan"]) else "Akreditovano"
            if trenutni_akr.lower() == "neakreditovano":
                trenutni_akr = "Nije akreditovano"
            if trenutni_akr not in akr_opcije and trenutni_akr:
                akr_opcije.append(trenutni_akr)
            akr_val = r3_c1.selectbox("Akreditacija:", akr_opcije, index=akr_opcije.index(trenutni_akr) if trenutni_akr in akr_opcije else 0)
            napomena_val = r3_c2.text_input("Napomena (opciono):", value=str(postojeci_red["Napomena"]) if postojeci_red is not None and pd.notna(postojeci_red["Napomena"]) else "")

            opis_val = st.text_area("Opis i svrha dokumenta (Opis_svrha) *:", value=str(postojeci_red["Opis_svrha"]) if postojeci_red is not None and pd.notna(postojeci_red["Opis_svrha"]) else "", height=80)

            trenutni_link = str(postojeci_red["Link_dokumenta"]).strip() if postojeci_red is not None and "Link_dokumenta" in postojeci_red and pd.notna(postojeci_red["Link_dokumenta"]) else ""
            f_c1, f_c2 = st.columns([2.5, 2.5])
            novi_fajl = f_c1.file_uploader("Priloži dokument (PDF, DOC, DOCX, XLS, XLSX):", type=["pdf", "doc", "docx", "xls", "xlsx"])
            rucni_link = f_c2.text_input("Ili ostavi/nalepi postojeći Google Drive link:", value=trenutni_link)

            st.markdown("**🌾 Povezivanje sa kulturama (tabela `Kulture` i `Dokumenti_Kulture`)**")
            sve_kulture_lista = df_kul["Naziv_kulture"].dropna().unique().tolist() if not df_kul.empty else []
            default_kul = [k for k in postojece_kulture_dok if k in sve_kulture_lista]

            k_c1, k_c2, k_c3 = st.columns([2.5, 1.5, 1.5])
            izabrane_kulture = k_c1.multiselect("Izaberi postojeće kulture:", sve_kulture_lista, default=default_kul)
            nova_kultura_naziv = k_c2.text_input("Ili dodaj novu kulturu:")
            nova_kultura_kat = k_c3.text_input("Kategorija / obim nove kulture:")

            b_save, b_cancel = st.columns(2)
            sacuvaj_std = b_save.form_submit_button("💾 Sačuvaj dokument i poveži tabele", type="primary", use_container_width=True)
            otkazi_std = b_cancel.form_submit_button("❌ Otkaži", use_container_width=True)
            if otkazi_std:
                st.session_state["prikazi_formu_standard"] = False
                st.session_state["edit_standard_id"] = None
                st.rerun()

            if sacuvaj_std:
                konacni_obim = obim_novi.strip() if obim_novi.strip() else (obim_sel if obim_sel != "-- Izaberi postojeći obim --" else "")
                konacna_primena = primena_nova.strip() if primena_nova.strip() else (primena_sel if primena_sel != "-- Izaberi postojeću primenu --" else "")

                if not vrsta_val.strip() or not broj_val.strip() or not naziv_val.strip():
                    st.error("Polja Vrsta dokumenta, Broj/Oznaka i Naziv su obavezna!")
                else:
                    konacni_link = rucni_link.strip()
                    if novi_fajl is not None:
                        with st.spinner("Otpremanje dokumenta na Google Drive..."):
                            try:
                                konacni_link = upload_dokument_na_drive(novi_fajl, vrsta_val, broj_val, naziv_val)
                            except Exception as e:
                                st.error(f"Greška pri otpremanju na Google Drive: {e}")
                                st.stop()

                    sve_odabrane_kulture = list(izabrane_kulture)
                    if nova_kultura_naziv.strip():
                        nk = nova_kultura_naziv.strip()
                        postoji_k = run_query("SELECT id FROM Kulture WHERE LOWER(TRIM(Naziv_kulture)) = LOWER(%s)", (nk,))
                        if postoji_k.empty:
                            execute_db(
                                "INSERT INTO Kulture (Naziv_kulture, Kategorija_obim) VALUES (%s, %s)",
                                (nk, nova_kultura_kat.strip() if nova_kultura_kat.strip() else "Ostalo")
                            )
                        if nk not in sve_odabrane_kulture:
                            sve_odabrane_kulture.append(nk)

                    if edit_id is None:
                        ok_dok = execute_db(
                            """INSERT INTO Dokumenti
                               (Vrsta_dokumenta, Broj_Ime, Naziv, Verzija, Vazeci_Nevazeci, Obim, Primena, Akreditovan, Opis_svrha, Napomena, Link_dokumenta)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                            (
                                vrsta_val.strip(), broj_val.strip(), naziv_val.strip(), verzija_val.strip(),
                                status_val, konacni_obim, konacna_primena, akr_val,
                                opis_val.strip(), napomena_val.strip(), konacni_link
                            )
                        )
                        novi_id_df = run_query("SELECT MAX(id) AS max_id FROM Dokumenti")
                        ciljni_dok_id = int(novi_id_df.iloc[0]["max_id"]) if not novi_id_df.empty and pd.notna(novi_id_df.iloc[0]["max_id"]) else None
                    else:
                        ok_dok = execute_db(
                            """UPDATE Dokumenti SET
                               Vrsta_dokumenta=%s, Broj_Ime=%s, Naziv=%s, Verzija=%s, Vazeci_Nevazeci=%s,
                               Obim=%s, Primena=%s, Akreditovan=%s, Opis_svrha=%s, Napomena=%s, Link_dokumenta=%s
                               WHERE id=%s""",
                            (
                                vrsta_val.strip(), broj_val.strip(), naziv_val.strip(), verzija_val.strip(),
                                status_val, konacni_obim, konacna_primena, akr_val,
                                opis_val.strip(), napomena_val.strip(), konacni_link, int(edit_id)
                            )
                        )
                        ciljni_dok_id = int(edit_id)

                    if ok_dok and ciljni_dok_id is not None:
                        execute_db("DELETE FROM Dokumenti_Kulture WHERE dokument_id = %s", (ciljni_dok_id,))
                        osvezene_kulture = run_query("SELECT id, Naziv_kulture FROM Kulture")
                        mapa_k_id = {
                            str(r["Naziv_kulture"]).strip().lower(): (int(r["id"]), str(r["Naziv_kulture"]).strip())
                            for _, r in osvezene_kulture.iterrows()
                        }
                        for k_naziv in sve_odabrane_kulture:
                            kljuc = k_naziv.strip().lower()
                            if kljuc in mapa_k_id:
                                k_id, tacan_naziv_k = mapa_k_id[kljuc]
                                execute_db(
                                    """INSERT INTO Dokumenti_Kulture (dokument_id, kultura_id, Broj_Dokumenta, Naziv_Kulture)
                                       VALUES (%s, %s, %s, %s)""",
                                    (ciljni_dok_id, k_id, broj_val.strip(), tacan_naziv_k)
                                )

                        st.session_state["prikazi_formu_standard"] = False
                        st.session_state["edit_standard_id"] = None
                        st.success("Dokument i sve veze su uspešno sačuvani!")
                        st.rerun()

st.markdown("---")
if df_dok.empty:
    st.info("Trenutno nema unetih dokumenata/standarda u bazi podataka.")
    st.stop()

# Opcije za spojeni filter (Kultura + Broj i Naziv)
sub_kn = primeni_ostale_filtere(df_dok, "f_kultura_naziv")
kulture_opcije = [f"🌾 Kultura: {k}" for k in sorted(list({k for lst in sub_kn["Povezane_Kulture"] for k in lst}))]
dokumenti_opcije = [f"🔖 Dokument: {n}" for n in sorted([n for n in sub_kn["Broj_i_Naziv"].dropna().astype(str).unique() if n.strip()])]
opcije_spojeni = kulture_opcije + dokumenti_opcije
if st.session_state["f_kultura_naziv"] != "Sve" and st.session_state["f_kultura_naziv"] not in opcije_spojeni:
    opcije_spojeni.insert(0, st.session_state["f_kultura_naziv"])

# Opcije za filter Primena
sub_p = primeni_ostale_filtere(df_dok, "f_primena")
opcije_primena = sorted([p for p in sub_p["Primena"].dropna().astype(str).unique() if p.strip()])
if st.session_state["f_primena"] != "Sve" and st.session_state["f_primena"] not in opcije_primena:
    opcije_primena.insert(0, st.session_state["f_primena"])

st.subheader("🔍 Pretraga i filtriranje")

col_f1, col_f2 = st.columns(2)

with col_f1:
    f1_in, f1_btn = st.columns([8, 1])
    f1_in.selectbox("🌾🔖 Kultura, broj ili naziv dokumenta:", ["Sve"] + opcije_spojeni, key="f_kultura_naziv")
    f1_btn.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
    f1_btn.button("✖", key="clr_kn", help="Obriši filter Kultura / Dokument", on_click=reset_filter, args=("f_kultura_naziv",), use_container_width=True)

with col_f2:
    f2_in, f2_btn = st.columns([8, 1])
    f2_in.selectbox("🧪 Primena:", ["Sve"] + opcije_primena, key="f_primena")
    f2_btn.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
    f2_btn.button("✖", key="clr_p", help="Obriši filter Primena", on_click=reset_filter, args=("f_primena",), use_container_width=True)

# Dugme za brisanje svih filtera odmah ispod filtera
st.button("🔄 Obriši sve filtere", on_click=reset_all_filters)

# Slobodna pretraga (automatski briše gornje filtere čim se nešto ukuca i prepoznaje npr. 'srpsiso')
st.text_input(
    "🔎 Slobodna pretraga (kucaj npr. 'srpsiso', 'SRPS ISO', kulturu, naziv... — automatski resetuje filtere):",
    key="slobodna_pretraga_txt",
    on_change=on_slobodna_pretraga_change
)

df_rez = primeni_ostale_filtere(df_dok, None)
upit_slobodan = normalizuj_tekst(st.session_state["slobodna_pretraga_txt"])
if upit_slobodan:
    df_rez = df_rez[df_rez["Norm_Sve"].str.contains(upit_slobodan, na=False)]

st.markdown("---")
st.subheader(f"📋 Pronađeni dokumenti ({len(df_rez)})")

if df_rez.empty:
    st.warning("Nema dokumenata koji odgovaraju izabranim filterima.")
else:
    for _, red in df_rez.iterrows():
        dok_id = int(red["id"])
        vrsta = str(red["Vrsta_dokumenta"]) if pd.notna(red["Vrsta_dokumenta"]) else "-"
        broj_naziv = str(red["Broj_i_Naziv"]) if pd.notna(red["Broj_i_Naziv"]) else "-"
        verzija = str(red["Verzija"]) if pd.notna(red["Verzija"]) and str(red["Verzija"]).strip() else "-"
        status = str(red["Vazeci_Nevazeci"]) if pd.notna(red["Vazeci_Nevazeci"]) and str(red["Vazeci_Nevazeci"]).strip() else "-"
        obim = str(red["Obim"]) if pd.notna(red["Obim"]) and str(red["Obim"]).strip() else "-"
        primena = str(red["Primena"]) if pd.notna(red["Primena"]) and str(red["Primena"]).strip() else "-"
        akreditovan_raw = str(red["Akreditovan"]).strip() if pd.notna(red["Akreditovan"]) and str(red["Akreditovan"]).strip() else "-"
        opis_svrha = str(red["Opis_svrha"]) if pd.notna(red["Opis_svrha"]) and str(red["Opis_svrha"]).strip() else "Nema unetog opisa svrhe."
        napomena = str(red["Napomena"]) if pd.notna(red["Napomena"]) and str(red["Napomena"]).strip() else ""
        link_dok = str(red["Link_dokumenta"]).strip() if "Link_dokumenta" in red and pd.notna(red["Link_dokumenta"]) else ""
        kulture_tagovi = ", ".join(red["Povezane_Kulture"]) if red["Povezane_Kulture"] else "Nije vezano za kulturu"

        _, dozvoljen_download = odredi_ciljni_folder_i_dozvole(vrsta)

        # Zelena tačkica za važeći, crvena za nevažeći
        st_low = status.lower()
        if "nevažeć" in st_low or "nevazec" in st_low:
            status_prikaz = f"🔴 {status}"
        elif "važeć" in st_low or "vazec" in st_low:
            status_prikaz = f"🟢 {status}"
        else:
            status_prikaz = status

        # Zelena slova za akreditovano, crvena slova za nije akreditovano
        akr_low = akreditovan_raw.lower()
        if "nije" in akr_low or "ne" == akr_low or "neakredit" in akr_low:
            tekst_akr = "Nije akreditovano" if "neakredit" in akr_low else akreditovan_raw
            akr_prikaz = f"<span style='color:#d93025; font-weight:bold;'>{tekst_akr}</span>"
        elif "akredit" in akr_low or "da" == akr_low:
            akr_prikaz = f"<span style='color:#188038; font-weight:bold;'>{akreditovan_raw}</span>"
        else:
            akr_prikaz = akreditovan_raw

        with st.container(border=True):
            cols = st.columns([1.1, 2.5, 0.7, 1.0, 1.0, 1.1, 1.1, 1.2, 0.5] if is_admin else [1.1, 2.7, 0.7, 1.0, 1.1, 1.2, 1.1, 1.2])
            cols[0].markdown(f"**Vrsta:**<br>{vrsta}", unsafe_allow_html=True)
            cols[1].markdown(f"**Broj i naziv:**<br>**{broj_naziv}**", unsafe_allow_html=True)
            cols[2].markdown(f"**Verzija:**<br>{verzija}", unsafe_allow_html=True)
            cols[3].markdown(f"**Status:**<br>{status_prikaz}", unsafe_allow_html=True)
            cols[4].markdown(f"**Obim:**<br>{obim}", unsafe_allow_html=True)
            cols[5].markdown(f"**Primena:**<br>{primena}", unsafe_allow_html=True)
            cols[6].markdown(f"**Akreditovan:**<br>{akr_prikaz}", unsafe_allow_html=True)

            with cols[7]:
                if link_dok.startswith("http"):
                    if dozvoljen_download:
                        b_v, b_d = st.columns(2)
                        b_v.link_button("👁️", link_dok, help="Pregled dokumenta", use_container_width=True)
                        b_d.link_button("⬇️", napravi_download_link(link_dok), help="Preuzmi dokument", use_container_width=True)
                    else:
                        st.link_button("👁️ Pregled", link_dok, help="Standard je dostupan samo za pregled", use_container_width=True)
                else:
                    st.caption("Nema fajla")

            if is_admin:
                with cols[8]:
                    if st.button("✏️", key=f"edit_std_{dok_id}", help="Izmeni dokument"):
                        st.session_state["edit_standard_id"] = dok_id
                        st.session_state["prikazi_formu_standard"] = True
                        st.rerun()

            st.markdown(f"**Opis / svrha:** {opis_svrha}")
            st.caption(f"🌾 Kulture: {kulture_tagovi}" + (f"  |  📝 Napomena: {napomena}" if napomena else ""))
