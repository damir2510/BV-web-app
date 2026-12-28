from datetime import datetime
import hashlib
import streamlit as st
from db_utils import execute_db, run_query
from pristup import NIVO_ADMIN_NAJVISI, proveri_pristup

st.set_page_config(page_title="BV Evidencija", layout="wide", page_icon="🏢")

if "ulogovan" not in st.session_state:
    st.session_state["ulogovan"] = False


def napravi_token(korisnik, lozinka):
    return hashlib.sha256(f"bv_tajna_{korisnik}_{lozinka}".encode()).hexdigest()[:24]


# Automatska provera trajne prijave ako tab dugo stoji otvoren ili se osveži stranica
if not st.session_state["ulogovan"] and "sesija" in st.query_params:
    sacuvani_token = st.query_params["sesija"]
    svi_korisnici = run_query(
        "SELECT id, korisnicko_ime, lozinka, ime_prezime, is_premium FROM zaposleni WHERE aktivan = 1"
    )
    if not svi_korisnici.empty:
        for _, row in svi_korisnici.iterrows():
            if napravi_token(row["korisnicko_ime"], row["lozinka"]) == sacuvani_token:
                st.session_state["ulogovan"] = True
                st.session_state["user_id"] = int(row["id"])
                st.session_state["is_premium"] = int(row["is_premium"])
                st.session_state["ime_korisnika"] = row["ime_prezime"]
                break

p_pocetna = st.Page("pages/pocetna.py", title="Početna", icon="🏠", default=True)
p_oprema = st.Page("pages/oprema.py", title="Oprema", icon="⚙️")
p_mapa = st.Page("pages/mapa_opreme.py", title="Mapa", icon="🗺️")
p_brojevi = st.Page("pages/brojevi_posla.py", title="Brojevi posla", icon="🔢")
p_standardi = st.Page("pages/standardi.py", title="Standardi", icon="📜")
p_uputstva = st.Page("pages/uputstva.py", title="Uputstva", icon="📖")
p_profil = st.Page("pages/profil.py", title="Moj profil", icon="👤")
p_kulture = st.Page("pages/kulture.py", title="Dodaj izmeni kulture", icon="🌾")
p_obrasci = st.Page("pages/obrasci.py", title="Obrasci", icon="🗂️")
p_klijenti = st.Page("pages/klijenti.py", title="Baza klijenata", icon="🏢")


def izvrsi_prijava():
    u = st.session_state.korisnik_input
    p = st.session_state.lozinka_input
    res = run_query(
        "SELECT id, ime_prezime, is_premium FROM zaposleni WHERE korisnicko_ime = %s AND lozinka = %s AND aktivan = 1",
        (u, p),
    )
    if not res.empty:
        st.session_state["ulogovan"] = True
        korisnik_red = next(iter(res.to_dict(orient="records")))
        korisnik_id = int(korisnik_red["id"])
        st.session_state["user_id"] = korisnik_id
        st.session_state["is_premium"] = int(korisnik_red["is_premium"])
        st.session_state["ime_korisnika"] = korisnik_red["ime_prezime"]
        st.query_params["sesija"] = napravi_token(u, p)

        trenutno_vreme = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        execute_db(
            "UPDATE zaposleni SET zadnji_put_na_web = %s WHERE id = %s",
            (trenutno_vreme, korisnik_id),
        )
    else:
        st.error("❌ Pogrešno korisničko ime, lozinka ili je nalog neaktivan!")


if not st.session_state["ulogovan"]:
    st.markdown("<style>[data-testid='stSidebar'] {display:none;}</style>", unsafe_allow_html=True)
    st.title("👋 BV Web App")
    st.write("Unesite podatke za pristup sistemu evidencije.")
    st.markdown("---")
    col1, col2, col3 = st.columns([1.8, 2.4, 1.8])
    with col2:
        st.markdown(
            """
            <style>
                div[data-testid="stTextInput"] > div > div {
                    min-height: 2.3rem !important;
                    height: 2.3rem !important;
                }
                div[data-testid="stTextInput"] input {
                    padding-top: 0.25rem !important;
                    padding-bottom: 0.25rem !important;
                    font-size: 0.9rem !important;
                }
                div[data-testid="stTextInput"] {
                    margin-bottom: 0.4rem !important;
                }
                button[kind="primary"] {
                    min-height: 2.4rem !important;
                    height: 2.4rem !important;
                    padding-top: 0.25rem !important;
                    padding-bottom: 0.25rem !important;
                }
            </style>
            """,
            unsafe_allow_html=True,
        )
        st.text_input("Korisničko ime:", key="korisnik_input")
        st.text_input("Lozinka:", type="password", key="lozinka_input", on_change=izvrsi_prijava)
        if st.button("🚀 PRIJAVI SE", use_container_width=True, type="primary"):
            izvrsi_prijava()
else:
    nivo = proveri_pristup(NIVO_ADMIN_NAJVISI)
    is_admin = nivo >= NIVO_ADMIN_NAJVISI

    stranice = [
        p_pocetna,
        p_oprema,
        p_mapa,
        p_brojevi,
        p_standardi,
        p_uputstva,
        p_kulture,
        p_profil,
        p_obrasci,
    ]
    if is_admin:
        stranice.append(p_klijenti)

    pg = st.navigation(stranice)
    pg.run()
