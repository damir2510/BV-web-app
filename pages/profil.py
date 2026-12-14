import streamlit as st
import pandas as pd
import re
from db_utils import run_query, execute_db
from pristup import (
    proveri_pristup,
    naziv_uloge,
    ULOGE_MAPA,
    NIVO_GOST,
    NIVO_ADMIN_NAJVISI,
)

st.set_page_config(page_title="Moj profil i zaposleni - BV Sistem", layout="wide")

st.markdown("""
    <style>
        [data-testid="stSidebarNav"] ul { display: none; }
    </style>
""", unsafe_allow_html=True)

proveri_pristup(NIVO_GOST)

ime_korisnika = st.session_state.get('ime_korisnika', '')
user_id = st.session_state.get('user_id') or st.session_state.get('korisnik_id') or st.session_state.get('zaposleni_id')

def ocisti_srpska_slova(tekst):
    zamene = {'č': 'c', 'ć': 'c', 'ž': 'z', 'š': 's', 'đ': 'dj',
              'Č': 'C', 'Ć': 'C', 'Ž': 'Z', 'Š': 'S', 'Đ': 'Dj'}
    for k, v in zamene.items():
        tekst = tekst.replace(k, v)
    return tekst

def formatiraj_telefon(tel_raw):
    if not tel_raw or not str(tel_raw).strip():
        return ""
    s = re.sub(r'[\s\-\/\(\)]', '', str(tel_raw).strip())
    if s.startswith("00381"):
        return "+381" + s[5:]
    if s.startswith("0") and len(s) >= 8:
        return "+381" + s[1:]
    if s.startswith("381") and not s.startswith("+"):
        return "+" + s
    return s

def generisi_inicijale_i_korisnicko(ime_prezime, postojeca_kor_imena):
    cisto = ocisti_srpska_slova(ime_prezime.strip())
    delovi = [re.sub(r'[^a-zA-Z0-9]', '', d) for d in cisto.split() if re.sub(r'[^a-zA-Z0-9]', '', d)]

    if not delovi:
        inicijali = "XX"
        baza_user = "korisnik"
    elif len(delovi) == 1:
        inicijali = delovi[0][:2].upper()
        baza_user = delovi[0].lower()
    else:
        inicijali = (delovi[0][0] + delovi[-1][0]).upper()
        baza_user = f"{delovi[0][0].lower()}{delovi[-1].lower()}"

    konacni_user = baza_user
    brojac = 2
    postojeci_set = {str(u).strip().lower() for u in postojeca_kor_imena if pd.notna(u)}
    while konacni_user.lower() in postojeci_set:
        konacni_user = f"{baza_user}{brojac}"
        brojac += 1

    return inicijali, konacni_user

st.sidebar.markdown(f"👤 Prijavljeni: **{ime_korisnika}**")
if st.sidebar.button("🏠 Početna strana", use_container_width=True):
    st.switch_page("pages/pocetna.py")

st.title("👤 Moj profil")

df_svi = run_query("SELECT * FROM zaposleni ORDER BY aktivan DESC, is_premium DESC, ime_prezime ASC")
df_regioni = run_query("SELECT naziv FROM regioni WHERE aktivan = 1 ORDER BY naziv ASC")
lista_regiona_baza = (
    df_regioni["naziv"].dropna().astype(str).str.strip().tolist()
    if (df_regioni is not None and not df_regioni.empty and "naziv" in df_regioni.columns)
    else []
)

if df_svi.empty:
    st.error("Nije moguće učitati podatke iz tabele zaposleni.")
    st.stop()

df_user = pd.DataFrame()
if user_id is not None:
    df_user = df_svi[df_svi["id"] == int(user_id)]

if df_user.empty and ime_korisnika:
    df_user = df_svi[
        (df_svi["ime_prezime"].fillna("").astype(str).str.strip() == str(ime_korisnika).strip())
        | (df_svi["korisnicko_ime"].fillna("").astype(str).str.strip() == str(ime_korisnika).strip())
    ]

if df_user.empty:
    st.error("Nije moguće pronaći podatke za trenutno prijavljenog korisnika.")
    st.stop()

korisnik = df_user.iloc[0]
stvarni_id = int(korisnik["id"])
trenutni_nivo_korisnika = int(korisnik["is_premium"] if pd.notna(korisnik["is_premium"]) else 0)
is_admin = trenutni_nivo_korisnika >= NIVO_ADMIN_NAJVISI

trenutna_lozinka_baza = str(korisnik["lozinka"]) if pd.notna(korisnik["lozinka"]) else ""
trenutni_telefon = str(korisnik["telefon"]) if pd.notna(korisnik["telefon"]) else ""
moj_region = (
    str(korisnik["region"]).strip()
    if ("region" in korisnik and pd.notna(korisnik["region"]) and str(korisnik["region"]).
