import streamlit as st
import pandas as pd
from db_utils import run_query, execute_db
from pristup import proveri_pristup, NIVO_SARADNIK, NIVO_ADMIN_NAJVISI

st.set_page_config(page_title="Dodaj / izmeni kulture - BV Sistem", layout="wide")

st.markdown("""
    <style>
        [data-testid="stSidebarNav"] ul { display: none; }
    </style>
""", unsafe_allow_html=True)

nivo = proveri_pristup(NIVO_SARADNIK)
is_admin = nivo >= NIVO_ADMIN_NAJVISI

ime_korisnika = st.session_state.get("ime_korisnika", "Korisnik")
st.sidebar.markdown(f"👤 Prijavljeni: **{ime_korisnika}**")
if st.sidebar.button("🏠 Početna strana", use_container_width=True):
    st.switch_page("pages/pocetna.py")

if not is_admin:
    st.warning("Ova stranica je dostupna samo administratorima.")
    st.stop()

# Osiguraj da kolona Vidljiva postoji u tabeli Kulture (1 = vidi se u nalozima, 0 = ne vidi se)
kol_vidljiva = run_query("SHOW COLUMNS FROM Kulture LIKE 'Vidljiva'")
if kol_vidljiva is None or kol_vidljiva.empty:
    execute_db("ALTER TABLE Kulture ADD COLUMN Vidljiva TINYINT(1) NOT NULL DEFAULT 1")

st.title("🌾 Dodaj / izmeni kulture")
st.caption("Upravljanje kulturama, kategorijama (`Kategorija`) i vidljivošću u nalozima (`1` = Vidi se u nalozima, `0` = Ne vidi se u nalozima).")

df_kat = run_query("SELECT id, naziv FROM Kategorija ORDER BY naziv ASC")
lista_kategorija = (
    [str(x).strip() for x in df_kat["naziv"].dropna().unique() if str(x).strip()]
    if df_kat is not None and not df_kat.empty
    else []
)

df_kul = run_query("SELECT * FROM Kulture ORDER BY Naziv_kulture ASC")

# --- 1. DODAVANJE NOVE KULTURE ---
st.markdown("### ➕ Dodaj novu kulturu")
with st.form("forma_nova_kultura", clear_on_submit=True):
    c1, c2, c3, c4 = st.columns([2.0, 1.8, 1.8, 1.4])
    naziv_nove = c1.text_input("Naziv kulture *:")
    kat_sel = c2.selectbox("Kategorija (iz postojećih):", ["-- Izaberi kategoriju --"] + lista_kategorija)
    kat_nova = c2.text_input("Ili upiši novu kategoriju:")
    vidljiva_nova_label = c3.selectbox(
        "Vidljiva u nalozima:",
        ["1 — Vidi se u nalozima", "0 — Ne vidi se u nalozima"],
        index=0
    )
    sacuvaj_novu = c4.form_submit_button("💾 Sačuvaj kulturu", type="primary", use_container_width=True)

    if sacuvaj_novu:
        nk = naziv_nove.strip()
        konacna_kat = (
            kat_nova.strip()
            if kat_nova.strip()
            else (kat_sel if kat_sel != "-- Izaberi kategoriju --" else "Ostalo")
        )
        vidljiva_val = 1 if vidljiva_nova_label.startswith("1") else 0

        if not nk:
            st.error("Naziv kulture je obavezan!")
        else:
            if konacna_kat:
                execute_db("INSERT IGNORE INTO Kategorija (naziv) VALUES (%s)", (konacna_kat,))
            postoji = run_query("SELECT id FROM Kulture WHERE LOWER(TRIM(Naziv_kulture)) = LOWER(%s)", (nk,))
            if postoji is not None and not postoji.empty:
                st.warning(f"Kultura **{nk}** već postoji u tabeli `Kulture`. Možeš je izmeniti ispod.")
            else:
                ok = execute_db(
                    "INSERT INTO Kulture (Naziv_kulture, Kategorija_obim, Vidljiva) VALUES (%s, %s, %s)",
                    (nk, konacna_kat, vidljiva_val)
                )
                if ok:
                    st.success(f"Dodata kultura **{nk}** (kategorija: **{konacna_kat}**, Vidljiva: **{vidljiva_val}**).")
                    st.rerun()

st.markdown("---")

# --- 2. IZMENA POSTOJEĆIH KULTURA ---
st.markdown("### ✏️ Izmeni postojeće kulture")
if df_kul is None or df_kul.empty:
    st.info("Trenutno nema kultura u tabeli `Kulture`.")
else:
    pretraga_k = st.text_input("🔎 Filtriraj kulture po nazivu ili kategoriji:", "").strip().lower()
    df_prikaz = df_kul.copy()
    if pretraga_k:
        df_prikaz = df_prikaz[
            df_prikaz["Naziv_kulture"].fillna("").astype(str).str.lower().str.contains(pretraga_k, na=False)
            | df_prikaz["Kategorija_obim"].fillna("").astype(str).str.lower().str.contains(pretraga_k, na=False)
        ]

    for _, red in df_prikaz.iterrows():
        kid = int(red["id"])
        knaziv = str(red["Naziv_kulture"]).strip()
        tkat = (
            str(red["Kategorija_obim"]).strip()
            if "Kategorija_obim" in red and pd.notna(red["Kategorija_obim"]) and str(red["Kategorija_obim"]).strip()
            else ""
        )
        tvid = int(red["Vidljiva"]) if "Vidljiva" in red and pd.notna(red["Vidljiva"]) else 1

        opcije_k = ["-- Izaberi kategoriju --"] + lista_kategorija
        if tkat and tkat not in opcije_k:
            opcije_k.append(tkat)
        idx_k = opcije_k.index(tkat) if tkat in opcije_k else 0

        with st.container(border=True):
            col_n, col_k, col_kt, col_v, col_b = st.columns([2.0, 1.8, 1.8, 1.5, 1.0])
            col_n.markdown(f"**{knaziv}**")
            izab_k = col_k.selectbox("Kategorija:", opcije_k, index=idx_k, key=f"kat_sel_{kid}", label_visibility="collapsed")
            novi_kt = col_kt.text_input("Nova kategorija:", value="", placeholder="Nova kategorija...", key=f"kat_txt_{kid}", label_visibility="collapsed")
            vid_sel = col_v.selectbox(
                "Vidljiva:",
                ["1 — Vidi se u nalozima", "0 — Ne vidi se u nalozima"],
                index=0 if tvid == 1 else 1,
                key=f"vid_sel_{kid}",
                label_visibility="collapsed"
            )
            if col_b.button("💾 Sačuvaj", key=f"save_kul_{kid}", use_container_width=True):
                final_kat = (
                    novi_kt.strip()
                    if novi_kt.strip()
                    else (izab_k if izab_k != "-- Izaberi kategoriju --" else tkat)
                )
                final_vid = 1 if vid_sel.startswith("1") else 0
                if final_kat:
                    execute_db("INSERT IGNORE INTO Kategorija (naziv) VALUES (%s)", (final_kat,))
                ok_u = execute_db(
                    "UPDATE Kulture SET Kategorija_obim = %s, Vidljiva = %s WHERE id = %s",
                    (final_kat, final_vid, kid)
                )
                if ok_u:
                    st.success(f"Sačuvano za **{knaziv}**.")
                    st.rerun()
