import streamlit as st
import pandas as pd

# 5 nivoa ograničenja u celom programu (kolona is_premium u tabeli zaposleni)
NIVO_ADMIN_NAJVISI = 2
NIVO_ADMINISTRATOR = 1
NIVO_ZAPOSLENI = 0
NIVO_SARADNIK = -1
NIVO_GOST = -2

ULOGE_MAPA = {
    2: "👑 Admin najviši",
    1: "⭐ Administrator",
    0: "👤 Zaposleni",
    -1: "🤝 Saradnik",
    -2: "👁️ Gost",
}

def dohvati_nivo_pristupa():
    try:
        val = st.session_state.get("is_premium", 0)
        return int(val) if pd.notna(val) else 0
    except Exception:
        return 0

def naziv_uloge(val=None):
    k = dohvati_nivo_pristupa() if val is None else int(val)
    return ULOGE_MAPA.get(k, f"Nivo ({k})")

def proveri_pristup(min_nivo=NIVO_GOST):
    """Poziva se na vrhu svake stranice. Proverava da li je korisnik ulogovan i ima li dovoljan nivo."""
    if 'ulogovan' not in st.session_state or not st.session_state['ulogovan']:
        st.switch_page("glavna.py")
        st.stop()

    nivo = dohvati_nivo_pristupa()
    if nivo < min_nivo:
        st.error(f"⛔ Nemate dozvolu za pristup ovoj stranici (vaš nivo: {naziv_uloge(nivo)}).")
        if st.button("🏠 Nazad na početnu"):
            st.switch_page("pages/pocetna.py")
        st.stop()
    return nivo
