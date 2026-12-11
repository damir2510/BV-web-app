import io
import json
import os
import re
import pandas as pd
import streamlit as st
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

from db_utils import execute_db, run_query
from pristup import NIVO_ADMIN_NAJVISI, NIVO_SARADNIK, proveri_pristup

st.set_page_config(page_title="Standardi i Norme - BV Sistem", layout="wide")

st.markdown("""
    <style>
        [data-testid="stSidebarNav"] ul { display: none; }

        /* Pojačan desni i horizontalni klizač */
        ::-webkit-scrollbar {
            width: 16px !important;
            height: 16px !important;
        }
        ::-webkit-scrollbar-track {
            background: rgba(148, 163, 184, 0.25) !important;
            border-radius: 8px !important;
        }
        ::-webkit-scrollbar-thumb {
            background: rgba(100, 116, 139, 0.85) !important;
            border-radius: 8px !important;
            border: 3px solid rgba(148, 163, 184, 0.25) !important;
        }
        ::-webkit-scrollbar-thumb:hover {
            background: rgba(71, 85, 105, 0.98) !important;
        }
        * {
            scrollbar-width: auto;
            scrollbar-color: rgba(100, 116, 139, 0.85) rgba(148, 163, 184, 0.25);
        }

        /* Zbijeniji vertikalni razmaci i kompaktnija dugmad unutar kartice */
        div[data-testid="stVerticalBlockBorderWrapper"] {
            padding-top: 0.45rem !important;
            padding-bottom: 0.45rem !important;
            margin-bottom: 0.45rem !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] div[data-testid="stVerticalBlock"] {
            gap: 0.12rem !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] div[data-testid="stHorizontalBlock"] {
            margin-bottom: 0px !important;
            padding-bottom: 0px !important;
            gap: 0.3rem !important;
            align-items: center !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] a[data-testid="stBaseLinkButton-secondary"],
        div[data-testid="stVerticalBlockBorderWrapper"] button[data-testid="stBaseButton-secondary"] {
            min-height: 1.85rem !important;
            height: 1.85rem !important;
            padding: 0.1rem 0.45rem !important;
            font-size: 0.82rem !important;
            line-height: 1.1 !important;
        }
        .std-jedan-red {
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            line-height: 1.2;
            font-size: 0.92rem;
            margin: 0 !important;
            padding: 0 !important;
        }
        .std-red-tekst {
            margin: 1px 0 !important;
            padding: 0 !important;
            line-height: 1.22 !important;
            font-size: 0.92rem;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] div[data-testid="stCaptionContainer"] {
            margin-top: 1px !important;
            margin-bottom: 0px !important;
            line-height: 1.2 !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] div[data-testid="stCaptionContainer"] p {
            margin: 0 !important;
            line-height: 1.2 !important;
            font-size: 0.82rem !important;
        }
    </style>
""", unsafe_allow_html=True)

nivo = proveri_pristup(NIVO_SARADNIK)
is_admin = nivo >= NIVO_ADMIN_NAJVISI

ime_korisnika = st.session_state.get('ime_korisnika', 'Korisnik')

st.sidebar.markdown(f"👤 Prijavljeni: **{ime_korisnika}**")
if st.sidebar.button("🏠 Početna strana", use_container_width=True):
    st.switch_page("pages/pocetna.py")

kolone_check = run_query("SHOW COLUMNS FROM Dokumenti LIKE 'Link_dokumenta'")
if kolone_check.empty:
    execute_db("ALTER TABLE Dokumenti ADD COLUMN Link_dokumenta TEXT")

GLAVNI_DRIVE_FOLDER_ID = os.getenv("GLAVNI_DRIVE_FOLDER_ID", "13NlAHUkiZDB3Lm-1W9TOiU6WqZ3pib9P")
SCOPES = ["https://www." + "googleapis." + "com/auth/drive"]


