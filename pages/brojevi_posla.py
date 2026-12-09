import streamlit as st
import pandas as pd
import re
import urllib.parse
from datetime import datetime
from db_utils import run_query, execute_db
from pristup import proveri_pristup, NIVO_SARADNIK, NIVO_ADMINISTRATOR

st.set_page_config(page_title="Brojevi posla - BV Sistem", layout="wide")

st.markdown("""
    <style>
        [data-testid="stSidebarNav"] ul { display: none; }
        .akcije-red {
            display: flex;
            align-items: center;
            justify-content: flex-end;
            gap: 6px;
            margin-top: 6px;
        }
        .wa-btn-link {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 38px;
            height: 38px;
            border-radius: 0.5rem;
            border: 1px solid rgba(49, 51, 63, 0.2);
            background-color: #25D366;
            color: #ffffff !important;
            text-decoration: none !important;
            font-size: 1.05rem;
            line-height: 1;
            flex-shrink: 0;
        }
        .wa-btn-link:hover {
            background-color: #1ebe5d;
            border-color: #1ebe5d;
        }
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
            .wa-btn-link {
                width: 34px;
                height: 34px;
                font-size: 0.95rem;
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


def je_filijala_jedan(val):
    if val is None or pd.isna(val):
        return False
    if isinstance(val, (int, float)):
        return int(val) == 1
    return str(val).strip().lower() in ["1", "true", "da"]


def je_status_otvoren(status_val):
    s = normalizuj_tekst(status_val)
    return s.startswith("otvoren")


def format_par_naziv_mesto(naziv, mesto):
    n = (naziv or "").strip()
    m = (mesto or "").strip()
    if n and m:
        return f"{n} ({m})"
    return n or m or "-"


def format_izvoz_da_ne(val):
    s = normalizuj_tekst(val)
    if s in ["da", "yes", "true", "1", "izvoz"]:
        return "Da"
    return "Ne"


def napravi_whatsapp_url(podaci, br_posla):
    dt_p = pd.to_datetime(podaci.get("Datum"), errors="coerce")
    datum_txt = dt_p.strftime("%d.%m.%Y.") if pd.notnull(dt_p) else "-"
    klijent_txt = format_par_naziv_mesto(podaci.get("Klijent"), podaci.get("Mesto_klijenta"))
    mk_txt = format_par_naziv_mesto(podaci.get("Mesto_kontrole"), podaci.get("Mesto"))
    izvoz_txt = format_izvoz_da_ne(podaci.get("Izvoz"))

    linije = [
        f"Nalog br: {br_posla}",
        f"Datum: {datum_txt}",
        f"Klijent: {klijent_txt}",
    ]
    if podaci.get("Klijent_2") or podaci.get("Mesto_klijenta_2"):
        k2_txt = format_par_naziv_mesto(podaci.get("Klijent_2"), podaci.get("Mesto_klijenta_2"))
        linije.append(f"Klijent 2: {k2_txt}")

    linije.extend([
        f"Mesto kontrole: {mk_txt}",
        f"Vrsta posla: {podaci.get('Vrsta_posla') or '-'}",
        f"Vrsta robe: {podaci.get('Vrsta_robe') or '-'}",
        f"Roba: {podaci.get('Roba') or '-'}",
        f"Izvoz: {izvoz_txt}",
    ])
    if podaci.get("Napomena"):
        linije.append(f"Napomena: {podaci.get('Napomena')}")

    tekst = "\n".join(linije)
    return "https://api.whatsapp.com/send?text=" + urllib.parse.quote(tekst)


def generisi_sledeci_broj_posla(df_brojevi, datum_naloga):
    """Pregleda postojeće brojeve u bazi za zadnje dve cifre godine (xx/GG) i vraća max + 1."""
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


def lista_iz_kolone(df, kolona):
    if df is None or df.empty or kolona not in df.columns:
        return []
    stavke = []
    for x in df[kolona].dropna():
        s = str(x).strip()
        if s and s not in stavke:
            stavke.append(s)
    stavke.sort()
    return stavke


def mesta_za_klijenta(df_klijenti, naziv_klijenta, sva_mesta):
    if not naziv_klijenta or df_klijenti is None or df_klijenti.empty:
        return sva_mesta
    if "klijent" not in df_klijenti.columns or "mesto" not in df_klijenti.columns:
        return sva_mesta

    cilj = naziv_klijenta.strip().lower()
    prioritetna = []
    opciona = []

    for _, r in df_klijenti.iterrows():
        k_val = str(r["klijent"]).strip().lower() if pd.notna(r["klijent"]) else ""
        m_val = str(r["mesto"]).strip() if pd.notna(r["mesto"]) else ""
        if k_val != cilj or not m_val:
            continue

        f_val = r["filijala"] if "filijala" in r else None
        if je_filijala_jedan(f_val):
            if m_val not in prioritetna:
                prioritetna.append(m_val)
        else:
            if m_val not in opciona:
                opciona.append(m_val)

    prioritetna.sort()
    opciona = [m for m in sorted(opciona) if m not in prioritetna]

    rezultat = prioritetna + opciona
    return rezultat if rezultat else sva_mesta


def selectbox_sa_opcijom(container, label, opcije, trenutna_vrednost, prazno_label, key):
    lista = [prazno_label] + opcije
    if trenutna_vrednost and trenutna_vrednost not in lista:
        lista.append(trenutna_vrednost)
    idx = lista.index(trenutna_vrednost) if trenutna_vrednost in lista else 0
    izabrano = container.selectbox(label, lista, index=idx, key=key)
    return "" if izabrano == prazno_label else izabrano


def selectbox_mesta_klijenta(container, label, opcije_mesta, trenutna_vrednost, key, podrazumevaj_prvo=False):
    if not opcije_mesta:
        container.selectbox(label, ["-- Nema mesta --"], index=0, disabled=True, key=key)
        return ""
    if trenutna_vrednost and trenutna_vrednost in opcije_mesta:
        idx = opcije_mesta.index(trenutna_vrednost)
    elif podrazumevaj_prvo:
        idx = 0
    else:
        opcije_sa_praznim = ["-- Izaberi mesto --"] + opcije_mesta
        izabrano = container.selectbox(label, opcije_sa_praznim, index=0, key=key)
        return "" if izabrano == "-- Izaberi mesto --" else izabrano

    return container.selectbox(label, opcije_mesta, index=idx, key=key)


def skup_klijenata_i_mesta(k1, m1, k2, m2):
    """Vraća skup parova (klijent, mesto) nezavisno od redosleda (za duplu kontrolu)."""
    parovi = set()
    if normalizuj_tekst(k1) or normalizuj_tekst(m1):
        parovi.add((normalizuj_tekst(k1), normalizuj_tekst(m1)))
    if normalizuj_tekst(k2) or normalizuj_tekst(m2):
        parovi.add((normalizuj_tekst(k2), normalizuj_tekst(m2)))
    return parovi


def pronadji_duplikat_naloga(df_brojevi, novi_podaci):
    """
    Vraća postojeći red (Series) ako nalog već postoji po poslovnim pravilima:
    - isti Br_posla, ILI
    - za OTVORENE naloge: isti skup (klijent, mesto) - uključujući obrnut redosled kod duple kontrole -
      uz istu vrstu posla, vrstu robe, robu, mesto kontrole i mesto (bez obzira na inspektora).
    """
    if df_brojevi is None or df_brojevi.empty:
        return None

    novi_br = normalizuj_tekst(novi_podaci.get("Br_posla", ""))
    novi_vp = normalizuj_tekst(novi_podaci.get("Vrsta_posla", ""))
    novi_vr = normalizuj_tekst(novi_podaci.get("Vrsta_robe", ""))
    novi_rb = normalizuj_tekst(novi_podaci.get("Roba", ""))
    novi_mk = normalizuj_tekst(novi_podaci.get("Mesto_kontrole", ""))
    novi_m = normalizuj_tekst(novi_podaci.get("Mesto", ""))
    novi_parovi = skup_klijenata_i_mesta(
        novi_podaci.get("Klijent", ""),
        novi_podaci.get("Mesto_klijenta", ""),
        novi_podaci.get("Klijent_2", ""),
        novi_podaci.get("Mesto_klijenta_2", ""),
    )

    for _, red in df_brojevi.iterrows():
        post_br = normalizuj_tekst(val_str(red, "Br_posla", ""))
        if novi_br and post_br == novi_br:
            return red

        if not je_status_otvoren(val_str(red, "Status_naloga", "")):
            continue

        post_vp = normalizuj_tekst(val_str(red, "Vrsta_posla", ""))
        post_vr = normalizuj_tekst(val_str(red, "Vrsta_robe", ""))
        post_rb = normalizuj_tekst(val_str(red, "Roba", ""))
        post_mk = normalizuj_tekst(val_str(red, "Mesto_kontrole", ""))
        post_m = normalizuj_tekst(val_str(red, "Mesto", ""))

        if (
            post_vp == novi_vp
            and post_vr == novi_vr
            and post_rb == novi_rb
            and post_mk == novi_mk
            and post_m == novi_m
        ):
            post_parovi = skup_klijenata_i_mesta(
                val_str(red, "Klijent", ""),
                val_str(red, "Mesto_klijenta", ""),
                val_str(red, "Klijent_2", ""),
                val_str(red, "Mesto_klijenta_2", ""),
            )
            if novi_parovi and novi_parovi == post_parovi:
                return red

    return None


def prikazi_izgled_naloga(podaci, za_kreiranje=False):
    """Prikazuje čitljiv izgled naloga (za potvrdu kreiranja ili za već zaveden nalog)."""
    with st.container(border=True):
        if za_kreiranje:
            c1, c2 = st.columns(2)
            c1.markdown(f"**Broj posla:** {podaci.get('Br_posla', '-')}")
            dt_p = pd.to_datetime(podaci.get("Datum"), errors="coerce")
            c2.markdown(f"**Datum:** {dt_p.strftime('%d.%m.%Y.') if pd.notnull(dt_p) else '-'}")
        else:
            c1, c2, c3 = st.columns(3)
            c1.markdown(f"**Broj posla:** {podaci.get('Br_posla', '-')}")
            dt_p = pd.to_datetime(podaci.get("Datum"), errors="coerce")
            c2.markdown(f"**Datum:** {dt_p.strftime('%d.%m.%Y.') if pd.notnull(dt_p) else '-'}")
            c3.markdown(f"**Status naloga:** {podaci.get('Status_naloga', 'Otvoren')}")

        ima_k2 = bool(podaci.get("Klijent_2") or podaci.get("Mesto_klijenta_2"))
        if za_kreiranje:
            ck1, ck2 = st.columns(2)
            ck1.markdown(f"**Klijent:** {format_par_naziv_mesto(podaci.get('Klijent'), podaci.get('Mesto_klijenta'))}")
            if ima_k2:
                k2_opis = format_par_naziv_mesto(podaci.get("Klijent_2"), podaci.get("Mesto_klijenta_2"))
                ck2.markdown(f"**Dupla nominacija:** Da — {k2_opis}")
            else:
                ck2.markdown("**Dupla nominacija:** Ne")
        else:
            if ima_k2:
                ck1, ck2 = st.columns(2)
                ck1.markdown(f"**Klijent:** {format_par_naziv_mesto(podaci.get('Klijent'), podaci.get('Mesto_klijenta'))}")
                ck2.markdown(f"**Klijent 2:** {format_par_naziv_mesto(podaci.get('Klijent_2'), podaci.get('Mesto_klijenta_2'))}")
            else:
                st.markdown(f"**Klijent:** {format_par_naziv_mesto(podaci.get('Klijent'), podaci.get('Mesto_klijenta'))}")

        c_mk, c_vp = st.columns(2)
        c_mk.markdown(f"**Mesto kontrole:** {format_par_naziv_mesto(podaci.get('Mesto_kontrole'), podaci.get('Mesto'))}")
        c_vp.markdown(f"**Vrsta posla:** {podaci.get('Vrsta_posla') or '-'}")

        c_vr, c_rb, c_iz = st.columns(3)
        c_vr.markdown(f"**Vrsta robe:** {podaci.get('Vrsta_robe') or '-'}")
        c_rb.markdown(f"**Roba:** {podaci.get('Roba') or '-'}")
        c_iz.markdown(f"**Izvoz:** {format_izvoz_da_ne(podaci.get('Izvoz'))}")

        if podaci.get("Napomena"):
            st.caption(f"📝 Napomena: {podaci.get('Napomena')}")


def upisi_novi_nalog_u_bazu(nacrt):
    """Upisuje nacrt naloga u bazu uz proveru duplikata i vraća (ok, konacni_br, dupl_provera)."""
    df_sveze = run_query("SELECT * FROM Brojevi_posla")
    if df_sveze is None:
        df_sveze = pd.DataFrame()

    dupl_provera = pronadji_duplikat_naloga(df_sveze, {**nacrt, "Br_posla": ""})
    if dupl_provera is not None:
        return False, None, dupl_provera

    konacni_br = generisi_sledeci_broj_posla(df_sveze, nacrt["Datum"])
    izvoz_db = "Izvoz" if format_izvoz_da_ne(nacrt.get("Izvoz")) == "Da" else ""

    ok = execute_db(
        """INSERT INTO Brojevi_posla
           (Br_posla, Datum, Inspektor, Vrsta_posla, Vrsta_robe, Roba,
            Klijent, Mesto_klijenta, Klijent_2, Mesto_klijenta_2,
            Mesto_kontrole, Mesto, Status_naloga, Izvoz, Napomena, Izmena_statusa)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            konacni_br,
            nacrt["Datum"],
            nacrt["Inspektor"],
            nacrt["Vrsta_posla"],
            nacrt["Vrsta_robe"],
            nacrt["Roba"],
            nacrt["Klijent"],
            nacrt["Mesto_klijenta"],
            nacrt["Klijent_2"],
            nacrt["Mesto_klijenta_2"],
            nacrt["Mesto_kontrole"],
            nacrt["Mesto"],
            "Otvoren",
            izvoz_db,
            nacrt["Napomena"],
            f"{ime_korisnika} ({datetime.now().strftime('%d.%m.%Y. %H:%M')})",
        ),
    )
    return bool(ok), konacni_br, None


