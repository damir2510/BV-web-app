import re
import pandas as pd
import streamlit as st

from db_utils import execute_db, run_query
from pristup import NIVO_ADMIN_NAJVISI, NIVO_SARADNIK, proveri_pristup

st.set_page_config(page_title="Baza klijenata - BV Sistem", layout="wide")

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

execute_db("""
    CREATE TABLE IF NOT EXISTS klijenti (
        id INT AUTO_INCREMENT PRIMARY KEY,
        klijent VARCHAR(255) NOT NULL,
        mesto VARCHAR(255),
        grupacija VARCHAR(255),
        adresa VARCHAR(255),
        email VARCHAR(255),
        filijala INT NULL
    )
""")


def val_str(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "-"
    s = str(v).strip()
    return "-" if not s or s.lower() == "none" else s


def je_filijala_jedan(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return False
    return str(val).strip().lower() in {"1", "1.0", "true", "da"}


def normalizuj_tekst(tekst):
    if tekst is None or (isinstance(tekst, float) and pd.isna(tekst)):
        return ""
    s = str(tekst).lower().strip()
    for k, v in {"č": "c", "ć": "c", "ž": "z", "š": "s", "đ": "dj"}.items():
        s = s.replace(k, v)
    return re.sub(r"\s+", " ", s)


st.title("🏢 Baza klijenata")

df_kl = run_query(
    "SELECT id, klijent, mesto, grupacija, adresa, email, filijala FROM klijenti ORDER BY klijent ASC, mesto ASC, id DESC"
)
if df_kl is None:
    df_kl = pd.DataFrame()

if is_admin:
    if "prikazi_formu_klijent" not in st.session_state:
        st.session_state["prikazi_formu_klijent"] = False
    if "edit_klijent_id" not in st.session_state:
        st.session_state["edit_klijent_id"] = None

    c_adm1, c_adm2 = st.columns([1.6, 4.4])
    if c_adm1.button("➕ Dodaj klijenta", type="primary", use_container_width=True):
        st.session_state["edit_klijent_id"] = None
        st.session_state["prikazi_formu_klijent"] = not st.session_state["prikazi_formu_klijent"]

    if st.session_state["prikazi_formu_klijent"]:
        edit_id = st.session_state["edit_klijent_id"]
        red_edit = None
        if edit_id is not None and not df_kl.empty and "id" in df_kl.columns:
            m = df_kl[df_kl["id"] == int(edit_id)]
            if not m.empty:
                red_edit = m.iloc[0]

        with st.form("forma_klijent_admin"):
            st.markdown(f"#### {'✏️ Izmena klijenta' if red_edit is not None else '📥 Novi klijent'}")

            fc1, fc2, fc3 = st.columns([2.2, 1.8, 1.8])
            klijent_init = str(red_edit.get("klijent") or "") if red_edit is not None else ""
            mesto_init = str(red_edit.get("mesto") or "") if red_edit is not None else ""
            grupacija_init = str(red_edit.get("grupacija") or "") if red_edit is not None else ""

            klijent_unos = fc1.text_input("Naziv klijenta *:", value=klijent_init)
            mesto_unos = fc2.text_input("Mesto *:", value=mesto_init)
            grupacija_unos = fc3.text_input("Grupacija:", value=grupacija_init)

            fc4, fc5, fc6 = st.columns([2.2, 2.0, 1.6])
            adresa_init = str(red_edit.get("adresa") or "") if red_edit is not None else ""
            email_init = str(red_edit.get("email") or "") if red_edit is not None else ""
            fil_init = je_filijala_jedan(red_edit.get("filijala")) if red_edit is not None else False

            adresa_unos = fc4.text_input("Adresa:", value=adresa_init)
            email_unos = fc5.text_input("Email:", value=email_init)
            with fc6:
                st.markdown("<div style='margin-top: 24px;'></div>", unsafe_allow_html=True)
                filijala_unos = st.checkbox("Glavna filijala (1)", value=fil_init)

            obrisi_potvrda = False
            if red_edit is not None:
                obrisi_potvrda = st.checkbox("⚠️ Potvrđujem trajno brisanje ovog zapisa iz baze")

            b1, b2, b3 = st.columns([2, 2, 1.5])
            sacuvaj_btn = b1.form_submit_button("💾 Sačuvaj", type="primary", use_container_width=True)
            obrisi_btn = b2.form_submit_button("🗑️ Obriši", use_container_width=True) if red_edit is not None else False
            otkazi_btn = b3.form_submit_button("❌ Otkaži", use_container_width=True)

            if otkazi_btn:
                st.session_state["prikazi_formu_klijent"] = False
                st.session_state["edit_klijent_id"] = None
                st.rerun()

            if sacuvaj_btn:
                if not klijent_unos.strip() or not mesto_unos.strip():
                    st.error("Polja Naziv klijenta i Mesto su obavezna.")
                else:
                    fil_val = 1 if filijala_unos else None
                    grp_val = grupacija_unos.strip() or None
                    adr_val = adresa_unos.strip() or None
                    eml_val = email_unos.strip() or None

                    if red_edit is None:
                        ok = execute_db(
                            """INSERT INTO klijenti (klijent, mesto, grupacija, adresa, email, filijala)
                               VALUES (%s, %s, %s, %s, %s, %s)""",
                            (klijent_unos.strip(), mesto_unos.strip(), grp_val, adr_val, eml_val, fil_val),
                        )
                    else:
                        ok = execute_db(
                            """UPDATE klijenti
                               SET klijent = %s, mesto = %s, grupacija = %s, adresa = %s, email = %s, filijala = %s
                               WHERE id = %s""",
                            (klijent_unos.strip(), mesto_unos.strip(), grp_val, adr_val, eml_val, fil_val, int(edit_id)),
                        )
                    if ok:
                        st.session_state["prikazi_formu_klijent"] = False
                        st.session_state["edit_klijent_id"] = None
                        st.success("Podaci o klijentu su sačuvani.")
                        st.rerun()
                    else:
                        st.error("Greška pri čuvanju u bazu.")

            if red_edit is not None and obrisi_btn:
                if not obrisi_potvrda:
                    st.warning("Prvo štikliraj potvrdu brisanja.")
                else:
                    ok = execute_db("DELETE FROM klijenti WHERE id = %s", (int(edit_id),))
                    if ok:
                        st.session_state["prikazi_formu_klijent"] = False
                        st.session_state["edit_klijent_id"] = None
                        st.success("Zapis je obrisan iz tabele klijenti.")
                        st.rerun()
                    else:
                        st.error("Greška pri brisanju iz baze.")

st.markdown("---")

if df_kl.empty:
    st.info("Trenutno nema unetih klijenata u tabeli `klijenti`.")
    st.stop()

# Gornji red filtera
f1, f2, f3, f4 = st.columns([2.2, 1.5, 1.5, 1.3])
pretraga_kl = f1.text_input("🔎 Pretraga (klijent, mesto, grupacija, adresa, email):").strip()

grupacije_opcije = sorted([str(x).strip() for x in df_kl["grupacija"].dropna().unique() if str(x).strip()])
filter_grupacija = f2.selectbox("🏷️ Grupacija:", ["Sve grupacije"] + grupacije_opcije)

mesta_opcije = sorted([str(x).strip() for x in df_kl["mesto"].dropna().unique() if str(x).strip()])
filter_mesto = f3.selectbox("📍 Mesto:", ["Sva mesta"] + mesta_opcije)

filter_filijala = f4.selectbox("🏢 Filijala:", ["Svi", "Samo glavne (1)", "Ostala / opcija"])

df_prikaz = df_kl.copy()
if pretraga_kl:
    q = normalizuj_tekst(pretraga_kl)
    df_prikaz = df_prikaz[
        df_prikaz.apply(
            lambda r: q in normalizuj_tekst(
                f"{r.get('klijent', '')} {r.get('mesto', '')} {r.get('grupacija', '')} {r.get('adresa', '')} {r.get('email', '')}"
            ),
            axis=1,
        )
    ]

if filter_grupacija != "Sve grupacije":
    df_prikaz = df_prikaz[df_prikaz["grupacija"].fillna("").astype(str).str.strip() == filter_grupacija]

if filter_mesto != "Sva mesta":
    df_prikaz = df_prikaz[df_prikaz["mesto"].fillna("").astype(str).str.strip() == filter_mesto]

if filter_filijala != "Svi":
    je_jed = df_prikaz["filijala"].apply(je_filijala_jedan)
    df_prikaz = df_prikaz[je_jed] if filter_filijala == "Samo glavne (1)" else df_prikaz[~je_jed]

st.subheader(f"📋 Klijenti ({len(df_prikaz)})")

if df_prikaz.empty:
    st.warning("Nema klijenata koji odgovaraju izabranim filterima.")
else:
    for _, red in df_prikaz.iterrows():
        kl_id = int(red["id"]) if pd.notna(red.get("id")) else 0
        kl_naziv = val_str(red.get("klijent"))
        kl_mesto = val_str(red.get("mesto"))
        kl_grupacija = val_str(red.get("grupacija"))
        kl_adresa = val_str(red.get("adresa"))
        kl_email = val_str(red.get("email"))
        oznaka_fil = "🟢 Glavna (1)" if je_filijala_jedan(red.get("filijala")) else "⚪ Opciono"

        with st.container(border=True):
            c_info, c_act = st.columns([5.3, 0.7])
            c_info.markdown(
                f"**{kl_naziv}** &nbsp;|&nbsp; 📍 **Mesto:** {kl_mesto} &nbsp;|&nbsp; 🏷️ **Grupacija:** {kl_grupacija} &nbsp;|&nbsp; 🏢 **Filijala:** {oznaka_fil}"
            )
            c_info.caption(f"🏠 Adresa: {kl_adresa}  |  ✉️ Email: {kl_email}")

            if is_admin and kl_id:
                if c_act.button("✏️", key=f"edit_kl_{kl_id}", help="Izmeni ili obriši klijenta", use_container_width=True):
                    st.session_state["edit_klijent_id"] = kl_id
                    st.session_state["prikazi_formu_klijent"] = True
                    st.rerun()