def get_drive_service():
    token_json_str = os.getenv("GOOGLE_TOKEN_JSON", "").strip()
    if not token_json_str:
        return None
    info = json.loads(token_json_str)
    creds = Credentials.from_authorized_user_info(info, SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return build("drive", "v3", credentials=creds)


def odredi_ciljni_folder_i_dozvole(vrsta_dokumenta):
    v = str(vrsta_dokumenta).strip().lower()
    if "pravilnik" in v:
        return "Pravilnici", True
    elif "asocijacij" in v:
        return "Asocijacije", True
    elif "uputstv" in v:
        return "Uputstva", True
    elif "procedur" in v:
        return "Procedure", True
    else:
        return "Standardi", False


def get_or_create_folder(service, folder_name):
    query = (
        f"name = '{folder_name}' and '{GLAVNI_DRIVE_FOLDER_ID}' in parents "
        f"and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    )
    res = service.files().list(q=query, fields="files(id)").execute().get("files", [])
    if res:
        return next(iter(res)).get("id")
    meta = {
        "name": folder_name,
        "mimeType": "application/vnd.google-apps.folder",
        "parents": [GLAVNI_DRIVE_FOLDER_ID]
    }
    folder = service.files().create(body=meta, fields="id").execute()
    return folder.get("id")


def upload_dokument_na_drive(uploaded_file, vrsta_dok, broj_ime, naziv_dok=""):
    service = get_drive_service()
    if not service:
        raise RuntimeError("GOOGLE_TOKEN_JSON nije podešen na Railway-u.")

    folder_naziv, dozvoljen_download = odredi_ciljni_folder_i_dozvole(vrsta_dok)
    folder_id = get_or_create_folder(service, folder_naziv)

    cist_broj = re.sub(r'[^a-zA-Z0-9_-]', '_', str(broj_ime).strip())
    cist_naziv = re.sub(r'[^a-zA-Z0-9_-]', '_', str(naziv_dok).strip())[:50]
    ekst = uploaded_file.name.split('.')[-1] if '.' in uploaded_file.name else 'pdf'
    ime_fajla = f"{cist_broj}_{cist_naziv}.{ekst}" if cist_naziv else f"{cist_broj}.{ekst}"

    file_metadata = {
        "name": ime_fajla,
        "parents": [folder_id],
        "copyRequiresWriterPermission": not dozvoljen_download
    }
    media = MediaIoBaseUpload(
        io.BytesIO(uploaded_file.getvalue()),
        mimetype=uploaded_file.type or "application/octet-stream",
        resumable=False
    )
    fajl = service.files().create(body=file_metadata, media_body=media, fields="id, webViewLink").execute()
    service.permissions().create(fileId=fajl["id"], body={"type": "anyone", "role": "reader"}).execute()
    return fajl.get("webViewLink")


def normalizuj_tekst(tekst):
    if tekst is None or (isinstance(tekst, float) and pd.isna(tekst)):
        return ""
    s = str(tekst).lower().strip()
    zamene = {'č': 'c', 'ć': 'c', 'ž': 'z', 'š': 's', 'đ': 'dj'}
    for k, v in zamene.items():
        s = s.replace(k, v)
    return re.sub(r'[^a-z0-9]', '', s)


SINONIMI_PRETRAGA = {
    # Opšte grupe i stočna hrana
    "zitarice": ["psenica", "kukuruz", "jecam", "ovas", "zob", "raz", "tritikale", "sirak", "proso", "heljda", "zitaric"],
    "zitarica": ["psenica", "kukuruz", "jecam", "ovas", "zob", "raz", "tritikale", "sirak", "proso", "zitaric"],
    "uljarice": ["suncokret", "soja", "uljanarepica", "repica", "lan", "uljaric"],
    "uljarica": ["suncokret", "soja", "uljanarepica", "repica", "lan", "uljaric"],
    "stocna": ["stocnahrana", "hranazazivotinje", "jecam", "kukuruz", "sacm", "pogac", "mekinj"],
    "stocni": ["jecam", "kukuruz", "stocnahrana", "hranazazivotinje"],
    "stocno": ["stocnahrana", "hranazazivotinje", "jecam", "kukuruz"],
    "stocnahrana": ["hranazazivotinje", "sacm", "pogac", "mekinj", "krmiv"],
    "krmivo": ["stocnahrana", "hranazazivotinje", "sacm", "pogac"],
    "krmiva": ["stocnahrana", "hranazazivotinje", "sacm", "pogac"],
    "sacma": ["sacm", "pogac", "soj", "suncokret", "repic", "hranazazivotinje"],
    "pogaca": ["pogac", "sacm", "soj", "suncokret", "repic", "hranazazivotinje"],
    "merkantilna": ["psenica", "kukuruz", "soja", "suncokret", "jecam"],
    "merkantilni": ["kukuruz", "jecam", "psenica", "suncokret"],
    "merkantilno": ["zrno", "psenica", "kukuruz", "soja", "suncokret"],

    # Pšenica
    "merkantilnapsenica": ["psenica"],
    "hlebnapsenica": ["psenica"],
    "tvrdapsenica": ["durumpsenica", "durum", "psenica"],
    "durum": ["durumpsenica", "psenica"],
    "spelta": ["psenica", "spelt"],

    # Kukuruz
    "merkantilnikukuruz": ["kukuruz"],
    "stocnikukuruz": ["kukuruz", "stocnahrana", "hranazazivotinje"],
    "kokicar": ["kukuruzkokicar", "kukuruz"],
    "secerac": ["kukuruzsecerac", "kukuruz"],

    # Ječam
    "stocnijecam": ["jecam", "stocnahrana", "hranazazivotinje"],
    "pivskijecam": ["jecam", "slad"],
    "ozimijecam": ["jecam"],
    "jarijecam": ["jecam"],

    # Ostale žitarice
    "zob": ["ovas", "zob"],
    "ovas": ["ovas", "zob"],
    "raz": ["raz", "tritikale"],
    "tritikale": ["tritikale", "psenica", "raz"],
    "sirak": ["sirak", "hranazazivotinje"],
    "proso": ["proso"],

    # Uljarice (Suncokret, Soja, Uljana repica)
    "repica": ["uljanarepica", "repic"],
    "uljanarepica": ["uljanarepica", "repic"],
    "sojinozrno": ["soja"],
    "sojinasacma": ["soja", "sacm", "pogac", "hranazazivotinje"],
    "suncokretovasacma": ["suncokret", "sacm", "pogac", "hranazazivotinje"],
    "visokooleinski": ["suncokret"],
    "linolni": ["suncokret"],
}


def poklapa_se_sa_upitom(norm_tekst_reda, sirov_upit):
    if not sirov_upit:
        return True
    delovi = [normalizuj_tekst(d) for d in sirov_upit.split() if normalizuj_tekst(d)]
    if not delovi:
        return True

    spojen_upit = "".join(delovi)
    if spojen_upit in SINONIMI_PRETRAGA:
        return any(s in norm_tekst_reda for s in SINONIMI_PRETRAGA[spojen_upit])

    def proveri_jedan_pojam(pojam):
        kandidati = [pojam] + SINONIMI_PRETRAGA.get(pojam, [])
        if any(k in norm_tekst_reda for k in kandidati):
            return True
        if len(pojam) >= 6:
            for i in range(3, len(pojam) - 2):
                levi, desni = pojam[:i], pojam[i:]
                l_kand = [levi] + SINONIMI_PRETRAGA.get(levi, [])
                d_kand = [desni] + SINONIMI_PRETRAGA.get(desni, [])
                if any(lk in norm_tekst_reda for lk in l_kand) and any(dk in norm_tekst_reda for dk in d_kand):
                    return True
        return False

    return all(proveri_jedan_pojam(deo) for deo in delovi)


def formatiraj_status(val):
    s = str(val or "").strip()
    if not s or s == "-":
        return "-"
    sl = s.lower()
    if "nevažeć" in sl or "nevazec" in sl:
        return f"🔴 {s}"
    if "važeć" in sl or "vazec" in sl:
        return f"🟢 {s}"
    return f"⚪ {s}"


def formatiraj_akreditaciju(val):
    s = str(val or "").strip().lower()
    if not s or s == "-":
        return "-"
    if any(k in s for k in ["nisu", "nije", "neakredit"]) or s in {"ne", "0", "false", "no"}:
        return "🔴 Ne"
    if "akredit" in s or s in {"da", "1", "true", "yes"}:
        return "🟢 Da"
    return f"⚪ {val}"


st.title("📜 Važeći standardi i norme")

df_dok = run_query("SELECT * FROM Dokumenti ORDER BY id DESC")
df_kul = run_query("SELECT * FROM Kulture ORDER BY Naziv_kulture ASC")
df_dk = run_query("SELECT * FROM Dokumenti_Kulture")
df_kat = run_query("SELECT id, naziv FROM Kategorija ORDER BY naziv ASC")
postojece_kategorije_lista = (
    [str(x).strip() for x in df_kat["naziv"].dropna().unique() if str(x).strip()]
    if df_kat is not None and not df_kat.empty
    else []
)

if not df_dok.empty:
    def rang_statusa(val):
        s = str(val).strip().lower() if pd.notna(val) else ""
        if "nevažeć" in s or "nevazec" in s:
            return 1
        if "važeć" in s or "vazec" in s:
            return 0
        return 2

    def rang_vrste(val):
        v = str(val).strip().lower() if pd.notna(val) else ""
        if "pravilnik" in v:
            return 0
        if "standard" in v:
            return 1
        if "asocijacij" in v:
            return 2
        if "uputstv" in v:
            return 3
        if "procedur" in v:
            return 4
        return 5

    def rang_akreditacije(val):
        a = str(val).strip().lower() if pd.notna(val) else ""
        if "nisu" in a or "nije" in a or "ne" == a or "neakredit" in a:
            return 1
        if "akredit" in a or "da" == a:
            return 0
        return 2

    df_dok["_sort_status"] = df_dok["Vazeci_Nevazeci"].apply(rang_statusa)
    df_dok["_sort_vrsta"] = df_dok["Vrsta_dokumenta"].apply(rang_vrste)
    df_dok["_sort_akr"] = df_dok["Akreditovan"].apply(rang_akreditacije)
    df_dok = df_dok.sort_values(
        by=["_sort_status", "_sort_vrsta", "_sort_akr", "Broj_Ime", "id"],
        ascending=[True, True, True, True, False]
    ).drop(columns=["_sort_status", "_sort_vrsta", "_sort_akr"]).reset_index(drop=True)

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
            f"{r.get('Vrsta_dokumenta', '')} {r.get('Broj_Ime', '')} {r.get('Naziv', '')} {' '.join(r['Povezane_Kulture'])} {r.get('Primena', '')} {r.get('Obim', '')} {r.get('Verzija', '')} {r.get('Vazeci_Nevazeci', '')} {r.get('Akreditovan', '')} {r.get('Opis_svrha', '')} {r.get('Napomena', '')}"
        ),
        axis=1
    )