def primeni_grupni_status(selektovani_ids, novi_status):
    if not selektovani_ids:
        st.warning("⚠️ Prvo štikliraj bar jedan nalog za promenu statusa!")
        return
    izmena_zapis = f"{novi_status} - {ime_korisnika} ({datetime.now().strftime('%d.%m.%Y. %H:%M')})"
    placeholders = ", ".join(["%s"] * len(selektovani_ids))
    sql = f"UPDATE Brojevi_posla SET Status_naloga = %s, Izmena_statusa = %s WHERE id IN ({placeholders})"
    ok = execute_db(sql, [novi_status, izmena_zapis] + selektovani_ids)
    if ok:
        for sid in selektovani_ids:
            if f"sel_bp_{sid}" in st.session_state:
                del st.session_state[f"sel_bp_{sid}"]
        st.session_state["grupni_status_upit"] = False
        st.success(f"✅ Status za {len(selektovani_ids)} nalog(a) je promenjen u '{novi_status}'!")
        st.rerun()
    else:
        st.error("Greška pri promeni statusa u bazi.")


st.title("🔢 Brojevi posla")

df_svi = run_query("SELECT * FROM Brojevi_posla ORDER BY Datum DESC, id DESC")
if df_svi is None:
    df_svi = pd.DataFrame()

