import streamlit as st

st.set_page_config(page_title="Početna - BV Sistem", layout="wide")

st.markdown("""
    <style>
        [data-testid="stSidebarNav"] ul { display: none; }
        div.stButton > button {
            height: 125px;
            border-radius: 14px;
            border: 1px solid #d0d7de;
            transition: all 0.2s ease;
            padding: 12px;
        }
        div.stButton > button p {
            font-size: 16px !important;
            line-height: 1.35 !important;
        }
        div.stButton > button p:first-child {
            font-size: 36px !important;
            margin-bottom: 6px !important;
        }
        div.stButton > button:hover {
            border-color: #1f4e78;
            transform: translateY(-2px);
        }
    </style>
""", unsafe_allow_html=True)

if 'ulogovan' not in st.session_state or not st.session_state['ulogovan']:
    st.switch_page("glavna.py")
    st.stop()

is_admin = int(st.session_state.get('is_premium', 0)) == 1
ime_korisnika = st.session_state.get('ime_korisnika', 'Korisnik')

st.sidebar.markdown(f"👤 Prijavljeni: **{ime_korisnika}**")
if st.sidebar.button("🚪 Odjavi se", use_container_width=True):
    st.session_state['ulogovan'] = False
    if "sesija" in st.query_params:
        del st.query_params["sesija"]
    st.rerun()

st.markdown("<h1 style='text-align: center; margin-bottom: 5px;'>🏢 Poslovni Portal</h1>", unsafe_allow_html=True)
st.markdown("<p style='text-align: center; color: gray; margin-bottom: 30px;'>Izaberite oblast za rad</p>", unsafe_allow_html=True)

# --- GLAVNI MODULI (ZA SVE KORISNIKE) ---
c1, c2, c3 = st.columns(3)
with c1:
    if st.button("⚙️\n\n**OPREMA**\n\nEvidencija, kartoni i mapa", use_container_width=True):
        st.switch_page("pages/oprema.py")
with c2:
    if st.button("🔢\n\n**BROJEVI POSLA**\n\nPregled i evidencija poslova", use_container_width=True):
        st.info("Stranica 'Brojevi posla' je u pripremi.")
with c3:
    if st.button("📜\n\n**STANDARDI**\n\nVažeći standardi i norme", use_container_width=True):
        st.info("Stranica 'Standardi' je u pripremi.")

st.markdown("<div style='margin-top: 15px;'></div>", unsafe_allow_html=True)

c4, c5, c6 = st.columns(3)
with c4:
    if st.button("📋\n\n**PROCEDURE**\n\nRadne i poslovne procedure", use_container_width=True):
        st.info("Stranica 'Procedure' je u pripremi.")
with c5:
    if st.button("📖\n\n**UPUTSTVA**\n\nTehnička i radna uputstva", use_container_width=True):
        with c5:
    if st.button("📖\n\n**UPUTSTVA**\n\nTehnička i radna uputstva", use_container_width=True):
        st.switch_page("pages/uputstva.py")

with c6:
    if st.button("🗂️\n\n**OBRASCI**\n\nZvanični formulari i zapisi", use_container_width=True):
        st.info("Stranica 'Obrasci' je u pripremi.")

# --- ADMIN MODULI (SAMO ZA is_premium == 1) ---
if is_admin:
    st.markdown("---")
    st.markdown("### 🔐 Administracija")
    ca1, ca2, ca3 = st.columns(3)
    with ca1:
        if st.button("🔍\n\n**INTERNE PROVERE**\n\nKontrola i zapisnici provera", use_container_width=True):
            st.info("Stranica 'Interne provere' je u pripremi.")
    with ca2:
        if st.button("👥\n\n**DODAJ KORISNIKA**\n\nUpravljanje zaposlenima i pristupom", use_container_width=True):
            st.switch_page("pages/korisnici.py")
    with ca3:
        if st.button("🆕\n\n**NOVI NALOG**\n\nKreiranje novog naloga / klijenta", use_container_width=True):
            st.info("Stranica 'Novi nalog' je u pripremi.")