if is_admin:
    if "prikazi_formu_standard" not in st.session_state:
        st.session_state["prikazi_formu_standard"] = False
    if "edit_standard_id" not in st.session_state:
        st.session_state["edit_standard_id"] = None

    c_adm1, c_adm2 = st.columns([1.8, 4])
    if c_adm1.button("➕ Dodaj novi dokument pojedinačno", type="primary", use_container_width=True):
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

        postojece_obim_lista = postojece_kategorije_lista
        postojece_primena_lista = (
            sorted([str(x).strip() for x in df_dok["Primena"].dropna().unique() if str(x).strip()])
            if not df_dok.empty and "Primena" in df_dok.columns
            else []
        )

        with st.form("forma_standard_sve_tabele"):
            st.markdown(f"#### {'✏️ Izmena dokumenta' if postojeci_red is not None else '📥 Unos novog dokumenta'}")

            r1_c1, r1_c2, r1_c3 = st.columns([1.5, 1.5, 2.5])
            vrste_predlozi = ["Standard", "Pravilnik", "Asocijacije", "Uputstvo", "Procedura"]
            if not df_dok.empty and "Vrsta_dokumenta" in df_dok.columns:
                for v in df_dok["Vrsta_dokumenta"].dropna().unique():
                    if str(v).strip() and str(v).strip() not in vrste_predlozi:
                        vrste_predlozi.append(str(v).strip())

            trenutna_vrsta = (
                str(postojeci_red["Vrsta_dokumenta"]).strip()
                if postojeci_red is not None and pd.notna(postojeci_red["Vrsta_dokumenta"])
                else "Standard"
            )
            if trenutna_vrsta and trenutna_vrsta not in vrste_predlozi:
                vrste_predlozi.append(trenutna_vrsta)

            vrsta_val = r1_c1.selectbox(
                "Vrsta dokumenta *:",
                vrste_predlozi,
                index=vrste_predlozi.index(trenutna_vrsta) if trenutna_vrsta in vrste_predlozi else 0
            )
            broj_val = r1_c2.text_input(
                "Broj / Oznaka * (Broj_Ime):",
                value=str(postojeci_red["Broj_Ime"]) if postojeci_red is not None and pd.notna(postojeci_red["Broj_Ime"]) else ""
            )
            naziv_val = r1_c3.text_input(
                "Naziv dokumenta *:",
                value=str(postojeci_red["Naziv"]) if postojeci_red is not None and pd.notna(postojeci_red["Naziv"]) else ""
            )

            r2_c1, r2_c2, r2_c3, r2_c4 = st.columns([1, 1.2, 1.8, 1.8])
            verzija_val = r2_c1.text_input(
                "Verzija:",
                value=str(postojeci_red["Verzija"]) if postojeci_red is not None and pd.notna(postojeci_red["Verzija"]) else ""
            )
            status_opcije = ["Važeći", "Nevažeći"]
            trenutni_status = (
                str(postojeci_red["Vazeci_Nevazeci"])
                if postojeci_red is not None and pd.notna(postojeci_red["Vazeci_Nevazeci"])
                else "Važeći"
            )
            if trenutni_status not in status_opcije and trenutni_status.strip():
                status_opcije.append(trenutni_status)
            status_val = r2_c2.selectbox(
                "Status:",
                status_opcije,
                index=status_opcije.index(trenutni_status) if trenutni_status in status_opcije else 0
            )

            trenutni_obim = (
                str(postojeci_red["Obim"]).strip()
                if postojeci_red is not None and pd.notna(postojeci_red["Obim"])
                else ""
            )
            opcije_obim_form = ["-- Izaberi postojeći obim --"] + postojece_obim_lista
            if trenutni_obim and trenutni_obim not in opcije_obim_form:
                opcije_obim_form.append(trenutni_obim)
            idx_obim = opcije_obim_form.index(trenutni_obim) if trenutni_obim in opcije_obim_form else 0
            obim_sel = r2_c3.selectbox("Obim (iz postojećih):", opcije_obim_form, index=idx_obim)
            obim_novi = r2_c3.text_input("Ili upiši novi obim:", value="" if idx_obim > 0 else trenutni_obim)

            trenutna_primena = (
                str(postojeci_red["Primena"]).strip()
                if postojeci_red is not None and pd.notna(postojeci_red["Primena"])
                else ""
            )
            opcije_primena_form = ["-- Izaberi postojeću primenu --"] + postojece_primena_lista
            if trenutna_primena and trenutna_primena not in opcije_primena_form:
                opcije_primena_form.append(trenutna_primena)
            idx_primena = opcije_primena_form.index(trenutna_primena) if trenutna_primena in opcije_primena_form else 0
            primena_sel = r2_c4.selectbox("Primena (iz postojećih):", opcije_primena_form, index=idx_primena)
            primena_nova = r2_c4.text_input("Ili upiši novu primenu:", value="" if idx_primena > 0 else trenutna_primena)

            r3_c1, r3_c2 = st.columns([1.5, 3.5])
            akr_opcije = ["Akreditovano", "Nisu akreditovani"]
            trenutni_akr = (
                str(postojeci_red["Akreditovan"]).strip()
                if postojeci_red is not None and pd.notna(postojeci_red["Akreditovan"])
                else "Akreditovano"
            )
            if trenutni_akr.lower() in ("neakreditovano", "nije akreditovano"):
                trenutni_akr = "Nisu akreditovani"
            if trenutni_akr not in akr_opcije and trenutni_akr:
                akr_opcije.append(trenutni_akr)
            akr_val = r3_c1.selectbox(
                "Akreditacija:",
                akr_opcije,
                index=akr_opcije.index(trenutni_akr) if trenutni_akr in akr_opcije else 0
            )
            napomena_val = r3_c2.text_input(
                "Napomena (opciono):",
                value=str(postojeci_red["Napomena"]) if postojeci_red is not None and pd.notna(postojeci_red["Napomena"]) else ""
            )

            opis_val = st.text_area(
                "Opis i svrha dokumenta (Opis_svrha):",
                value=str(postojeci_red["Opis_svrha"]) if postojeci_red is not None and pd.notna(postojeci_red["Opis_svrha"]) else "",
                height=80
            )

            trenutni_link = (
                str(postojeci_red["Link_dokumenta"]).strip()
                if postojeci_red is not None and "Link_dokumenta" in postojeci_red and pd.notna(postojeci_red["Link_dokumenta"])
                else ""
            )
            f_c1, f_c2 = st.columns([2.5, 2.5])
            novi_fajl = f_c1.file_uploader(
                "Prevuci ili izaberi fajl (ima prednost nad linkom):",
                type=["pdf", "doc", "docx", "xls", "xlsx"]
            )
            rucni_link = f_c2.text_input("Postojeći / ručni link (veb adresa):", value=trenutni_link)

            st.markdown("**🌾 Povezivanje sa kulturama (tabela `Kulture` i `Dokumenti_Kulture`)**")
            sve_kulture_lista = df_kul["Naziv_kulture"].dropna().unique().tolist() if not df_kul.empty else []
            default_kul = [k for k in postojece_kulture_dok if k in sve_kulture_lista]

            k_c1, k_c2, k_c3 = st.columns([2.5, 1.5, 1.5])
            izabrane_kulture = k_c1.multiselect("Izaberi postojeće kulture:", sve_kulture_lista, default=default_kul)
            nova_kultura_naziv = k_c2.text_input("Ili dodaj novu kulturu:")
            opcije_kat_kul = ["-- Izaberi kategoriju --"] + postojece_kategorije_lista
            nova_kultura_kat_sel = k_c3.selectbox("Kategorija / obim (iz postojećih):", opcije_kat_kul, index=0)
            nova_kultura_kat_txt = k_c3.text_input("Ili upiši novu kategoriju:")

            b_save, b_cancel = st.columns(2)
            sacuvaj_std = b_save.form_submit_button("💾 Sačuvaj izmene", type="primary", use_container_width=True)
            otkazi_std = b_cancel.form_submit_button("❌ Otkaži", use_container_width=True)

            if otkazi_std:
                st.session_state["prikazi_formu_standard"] = False
                st.session_state["edit_standard_id"] = None
                st.rerun()

            if sacuvaj_std:
                konacni_obim = (
                    obim_novi.strip()
                    if obim_novi.strip()
                    else (obim_sel if obim_sel != "-- Izaberi postojeći obim --" else "")
                )
                konacna_primena = (
                    primena_nova.strip()
                    if primena_nova.strip()
                    else (primena_sel if primena_sel != "-- Izaberi postojeću primenu --" else "")
                )
                konacna_kat_kul = (
                    nova_kultura_kat_txt.strip()
                    if nova_kultura_kat_txt.strip()
                    else (nova_kultura_kat_sel if nova_kultura_kat_sel != "-- Izaberi kategoriju --" else "Ostalo")
                )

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

                    if konacni_obim:
                        execute_db("INSERT IGNORE INTO Kategorija (naziv) VALUES (%s)", (konacni_obim,))

                    sve_odabrane_kulture = list(izabrane_kulture)
                    if nova_kultura_naziv.strip():
                        nk = nova_kultura_naziv.strip()
                        execute_db("INSERT IGNORE INTO Kategorija (naziv) VALUES (%s)", (konacna_kat_kul,))
                        postoji_k = run_query("SELECT id FROM Kulture WHERE LOWER(TRIM(Naziv_kulture)) = LOWER(%s)", (nk,))
                        if postoji_k.empty:
                            execute_db(
                                "INSERT INTO Kulture (Naziv_kulture, Kategorija_obim) VALUES (%s, %s)",
                                (nk, konacna_kat_kul)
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
                        ciljni_dok_id = (
                            int(novi_id_df.iloc[0]["max_id"])
                            if not novi_id_df.empty and pd.notna(novi_id_df.iloc[0]["max_id"])
                            else None
                        )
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

if "f_primena_dok" not in st.session_state:
    st.session_state["f_primena_dok"] = "Sve"
if "pretraga_dok_txt" not in st.session_state:
    st.session_state["pretraga_dok_txt"] = ""

c_pretraga, c_primena = st.columns([3, 1.5])
sirov_upit = c_pretraga.text_input(
    "🔎 Pretraga (npr. 'ječam', 'stočni ječam', 'srpsiso', broj, naziv...):",
    key="pretraga_dok_txt"
).strip()

df_nakon_teksta = df_dok[df_dok["Norm_Sve"].apply(lambda t: poklapa_se_sa_upitom(t, sirov_upit))] if sirov_upit else df_dok.copy()

opcije_primena = sorted([p for p in df_nakon_teksta["Primena"].dropna().astype(str).unique() if p.strip()])
if st.session_state["f_primena_dok"] != "Sve" and st.session_state["f_primena_dok"] not in opcije_primena:
    st.session_state["f_primena_dok"] = "Sve"

izabrana_primena = c_primena.selectbox("🧪 Filter Primena:", ["Sve"] + opcije_primena, key="f_primena_dok")

df_rez = df_nakon_teksta.copy()
if izabrana_primena != "Sve":
    df_rez = df_rez[df_rez["Primena"].fillna("").astype(str) == izabrana_primena]

st.markdown("---")
st.subheader(f"📋 Pronađeni dokumenti ({len(df_rez)})")

if df_rez.empty:
    st.warning("Nema dokumenata koji odgovaraju pretrazi.")
else:
    for _, red in df_rez.iterrows():
        dok_id = int(red["id"])
        vrsta = str(red["Vrsta_dokumenta"]).strip() if pd.notna(red["Vrsta_dokumenta"]) and str(red["Vrsta_dokumenta"]).strip() else "-"
        broj_raw = str(red["Broj_Ime"]).strip() if pd.notna(red["Broj_Ime"]) else ""
        naziv_raw = str(red["Naziv"]).strip() if pd.notna(red["Naziv"]) else ""
        broj_naziv = str(red["Broj_i_Naziv"]).strip() if pd.notna(red["Broj_i_Naziv"]) and str(red["Broj_i_Naziv"]).strip() else "-"
        verzija = str(red["Verzija"]).strip() if pd.notna(red["Verzija"]) and str(red["Verzija"]).strip() else "-"
        status = str(red["Vazeci_Nevazeci"]).strip() if pd.notna(red["Vazeci_Nevazeci"]) and str(red["Vazeci_Nevazeci"]).strip() else "-"
        obim = str(red["Obim"]).strip() if pd.notna(red["Obim"]) and str(red["Obim"]).strip() else "-"
        primena = str(red["Primena"]).strip() if pd.notna(red["Primena"]) and str(red["Primena"]).strip() else "-"
        akreditovan_raw = str(red["Akreditovan"]).strip() if pd.notna(red["Akreditovan"]) and str(red["Akreditovan"]).strip() else "-"
        opis_svrha = str(red["Opis_svrha"]).strip() if pd.notna(red["Opis_svrha"]) and str(red["Opis_svrha"]).strip() else "Nema unetog opisa svrhe."
        napomena = str(red["Napomena"]).strip() if pd.notna(red["Napomena"]) and str(red["Napomena"]).strip() else ""
        link_dok = str(red["Link_dokumenta"]).strip() if "Link_dokumenta" in red and pd.notna(red["Link_dokumenta"]) else ""
        kulture_tagovi = ", ".join(red["Povezane_Kulture"]) if red["Povezane_Kulture"] else "Nije vezano za kulturu"

        status_prikaz = formatiraj_status(status)
        akr_prikaz = formatiraj_akreditaciju(akreditovan_raw)

        with st.container(border=True):
            cols = (
                st.columns([1.0, 2.25, 1.35, 1.2, 1.2, 0.42])
                if is_admin
                else st.columns([1.05, 2.35, 1.4, 1.25, 1.25])
            )
            cols[0].markdown(f"<div class='std-jedan-red'><b>{vrsta}</b></div>", unsafe_allow_html=True)
            cols[1].markdown(f"<div class='std-jedan-red'><b>Verzija:</b> {verzija}</div>", unsafe_allow_html=True)
            cols[2].markdown(f"<div class='std-jedan-red'><b>Status:</b> {status_prikaz}</div>", unsafe_allow_html=True)
            cols[3].markdown(f"<div class='std-jedan-red'><b>Akreditovan:</b> {akr_prikaz}</div>", unsafe_allow_html=True)

            with cols[4]:
                if link_dok.startswith("http"):
                    st.link_button("👁️ Pregled", link_dok, help="Pregled dokumenta", use_container_width=True)
                else:
                    if is_admin:
                        brzi_fajl = st.file_uploader(
                            "Prevuci fajl",
                            type=["pdf", "doc", "docx", "xls", "xlsx"],
                            key=f"drop_dok_{dok_id}",
                            label_visibility="collapsed"
                        )
                        if brzi_fajl is not None:
                            with st.spinner("Otpremanje..."):
                                try:
                                    novi_link = upload_dokument_na_drive(brzi_fajl, vrsta, broj_raw, naziv_raw)
                                    execute_db("UPDATE Dokumenti SET Link_dokumenta = %s WHERE id = %s", (novi_link, dok_id))
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"Greška: {e}")
                    else:
                        st.caption("Nema fajla")

            if is_admin:
                with cols[5]:
                    if st.button("✏️", key=f"edit_std_{dok_id}", help="Izmeni dokument", use_container_width=True):
                        st.session_state["edit_standard_id"] = dok_id
                        st.session_state["prikazi_formu_standard"] = True
                        st.rerun()

            st.markdown(f"<div class='std-red-tekst'><b>Obim:</b> {obim} &nbsp;&nbsp;&nbsp; <b>Primena:</b> {primena}</div>", unsafe_allow_html=True)
            st.markdown(f"<div class='std-red-tekst'><b>Naziv:</b> {broj_naziv}</div>", unsafe_allow_html=True)
            st.markdown(f"<div class='std-red-tekst'><b>Opis / svrha:</b> {opis_svrha}</div>", unsafe_allow_html=True)
            st.caption(f"🌾 Obuhvata: {kulture_tagovi}" + (f"  |  📝 Napomena: {napomena}" if napomena else ""))