if is_admin:
    if "prikazi_formu_bp" not in st.session_state:
        st.session_state["prikazi_formu_bp"] = False
    if "edit_bp_id" not in st.session_state:
        st.session_state["edit_bp_id"] = None
    if "nacrt_novi_nalog" not in st.session_state:
        st.session_state["nacrt_novi_nalog"] = None
    if "postojeći_duplikat_nalog" not in st.session_state:
        st.session_state["postojeći_duplikat_nalog"] = None
    if "whatsapp_poslat_link" not in st.session_state:
        st.session_state["whatsapp_poslat_link"] = None
    if "grupni_status_upit" not in st.session_state:
        st.session_state["grupni_status_upit"] = False

    if st.session_state["whatsapp_poslat_link"] is not None:
        wa_info = st.session_state["whatsapp_poslat_link"]
        st.success(f"✅ Nalog {wa_info['br']} je sačuvan u bazi.")
        st.link_button("📲 Otvori WhatsApp poruku", wa_info["url"], type="primary")
        if st.button("Zatvori", key="btn_zatvori_wa_link"):
            st.session_state["whatsapp_poslat_link"] = None
            st.rerun()

    edit_id = st.session_state["edit_bp_id"]
    stari = None
    if edit_id is not None and not df_svi.empty and "id" in df_svi.columns:
        m = df_svi[df_svi["id"] == int(edit_id)]
        if not m.empty:
            stari = m.iloc[0]

    je_novi_unos = st.session_state["prikazi_formu_bp"] and stari is None
    ima_ekran_potvrde_ili_duplikata = (
        st.session_state["nacrt_novi_nalog"] is not None
        or st.session_state["postojeći_duplikat_nalog"] is not None
        or st.session_state["whatsapp_poslat_link"] is not None
    )

    if not je_novi_unos and not ima_ekran_potvrde_ili_duplikata:
        c_adm1, c_adm2 = st.columns([1.5, 4.5])
        if c_adm1.button("➕ Dodaj novi broj posla", type="primary", use_container_width=True):
            st.session_state["edit_bp_id"] = None
            st.session_state["nacrt_novi_nalog"] = None
            st.session_state["postojeći_duplikat_nalog"] = None
            st.session_state["whatsapp_poslat_link"] = None
            st.session_state["prikazi_formu_bp"] = True
            st.rerun()

    # 1. Ekran kada nalog već postoji
    if st.session_state["postojeći_duplikat_nalog"] is not None:
        dupl = st.session_state["postojeći_duplikat_nalog"]
        br_post = dupl.get("Br_posla", "-")
        st.error(f"Nalog već zaveden pod brojem {br_post}")
        prikazi_izgled_naloga(dupl, za_kreiranje=False)
        if st.button("Zatvori", type="primary", key="btn_zatvori_duplikat"):
            st.session_state["postojeći_duplikat_nalog"] = None
            st.session_state["prikazi_formu_bp"] = False
            st.rerun()

    # 2. Ekran kada su uslovi zadovoljeni pre konačnog upisa u bazu
    elif st.session_state["nacrt_novi_nalog"] is not None:
        nacrt = st.session_state["nacrt_novi_nalog"]
        br_novi = nacrt.get("Br_posla", "-")
        st.success(f"Nalog je uspešno kreiran pod brojem {br_novi}")
        prikazi_izgled_naloga(nacrt, za_kreiranje=True)

        b_otk, b_sac, b_sac_pos = st.columns(3)
        if b_otk.button("Otkaži", use_container_width=True, key="btn_otkazi_nacrt"):
            st.session_state["nacrt_novi_nalog"] = None
            st.session_state["prikazi_formu_bp"] = False
            st.rerun()

        if b_sac.button("Sačuvaj", type="primary", use_container_width=True, key="btn_potvrdi_sacuvaj_nacrt"):
            ok, konacni_br, dupl_provera = upisi_novi_nalog_u_bazu(nacrt)
            if dupl_provera is not None:
                st.session_state["nacrt_novi_nalog"] = None
                st.session_state["postojeći_duplikat_nalog"] = {
                    "Br_posla": val_str(dupl_provera, "Br_posla"),
                    "Datum": dupl_provera.get("Datum"),
                    "Status_naloga": val_str(dupl_provera, "Status_naloga"),
                    "Inspektor": val_str(dupl_provera, "Inspektor", ""),
                    "Vrsta_posla": val_str(dupl_provera, "Vrsta_posla", ""),
                    "Vrsta_robe": val_str(dupl_provera, "Vrsta_robe", ""),
                    "Roba": val_str(dupl_provera, "Roba", ""),
                    "Klijent": val_str(dupl_provera, "Klijent", ""),
                    "Mesto_klijenta": val_str(dupl_provera, "Mesto_klijenta", ""),
                    "Klijent_2": val_str(dupl_provera, "Klijent_2", ""),
                    "Mesto_klijenta_2": val_str(dupl_provera, "Mesto_klijenta_2", ""),
                    "Mesto_kontrole": val_str(dupl_provera, "Mesto_kontrole", ""),
                    "Mesto": val_str(dupl_provera, "Mesto", ""),
                    "Izvoz": val_str(dupl_provera, "Izvoz", ""),
                    "Napomena": val_str(dupl_provera, "Napomena", ""),
                }
                st.rerun()
            if ok:
                st.session_state["nacrt_novi_nalog"] = None
                st.session_state["prikazi_formu_bp"] = False
                st.success(f"✅ Nalog {konacni_br} je uspešno sačuvan u bazi!")
                st.rerun()

        if b_sac_pos.button("Sačuvaj i pošalji", use_container_width=True, key="btn_potvrdi_sacuvaj_i_posalji"):
            ok, konacni_br, dupl_provera = upisi_novi_nalog_u_bazu(nacrt)
            if dupl_provera is not None:
                st.session_state["nacrt_novi_nalog"] = None
                st.session_state["postojeći_duplikat_nalog"] = {
                    "Br_posla": val_str(dupl_provera, "Br_posla"),
                    "Datum": dupl_provera.get("Datum"),
                    "Status_naloga": val_str(dupl_provera, "Status_naloga"),
                    "Inspektor": val_str(dupl_provera, "Inspektor", ""),
                    "Vrsta_posla": val_str(dupl_provera, "Vrsta_posla", ""),
                    "Vrsta_robe": val_str(dupl_provera, "Vrsta_robe", ""),
                    "Roba": val_str(dupl_provera, "Roba", ""),
                    "Klijent": val_str(dupl_provera, "Klijent", ""),
                    "Mesto_klijenta": val_str(dupl_provera, "Mesto_klijenta", ""),
                    "Klijent_2": val_str(dupl_provera, "Klijent_2", ""),
                    "Mesto_klijenta_2": val_str(dupl_provera, "Mesto_klijenta_2", ""),
                    "Mesto_kontrole": val_str(dupl_provera, "Mesto_kontrole", ""),
                    "Mesto": val_str(dupl_provera, "Mesto", ""),
                    "Izvoz": val_str(dupl_provera, "Izvoz", ""),
                    "Napomena": val_str(dupl_provera, "Napomena", ""),
                }
                st.rerun()
            if ok:
                wa_url = napravi_whatsapp_url(nacrt, konacni_br)
                st.session_state["nacrt_novi_nalog"] = None
                st.session_state["prikazi_formu_bp"] = False
                st.session_state["whatsapp_poslat_link"] = {"br": konacni_br, "url": wa_url}
                st.rerun()

    # 3. Forma za novi nalog ili izmenu postojećeg naloga
    elif st.session_state["prikazi_formu_bp"]:
        df_zap = run_query("SELECT ime_prezime FROM zaposleni ORDER BY ime_prezime ASC")
        inspektori_lista = lista_iz_kolone(df_zap, "ime_prezime")

        df_klijenti = run_query("SELECT klijent, mesto, filijala FROM klijenti")
        if df_klijenti is None or df_klijenti.empty:
            df_klijenti = run_query("SELECT klijent, mesto FROM klijenti")
        klijenti_lista = lista_iz_kolone(df_klijenti, "klijent")
        sva_mesta_lista = lista_iz_kolone(df_klijenti, "mesto")

        df_vrste_k = run_query("SELECT naziv FROM vrsta_kontrole ORDER BY naziv ASC")
        vrste_posla_lista = lista_iz_kolone(df_vrste_k, "naziv")

        df_kat = run_query("SELECT naziv FROM Kategorija ORDER BY naziv ASC")
        vrste_robe_lista = lista_iz_kolone(df_kat, "naziv")

        df_kul = run_query("SELECT Naziv_kulture, Kategorija_obim, Vidljiva FROM Kulture ORDER BY Naziv_kulture ASC")

        with st.container(border=True):
            st.markdown(
                f"#### {'✏️ Izmena naloga: ' + val_str(stari, 'Br_posla') if stari is not None else '📥 Unos novog naloga'}"
            )

            stari_dat = pd.to_datetime(stari["Datum"], errors="coerce") if (stari is not None and "Datum" in stari) else pd.NaT
            podrazumevani_datum = stari_dat.date() if pd.notnull(stari_dat) else datetime.now().date()

            if stari is None:
                r1_1, r1_2 = st.columns([1.2, 2.3])
                f_dat = r1_1.date_input("Datum *:", value=podrazumevani_datum, key="bp_datum")
                f_br = ""
                f_insp = selectbox_sa_opcijom(
                    r1_2, "Inspektor *:", inspektori_lista, "", "-- Izaberi inspektora --", "bp_inspektor"
                )
                f_status = "Otvoren"
            else:
                r1_1, r1_2, r1_3, r1_4 = st.columns([1.1, 1.2, 1.6, 1.2])
                f_dat = r1_1.date_input("Datum *:", value=podrazumevani_datum, key="bp_datum")
                f_br = r1_2.text_input("Broj posla *:", value=val_str(stari, "Br_posla", ""), key="bp_br_edit")
                tren_insp = val_str(stari, "Inspektor", "")
                f_insp = selectbox_sa_opcijom(
                    r1_3, "Inspektor *:", inspektori_lista, tren_insp, "-- Izaberi inspektora --", "bp_inspektor"
                )
                statusi_opcije = ["Otvoren", "Zatvoren", "Storniran"]
                tren_st = val_str(stari, "Status_naloga", "Otvoren")
                if tren_st and tren_st not in statusi_opcije:
                    statusi_opcije.insert(0, tren_st)
                idx_st = statusi_opcije.index(tren_st) if tren_st in statusi_opcije else 0
                f_status = r1_4.selectbox("Status naloga:", statusi_opcije, index=idx_st, key="bp_status")

            r2_1, r2_2, r2_3, r2_4 = st.columns([1.4, 1.5, 1.7, 1.1])
            tren_vrsta_p = val_str(stari, "Vrsta_posla", "") if stari is not None else ""
            f_vrsta_p = selectbox_sa_opcijom(
                r2_1, "Vrsta posla *:", vrste_posla_lista, tren_vrsta_p, "-- Izaberi vrstu posla --", "bp_vrsta_posla"
            )

            tren_vrsta_r = val_str(stari, "Vrsta_robe", "") if stari is not None else ""
            f_vrsta_r = selectbox_sa_opcijom(
                r2_2, "Vrsta robe *:", vrste_robe_lista, tren_vrsta_r, "-- Izaberi vrstu robe --", "bp_vrsta_robe"
            )

            dostupne_robe = []
            if f_vrsta_r and df_kul is not None and not df_kul.empty:
                vrsta_norm = f_vrsta_r.strip().lower()
                for _, rk in df_kul.iterrows():
                    kat_k = str(rk["Kategorija_obim"]).strip().lower() if "Kategorija_obim" in rk and pd.notna(rk["Kategorija_obim"]) else ""
                    vid_k = int(rk["Vidljiva"]) if "Vidljiva" in rk and pd.notna(rk["Vidljiva"]) else 1
                    naz_k = str(rk["Naziv_kulture"]).strip() if "Naziv_kulture" in rk and pd.notna(rk["Naziv_kulture"]) else ""
                    if kat_k == vrsta_norm and vid_k == 1 and naz_k and naz_k not in dostupne_robe:
                        dostupne_robe.append(naz_k)

            tren_roba = val_str(stari, "Roba", "") if stari is not None else ""
            if dostupne_robe:
                f_roba = selectbox_sa_opcijom(
                    r2_3, "Roba *:", dostupne_robe, tren_roba, "-- Izaberi robu --", "bp_roba"
                )
            else:
                if tren_roba:
                    f_roba = selectbox_sa_opcijom(
                        r2_3, "Roba *:", [tren_roba], tren_roba, "-- Nema vidljivih kultura za ovu vrstu --", "bp_roba_fallback"
                    )
                else:
                    r2_3.selectbox("Roba *:", ["-- Nema vidljivih kultura za ovu vrstu --"], index=0, disabled=True, key="bp_roba_empty")
                    f_roba = ""

            tren_izvoz = format_izvoz_da_ne(val_str(stari, "Izvoz", "Ne") if stari is not None else "Ne")
            f_izvoz = r2_4.selectbox("Izvoz:", ["Ne", "Da"], index=(1 if tren_izvoz == "Da" else 0), key="bp_izvoz_sb")

            r3_1, r3_2, r3_3 = st.columns([1.6, 1.6, 1.3])
            f_klijent = selectbox_sa_opcijom(
                r3_1, "Klijent *:", klijenti_lista,
                val_str(stari, "Klijent", "") if stari is not None else "",
                "-- Izaberi klijenta --", "bp_klijent"
            )
            mesta_k1 = mesta_za_klijenta(df_klijenti, f_klijent, sva_mesta_lista)
            f_mesto_kl = selectbox_mesta_klijenta(
                r3_2,
                "Mesto klijenta *:",
                mesta_k1,
                val_str(stari, "Mesto_klijenta", "") if stari is not None else "",
                key=f"bp_mesto_kl_{f_klijent}",
                podrazumevaj_prvo=bool(f_klijent),
            )
            ima_drugi_kl = (
                (val_str(stari, "Klijent_2", "") != "-" or val_str(stari, "Mesto_klijenta_2", "") != "-")
                if stari is not None else False
            )
            with r3_3:
                st.markdown("<div style='margin-top: 24px;'></div>", unsafe_allow_html=True)
                dupla_nominacija = st.checkbox("Dupla nominacija", value=ima_drugi_kl, key="bp_dupla_nom")

            if dupla_nominacija:
                r3b_1, r3b_2 = st.columns(2)
                f_klijent_2 = selectbox_sa_opcijom(
                    r3b_1, "Klijent 2 *:", klijenti_lista,
                    val_str(stari, "Klijent_2", "") if stari is not None else "",
                    "-- Izaberi klijenta 2 --", "bp_klijent_2"
                )
                mesta_k2 = mesta_za_klijenta(df_klijenti, f_klijent_2, sva_mesta_lista)
                f_mesto_kl_2 = selectbox_mesta_klijenta(
                    r3b_2,
                    "Mesto klijenta 2 *:",
                    mesta_k2,
                    val_str(stari, "Mesto_klijenta_2", "") if stari is not None else "",
                    key=f"bp_mesto_kl_2_{f_klijent_2}",
                    podrazumevaj_prvo=bool(f_klijent_2),
                )
            else:
                f_klijent_2 = ""
                f_mesto_kl_2 = ""

            r4_1, r4_2, r4_3 = st.columns([1.4, 1.4, 2.4])
            f_mesto_kont = selectbox_sa_opcijom(
                r4_1, "Mesto kontrole *:", klijenti_lista,
                val_str(stari, "Mesto_kontrole", "") if stari is not None else "",
                "-- Izaberi mesto kontrole --", "bp_mesto_kont"
            )
            mesta_mk = mesta_za_klijenta(df_klijenti, f_mesto_kont, sva_mesta_lista)
            f_mesto = selectbox_mesta_klijenta(
                r4_2,
                "Mesto *:",
                mesta_mk,
                val_str(stari, "Mesto", "") if stari is not None else "",
                key=f"bp_mesto_{f_mesto_kont}",
                podrazumevaj_prvo=bool(f_mesto_kont),
            )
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
                sacuvaj_bp = b1.button("Kreiraj nalog", type="primary", use_container_width=True)
                otkazi_bp = b2.button("❌ Otkaži", use_container_width=True)
                obrisi_bp = False

            if otkazi_bp:
                st.session_state["prikazi_formu_bp"] = False
                st.session_state["edit_bp_id"] = None
                st.session_state["nacrt_novi_nalog"] = None
                st.session_state["postojeći_duplikat_nalog"] = None
                st.session_state["whatsapp_poslat_link"] = None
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
                greske = []
                if not f_dat:
                    greske.append("Datum")
                if not f_insp.strip():
                    greske.append("Inspektor")
                if not f_vrsta_p.strip():
                    greske.append("Vrsta posla")
                if not f_vrsta_r.strip():
                    greske.append("Vrsta robe")
                if not f_roba.strip():
                    greske.append("Roba")
                if not f_klijent.strip():
                    greske.append("Klijent")
                if not f_mesto_kl.strip():
                    greske.append("Mesto klijenta")
                if dupla_nominacija:
                    if not f_klijent_2.strip():
                        greske.append("Klijent 2")
                    if not f_mesto_kl_2.strip():
                        greske.append("Mesto klijenta 2")
                if not f_mesto_kont.strip():
                    greske.append("Mesto kontrole")
                if not f_mesto.strip():
                    greske.append("Mesto")
                if stari is not None and not f_br.strip():
                    greske.append("Broj posla")

                if greske:
                    st.error("Obavezna polja nisu popunjena: " + ", ".join(greske))
                elif stari is None:
                    kandidat_br = generisi_sledeci_broj_posla(df_svi, f_dat)
                    kandidat_podaci = {
                        "Br_posla": kandidat_br,
                        "Datum": f_dat,
                        "Inspektor": f_insp.strip(),
                        "Vrsta_posla": f_vrsta_p.strip(),
                        "Vrsta_robe": f_vrsta_r.strip(),
                        "Roba": f_roba.strip(),
                        "Klijent": f_klijent.strip(),
                        "Mesto_klijenta": f_mesto_kl.strip(),
                        "Klijent_2": f_klijent_2.strip() if dupla_nominacija else "",
                        "Mesto_klijenta_2": f_mesto_kl_2.strip() if dupla_nominacija else "",
                        "Mesto_kontrole": f_mesto_kont.strip(),
                        "Mesto": f_mesto.strip(),
                        "Status_naloga": "Otvoren",
                        "Izvoz": f_izvoz,
                        "Napomena": f_napomena.strip(),
                    }
                    dupl = pronadji_duplikat_naloga(df_svi, {**kandidat_podaci, "Br_posla": ""})
                    if dupl is not None:
                        st.session_state["postojeći_duplikat_nalog"] = {
                            "Br_posla": val_str(dupl, "Br_posla"),
                            "Datum": dupl.get("Datum"),
                            "Status_naloga": val_str(dupl, "Status_naloga"),
                            "Inspektor": val_str(dupl, "Inspektor", ""),
                            "Vrsta_posla": val_str(dupl, "Vrsta_posla", ""),
                            "Vrsta_robe": val_str(dupl, "Vrsta_robe", ""),
                            "Roba": val_str(dupl, "Roba", ""),
                            "Klijent": val_str(dupl, "Klijent", ""),
                            "Mesto_klijenta": val_str(dupl, "Mesto_klijenta", ""),
                            "Klijent_2": val_str(dupl, "Klijent_2", ""),
                            "Mesto_klijenta_2": val_str(dupl, "Mesto_klijenta_2", ""),
                            "Mesto_kontrole": val_str(dupl, "Mesto_kontrole", ""),
                            "Mesto": val_str(dupl, "Mesto", ""),
                            "Izvoz": val_str(dupl, "Izvoz", ""),
                            "Napomena": val_str(dupl, "Napomena", ""),
                        }
                        st.session_state["prikazi_formu_bp"] = False
                        st.rerun()
                    else:
                        st.session_state["nacrt_novi_nalog"] = kandidat_podaci
                        st.session_state["prikazi_formu_bp"] = False
                        st.rerun()
                else:
                    izmena_info = stari["Izmena_statusa"] if "Izmena_statusa" in stari else None
                    if val_str(stari, "Status_naloga", "") != f_status:
                        izmena_info = f"{f_status} - {ime_korisnika} ({datetime.now().strftime('%d.%m.%Y. %H:%M')})"
                    izvoz_db = "Izvoz" if f_izvoz == "Da" else ""
                    ok = execute_db(
                        """UPDATE Brojevi_posla SET
                           Br_posla=%s, Datum=%s, Inspektor=%s, Vrsta_posla=%s, Vrsta_robe=%s, Roba=%s,
                           Klijent=%s, Mesto_klijenta=%s, Klijent_2=%s, Mesto_klijenta_2=%s,
                           Mesto_kontrole=%s, Mesto=%s, Status_naloga=%s, Izvoz=%s, Napomena=%s, Izmena_statusa=%s
                           WHERE id=%s""",
                        (
                            f_br.strip(), f_dat, f_insp.strip(), f_vrsta_p.strip(), f_vrsta_r.strip(), f_roba.strip(),
                            f_klijent.strip(), f_mesto_kl.strip(),
                            f_klijent_2.strip() if dupla_nominacija else "",
                            f_mesto_kl_2.strip() if dupla_nominacija else "",
                            f_mesto_kont.strip(), f_mesto.strip(), f_status, izvoz_db, f_napomena.strip(),
                            izmena_info, int(edit_id)
                        )
                    )
                    if ok:
                        st.session_state["prikazi_formu_bp"] = False
                        st.session_state["edit_bp_id"] = None
                        st.success(f"✅ Nalog {f_br.strip()} je uspešno sačuvan!")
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

