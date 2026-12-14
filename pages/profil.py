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
    if ("region" in korisnik and pd.notna(korisnik["region"]) and str(korisnik["region"]).strip())
    else "-"
)

c_podaci, c_forma = st.columns([1.2, 1.5])

with c_podaci:
    with st.container(border=True):
        st.subheader("📋 Moji podaci")
        st.markdown(f"**Ime i prezime:** {korisnik['ime_prezime'] if pd.notna(korisnik['ime_prezime']) else '-'}")
        st.markdown(f"**Korisničko ime:** `{korisnik['korisnicko_ime']}`" if pd.notna(korisnik['korisnicko_ime']) else "**Korisničko ime:** -")
        st.markdown(f"**Inicijali:** {korisnik['inicijali'] if pd.notna(korisnik['inicijali']) else '-'}")
        st.markdown(f"**Region:** {moj_region}")
        st.markdown(f"**Telefon:** {trenutni_telefon if trenutni_telefon else '-'}")
        st.markdown(f"**Nivo pristupa:** {naziv_uloge(trenutni_nivo_korisnika)}")
        if pd.notna(korisnik.get("last_seen")):
            st.caption(f"Poslednja aktivnost: {korisnik['last_seen']}")

with c_forma:
    with st.form("forma_licni_profil"):
        st.subheader("✏️ Izmena mog telefona i lozinke")
        novi_telefon = st.text_input("📞 Broj telefona (npr. 0605577243 ili +381605577243):", value=trenutni_telefon)

        st.markdown("---")
        st.caption("Ostavi polja za lozinku prazna ako ne želiš da je menjaš.")
        stara_lozinka = st.text_input("🔒 Trenutna lozinka:", type="password")
        nova_lozinka = st.text_input("🔑 Nova lozinka:", type="password")
        potvrda_lozinke = st.text_input("🔑 Ponovi novu lozinku:", type="password")

        if st.form_submit_button("💾 Sačuvaj moje izmene", type="primary", use_container_width=True):
            formatiran_tel = formatiraj_telefon(novi_telefon)
            promena_lozinke = bool(nova_lozinka.strip() or potvrda_lozinke.strip())

            if promena_lozinke:
                if stara_lozinka != trenutna_lozinka_baza:
                    st.error("Trenutna lozinka nije ispravna!")
                    st.stop()
                if len(nova_lozinka.strip()) < 4:
                    st.error("Nova lozinka mora imati najmanje 4 karaktera!")
                    st.stop()
                if nova_lozinka != potvrda_lozinke:
                    st.error("Nova lozinka i potvrda se ne poklapaju!")
                    st.stop()
                ok = execute_db(
                    "UPDATE zaposleni SET telefon = %s, lozinka = %s WHERE id = %s",
                    (formatiran_tel, nova_lozinka.strip(), stvarni_id)
                )
            else:
                ok = execute_db(
                    "UPDATE zaposleni SET telefon = %s WHERE id = %s",
                    (formatiran_tel, stvarni_id)
                )

            if ok:
                st.success("✅ Vaši podaci su uspešno sačuvani!")
                st.rerun()
            else:
                st.error("Greška pri čuvanju podataka.")

