import streamlit as st
import pandas as pd
import re
from db_utils import run_query, execute_db

st.set_page_config(page_title="Upravljanje Korisnicima", layout="wide")

st.markdown("""
    <style>
        [data-testid="stSidebarNav"] ul { display: none; }
    </style>
""", unsafe_allow_html=True)

if 'ulogovan' not in st.session_state or not st.session_state['ulogovan']:
    st.switch_page("glavna.py")
    st.stop()

is_admin = int(st.session_state.get('is_premium', 0)) == 1
if not is_admin:
    st.error("Nemate ovlašćenje za pristup ovoj stranici.")
    if st.button("🏠 Nazad na Početnu"):
        st.switch_page("pages/pocetna.py")
    st.stop()

ime_korisnika = st.session_state.get('ime_korisnika', 'Korisnik')
st.sidebar.markdown(f"👤 Prijavljeni: **{ime_korisnika}**")
if st.sidebar.button("🏠 Početna strana", use_container_width=True):
    st.switch_page("pages/pocetna.py")

def ocisti_slova(tekst):
    zamene = {"č": "c", "ć": "c", "ž": "z", "š": "s", "đ": "dj", "Č": "C", "Ć": "C", "Ž": "Z", "Š": "S", "Đ": "Dj"}
    s = str(tekst or "").strip()
    for k, v in zamene.items():
        s = s.replace(k, v)
    return s

def generisi_korisnicko_ime(ime_prezime):
    cisto = ocisti_slova(ime_prezime).lower()
    delovi = re.findall(r"[a-z0-9]+", cisto)
    if len(delovi) >= 2:
        ime = delovi.pop(0)
        prezime = "".join(delovi)
        return f"{ime[0]}{prezime}"
    return delovi.pop(0) if delovi else "korisnik"


def generisi_inicijale(ime_prezime):
    delovi = str(ime_prezime or "").strip().split()
    return "".join(d.upper()[0] for d in delovi if d)[:4]

st.title("👥 Upravljanje zaposlenima i korisničkim nalozima")

df_zap = run_query("SELECT * FROM zaposleni ORDER BY id ASC")

# --- 1. PREGLED SVIH ZAPOSLENIH ---
if not df_zap.empty:
    pretraga = st.text_input("🔍 Pretraži zaposlene (Ime, korisničko ime, telefon):", "").lower()
    df_prikaz = df_zap.copy()
    if pretraga:
        df_prikaz = df_prikaz[df_prikaz.astype(str).apply(lambda x: x.str.lower().str.contains(pretraga)).any(axis=1)]
    st.dataframe(df_prikaz, use_container_width=True, hide_index=True)
else:
    st.info("Tabela zaposlenih je trenutno prazna.")

# --- 2. DUGMIĆI ZA DODAVANJE I IZMENU ---
for klj in ["prikazi_novi_kor", "prikazi_edit_kor"]:
    if klj not in st.session_state:
        st.session_state[klj] = False

col_k1, col_k2 = st.columns(2)
with col_k1:
    if st.button("➕ Dodaj novog korisnika", use_container_width=True, type="primary"):
        st.session_state["prikazi_novi_kor"] = not st.session_state["prikazi_novi_kor"]
        st.session_state["prikazi_edit_kor"] = False
with col_k2:
    if not df_zap.empty:
        if st.button("✏️ Izmeni / Obriši postojećeg korisnika", use_container_width=True):
            st.session_state["prikazi_edit_kor"] = not st.session_state["prikazi_edit_kor"]
            st.session_state["prikazi_novi_kor"] = False

# --- FORMA ZA NOVOG KORISNIKA ---
if st.session_state["prikazi_novi_kor"]:
    with st.form("form_novi_korisnik"):
        st.markdown("#### ➕ Unos novog zaposlenog")
        st.caption("Korisničko ime (ime.prezime) i inicijali se generišu automatski, a početna lozinka je uvek **1234**.")

        c1, c2, c3 = st.columns(3)
        n_ime = c1.text_input("Ime i prezime *:")
        n_tel = c2.text_input("Telefon:")
        n_prem = c3.selectbox("Nivo ovlašćenja (is_premium):", [2, 1, 3], format_func=lambda x: "1 - Glavni Admin (puna prava)" if x == 1 else ("2 - Standardni korisnik" if x == 2 else "3 - Ograničeni pregled"))

        c4, c5, c6, c7 = st.columns(4)
        n_sat = c4.number_input("Cena sata:", min_value=0.0, value=0.0, step=50.0)
        n_km = c5.number_input("Cena km:", min_value=0.0, value=0.0, step=5.0)
        n_amort = c6.number_input("Cena amortizacija:", min_value=0.0, value=0.0, step=50.0)
        n_min_mes = c7.number_input("Min. mesečna cena:", min_value=0.0, value=0.0, step=500.0)

        n_aktivan = st.checkbox("Aktivan nalog", value=True)

        cb1, cb2 = st.columns(2)
        sacuvaj_k = cb1.form_submit_button("💾 Sačuvaj korisnika", type="primary", use_container_width=True)
        otkazi_k = cb2.form_submit_button("❌ Otkaži", use_container_width=True)

        if otkazi_k:
            st.session_state["prikazi_novi_kor"] = False
            st.rerun()

        if sacuvaj_k:
            if not n_ime.strip():
                st.error("Ime i prezime su obavezni!")
            else:
                osnova_user = generisi_korisnicko_ime(n_ime)
                kor_ime = osnova_user
                if not df_zap.empty and 'korisnicko_ime' in df_zap.columns:
                    postojeca = set(df_zap['korisnicko_ime'].dropna().astype(str).str.lower().tolist())
                    brojac = 2
                    while kor_ime.lower() in postojeca:
                        kor_ime = f"{osnova_user}{brojac}"
                        brojac += 1

                inic = generisi_inicijale(n_ime)
                ok = execute_db(
                    "INSERT INTO zaposleni (ime_prezime, telefon, inicijali, cena_sata, cena_km, cena_amortizacija, min_mesecna_cena, aktivan, korisnicko_ime, lozinka, is_premium) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (n_ime.strip(), n_tel.strip(), inic, n_sat, n_km, n_amort, n_min_mes, 1 if n_aktivan else 0, kor_ime, "1234", int(n_prem))
                )
                if ok:
                    st.session_state["prikazi_novi_kor"] = False
                    st.success(f"Korisnik **{n_ime.strip()}** je dodat! Korisničko ime: **`{kor_ime}`**, početna lozinka: **`1234`**.")
                    st.rerun()

