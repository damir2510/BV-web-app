import streamlit as st
import pandas as pd
import re
from datetime import datetime
from db_utils import run_query, execute_db
from pristup import proveri_pristup, NIVO_SARADNIK, NIVO_ADMINISTRATOR

st.set_page_config(page_title="Brojevi posla - BV Sistem", layout="wide")

st.markdown("""
    <style>
        [data-testid="stSidebarNav"] ul { display: none; }
    </style>
""", unsafe_allow_html=True)

nivo = proveri_pristup(NIVO_SARADNIK)
is_admin = nivo >= NIVO_ADMINISTRATOR
ime_korisnika = st.session_state.get('ime_korisnika', 'Korisnik')

st.sidebar.markdown(f"👤 Prijavljeni: **{ime_korisnika}**")
if st.sidebar.button("🏠 Početna strana", use_container_width=True):
    st.switch_page("pages/pocetna.py")

def normalizuj_tekst(tekst):
    if tekst is None or (isinstance(tekst, float) and pd.isna(tekst)):
        return ""
    s = str(tekst).lower().strip()
    zamene = {'č': 'c', 'ć': 'c', 'ž': 'z', 'š': 's', 'đ': 'dj'}
    for k, v in zamene.items():
        s = s.replace(k, v)
    return s

st.title("🔢 Brojevi posla")

df_svi = run_query("SELECT * FROM Brojevi_posla ORDER BY Datum DESC, id DESC")

if df_svi.empty:
    st.info("Trenutno nema unetih naloga u tabeli Brojevi_posla.")
    df_otvoreni = pd.DataFrame()
else:
    mask_otvoreni = df_svi["Status_naloga"].fillna("").astype(str).str.strip().str.lower().str.startswith("otvoren")
    df_otvoreni = df_svi[mask_otvoreni].copy()

prikazi_sve_admin = False
if is_admin and not df_svi.empty:
    prikazi_sve_admin = st.checkbox("👁️ Prikaži i zatvorene / ostale naloge (samo za administratore)", value=False)

df_radni = df_svi.copy() if prikazi_sve_admin else df_otvoreni.copy()

pretraga = st.text_input(
    "🔎 Pretraga (broj posla, klijent, mesto, kultura/roba, inspektor, vrsta posla...):",
    ""
).strip()

if not df_radni.empty and pretraga:
    delovi = [normalizuj_tekst(d) for d in pretraga.split() if normalizuj_tekst(d)]
    if delovi:
        kolone_pretraga = [
            c for c in [
                "Br_posla", "Datum", "Inspektor", "Vrsta_posla", "Vrsta_robe", "Roba",
                "Klijent", "Mesto_klijenta", "Klijent_2", "Mesto_klijenta_2",
                "Mesto_kontrole", "Mesto", "Status_naloga", "Izvoz", "Napomena"
            ] if c in df_radni.columns
        ]
        norm_serija = df_radni[kolone_pretraga].fillna("").astype(str).agg(" ".join, axis=1).apply(normalizuj_tekst)
        df_radni = df_radni[norm_serija.apply(lambda txt: all(d in txt for d in delovi))]

st.caption(f"Prikazano naloga: **{len(df_radni)}**")

if not df_radni.empty:
    sakrij_kolone = {"id", "title", "izmena_statusa"}
    vidljive_kolone = [c for c in df_radni.columns if c.lower() not in sakrij_kolone]
    df_prikaz = df_radni[vidljive_kolone].copy()
    if "Datum" in df_prikaz.columns:
        df_prikaz["Datum"] = pd.to_datetime(df_prikaz["Datum"], errors="coerce").dt.strftime("%d.%m.%Y.").fillna("")
    st.dataframe(df_prikaz, use_container_width=True, hide_index=True)
else:
    st.warning("Nema otvorenih naloga koji odgovaraju zadatoj pretrazi.")