if is_admin:
    st.markdown("---")
    st.title("👥 Upravljanje korisnicima i zaposlenima")

    if "prikazi_formu_zaposleni" not in st.session_state:
        st.session_state["prikazi_formu_zaposleni"] = False
    if "edit_zaposleni_id" not in st.session_state:
        st.session_state["edit_zaposleni_id"] = None

    if st.button("➕ Dodaj novog korisnika", type="primary"):
        st.session_state["edit_zaposleni_id"] = None
        st.session_state["prikazi_formu_zaposleni"] = not st.session_state["prikazi_formu_zaposleni"]

    if st.session_state["prikazi_formu_zaposleni"]:
        edit_zap_id = st.session_state["edit_zaposleni_id"]
        zap_red = None
        if edit_zap_id is not None:
            m = df_svi[df_svi["id"] == int(edit_zap_id)]
            if not m.empty:
                zap_red = m.iloc[0]

        with st.form("forma_admin_zaposleni"):
            st.markdown(f"#### {'✏️ Izmena korisnika: ' + str(zap_red['ime_prezime']) if zap_red is not None else '📥 Unos novog korisnika'}")

            r1_1, r1_2, r1_3 = st.columns([2.2, 1.5, 1.5])
            ime_val = r1_1.text_input("Ime i prezime *:", value=str(zap_red["ime_prezime"]) if zap_red is not None and pd.notna(zap_red["ime_prezime"]) else "")
            tel_val = r1_2.text_input("Telefon:", value=str(zap_red["telefon"]) if zap_red is not None and pd.notna(zap_red["telefon"]) else "")
            lozinka_val = r1_3.text_input("Lozinka *:", value=str(zap_red["lozinka"]) if zap_red is not None and pd.notna(zap_red["lozinka"]) else "1234")

            if zap_red is not None:
                st.caption(f"Automatski dodeljeno: Korisničko ime **`{zap_red['korisnicko_ime']}`** | Inicijali **`{zap_red['inicijali']}`**")
            else:
                st.caption("Korisničko ime (npr. pcobanov) i inicijali (npr. PC) se automatski generišu iz imena i prezimena. Početna šifra je 1234.")

            dostupni_nivoi = [2, 1, 0, -1, -2]
            opcije_uloga = [ULOGE_MAPA[n] for n in dostupni_nivoi]

            trenutni_nivo_red = int(zap_red["is_premium"]) if (zap_red is not None and pd.notna(zap_red["is_premium"])) else 0
            if trenutni_nivo_red not in dostupni_nivoi:
                dostupni_nivoi.insert(0, trenutni_nivo_red)
                opcije_uloga.insert(0, naziv_uloge(trenutni_nivo_red))

            opcije_regiona = ["— Bez regiona —"] + list(lista_regiona_baza)
            trenutni_region_red = (
                str(zap_red["region"]).strip()
                if (zap_red is not None and "region" in zap_red and pd.notna(zap_red["region"]) and str(zap_red["region"]).strip())
                else "— Bez regiona —"
            )
            if trenutni_region_red not in opcije_regiona:
                opcije_regiona.append(trenutni_region_red)

            r2_1, r2_2, r2_3 = st.columns([1.4, 1.4, 1.2])
            uloga_izbor = r2_1.selectbox(
                "Nivo ograničenja (uloga):",
                opcije_uloga,
                index=dostupni_nivoi.index(trenutni_nivo_red)
            )
            region_izbor = r2_2.selectbox(
                "Region:",
                opcije_regiona,
                index=opcije_regiona.index(trenutni_region_red)
            )
            aktivan_idx = 0 if (zap_red is None or int(zap_red["aktivan"] if pd.notna(zap_red["aktivan"]) else 1) == 1) else 1
            aktivan_val = r2_3.selectbox("Status:", ["Aktivan (1)", "Neaktivan (0)"], index=aktivan_idx)

            r3_1, r3_2, r3_3, r3_4 = st.columns(4)
            cena_sata_val = r3_1.number_input("Cena sata:", value=float(zap_red["cena_sata"]) if zap_red is not None and pd.notna(zap_red["cena_sata"]) else 0.0, step=10.0)
            cena_km_val = r3_2.number_input("Cena km:", value=float(zap_red["cena_km"]) if zap_red is not None and pd.notna(zap_red["cena_km"]) else 0.0, step=1.0)
            cena_amort_val = r3_3.number_input("Cena amortizacija:", value=float(zap_red["cena_amortizacija"]) if zap_red is not None and pd.notna(zap_red["cena_amortizacija"]) else 0.0, step=10.0)
            min_mes_val = r3_4.number_input("Min. mesečna cena:", value=float(zap_red["min_mesecna_cena"]) if zap_red is not None and pd.notna(zap_red["min_mesecna_cena"]) else 0.0, step=100.0)

            b1, b2 = st.columns(2)
            sacuvaj_zap = b1.form_submit_button("💾 Sačuvaj korisnika", type="primary", use_container_width=True)
            otkazi_zap = b2.form_submit_button("❌ Otkaži", use_container_width=True)

            if otkazi_zap:
                st.session_state["prikazi_formu_zaposleni"] = False
                st.session_state["edit_zaposleni_id"] = None
                st.rerun()

            if sacuvaj_zap:
                if not ime_val.strip() or not lozinka_val.strip():
                    st.error("Ime i prezime i lozinka su obavezni!")
                else:
                    izabrani_nivo = dostupni_nivoi[opcije_uloga.index(uloga_izbor)]
                    aktivan_num = 1 if "1" in aktivan_val else 0
                    formatiran_tel_zap = formatiraj_telefon(tel_val)
                    sacuvani_region = None if region_izbor == "— Bez regiona —" else region_izbor

                    if edit_zap_id is None:
                        auto_inicijali, auto_kor_ime = generisi_inicijale_i_korisnicko(
                            ime_val, df_svi["korisnicko_ime"].tolist()
                        )
                        ok = execute_db(
                            """INSERT INTO zaposleni
                               (ime_prezime, telefon, inicijali, cena_sata, cena_km, cena_amortizacija, min_mesecna_cena, aktivan, korisnicko_ime, lozinka, is_premium, region)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                            (
                                ime_val.strip(), formatiran_tel_zap, auto_inicijali,
                                cena_sata_val, cena_km_val, cena_amort_val, min_mes_val,
                                aktivan_num, auto_kor_ime, lozinka_val.strip(), izabrani_nivo, sacuvani_region
                            )
                        )
                    else:
                        stari_user = str(zap_red["korisnicko_ime"]).strip() if pd.notna(zap_red["korisnicko_ime"]) else ""
                        novi_inic, predlog_user = generisi_inicijale_i_korisnicko(
                            ime_val, df_svi[df_svi["id"] != int(edit_zap_id)]["korisnicko_ime"].tolist()
                        )
                        konacni_user = stari_user if stari_user else predlog_user

                        ok = execute_db(
                            """UPDATE zaposleni SET
                               ime_prezime=%s, telefon=%s, inicijali=%s, cena_sata=%s, cena_km=%s,
                               cena_amortizacija=%s, min_mesecna_cena=%s, aktivan=%s, korisnicko_ime=%s, lozinka=%s, is_premium=%s, region=%s
                               WHERE id=%s""",
                            (
                                ime_val.strip(), formatiran_tel_zap, novi_inic,
                                cena_sata_val, cena_km_val, cena_amort_val, min_mes_val,
                                aktivan_num, konacni_user, lozinka_val.strip(), izabrani_nivo, sacuvani_region,
                                int(edit_zap_id)
                            )
                        )

                    if ok:
                        st.session_state["prikazi_formu_zaposleni"] = False
                        st.session_state["edit_zaposleni_id"] = None
                        st.success("✅ Podaci su sačuvani!")
                        st.rerun()
                    else:
                        st.error("Greška pri upisu u bazu.")

    st.markdown("### 📋 Lista svih korisnika")
    for _, r in df_svi.iterrows():
        zid = int(r["id"])
        je_aktivan = int(r["aktivan"] if pd.notna(r["aktivan"]) else 1) == 1
        nivo_reda = int(r["is_premium"] if pd.notna(r["is_premium"]) else 0)
        status_txt = "🟢 Aktivan" if je_aktivan else "🔴 Neaktivan"
        uloga_txt = naziv_uloge(nivo_reda)
        region_txt = (
            str(r["region"]).strip()
            if ("region" in r and pd.notna(r["region"]) and str(r["region"]).strip())
            else "-"
        )

        with st.container(border=True):
            c1, c2, c3, c4, c5, c6, c7, c8 = st.columns([2.0, 1.2, 1.1, 1.1, 1.2, 1.0, 0.45, 0.45])
            c1.markdown(f"**{r['ime_prezime']}** ({r['inicijali'] if pd.notna(r['inicijali']) else '-'})<br><small>{uloga_txt} | {status_txt}</small>", unsafe_allow_html=True)
            c2.markdown(f"**Korisničko ime:**<br>`{r['korisnicko_ime']}`", unsafe_allow_html=True)
            c3.markdown(f"**Lozinka:**<br>`{r['lozinka']}`", unsafe_allow_html=True)
            c4.markdown(f"**Region:**<br>{region_txt}", unsafe_allow_html=True)
            c5.markdown(f"**Telefon:**<br>{r['telefon'] if pd.notna(r['telefon']) and str(r['telefon']).strip() else '-'}", unsafe_allow_html=True)
            c6.markdown(f"**Sat / Km:**<br>{r['cena_sata'] or 0} / {r['cena_km'] or 0}", unsafe_allow_html=True)

            with c7:
                if st.button("✏️", key=f"edit_zap_{zid}", help="Izmeni korisnika / promeni šifru"):
                    st.session_state["edit_zaposleni_id"] = zid
                    st.session_state["prikazi_formu_zaposleni"] = True
                    st.rerun()

            with c8:
                if zid != stvarni_id:
                    if st.button("🗑️", key=f"del_zap_{zid}", help="Obriši korisnika"):
                        execute_db("DELETE FROM zaposleni WHERE id = %s", (zid,))
                        st.rerun()

            detalji = []
            if pd.notna(r.get("cena_amortizacija")):
                detalji.append(f"Amortizacija: {r['cena_amortizacija']}")
            if pd.notna(r.get("min_mesecna_cena")):
                detalji.append(f"Min. mesečno: {r['min_mesecna_cena']}")
            if pd.notna(r.get("device_model")) and str(r["device_model"]).strip():
                detalji.append(f"Uređaj: {r['device_model']}")
            if pd.notna(r.get("last_seen")) and str(r["last_seen"]).strip():
                detalji.append(f"Poslednji pristup: {r['last_seen']}")
            if detalji:
                st.caption("  |  ".join(detalji))
