import streamlit as st
from pristup import (
    proveri_pristup,
    naziv_uloge,
    NIVO_ADMIN_NAJVISI,
    NIVO_SARADNIK,
    NIVO_GOST,
)

st.set_page_config(page_title="Početna - BV Sistem", layout="wide")

st.markdown("""
    <style>
        [data-testid="stSidebarNav"] ul { display: none; }

        /* Normalna veličina dugmadi u bočnom meniju (kao na ostalim stranama) */
        [data-testid="stSidebar"] div.stButton > button {
            height: auto !important;
            min-height: 2.4rem !important;
            border-radius: 0.5rem !important;
            border: 1px solid rgba(49, 51, 63, 0.2) !important;
            padding: 0.35rem 0.75rem !important;
            transform: none !important;
        }
        [data-testid="stSidebar"] div.stButton > button p {
            font-size: 0.9rem !important;
            line-height: 1.25 !important;
            margin: 0 !important;
        }
        [data-testid="stSidebar"] div.stButton > button p:first-child {
            font-size: 0.9rem !important;
            margin-bottom: 0 !important;
        }

        /* Velike kartice samo za module na glavnoj površini */
        div.portal-kartice div.stButton > button {
            height: 125px;
            border-radius: 14px;
            border: 1px solid #d0d7de;
            transition: all 0.2s ease;
            padding: 12px;
        }
        div.portal-kartice div.stButton > button p {
            font-size: 16px !important;
            line-height: 1.35 !important;
        }
        div.portal-kartice div.stButton > button p:first-child {
            font-size: 36px !important;
            margin-bottom: 6px !important;
        }
        div.portal-kartice div.stButton > button:hover {
            border-color: #1f4e78;
            transform: translateY(-2px);
        }
    </style>
""", unsafe_allow_html=True)

nivo = proveri_pristup(NIVO_GOST)
is_admin = nivo >= NIVO_ADMIN_NAJVISI
ime_korisnika = st.session_state.get("ime_korisnika", "Korisnik")

st.sidebar.markdown(f"👤 Prijavljeni: **{ime_korisnika}**")
st.sidebar.caption(f"Nivo: {naziv_uloge(nivo)}")

if st.sidebar.button("🚪 Odjavi se", use_container_width=True):
    st.session_state["ulogovan"] = False
    if "sesija" in st.query_params:
        del st.query_params["sesija"]
    st.rerun()

tekst_profil = "👥 Profil i korisnici" if is_admin else "👤 Moj profil"
if st.sidebar.button(tekst_profil, use_container_width=True):
    st.switch_page("pages/profil.py")

st.markdown('<div class="portal-kartice">', unsafe_allow_html=True)

st.markdown("<h1 style='text-align: center; margin-bottom: 5px;'>🏢 Poslovni Portal</h1>", unsafe_allow_html=True)
st.markdown("<p style='text-align: center; color: gray; margin-bottom: 30px;'>Izaberite oblast za rad</p>", unsafe_allow_html=True)

# --- GLAVNI MODULI (Svi osim Gosta imaju pristup napravljenim stranicama) ---
moduli = []

if nivo >= NIVO_SARADNIK:
    moduli.append(("⚙️\n\n**OPREMA**\n\nEvidencija, kartoni i mapa", "pages/oprema.py", None))
    moduli.append(("🔢\n\n**BROJEVI POSLA**\n\nPregled i evidencija poslova", "pages/brojevi_posla.py", None))
    moduli.append(("📜\n\n**STANDARDI**\n\nVažeći standardi i norme", "pages/standardi.py", None))
    moduli.append(("📋\n\n**PROCEDURE**\n\nRadne i poslovne procedure", None, "Stranica 'Procedure' je u pripremi."))
    moduli.append(("📖\n\n**UPUTSTVA**\n\nTehnička i radna uputstva", "pages/uputstva.py", None))
    moduli.append(("🗂️\n\n**OBRASCI**\n\nZvanični formulari i zapisi", "pages/obrasci.py", None))
    moduli.append(("🏢\n\n**BAZA KLIJENATA**\n\nPregled, mesta i filijale", "pages/klijenti.py", None))
else:
    st.info("👁️ Prijavljeni ste kao **Gost**. Trenutno nemate pristup poslovnim modulima — u levom meniju možete urediti svoj profil.")

for i in range(0, len(moduli), 3):
    red = moduli[i:i + 3]
    kolone = st.columns(3)
    for idx, (labela, putanja, info_poruka) in enumerate(red):
        with kolone[idx]:
            if st.button(labela, key=f"mod_btn_{i}_{idx}", use_container_width=True):
                if putanja:
                    st.switch_page(putanja)
                elif info_poruka:
                    st.info(info_poruka)
    st.markdown("<div style='margin-top: 15px;'></div>", unsafe_allow_html=True)

# --- ADMIN MODULI (SAMO ZA Admin najviši = 2) ---
if is_admin:
    st.markdown("---")
    st.markdown("### 🔐 Administracija")
    ca1, ca2 = st.columns(2)
    with ca1:
        if st.button("🔍\n\n**INTERNE PROVERE**\n\nKontrola i zapisnici provera", use_container_width=True):
            st.info("Stranica 'Interne provere' je u pripremi.")
    with ca2:
        if st.button("🆕\n\n**NOVI NALOG**\n\nKreiranje novog naloga / klijenta", use_container_width=True):
            st.info("Stranica 'Novi nalog' je u pripremi.")
    st.markdown("<div style='margin-top: 10px;'></div>", unsafe_allow_html=True)
    if st.button("🌾\n\n **Dodaj izmeni kulture** \n\nKulture, kategorije i vidljivost u nalozima", use_container_width=True):
        st.switch_page("pages/kulture.py")

st.markdown("</div>", unsafe_allow_html=True)