klik_zatvori_grupno = False
klik_storniraj_grupno = False

if is_admin and not df_radni.empty:
    c_naslov, c_stat_btn = st.columns([3.8, 1.4])
    c_naslov.subheader(f"📋 Pronađeni nalozi ({len(df_radni)})")
    if c_stat_btn.button(
        "🔄 Izmeni status",
        type="primary",
        use_container_width=True,
        key="btn_pokreni_izmenu_statusa"
    ):
        st.session_state["grupni_status_upit"] = not st.session_state["grupni_status_upit"]
        st.rerun()

    if st.session_state["grupni_status_upit"]:
        with st.container(border=True):
            st.markdown("**Izaberi novi status za selektovane naloge:**")
            g1, g2, g3 = st.columns([1.4, 1.4, 1.0])
            klik_zatvori_grupno = g1.button("Zatvoren", type="primary", use_container_width=True, key="btn_stat_zatvoren")
            klik_storniraj_grupno = g2.button("Storniran", use_container_width=True, key="btn_stat_storniran")
            if g3.button("Otkaži", use_container_width=True, key="btn_stat_otkazi"):
                st.session_state["grupni_status_upit"] = False
                st.rerun()

    st.markdown(
        "<div style='text-align: right; font-size: 12px; color: gray; margin-bottom: 4px;'>"
        "☑️ <b>Selektuj</b> &nbsp;&nbsp; ✏️ <b>Izmeni</b> &nbsp;&nbsp; 💬 <b>Pošalji</b></div>",
        unsafe_allow_html=True
    )
