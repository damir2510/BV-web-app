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
        @media (max-width: 768px) {
            .block-container {
                padding-top: 1rem !important;
                padding-left: 0.6rem !important;
                padding-right: 0.6rem !important;
            }
            div[data-testid="stHorizontalBlock"] {
                gap: 0.35rem !important;
            }
            .stButton > button {
                padding-left: 0.45rem !important;
                padding-right: 0.45rem !important;
                font-size: 0.85rem !important;
            }
        }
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


def val_str(red, kolona, prazno="-"):
    if red is None:
        return prazno
    v = red.get(kolona) if hasattr(red, "get") else (red[kolona] if kolona in red else None)
    if v is None or pd.isna(v) or str(v).strip() in ["", "None", "nan", "NaT"]:
        return prazno
    return str(v).strip()


def generisi_sledeci_broj_posla(df_brojevi, datum_naloga):
    """Pregleda postojeće brojeve u bazi za zadnju dve cifre godine (xx/GG) i vraća max + 1."""
    godina_2 = datum_naloga.strftime("%y")
    sufiks = f"/{godina_2}"
    max_br = 0

    if df_brojevi is not None and not df_brojevi.empty and "Br_posla" in df_brojevi.columns:
        for val in df_brojevi["Br_posla"].dropna():
            s = str(val).strip()
            if s.endswith(sufiks):
                levo = s[:-len(sufiks)].strip()
                m = re.match(r"^(\d+)$", levo)
                if m:
                    br = int(m.group(1))
                    if br > max_br:
                        max_br = br

    return f"{max_br + 1:02d}{sufiks}"


st.title("🔢 Brojevi posla")

df_svi = run_query("SELECT * FROM Brojevi_posla ORDER BY Datum DESC, id DESC")
if df_svi is None:
    df_svi = pd.DataFrame()