# --- FORMA ZA IZMENU / BRISANJE POSTOJEĆEG KORISNIKA ---
if st.session_state["prikazi_edit_kor"] and not df_zap.empty:
    lista_zap = df_zap.to_dict(orient="records")
    mapa_zap = {f"ID {r.get('id')} | {r.get('ime_prezime')} ({r.get('korisnicko_ime')})": r for r in lista_zap}
    izbor_zap = st.selectbox("Izaberi zaposlenog za izmenu:", list(mapa_zap.keys()))
    stari_k = mapa_zap.get(izbor_zap, {})

    with st.form("form_izmeni_korisnika"):
        st.markdown(f"#### ✏️ Izmena zaposlenog: {stari_k.get('ime_prezime')}")

        ec1, ec2, ec3 = st.columns(3)
        e_ime = ec1.text_input("Ime i prezime:", value=str(stari_k.get("ime_prezime") or ""))
        e_user = ec2.text_input("Korisničko ime:", value=str(stari_k.get("korisnicko_ime") or ""))
        e_tel = ec3.text_input("Telefon:", value=str(stari_k.get("telefon") or ""))

        ec4, ec5, ec6 = st.columns(3)
        e_inic = ec4.text_input("Inicijali:", value=str(stari_k.get("inicijali") or ""))
        e_loz = ec5.text_input("Lozinka:", value=str(stari_k.get("lozinka") or "1234"))
        tren_prem = int(stari_k.get("is_premium") or 2)
        opcije_prem = [1, 2, 3]
        if tren_prem not in opcije_prem:
            opcije_prem.append(tren_prem)
        e_prem = ec6.selectbox("Nivo ovlašćenja (is_premium):", opcije_prem, index=opcije_prem.index(tren_prem))

        ec7, ec8, ec9, ec10 = st.columns(4)
        e_sat = ec7.number_input("Cena sata:", min_value=0.0, value=float(stari_k.get("cena_sata") or 0.0), step=50.0)
        e_km = ec8.number_input("Cena km:", min_value=0.0, value=float(stari_k.get("cena_km") or 0.0), step=5.0)
        e_amort = ec9.number_input("Cena amortizacija:", min_value=0.0, value=float(stari_k.get("cena_amortizacija") or 0.0), step=50.0)
        e_min_mes = ec10.number_input("Min. mesečna cena:", min_value=0.0, value=float(stari_k.get("min_mesecna_cena") or 0.0), step=500.0)

        e_aktivan = st.checkbox("Aktivan nalog", value=bool(stari_k.get("aktivan")))
        potvrdi_brisanje_k = st.checkbox(f"⚠️ Potvrđujem trajno brisanje korisnika {stari_k.get('ime_prezime')} iz baze")

        eb1, eb2, eb3 = st.columns(3)
        sacuvaj_ek = eb1.form_submit_button("💾 Sačuvaj izmene", type="primary", use_container_width=True)
        otkazi_ek = eb2.form_submit_button("❌ Otkaži", use_container_width=True)
        obrisi_ek = eb3.form_submit_button("🗑️ Obriši iz baze", use_container_width=True)

        if otkazi_ek:
            st.session_state["prikazi_edit_kor"] = False
            st.rerun()

        if obrisi_ek:
            if not potvrdi_brisanje_k:
                st.warning("⚠️ Prvo štikliraj kvačicu iznad za potvrdu brisanja!")
            else:
                ok = execute_db("DELETE FROM zaposleni WHERE id = %s", (int(stari_k.get("id")),))
                if ok:
                    st.session_state["prikazi_edit_kor"] = False
                    st.success("Korisnik je trajno obrisan iz baze!")
                    st.rerun()

        if sacuvaj_ek:
            ok = execute_db(
                "UPDATE zaposleni SET ime_prezime=%s, korisnicko_ime=%s, telefon=%s, inicijali=%s, lozinka=%s, is_premium=%s, cena_sata=%s, cena_km=%s, cena_amortizacija=%s, min_mesecna_cena=%s, aktivan=%s WHERE id=%s",
                (e_ime.strip(), e_user.strip(), e_tel.strip(), e_inic.strip(), e_loz.strip(), int(e_prem), e_sat, e_km, e_amort, e_min_mes, 1 if e_aktivan else 0, int(stari_k.get("id")))
            )
            if ok:
                st.session_state["prikazi_edit_kor"] = False
                st.success(f"Podaci za korisnika {e_ime.strip()} su sačuvani!")
                st.rerun()