else:
    st.subheader(f"📋 Pronađeni nalozi ({len(df_radni)})")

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

        wa_url_red = napravi_whatsapp_url(
            {
                "Datum": red.get("Datum") if "Datum" in red else None,
                "Klijent": klijent,
                "Mesto_klijenta": mesto_kl,
                "Klijent_2": klijent_2,
                "Mesto_klijenta_2": mesto_kl_2,
                "Mesto_kontrole": mesto_kontrole,
                "Mesto": mesto,
                "Vrsta_posla": vrsta_posla if vrsta_posla != "-" else "",
                "Vrsta_robe": vrsta_robe if vrsta_robe != "-" else "",
                "Roba": roba if roba != "-" else "",
                "Izvoz": izvoz,
                "Napomena": napomena if napomena != "-" else "",
            },
            br_posla,
        )

        with st.container(border=True):
            cols = (
                st.columns([1.2, 1.0, 2.25, 1.55, 1.5, 1.45, 1.0, 0.32, 0.85])
                if is_admin
                else st.columns([1.25, 1.05, 2.35, 1.65, 1.65, 1.45, 1.05, 0.45])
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
                    ak_c1, ak_c2 = st.columns([1, 1])
                    with ak_c1:
                        st.markdown("<div style='margin-top: 4px;'></div>", unsafe_allow_html=True)
                        if st.button("✏️", key=f"edit_bp_{bp_id}", help="Izmeni ili obriši nalog"):
                            st.session_state["edit_bp_id"] = bp_id
                            st.session_state["prikazi_formu_bp"] = True
                            st.session_state["nacrt_novi_nalog"] = None
                            st.session_state["postojeći_duplikat_nalog"] = None
                            st.session_state["whatsapp_poslat_link"] = None
                            st.rerun()
                    with ak_c2:
                        st.markdown(
                            f"<div style='margin-top: 4px;'><a class='wa-btn-link' href='{wa_url_red}' target='_blank' title='Pošalji nalog preko WhatsApp-a'>💬</a></div>",
                            unsafe_allow_html=True,
                        )
            else:
                with cols[7]:
                    st.markdown(
                        f"<div style='margin-top: 6px; text-align: right;'><a class='wa-btn-link' href='{wa_url_red}' target='_blank' title='Pošalji nalog preko WhatsApp-a'>💬</a></div>",
                        unsafe_allow_html=True,
                    )

            detalji = [f"👤 Inspektor: {inspektor}"]
            if izvoz:
                detalji.append(f"🚢 Izvoz: {izvoz}")
            if napomena:
                detalji.append(f"📝 Napomena: {napomena}")

            st.caption("  |  ".join(detalji))

    if is_admin and klik_zatvori_grupno:
        primeni_grupni_status(selektovani_ids, "Zatvoren")
    elif is_admin and klik_storniraj_grupno:
        primeni_grupni_status(selektovani_ids, "Storniran")