if is_admin:
    if "prikazi_formu_bp" not in st.session_state:
        st.session_state["prikazi_formu_bp"] = False
    if "edit_bp_id" not in st.session_state:
        st.session_state["edit_bp_id"] = None

    edit_id = st.session_state["edit_bp_id"]
    stari = None
    if edit_id is not None and not df_svi.empty and "id" in df_svi.columns:
        m = df_svi[df_svi["id"] == int(edit_id)]
        if not m.empty:
            stari = m.iloc[0]

    je_novi_unos = st.session_state["prikazi_formu_bp"] and stari is None

    # Dugme se sakriva čim se otvori forma za novi posao, a vraća po čuvanju ili otkazivanju
    if not je_novi_unos:
        c_adm1, c_adm2 = st.columns([1.5, 4.5])
        if c_adm1.button("➕ Dodaj novi broj posla", type="primary", use_container_width=True):
            st.session_state["edit_bp_id"] = None
            st.session_state["prikazi_formu_bp"] = True
            st.rerun()

    if st.session_state["prikazi_formu_bp"]:
        df_zap = run_query("SELECT * FROM zaposleni")
        inspektori_lista = []
        if df_zap is not None and not df_zap.empty:
            for _, r in df_zap.iterrows():
                ime = str(r.get("Ime", "")).strip() if pd.notna(r.get("Ime")) else ""
                prezime = str(r.get("Prezime", "")).strip() if pd.notna(r.get("Prezime")) else ""
                puno = f"{ime} {prezime}".strip()
                if puno and puno not in inspektori_lista:
                    inspektori_lista.append(puno)
            inspektori_lista.sort()

        df_kat = run_query("SELECT naziv FROM Kategorija ORDER BY naziv ASC")
        vrste_robe_lista = (
            [str(x).strip() for x in df_kat["naziv"].dropna().unique() if str(x).strip()]
            if df_kat is not None and not df_kat.empty and "naziv" in df_kat.columns
            else []
        )

        df_kul = run_query("SELECT Naziv_kulture, Kategorija_obim, Vidljiva FROM Kulture ORDER BY Naziv_kulture ASC")

        with st.container(border=True):
            st.markdown(
                f"#### {'✏️ Izmena naloga: ' + val_str(stari, 'Br_posla') if stari is not None else '📥 Unos novog naloga'}"
            )

            stari_dat = pd.to_datetime(stari["Datum"], errors="coerce") if (stari is not None and "Datum" in stari) else pd.NaT
            podrazumevani_datum = stari_dat.date() if pd.notnull(stari_dat) else datetime.now().date()

            r1_1, r1_2, r1_3 = st.columns([1.2, 1.3, 2.0] if stari is None else [1.2, 1.2, 1.6])
            f_dat = r1_1.date_input("Datum:", value=podrazumevani_datum, key="bp_datum")

            if stari is None:
                auto_br = generisi_sledeci_broj_posla(df_svi, f_dat)
                r1_2.text_input("Broj posla (automatski):", value=auto_br, disabled=True)
                f_br = auto_br
            else:
                f_br = r1_2.text_input("Broj posla *:", value=val_str(stari, "Br_posla", ""))

            tren_insp = val_str(stari, "Inspektor", "") if stari is not None else ""
            opcije_insp = ["-- Izaberi inspektora --"] + inspektori_lista
            if tren_insp and tren_insp not in opcije_insp:
                opcije_insp.append(tren_insp)
            idx_insp = opcije_insp.index(tren_insp) if tren_insp in opcije_insp else 0
            f_insp = r1_3.selectbox("Inspektor:", opcije_insp, index=idx_insp, key="bp_inspektor")

            if stari is not None:
                r1_4 = st.columns(1)[0]
                statusi_opcije = ["Otvoren", "Zatvoren", "Storniran"]
                tren_st = val_str(stari, "Status_naloga", "Otvoren")
                if tren_st and tren_st not in statusi_opcije:
                    statusi_opcije.insert(0, tren_st)
                idx_st = statusi_opcije.index(tren_st) if tren_st in statusi_opcije else 0
                f_status = r1_4.selectbox("Status naloga:", statusi_opcije, index=idx_st, key="bp_status")
            else:
                f_status = "Otvoren"

            r2_1, r2_2, r2_3, r2_4 = st.columns([1.3, 1.5, 1.7, 1.2])
            f_vrsta_p = r2_1.text_input("Vrsta posla:", value=val_str(stari, "Vrsta_posla", "") if stari is not None else "")

            tren_vrsta_r = val_str(stari, "Vrsta_robe", "") if stari is not None else ""
            opcije_vrsta_r = ["-- Izaberi vrstu robe --"] + vrste_robe_lista
            if tren_vrsta_r and tren_vrsta_r not in opcije_vrsta_r:
                opcije_vrsta_r.append(tren_vrsta_r)
            idx_vrsta_r = opcije_vrsta_r.index(tren_vrsta_r) if tren_vrsta_r in opcije_vrsta_r else 0
            f_vrsta_r = r2_2.selectbox("Vrsta robe:", opcije_vrsta_r, index=idx_vrsta_r, key="bp_vrsta_robe")

            # Roba iz tabele Kulture (Naziv_kulture) gde Kategorija_obim == Vrsta robe i Vidljiva == 1
            dostupne_robe = []
            if f_vrsta_r != "-- Izaberi vrstu robe --" and df_kul is not None and not df_kul.empty:
                vrsta_norm = f_vrsta_r.strip().lower()
                for _, rk in df_kul.iterrows():
                    kat_k = str(rk["Kategorija_obim"]).strip().lower() if "Kategorija_obim" in rk and pd.notna(rk["Kategorija_obim"]) else ""
                    vid_k = int(rk["Vidljiva"]) if "Vidljiva" in rk and pd.notna(rk["Vidljiva"]) else 1
                    naz_k = str(rk["Naziv_kulture"]).strip() if "Naziv_kulture" in rk and pd.notna(rk["Naziv_kulture"]) else ""
                    if kat_k == vrsta_norm and vid_k == 1 and naz_k and naz_k not in dostupne_robe:
                        dostupne_robe.append(naz_k)

            tren_roba = val_str(stari, "Roba", "") if stari is not None else ""
            if dostupne_robe:
                opcije_roba = ["-- Izaberi robu --"] + dostupne_robe
                if tren_roba and tren_roba not in opcije_roba:
                    opcije_roba.append(tren_roba)
                idx_roba = opcije_roba.index(tren_roba) if tren_roba in opcije_roba else 0
                izabrana_roba = r2_3.selectbox("Roba:", opcije_roba, index=idx_roba, key="bp_roba")
                f_roba = "" if izabrana_roba == "-- Izaberi robu --" else izabrana_roba
            else:
                if tren_roba:
                    opcije_roba = [tren_roba, "-- Nema vidljivih kultura za ovu vrstu --"]
                    izabrana_roba = r2_3.selectbox("Roba:", opcije_roba, index=0, key="bp_roba_fallback")
                    f_roba = "" if izabrana_roba.startswith("--") else izabrana_roba
                else:
                    r2_3.selectbox("Roba:", ["-- Nema vidljivih kultura za ovu vrstu --"], index=0, disabled=True, key="bp_roba_empty")
                    f_roba = ""

            f_izvoz = r2_4.text_input("Izvoz:", value=val_str(stari, "Izvoz", "") if stari is not None else "")

            r3_1, r3_2, r3_3, r3_4 = st.columns(4)
            f_klijent = r3_1.text_input("Klijent:", value=val_str(stari, "Klijent", "") if stari is not None else "")
            f_mesto_kl = r3_2.text_input("Mesto klijenta:", value=val_str(stari, "Mesto_klijenta", "") if stari is not None else "")
            f_klijent_2 = r3_3.text_input("Klijent 2:", value=val_str(stari, "Klijent_2", "") if stari is not None else "")
            f_mesto_kl_2 = r3_4.text_input("Mesto klijenta 2:", value=val_str(stari, "Mesto_klijenta_2", "") if stari is not None else "")

            r4_1, r4_2, r4_3 = st.columns([1.2, 1.2, 2.6])
            f_mesto_kont = r4_1.text_input("Mesto kontrole:", value=val_str(stari, "Mesto_kontrole", "") if stari is not None else "")
            f_mesto = r4_2.text_input("Mesto:", value=val_str(stari, "Mesto", "") if stari is not None else "")
            f_napomena = r4_3.text_input("Napomena:", value=val_str(stari, "Napomena", "") if stari is not None else "")

            potvrdi_del = False
            if stari is not None:
                potvrdi_del = st.checkbox(f"⚠️ Potvrđujem trajno brisanje naloga {val_str(stari, 'Br_posla')} iz baze")

            if stari is not None:
                b1, b2, b3 = st.columns(3)
                sacuvaj_bp = b1.button("💾 Sačuvaj izmene", type="primary", use_container_width=True)
                otkazi_bp = b2.button("❌ Otkaži", use_container_width=True)
                obrisi_bp = b3.button("🗑️ Obriši nalog", use_container_width=True)
            else:
                b1, b2 = st.columns(2)
                sacuvaj_bp = b1.button("💾 Sačuvaj nalog", type="primary", use_container_width=True)
                otkazi_bp = b2.button("❌ Otkaži", use_container_width=True)
                obrisi_bp = False

            if otkazi_bp:
                st.session_state["prikazi_formu_bp"] = False
                st.session_state["edit_bp_id"] = None
                st.rerun()

            if obrisi_bp:
                if not potvrdi_del:
                    st.warning("Prvo štikliraj potvrdu brisanja iznad!")
                else:
                    ok = execute_db("DELETE FROM Brojevi_posla WHERE id = %s", (int(edit_id),))
                    if ok:
                        st.session_state["prikazi_formu_bp"] = False
                        st.session_state["edit_bp_id"] = None
                        st.success("✅ Nalog je obrisan iz baze!")
                        st.rerun()

            if sacuvaj_bp:
                konacni_br = generisi_sledeci_broj_posla(df_svi, f_dat) if stari is None else f_br.strip()
                konacni_insp = "" if f_insp == "-- Izaberi inspektora --" else f_insp.strip()
                konacna_vrsta_r = "" if f_vrsta_r == "-- Izaberi vrstu robe --" else f_vrsta_r.strip()

                if not konacni_br:
                    st.error("Broj posla je obavezan!")
                else:
                    if stari is None:
                        ok = execute_db(
                            """INSERT INTO Brojevi_posla
                               (Br_posla, Datum, Inspektor, Vrsta_posla, Vrsta_robe, Roba,
                                Klijent, Mesto_klijenta, Klijent_2, Mesto_klijenta_2,
                                Mesto_kontrole, Mesto, Status_naloga, Izvoz, Napomena, Izmena_statusa)
                               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                            (
                                konacni_br, f_dat, konacni_insp, f_vrsta_p.strip(), konacna_vrsta_r, f_roba.strip(),
                                f_klijent.strip(), f_mesto_kl.strip(), f_klijent_2.strip(), f_mesto_kl_2.strip(),
                                f_mesto_kont.strip(), f_mesto.strip(), "Otvoren", f_izvoz.strip(), f_napomena.strip(),
                                f"{ime_korisnika} ({datetime.now().strftime('%d.%m.%Y. %H:%M')})"
                            )
                        )
                    else:
                        izmena_info = stari["Izmena_statusa"] if "Izmena_statusa" in stari else None
                        if val_str(stari, "Status_naloga", "") != f_status:
                            izmena_info = f"{f_status} - {ime_korisnika} ({datetime.now().strftime('%d.%m.%Y. %H:%M')})"
                        ok = execute_db(
                            """UPDATE Brojevi_posla SET
                               Br_posla=%s, Datum=%s, Inspektor=%s, Vrsta_posla=%s, Vrsta_robe=%s, Roba=%s,
                               Klijent=%s, Mesto_klijenta=%s, Klijent_2=%s, Mesto_klijenta_2=%s,
                               Mesto_kontrole=%s, Mesto=%s, Status_naloga=%s, Izvoz=%s, Napomena=%s, Izmena_statusa=%s
                               WHERE id=%s""",
                            (
                                konacni_br, f_dat, konacni_insp, f_vrsta_p.strip(), konacna_vrsta_r, f_roba.strip(),
                                f_klijent.strip(), f_mesto_kl.strip(), f_klijent_2.strip(), f_mesto_kl_2.strip(),
                                f_mesto_kont.strip(), f_mesto.strip(), f_status, f_izvoz.strip(), f_napomena.strip(),
                                izmena_info, int(edit_id)
                            )
                        )

                    if ok:
                        st.session_state["prikazi_formu_bp"] = False
                        st.session_state["edit_bp_id"] = None
                        st.success(f"✅ Nalog {konacni_br} je uspešno sačuvan!")
                        st.rerun()

st.markdown("---")
if df_svi.empty:
    st.info("Trenutno nema unetih naloga u tabeli Brojevi_posla.")
    st.stop()

mask_otvoreni = df_svi["Status_naloga"].fillna("").astype(str).str.strip().str.lower().str.startswith("otvoren")
df_radni = df_svi[mask_otvoreni].copy()

if is_admin:
    if st.checkbox("👁️ Prikaži i zatvorene / stornirane naloge (Admin)", value=False):
        df_radni = df_svi.copy()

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

st.markdown("---")

if is_admin and not df_radni.empty:
    c_naslov, c_stat_izbor, c_stat_btn = st.columns([2.8, 1.2, 1.2])
    c_naslov.subheader(f"📋 Pronađeni nalozi ({len(df_radni)})")
    novi_grupni_status = c_stat_izbor.selectbox(
        "Novi status:",
        ["Zatvoren", "Storniran"],
        key="grupni_status_izbor",
        label_visibility="collapsed"
    )
    klik_izmeni_status = c_stat_btn.button(
        "🔄 Izmeni status",
        type="primary",
        use_container_width=True
    )
    st.markdown(
        "<div style='text-align: right; font-size: 12px; color: gray; margin-bottom: 4px;'>"
        "☑️ <b>Selektuj</b> &nbsp;&nbsp; ✏️ <b>Izmeni</b></div>",
        unsafe_allow_html=True
    )
else:
    st.subheader(f"📋 Pronađeni nalozi ({len(df_radni)})")
    novi_grupni_status = None
    klik_izmeni_status = False

if df_radni.empty:
    st.warning("Nema otvorenih naloga koji odgovaraju zadatoj pretrazi.")
else:
    selektovani_ids = []

    for _, red in df_radni.iterrows():
        bp_id = int(red["id"])
        br_posla = val_str(red, "Br_posla")
        dt_val = pd.to_datetime(red["Datum"] if "Datum" in red else None, errors="coerce")
        datum_str = dt_val.strftime("%d.%m.%Y.") if pd.notnull(dt_val) else "-"
        inspektor = val_str(red, "Inspektor")
        vrsta_posla = val_str(red, "Vrsta_posla")
        vrsta_robe = val_str(red, "Vrsta_robe")
        roba = val_str(red, "Roba")

        klijent = val_str(red, "Klijent", "")
        mesto_kl = val_str(red, "Mesto_klijenta", "")
        klijent_1_pun = f"{klijent} ({mesto_kl})" if (klijent and mesto_kl) else (klijent or "-")

        klijent_2 = val_str(red, "Klijent_2", "")
        mesto_kl_2 = val_str(red, "Mesto_klijenta_2", "")
        klijent_2_pun = f"{klijent_2} ({mesto_kl_2})" if (klijent_2 and mesto_kl_2) else klijent_2

        if klijent_2_pun:
            klijent_prikaz = f"**{klijent_1_pun}**<br>**{klijent_2_pun}**"
        else:
            klijent_prikaz = f"**{klijent_1_pun}**"

        mesto_kontrole = val_str(red, "Mesto_kontrole", "")
        mesto = val_str(red, "Mesto", "")
        if mesto_kontrole and mesto:
            mesto_kontrole_pun = f"{mesto_kontrole} ({mesto})"
        else:
            mesto_kontrole_pun = mesto_kontrole or mesto or "-"

        status_naloga = val_str(red, "Status_naloga")
        izvoz = val_str(red, "Izvoz", "")
        napomena = val_str(red, "Napomena", "")

        st_low = status_naloga.lower()
        if st_low.startswith("otvoren"):
            status_prikaz = f"🟢 {status_naloga}"
        elif st_low.startswith("zatvoren"):
            status_prikaz = f"🔴 {status_naloga}"
        elif st_low.startswith("storniran"):
            status_prikaz = f"⚫ {status_naloga}"
        else:
            status_prikaz = status_naloga

        with st.container(border=True):
            cols = (
                st.columns([1.25, 1.05, 2.35, 1.6, 1.55, 1.5, 1.05, 0.28, 0.34])
                if is_admin
                else st.columns([1.25, 1.05, 2.45, 1.7, 1.7, 1.5, 1.1])
            )
            cols[0].markdown(f"**Br. posla:**<br>**{br_posla}**", unsafe_allow_html=True)
            cols[1].markdown(f"**Datum:**<br>{datum_str}", unsafe_allow_html=True)
            cols[2].markdown(f"**Klijent:**<br>{klijent_prikaz}", unsafe_allow_html=True)
            cols[3].markdown(f"**Roba / Vrsta:**<br>{roba} ({vrsta_robe})", unsafe_allow_html=True)
            cols[4].markdown(f"**Vrsta posla:**<br>{vrsta_posla}", unsafe_allow_html=True)
            cols[5].markdown(f"**Mesto kontrole:**<br>{mesto_kontrole_pun}", unsafe_allow_html=True)
            cols[6].markdown(f"**Status:**<br>{status_prikaz}", unsafe_allow_html=True)

            if is_admin:
                with cols[7]:
                    st.markdown("<div style='margin-top: 8px;'></div>", unsafe_allow_html=True)
                    if st.checkbox("Selektuj", key=f"sel_bp_{bp_id}", label_visibility="collapsed"):
                        selektovani_ids.append(bp_id)

                with cols[8]:
                    if st.button("✏️", key=f"edit_bp_{bp_id}", help="Izmeni ili obriši nalog"):
                        st.session_state["edit_bp_id"] = bp_id
                        st.session_state["prikazi_formu_bp"] = True
                        st.rerun()

            detalji = [f"👤 Inspektor: {inspektor}"]
            if izvoz:
                detalji.append(f"🚢 Izvoz: {izvoz}")
            if napomena:
                detalji.append(f"📝 Napomena: {napomena}")

            st.caption("  |  ".join(detalji))

    if is_admin and klik_izmeni_status:
        if not selektovani_ids:
            st.warning("⚠️ Prvo štikliraj bar jedan nalog za promenu statusa!")
        else:
            izmena_zapis = f"{novi_grupni_status} - {ime_korisnika} ({datetime.now().strftime('%d.%m.%Y. %H:%M')})"
            placeholders = ", ".join(["%s"] * len(selektovani_ids))
            sql = f"UPDATE Brojevi_posla SET Status_naloga = %s, Izmena_statusa = %s WHERE id IN ({placeholders})"
            ok = execute_db(sql, [novi_grupni_status, izmena_zapis] + selektovani_ids)
            if ok:
                for sid in selektovani_ids:
                    if f"sel_bp_{sid}" in st.session_state:
                        del st.session_state[f"sel_bp_{sid}"]
                st.success(f"✅ Status za {len(selektovani_ids)} nalog(a) je promenjen u '{novi_grupni_status}'!")
                st.rerun()
            else:
                st.error("Greška pri promeni statusa u bazi.")