if is_admin:
    st.markdown("---")
    st.subheader("🛠️ Upravljanje nalozima (Admin)")

    for klj in ["prikazi_dodaj_bp", "prikazi_edit_bp"]:
        if klj not in st.session_state:
            st.session_state[klj] = False

    c_btn1, c_btn2 = st.columns(2)
    with c_btn1:
        if st.button("➕ Dodaj novi broj posla", type="primary", use_container_width=True):
            st.session_state["prikazi_dodaj_bp"] = not st.session_state["prikazi_dodaj_bp"]
            st.session_state["prikazi_edit_bp"] = False
    with c_btn2:
        if not df_svi.empty:
            if st.button("✏️ Izmeni / Obriši postojeći nalog", use_container_width=True):
                st.session_state["prikazi_edit_bp"] = not st.session_state["prikazi_edit_bp"]
                st.session_state["prikazi_dodaj_bp"] = False

    if st.session_state["prikazi_dodaj_bp"]:
        with st.form("form_dodaj_broj_posla"):
            st.markdown("#### ➕ Unos novog naloga")
            r1_1, r1_2, r1_3, r1_4 = st.columns(4)
            n_br = r1_1.text_input("Broj posla *:")
            n_dat = r1_2.date_input("Datum:", value=datetime.now().date())
            n_insp = r1_3.text_input("Inspektor:")
            n_status = r1_4.selectbox("Status naloga:", ["Otvoren", "Zatvoren", "Otkazan"])

            r2_1, r2_2, r2_3, r2_4 = st.columns(4)
            n_vrsta_p = r2_1.text_input("Vrsta posla:")
            n_vrsta_r = r2_2.text_input("Vrsta robe:")
            n_roba = r2_3.text_input("Roba (kultura):")
            n_izvoz = r2_4.text_input("Izvoz:")

            r3_1, r3_2, r3_3, r3_4 = st.columns(4)
            n_klijent = r3_1.text_input("Klijent:")
            n_mesto_kl = r3_2.text_input("Mesto klijenta:")
            n_klijent_2 = r3_3.text_input("Klijent 2:")
            n_mesto_kl_2 = r3_4.text_input("Mesto klijenta 2:")

            r4_1, r4_2, r4_3 = st.columns([1.2, 1.2, 2.6])
            n_mesto_kont = r4_1.text_input("Mesto kontrole:")
            n_mesto = r4_2.text_input("Mesto:")
            n_napomena = r4_3.text_input("Napomena:")

            b_s1, b_s2 = st.columns(2)
            sacuvaj_bp = b_s1.form_submit_button("💾 Sačuvaj nalog", type="primary", use_container_width=True)
            otkazi_bp = b_s2.form_submit_button("❌ Otkaži", use_container_width=True)

            if otkazi_bp:
                st.session_state["prikazi_dodaj_bp"] = False
                st.rerun()

            if sacuvaj_bp:
                if not n_br.strip():
                    st.error("Broj posla je obavezan!")
                else:
                    ok = execute_db(
                        """INSERT INTO Brojevi_posla
                           (Br_posla, Datum, Inspektor, Vrsta_posla, Vrsta_robe, Roba,
                            Klijent, Mesto_klijenta, Klijent_2, Mesto_klijenta_2,
                            Mesto_kontrole, Mesto, Status_naloga, Izvoz, Napomena, Izmena_statusa)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                        (
                            n_br.strip(), n_dat, n_insp.strip(), n_vrsta_p.strip(), n_vrsta_r.strip(), n_roba.strip(),
                            n_klijent.strip(), n_mesto_kl.strip(), n_klijent_2.strip(), n_mesto_kl_2.strip(),
                            n_mesto_kont.strip(), n_mesto.strip(), n_status, n_izvoz.strip(), n_napomena.strip(),
                            f"{ime_korisnika} ({datetime.now().strftime('%d.%m.%Y. %H:%M')})"
                        )
                    )
                    if ok:
                        st.session_state["prikazi_dodaj_bp"] = False
                        st.success(f"✅ Nalog {n_br.strip()} je uspešno dodat!")
                        st.rerun()

    if st.session_state["prikazi_edit_bp"] and not df_svi.empty:
        izvor_edit = df_radni if not df_radni.empty else df_svi
        mapa_bp = {}
        for _, r in izvor_edit.iterrows():
            bid = int(r["id"])
            oznaka = f"ID {bid} | Br: {r.get('Br_posla') or '-'} | {r.get('Klijent') or '-'} ({r.get('Mesto_klijenta') or '-'}) | {r.get('Status_naloga') or '-'}"
            mapa_bp[oznaka] = r

        izabrani_bp_kljuc = st.selectbox("Izaberi nalog za izmenu ili brisanje:", list(mapa_bp.keys()))
        stari = mapa_bp[izabrani_bp_kljuc]
        stari_id = int(stari["id"])

        with st.form("form_izmeni_broj_posla"):
            st.markdown(f"#### ✏️ Izmena naloga: {stari.get('Br_posla') or stari_id}")
            e1_1, e1_2, e1_3, e1_4 = st.columns(4)
            e_br = e1_1.text_input("Broj posla *:", value=str(stari.get("Br_posla") or ""))
            stari_dat = pd.to_datetime(stari.get("Datum"), errors="coerce")
            e_dat = e1_2.date_input("Datum:", value=stari_dat.date() if pd.notnull(stari_dat) else datetime.now().date())
            e_insp = e1_3.text_input("Inspektor:", value=str(stari.get("Inspektor") or ""))

            statusi_opcije = ["Otvoren", "Zatvoren", "Otkazan"]
            tren_st = str(stari.get("Status_naloga") or "Otvoren").strip()
            if tren_st and tren_st not in statusi_opcije:
                statusi_opcije.insert(0, tren_st)
            e_status = e1_4.selectbox("Status naloga:", statusi_opcije, index=statusi_opcije.index(tren_st) if tren_st in statusi_opcije else 0)

            e2_1, e2_2, e2_3, e2_4 = st.columns(4)
            e_vrsta_p = e2_1.text_input("Vrsta posla:", value=str(stari.get("Vrsta_posla") or ""))
            e_vrsta_r = e2_2.text_input("Vrsta robe:", value=str(stari.get("Vrsta_robe") or ""))
            e_roba = e2_3.text_input("Roba (kultura):", value=str(stari.get("Roba") or ""))
            e_izvoz = e2_4.text_input("Izvoz:", value=str(stari.get("Izvoz") or ""))

            e3_1, e3_2, e3_3, e3_4 = st.columns(4)
            e_klijent = e3_1.text_input("Klijent:", value=str(stari.get("Klijent") or ""))
            e_mesto_kl = e3_2.text_input("Mesto klijenta:", value=str(stari.get("Mesto_klijenta") or ""))
            e_klijent_2 = e3_3.text_input("Klijent 2:", value=str(stari.get("Klijent_2") or ""))
            e_mesto_kl_2 = e3_4.text_input("Mesto klijenta 2:", value=str(stari.get("Mesto_klijenta_2") or ""))

            e4_1, e4_2, e4_3 = st.columns([1.2, 1.2, 2.6])
            e_mesto_kont = e4_1.text_input("Mesto kontrole:", value=str(stari.get("Mesto_kontrole") or ""))
            e_mesto = e4_2.text_input("Mesto:", value=str(stari.get("Mesto") or ""))
            e_napomena = e4_3.text_input("Napomena:", value=str(stari.get("Napomena") or ""))

            potvrdi_del_bp = st.checkbox(f"⚠️ Potvrđujem trajno brisanje naloga {stari.get('Br_posla')} iz baze")

            be1, be2, be3 = st.columns(3)
            sacuvaj_ed_bp = be1.form_submit_button("💾 Sačuvaj izmene", type="primary", use_container_width=True)
            otkazi_ed_bp = be2.form_submit_button("❌ Otkaži", use_container_width=True)
            obrisi_ed_bp = be3.form_submit_button("🗑️ Obriši nalog", use_container_width=True)

            if otkazi_ed_bp:
                st.session_state["prikazi_edit_bp"] = False
                st.rerun()

            if obrisi_ed_bp:
                if not potvrdi_del_bp:
                    st.warning("Prvo štikliraj potvrdu brisanja iznad!")
                else:
                    ok = execute_db("DELETE FROM Brojevi_posla WHERE id = %s", (stari_id,))
                    if ok:
                        st.session_state["prikazi_edit_bp"] = False
                        st.success("✅ Nalog je obrisan iz baze!")
                        st.rerun()

            if sacuvaj_ed_bp:
                if not e_br.strip():
                    st.error("Broj posla je obavezan!")
                else:
                    izmena_info = stari.get("Izmena_statusa")
                    if str(stari.get("Status_naloga") or "").strip() != e_status:
                        izmena_info = f"{e_status} - {ime_korisnika} ({datetime.now().strftime('%d.%m.%Y. %H:%M')})"

                    ok = execute_db(
                        """UPDATE Brojevi_posla SET
                           Br_posla=%s, Datum=%s, Inspektor=%s, Vrsta_posla=%s, Vrsta_robe=%s, Roba=%s,
                           Klijent=%s, Mesto_klijenta=%s, Klijent_2=%s, Mesto_klijenta_2=%s,
                           Mesto_kontrole=%s, Mesto=%s, Status_naloga=%s, Izvoz=%s, Napomena=%s, Izmena_statusa=%s
                           WHERE id=%s""",
                        (
                            e_br.strip(), e_dat, e_insp.strip(), e_vrsta_p.strip(), e_vrsta_r.strip(), e_roba.strip(),
                            e_klijent.strip(), e_mesto_kl.strip(), e_klijent_2.strip(), e_mesto_kl_2.strip(),
                            e_mesto_kont.strip(), e_mesto.strip(), e_status, e_izvoz.strip(), e_napomena.strip(),
                            izmena_info, stari_id
                        )
                    )
                    if ok:
                        st.session_state["prikazi_edit_bp"] = False
                        st.success(f"✅ Izmene za nalog {e_br.strip()} su sačuvane!")
                        st.rerun()
