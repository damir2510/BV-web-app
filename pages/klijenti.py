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
        filijala INT NULL
    )
""")


def val_str(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "-"
    s = str(v).strip()
    return "-" if not s or s.lower() == "none" else s


def normalizuj_tekst(tekst):
    if tekst is None or (isinstance(tekst, float) and pd.isna(tekst)):
        return ""
    s = str(tekst).lower().strip()
    for k, v in {"č": "c", "ć": "c", "ž": "z", "š": "s", "đ": "dj"}.items():
        s = s.replace(k, v)
    return re.sub(r"\s+", " ", s)


st.title("🏢 Baza klijenata")

df_kl = run_query("SELECT * FROM klijenti ORDER BY klijent ASC, mesto ASC, id DESC")
if df_kl is None:
    df_kl = pd.DataFrame()

if is_admin:
    if "prikazi_formu_klijent" not in st.session_state:
        st.session_state["prikazi_formu_klijent"] = False
    if "edit_klijent_id" not in st.session_state:
        st.session_state["edit_klijent_id"] = None

    c_adm1, c_adm2 = st.columns([1.6, 4.4])
    if c_adm1.button("➕ Dodaj klijenta / mesto", type="primary", use_container_width=True):
        st.session_state["edit_klijent_id"] = None
        st.session_state["prikazi_formu_klijent"] = not st.session_state["prikazi_formu_klijent"]

    if st.session_state["prikazi_formu_klijent"]:
        edit_id = st.session_state["edit_klijent_id"]
        red_edit = None
        if edit_id is not None and not df_kl.empty and "id" in df_kl.columns:
            m = df_kl[df_kl["id"] == edit_id]
            if not m.empty:
                red_edit = m.iloc[0]

        with st.form("forma_klijent_admin"):
            st.markdown(f"#### {'✏️ Izmena zapisa klijenta' if red_edit is not None else '📥 Novi klijent / mesto'}")
            fc1, fc2, fc3 = st.columns([2.4, 2.0, 1.4])

            klijent_init = str(red_edit.get("klijent") or "") if red_edit is not None else ""
            mesto_init = str(red_edit.get("mesto") or "") if red_edit is not None else ""
            fil_raw = red_edit.get("filijala") if red_edit is not None and "filijala" in red_edit else None
            fil_init = str(fil_raw).strip() in {"1", "1.0", "true", "True"}

            klijent_unos = fc1.text_input("Naziv klijenta *:", value=klijent_init)
            mesto_unos = fc2.text_input("Mesto *:", value=mesto_init)
            filijala_unos = fc3.checkbox("Glavna filijala (1)", value=fil_init)

            obrisi_potvrda = False
            if red_edit is not None:
                obrisi_potvrda = st.checkbox("⚠️ Potvrđujem trajno brisanje ovog reda iz baze")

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
                    if red_edit is None:
                        ok = execute_db(
                            "INSERT INTO klijenti (klijent, mesto, filijala) VALUES (%s, %s, %s)",
                            (klijent_unos.strip(), mesto_unos.strip(), fil_val)
                        )
                    else:
                        ok = execute_db(
                            "UPDATE klijenti SET klijent = %s, mesto = %s, filijala = %s WHERE id = %s",
                            (klijent_unos.strip(), mesto_unos.strip(), fil_val, int(edit_id))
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
                        st.success("Red je obrisan iz tabele klijenti.")
                        st.rerun()
                    else:
                        st.error("Greška pri brisanju iz baze.")

st.markdown("---")

if df_kl.empty:
    st.info("Trenutno nema unetih klijenata u tabeli `klijenti`.")
    st.stop()

# Gornji red filtera
f1, f2, f3 = st.columns([2.6, 1.8, 1.6])
pretraga_kl = f1.text_input("🔎 Pretraga po klijentu ili mestu:").strip()

mesta_opcije = (
    sorted([str(x).strip() for x in df_kl["mesto"].dropna().unique() if str(x).strip()])
    if "mesto" in df_kl.columns
    else []
)
filter_mesto = f2.selectbox("📍 Filter po mestu:", ["Sva mesta"] + mesta_opcije)
filter_filijala = f3.selectbox("🏢 Filijala:", ["Svi", "Samo glavne (1)", "Ostala / opcija"])

df_prikaz = df_kl.copy()
if pretraga_kl:
    q = normalizuj_tekst(pretraga_kl)
    df_prikaz = df_prikaz[
        df_prikaz.apply(
            lambda r: q in normalizuj_tekst(f"{r.get('klijent', '')} {r.get('mesto', '')}"),
            axis=1
        )
    ]

if filter_mesto != "Sva mesta" and "mesto" in df_prikaz.columns:
    df_prikaz = df_prikaz[df_prikaz["mesto"].fillna("").astype(str).str.strip() == filter_mesto]

if "filijala" in df_prikaz.columns and filter_filijala != "Svi":
    je_jedinica = df_prikaz["filijala"].apply(lambda x: str(x).strip() in {"1", "1.0", "true", "True"})
    if filter_filijala == "Samo glavne (1)":
        df_prikaz = df_prikaz[je_jedinica]
    else:
        df_prikaz = df_prikaz[~je_jedinica]

st.subheader(f"📋 Klijenti ({len(df_prikaz)})")

if df_prikaz.empty:
    st.warning("Nema klijenata koji odgovaraju izabranim filterima.")
else:
    for _, red in df_prikaz.iterrows():
        kl_id = int(red["id"]) if "id" in red and pd.notna(red["id"]) else 0
        kl_naziv = val_str(red.get("klijent"))
        kl_mesto = val_str(red.get("mesto"))
        fil_v = red.get("filijala") if "filijala" in red else None
        je_glavna = str(fil_v).strip() in {"1", "1.0", "true", "True"}
        oznaka_fil = "🟢 Glavna (1)" if je_glavna else "⚪ Opciono"

        with st.container(border=True):
            c_info, c_act = st.columns([5.2, 0.8])
            c_info.markdown(
                f"**{kl_naziv}** &nbsp;&nbsp;|&nbsp;&nbsp; 📍 **Mesto:** {kl_mesto} &nbsp;&nbsp;|&nbsp;&nbsp; 🏢 **Filijala:** {oznaka_fil}"
            )
            if is_admin and kl_id:
                if c_act.button("✏️", key=f"edit_kl_{kl_id}", help="Izmeni ili obriši zapis", use_container_width=True):
                    st.session_state["edit_klijent_id"] = kl_id
                    st.session_state["prikazi_formu_klijent"] = True
                    st.rerun()
