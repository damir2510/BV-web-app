import json
import re
from datetime import datetime
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from db_utils import run_query, execute_db
from pristup import proveri_pristup, NIVO_SARADNIK, NIVO_ADMINISTRATOR

st.set_page_config(page_title="Brojevi posla - BV Sistem", layout="wide")

st.markdown("""
    <style>
        [data-testid="stSidebarNav"] ul { display: none; }
        div[data-testid="stVerticalBlockBorderWrapper"] {
            padding: 0.4rem 0.65rem !important;
            margin-bottom: 0.32rem !important;
            border-radius: 10px !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] p {
            margin-bottom: 0.08rem !important;
            line-height: 1.2 !important;
            font-size: 0.85rem !important;
        }
        .akcije-grupa .stButton > button {
            white-space: nowrap !important;
            min-width: fit-content !important;
            padding: 0.15rem 0.45rem !important;
            font-size: 0.78rem !important;
            line-height: 1.15 !important;
            height: 30px !important;
        }
        .klijent-tag {
            display: inline-block;
            font-size: 0.68rem;
            font-weight: 600;
            padding: 0px 5px;
            border-radius: 5px;
            background-color: #1f7a3e;
            color: #ffffff;
            margin-left: 3px;
            vertical-align: middle;
        }
        @media (max-width: 768px) {
            .block-container {
                padding-top: 0.65rem !important;
                padding-left: 0.45rem !important;
                padding-right: 0.45rem !important;
            }
            div[data-testid="stHorizontalBlock"] {
                gap: 0.25rem !important;
            }
            .stButton > button {
                padding-left: 0.35rem !important;
                padding-right: 0.35rem !important;
                font-size: 0.8rem !important;
                min-height: 34px !important;
            }
            div[data-testid="stVerticalBlockBorderWrapper"] {
                padding: 0.35rem 0.5rem !important;
                margin-bottom: 0.25rem !important;
            }
            div[data-testid="stVerticalBlockBorderWrapper"] p {
                font-size: 0.8rem !important;
            }
        }
    </style>
""", unsafe_allow_html=True)

nivo = proveri_pristup(NIVO_SARADNIK)
is_admin = nivo >= NIVO_ADMINISTRATOR
ime_korisnika = st.session_state.get("ime_korisnika", "Korisnik")

st.sidebar.markdown(f"👤 Prijavljeni: **{ime_korisnika}**")
if st.sidebar.button("🏠 Početna strana", use_container_width=True):
    st.switch_page("pages/pocetna.py")


def normalizuj_tekst(tekst):
    if tekst is None or (isinstance(tekst, float) and pd.isna(tekst)):
        return ""
    s = str(tekst).lower().strip()
    zamene = {
        "č": "c",
        "ć": "c",
        "ž": "z",
        "š": "s",
        "đ": "dj",
    }
    for k, v in zamene.items():
        s = s.replace(k, v)
    return " ".join(s.split())


def je_kategorija_vidljiva(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return True
    s = normalizuj_tekst(val)
    return s not in ["ne", "no", "false", "0"]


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
    return normalizuj_tekst(status_val).startswith("otvoren")


def format_da_ne(val):
    s = normalizuj_tekst(val)
    if s in ["da", "yes", "true", "1", "izvoz"]:
        return "Da"
    return "Ne"


def format_par_naziv_mesto(naziv, mesto):
    n = (naziv or "").strip()
    m = (mesto or "").strip()
    if n and n != "-" and m and m != "-":
        return f"{n} ({m})"
    return n if (n and n != "-") else (m if (m and m != "-") else "-")


def izvuci_klijente_naloga(podaci):
    """Vraća listu parova koji imaju ulogu klijenta na nalogu."""
    klijenti = []
    kupac = val_str(podaci, "Kupac", "")
    mesto_kupca = val_str(podaci, "Mesto_kupca", "")
    kupac_k = format_da_ne(val_str(podaci, "KupacK", "Ne")) == "Da"

    prodavac = val_str(podaci, "Prodavac", "")
    mesto_prodavca = val_str(podaci, "Mesto_prodavca", "")
    prodavac_k = format_da_ne(val_str(podaci, "ProdavacK", "Ne")) == "Da"

    klijent_plus = val_str(podaci, "Klijent_plus", "")
    mesto_kl_plus = val_str(podaci, "Mesto_klijenta_plus", "")

    if kupac_k and kupac:
        klijenti.append(("Kupac", format_par_naziv_mesto(kupac, mesto_kupca)))
    if prodavac_k and prodavac:
        klijenti.append(("Prodavac", format_par_naziv_mesto(prodavac, mesto_prodavca)))
    if klijent_plus:
        klijenti.append(("Klijent+", format_par_naziv_mesto(klijent_plus, mesto_kl_plus)))

    return klijenti


def napravi_mapa_regiona_inspektora():
    df_z = run_query("SELECT ime_prezime, region FROM zaposleni")
    mapa = {}
    if df_z is not None and not df_z.empty and "ime_prezime" in df_z.columns and "region" in df_z.columns:
        for _, r in df_z.iterrows():
            ime_k = normalizuj_tekst(r["ime_prezime"]) if pd.notna(r["ime_prezime"]) else ""
            reg_v = str(r["region"]).strip() if pd.notna(r["region"]) and str(r["region"]).strip() else "-"
            if ime_k:
                mapa[ime_k] = reg_v
    return mapa


def region_za_inspektora(ime_insp, mapa_regiona):
    kljuc = normalizuj_tekst(ime_insp)
    if not kljuc or kljuc == "-":
        return "-"
    return mapa_regiona.get(kljuc, "-")


def napravi_tekst_naloga(podaci, br_posla, region_txt="-"):
    kupac_txt = format_par_naziv_mesto(podaci.get("Kupac"), podaci.get("Mesto_kupca"))
    prodavac_txt = format_par_naziv_mesto(podaci.get("Prodavac"), podaci.get("Mesto_prodavca"))
    kupac_k = format_da_ne(podaci.get("KupacK"))
    prodavac_k = format_da_ne(podaci.get("ProdavacK"))
    klijent_plus_val = (podaci.get("Klijent_plus") or "").strip()
    mesto_kl_plus_val = (podaci.get("Mesto_klijenta_plus") or "").strip()
    mk_txt = format_par_naziv_mesto(podaci.get("Mesto_kontrole"), podaci.get("Mesto"))
    izvoz_txt = format_da_ne(podaci.get("Izvoz"))

    linije = [
        f"Nalog br: {br_posla}",
        f"Region: {region_txt or '-'}",
        f"Kupac: {kupac_txt}" + (" [Klijent]" if kupac_k == "Da" else ""),
        f"Prodavac: {prodavac_txt}" + (" [Klijent]" if prodavac_k == "Da" else ""),
    ]
    if klijent_plus_val:
        linije.append(f"Klijent+: {format_par_naziv_mesto(klijent_plus_val, mesto_kl_plus_val)}")

    linije.extend([
        f"Mesto kontrole: {mk_txt}",
        f"Vrsta posla: {podaci.get('Vrsta_posla') or '-'}",
        f"Roba: {podaci.get('Roba') or '-'}",
        f"Izvoz: {izvoz_txt}",
    ])
    nap = str(podaci.get("Napomena") or "").strip()
    if nap and nap != "-":
        linije.append(f"Napomena: {nap}")

    return "\n".join(linije)


def dugme_kopiraj_u_memoriju(tekst_za_kopiranje, kljuc="kopiraj"):
    siguran_kljuc = re.sub(r"[^a-zA-Z0-9_]", "_", str(kljuc))
    tekst_json = json.dumps(tekst_za_kopiranje or "", ensure_ascii=False)
    html_kod = f"""
    <div style="display:inline-flex; align-items:center; gap:5px; font-family:sans-serif;">
        <button id="btn_{siguran_kljuc}" type="button" onclick="kopirajTekst_{siguran_kljuc}()"
            title="Kopiraj tekst naloga u memoriju"
            style="display:inline-flex; align-items:center; justify-content:center; width:34px; height:34px;
                   border-radius:0.45rem; border:1px solid rgba(49, 51, 63, 0.25);
                   background-color:#ffffff; color:#111111; font-size:0.95rem;
                   line-height:1; cursor:pointer; padding:0; flex-shrink:0;">
            📋
        </button>
        <span id="msg_{siguran_kljuc}" style="font-size:11px; color:#1f7a3e; font-weight:600; white-space:nowrap;"></span>
    </div>
    <script>
    function kopirajTekst_{siguran_kljuc}() {{
        const tekst = {tekst_json};
        const msg = document.getElementById("msg_{siguran_kljuc}");
        const pokaziPotvrdu = () => {{
            if (msg) {{
                msg.textContent = "OK";
                setTimeout(() => {{ msg.textContent = ""; }}, 1500);
            }}
        }};
        if (navigator.clipboard && window.isSecureContext) {{
            navigator.clipboard.writeText(tekst).then(pokaziPotvrdu).catch(() => fallbackKopiraj(tekst, pokaziPotvrdu));
        }} else {{
            fallbackKopiraj(tekst, pokaziPotvrdu);
        }}
        function fallbackKopiraj(str, cb) {{
            const ta = document.createElement("textarea");
            ta.value = str;
            ta.style.position = "fixed";
            ta.style.left = "-9999px";
            document.body.appendChild(ta);
            ta.focus();
            ta.select();
            try {{ document.execCommand("copy"); cb(); }} catch (e) {{}}
            document.body.removeChild(ta);
        }}
    }}
    </script>
    """
    components.html(html_kod, height=38)


def generisi_sledeci_broj_posla(df_brojevi, datum_naloga):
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

    cilj = normalizuj_tekst(naziv_klijenta)
    prioritetna = []
    opciona = []

    for _, r in df_klijenti.iterrows():
        k_val = normalizuj_tekst(r["klijent"]) if pd.notna(r["klijent"]) else ""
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
    lista = [prazno_label] + list(opcije)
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
        opcije_sa_praznim = ["-- Izaberi mesto --"] + list(opcije_mesta)
        izabrano = container.selectbox(label, opcije_sa_praznim, index=0, key=key)
        return "" if izabrano == "-- Izaberi mesto --" else izabrano

    return container.selectbox(label, list(opcije_mesta), index=idx, key=key)


def skup_ucesnika_naloga(kupac, mesto_kupca, prodavac, mesto_prodavca, klijent_plus, mesto_kl_plus):
    parovi = set()
    for naziv, mesto in [(kupac, mesto_kupca), (prodavac, mesto_prodavca), (klijent_plus, mesto_kl_plus)]:
        if normalizuj_tekst(naziv) or normalizuj_tekst(mesto):
            parovi.add((normalizuj_tekst(naziv), normalizuj_tekst(mesto)))
    return parovi


def pronadji_duplikat_naloga(df_brojevi, novi_podaci):
    if df_brojevi is None or df_brojevi.empty:
        return None

    novi_br = normalizuj_tekst(novi_podaci.get("Br_posla", ""))
    novi_vp = normalizuj_tekst(novi_podaci.get("Vrsta_posla", ""))
    novi_vr = normalizuj_tekst(novi_podaci.get("Vrsta_robe", ""))
    novi_rb = normalizuj_tekst(novi_podaci.get("Roba", ""))
    novi_mk = normalizuj_tekst(novi_podaci.get("Mesto_kontrole", ""))
    novi_m = normalizuj_tekst(novi_podaci.get("Mesto", ""))
    novi_parovi = skup_ucesnika_naloga(
        novi_podaci.get("Kupac", ""),
        novi_podaci.get("Mesto_kupca", ""),
        novi_podaci.get("Prodavac", ""),
        novi_podaci.get("Mesto_prodavca", ""),
        novi_podaci.get("Klijent_plus", ""),
        novi_podaci.get("Mesto_klijenta_plus", ""),
    )

    for _, red in df_brojevi.iterrows():
        post_br = normalizuj_tekst(val_str(red, "Br_posla", ""))
        if novi_br and post_br == novi_br:
            return red

        if not je_status_otvoren(val_str(red, "Status_naloga", "")):
            continue

        if (
            normalizuj_tekst(val_str(red, "Vrsta_posla", "")) == novi_vp
            and normalizuj_tekst(val_str(red, "Vrsta_robe", "")) == novi_vr
            and normalizuj_tekst(val_str(red, "Roba", "")) == novi_rb
            and normalizuj_tekst(val_str(red, "Mesto_kontrole", "")) == novi_mk
            and normalizuj_tekst(val_str(red, "Mesto", "")) == novi_m
        ):
            post_parovi = skup_ucesnika_naloga(
                val_str(red, "Kupac", ""),
                val_str(red, "Mesto_kupca", ""),
                val_str(red, "Prodavac", ""),
                val_str(red, "Mesto_prodavca", ""),
                val_str(red, "Klijent_plus", ""),
                val_str(red, "Mesto_klijenta_plus", ""),
            )
            if novi_parovi and novi_parovi == post_parovi:
                return red

    return None


def napravi_dict_iz_reda(red):
    return {
        "Br_posla": val_str(red, "Br_posla"),
        "Datum": red.get("Datum") if hasattr(red, "get") else red["Datum"],
        "Status_naloga": val_str(red, "Status_naloga", "Otvoren"),
        "Inspektor": val_str(red, "Inspektor", ""),
        "Vrsta_posla": val_str(red, "Vrsta_posla", ""),
        "Vrsta_robe": val_str(red, "Vrsta_robe", ""),
        "Roba": val_str(red, "Roba", ""),
        "Kupac": val_str(red, "Kupac", ""),
        "Mesto_kupca": val_str(red, "Mesto_kupca", ""),
        "KupacK": format_da_ne(val_str(red, "KupacK", "Ne")),
        "Prodavac": val_str(red, "Prodavac", ""),
        "Mesto_prodavca": val_str(red, "Mesto_prodavca", ""),
        "ProdavacK": format_da_ne(val_str(red, "ProdavacK", "Ne")),
        "Klijent_plus": val_str(red, "Klijent_plus", ""),
        "Mesto_klijenta_plus": val_str(red, "Mesto_klijenta_plus", ""),
        "Mesto_kontrole": val_str(red, "Mesto_kontrole", ""),
        "Mesto": val_str(red, "Mesto", ""),
        "Izvoz": format_da_ne(val_str(red, "Izvoz", "Ne")),
        "Napomena": val_str(red, "Napomena", ""),
    }


def prikazi_izgled_naloga(
    podaci,
    mapa_regiona,
    kljuc_prefiks="pregled",
    prikazi_akcije=False,
    bp_id=None,
    selektovani_ids=None,
    rezim_statusa=False,
):
    br_posla = val_str(podaci, "Br_posla")
    dt_raw = podaci.get("Datum") if hasattr(podaci, "get") else (podaci["Datum"] if "Datum" in podaci else None)
    dt_val = pd.to_datetime(dt_raw, errors="coerce")
    datum_str = dt_val.strftime("%d.%m.%Y.") if pd.notnull(dt_val) else "-"
    inspektor = val_str(podaci, "Inspektor")
    region_txt = region_za_inspektora(inspektor, mapa_regiona)
    vrsta_posla = val_str(podaci, "Vrsta_posla")
    vrsta_robe = val_str(podaci, "Vrsta_robe")
    roba = val_str(podaci, "Roba")

    kupac = val_str(podaci, "Kupac", "")
    mesto_kupca = val_str(podaci, "Mesto_kupca", "")
    kupac_k = format_da_ne(val_str(podaci, "KupacK", "Ne"))
    kupac_txt = format_par_naziv_mesto(kupac, mesto_kupca)
    kupac_oznaka = "<span class='klijent-tag'>Klijent</span>" if kupac_k == "Da" else ""

    prodavac = val_str(podaci, "Prodavac", "")
    mesto_prodavca = val_str(podaci, "Mesto_prodavca", "")
    prodavac_k = format_da_ne(val_str(podaci, "ProdavacK", "Ne"))
    prodavac_txt = format_par_naziv_mesto(prodavac, mesto_prodavca)
    prodavac_oznaka = "<span class='klijent-tag'>Klijent</span>" if prodavac_k == "Da" else ""

    klijent_plus = val_str(podaci, "Klijent_plus", "")
    mesto_kl_plus = val_str(podaci, "Mesto_klijenta_plus", "")
    klijent_plus_txt = format_par_naziv_mesto(klijent_plus, mesto_kl_plus) if klijent_plus else ""

    mesto_kontrole = val_str(podaci, "Mesto_kontrole", "")
    mesto = val_str(podaci, "Mesto", "")
    mesto_kontrole_pun = format_par_naziv_mesto(mesto_kontrole, mesto)

    status_naloga = val_str(podaci, "Status_naloga", "Otvoren")
    st_low = status_naloga.lower()
    if st_low.startswith("otvoren"):
        status_prikaz = f"🟢 {status_naloga}"
    elif st_low.startswith("zatvoren"):
        status_prikaz = f"🔴 {status_naloga}"
    elif st_low.startswith("storniran"):
        status_prikaz = f"⚫ {status_naloga}"
    else:
        status_prikaz = status_naloga

    izvoz_txt = format_da_ne(val_str(podaci, "Izvoz", "Ne"))
    napomena = val_str(podaci, "Napomena", "")

    expand_key = f"exp_bp_{bp_id if bp_id is not None else kljuc_prefiks}"
    if expand_key not in st.session_state:
        st.session_state[expand_key] = False
    je_prosirено = st.session_state[expand_key]

    tekst_kop = napravi_tekst_naloga(
        {
            "Kupac": kupac,
            "Mesto_kupca": mesto_kupca,
            "KupacK": kupac_k,
            "Prodavac": prodavac,
            "Mesto_prodavca": mesto_prodavca,
            "ProdavacK": prodavac_k,
            "Klijent_plus": klijent_plus,
            "Mesto_klijenta_plus": mesto_kl_plus,
            "Mesto_kontrole": mesto_kontrole,
            "Mesto": mesto,
            "Vrsta_posla": vrsta_posla if vrsta_posla != "-" else "",
            "Roba": roba if roba != "-" else "",
            "Izvoz": izvoz_txt,
            "Napomena": napomena if napomena != "-" else "",
        },
        br_posla,
        region_txt=region_txt,
    )

    with st.container(border=True):
        # Gornji red: Br. posla + akcije + strelica za proširivanje
        h_left, h_right = st.columns([2.6, 2.2])
        with h_left:
            st.markdown(f"**{br_posla}** &nbsp;•&nbsp; {status_prikaz}", unsafe_allow_html=True)
        with h_right:
            st.markdown('<div class="akcije-grupa">', unsafe_allow_html=True)
            if prikazi_akcije and is_admin and bp_id is not None:
                if rezim_statusa:
                    ac1, ac2, ac3, ac4 = st.columns([0.55, 1.15, 0.75, 0.65])
                    with ac1:
                        if st.checkbox("Sel", key=f"sel_bp_{bp_id}", label_visibility="collapsed"):
                            if selektovani_ids is not None:
                                selektovani_ids.append(bp_id)
                    with ac2:
                        if st.button("Izmeni", key=f"edit_bp_{bp_id}", use_container_width=True):
                            st.session_state["edit_bp_id"] = bp_id
                            st.session_state["prikazi_formu_bp"] = True
                            st.session_state["nacrt_novi_nalog"] = None
                            st.session_state["postojeći_duplikat_nalog"] = None
                            st.rerun()
                    with ac3:
                        dugme_kopiraj_u_memoriju(tekst_kop, kljuc=kljuc_prefiks)
                    with ac4:
                        strelica = "▴" if je_prosirено else "▾"
                        if st.button(strelica, key=f"btn_exp_{bp_id}", use_container_width=True):
                            st.session_state[expand_key] = not je_prosirено
                            st.rerun()
                else:
                    ac1, ac2, ac3 = st.columns([1.3, 0.85, 0.7])
                    with ac1:
                        if st.button("Izmeni", key=f"edit_bp_{bp_id}", use_container_width=True):
                            st.session_state["edit_bp_id"] = bp_id
                            st.session_state["prikazi_formu_bp"] = True
                            st.session_state["nacrt_novi_nalog"] = None
                            st.session_state["postojeći_duplikat_nalog"] = None
                            st.rerun()
                    with ac2:
                        dugme_kopiraj_u_memoriju(tekst_kop, kljuc=kljuc_prefiks)
                    with ac3:
                        strelica = "▴" if je_prosirено else "▾"
                        if st.button(strelica, key=f"btn_exp_{bp_id}", use_container_width=True):
                            st.session_state[expand_key] = not je_prosirено
                            st.rerun()
            else:
                ac1, ac2 = st.columns([1.0, 0.7])
                with ac1:
                    dugme_kopiraj_u_memoriju(tekst_kop, kljuc=kljuc_prefiks)
                with ac2:
                    strelica = "▴" if je_prosirено else "▾"
                    if st.button(strelica, key=f"btn_exp_{kljuc_prefiks}", use_container_width=True):
                        st.session_state[expand_key] = not je_prosirено
                        st.rerun()
            st.markdown("</div>", unsafe_allow_html=True)

        # Uvijek vidljivo: svi klijenti, roba, vrsta posla, mjesto kontrole
        st.markdown(f"**Kupac:** {kupac_txt} {kupac_oznaka}", unsafe_allow_html=True)
        st.markdown(f"**Prodavac:** {prodavac_txt} {prodavac_oznaka}", unsafe_allow_html=True)
        if klijent_plus_txt:
            st.markdown(
                f"**Klijent+:** {klijent_plus_txt} <span class='klijent-tag'>Klijent</span>",
                unsafe_allow_html=True,
            )
        st.markdown(f"**Roba:** {roba} ({vrsta_robe})")
        st.markdown(f"**Vrsta posla:** {vrsta_posla}")
        st.markdown(f"**Mesto kontrole:** {mesto_kontrole_pun}")

        # Proširivi detalji na klik strelice
        if je_prosirено:
            detalji = [
                f"📅 Datum: {datum_str}",
                f"📍 Region: {region_txt}",
                f"🚢 Izvoz: {izvoz_txt}",
            ]
            if napomena and napomena != "-":
                detalji.append(f"📝 {napomena}")
            st.caption("  |  ".join(detalji))


def upisi_novi_nalog_u_bazu(nacrt):
    df_sveze = run_query("SELECT * FROM Brojevi_posla")
    if df_sveze is None:
        df_sveze = pd.DataFrame()

    dupl_provera = pronadji_duplikat_naloga(df_sveze, {**nacrt, "Br_posla": ""})
    if dupl_provera is not None:
        return False, None, dupl_provera

    konacni_br = generisi_sledeci_broj_posla(df_sveze, nacrt["Datum"])
    ok = execute_db(
        """INSERT INTO Brojevi_posla
           (Br_posla, Datum, Inspektor, Vrsta_posla, Vrsta_robe, Roba,
            Kupac, Mesto_kupca, KupacK,
            Prodavac, Mesto_prodavca, ProdavacK,
            Klijent_plus, Mesto_klijenta_plus,
            Mesto_kontrole, Mesto, Status_naloga, Izvoz, Napomena, Izmena_statusa)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            konacni_br,
            nacrt["Datum"],
            nacrt["Inspektor"],
            nacrt["Vrsta_posla"],
            nacrt["Vrsta_robe"],
            nacrt["Roba"],
            nacrt["Kupac"],
            nacrt["Mesto_kupca"],
            format_da_ne(nacrt.get("KupacK")),
            nacrt["Prodavac"],
            nacrt["Mesto_prodavca"],
            format_da_ne(nacrt.get("ProdavacK")),
            nacrt.get("Klijent_plus") or None,
            nacrt.get("Mesto_klijenta_plus") or None,
            nacrt["Mesto_kontrole"],
            nacrt["Mesto"],
            "Otvoren",
            format_da_ne(nacrt.get("Izvoz")),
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


# Zaglavlje sa brzim dugmetom za Početnu (korisno na mobilnom)
t_col1, t_col2 = st.columns([3.5, 1.3])
t_col1.title("🔢 Brojevi posla")
with t_col2:
    st.markdown("<div style='margin-top: 14px;'></div>", unsafe_allow_html=True)
    if st.button("🏠 Početna", use_container_width=True, key="btn_home_top"):
        st.switch_page("pages/pocetna.py")

df_svi = run_query("SELECT * FROM Brojevi_posla ORDER BY Datum DESC, id DESC")
if df_svi is None:
    df_svi = pd.DataFrame()

mapa_regiona = napravi_mapa_regiona_inspektora()

if is_admin:
    for klj, def_val in [
        ("prikazi_formu_bp", False),
        ("edit_bp_id", None),
        ("nacrt_novi_nalog", None),
        ("postojeći_duplikat_nalog", None),
        ("grupni_status_upit", False),
    ]:
        if klj not in st.session_state:
            st.session_state[klj] = def_val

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
    )

    if not je_novi_unos and not ima_ekran_potvrde_ili_duplikata:
        if st.button("➕ Dodaj novi broj posla", type="primary", use_container_width=True):
            st.session_state["edit_bp_id"] = None
            st.session_state["nacrt_novi_nalog"] = None
            st.session_state["postojeći_duplikat_nalog"] = None
            st.session_state["prikazi_formu_bp"] = True
            st.rerun()

    if st.session_state["postojeći_duplikat_nalog"] is not None:
        dupl = st.session_state["postojeći_duplikat_nalog"]
        br_post = dupl.get("Br_posla", "-")
        st.error(f"Nalog već zaveden pod brojem {br_post}")
        prikazi_izgled_naloga(dupl, mapa_regiona, kljuc_prefiks=f"dupl_{br_post}")
        if st.button("Zatvori", type="primary", key="btn_zatvori_duplikat"):
            st.session_state["postojeći_duplikat_nalog"] = None
            st.session_state["prikazi_formu_bp"] = False
            st.rerun()

    elif st.session_state["nacrt_novi_nalog"] is not None:
        nacrt = st.session_state["nacrt_novi_nalog"]
        br_novi = nacrt.get("Br_posla", "-")
        st.success(f"Proveri nalog pre upisa (predloženi broj: {br_novi})")
        prikazi_izgled_naloga(nacrt, mapa_regiona, kljuc_prefiks=f"nacrt_{br_novi}")

        b_otk, b_sac = st.columns(2)
        if b_otk.button("Otkaži", use_container_width=True, key="btn_otkazi_nacrt"):
            st.session_state["nacrt_novi_nalog"] = None
            st.session_state["prikazi_formu_bp"] = False
            st.rerun()

        if b_sac.button("Sačuvaj", type="primary", use_container_width=True, key="btn_potvrdi_sacuvaj_nacrt"):
            ok, konacni_br, dupl_provera = upisi_novi_nalog_u_bazu(nacrt)
            if dupl_provera is not None:
                st.session_state["nacrt_novi_nalog"] = None
                st.session_state["postojeći_duplikat_nalog"] = napravi_dict_iz_reda(dupl_provera)
                st.rerun()
            if ok:
                st.session_state["nacrt_novi_nalog"] = None
                st.session_state["prikazi_formu_bp"] = False
                st.success(f"✅ Nalog {konacni_br} je uspešno sačuvan u bazi!")
                st.rerun()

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

        try:
            df_kat = run_query("SELECT naziv, vidljivo FROM Kategorija ORDER BY naziv ASC")
        except Exception:
            df_kat = run_query("SELECT naziv FROM Kategorija ORDER BY naziv ASC")

        vrste_robe_lista = []
        if df_kat is not None and not df_kat.empty and "naziv" in df_kat.columns:
            for _, rk in df_kat.iterrows():
                naz_k = str(rk["naziv"]).strip() if pd.notna(rk["naziv"]) else ""
                vid_k = rk["vidljivo"] if "vidljivo" in rk else "Da"
                if naz_k and je_kategorija_vidljiva(vid_k) and naz_k not in vrste_robe_lista:
                    vrste_robe_lista.append(naz_k)

        df_kul = run_query("SELECT Naziv_kulture, Kategorija_obim, Vidljiva FROM Kulture ORDER BY Naziv_kulture ASC")

        with st.container(border=True):
            st.markdown(
                f"#### {'✏️ Izmena naloga: ' + val_str(stari, 'Br_posla') if stari is not None else '📥 Novi broj posla'}"
            )

            stari_dat = pd.to_datetime(stari["Datum"], errors="coerce") if (stari is not None and "Datum" in stari) else pd.NaT
            podrazumevani_datum = stari_dat.date() if pd.notnull(stari_dat) else datetime.now().date()

            # Red 1: Osnovno
            if stari is None:
                r1_1, r1_2 = st.columns(2)
                f_dat = r1_1.date_input("Datum *:", value=podrazumevani_datum, key="bp_datum")
                f_br = ""
                f_insp = selectbox_sa_opcijom(
                    r1_2, "Inspektor *:", inspektori_lista, "", "-- Izaberi inspektora --", "bp_inspektor"
                )
                f_status = "Otvoren"
            else:
                r1_1, r1_2 = st.columns(2)
                f_dat = r1_1.date_input("Datum *:", value=podrazumevani_datum, key="bp_datum")
                f_br = r1_2.text_input("Broj posla *:", value=val_str(stari, "Br_posla", ""), key="bp_br_edit")
                r1b_1, r1b_2 = st.columns(2)
                f_insp = selectbox_sa_opcijom(
                    r1b_1, "Inspektor *:", inspektori_lista, val_str(stari, "Inspektor", ""), "-- Izaberi inspektora --", "bp_inspektor"
                )
                statusi_opcije = ["Otvoren", "Zatvoren", "Storniran"]
                tren_st = val_str(stari, "Status_naloga", "Otvoren")
                if tren_st and tren_st not in statusi_opcije:
                    statusi_opcije.insert(0, tren_st)
                f_status = r1b_2.selectbox(
                    "Status naloga:", statusi_opcije, index=statusi_opcije.index(tren_st) if tren_st in statusi_opcije else 0, key="bp_status"
                )

            # Red 2: Posao i roba
            r2_1, r2_2 = st.columns(2)
            f_vrsta_p = selectbox_sa_opcijom(
                r2_1, "Vrsta posla *:", vrste_posla_lista, val_str(stari, "Vrsta_posla", "") if stari is not None else "", "-- Izaberi vrstu posla --", "bp_vrsta_posla"
            )
            f_vrsta_r = selectbox_sa_opcijom(
                r2_2, "Vrsta robe *:", vrste_robe_lista, val_str(stari, "Vrsta_robe", "") if stari is not None else "", "-- Izaberi vrstu robe --", "bp_vrsta_robe"
            )

            dostupne_robe = []
            if f_vrsta_r and df_kul is not None and not df_kul.empty:
                vrsta_norm = normalizuj_tekst(f_vrsta_r)
                for _, rk in df_kul.iterrows():
                    kat_k = normalizuj_tekst(rk["Kategorija_obim"]) if "Kategorija_obim" in rk and pd.notna(rk["Kategorija_obim"]) else ""
                    vid_k = int(rk["Vidljiva"]) if "Vidljiva" in rk and pd.notna(rk["Vidljiva"]) else 1
                    naz_k = str(rk["Naziv_kulture"]).strip() if "Naziv_kulture" in rk and pd.notna(rk["Naziv_kulture"]) else ""
                    if kat_k == vrsta_norm and vid_k == 1 and naz_k and naz_k not in dostupne_robe:
                        dostupne_robe.append(naz_k)

            r2b_1, r2b_2 = st.columns([2.2, 1.0])
            tren_roba = val_str(stari, "Roba", "") if stari is not None else ""
            if dostupne_robe:
                f_roba = selectbox_sa_opcijom(r2b_1, "Roba *:", dostupne_robe, tren_roba, "-- Izaberi robu --", "bp_roba")
            elif tren_roba:
                f_roba = selectbox_sa_opcijom(r2b_1, "Roba *:", [tren_roba], tren_roba, "-- Izaberi robu --", "bp_roba_fb")
            else:
                r2b_1.selectbox("Roba *:", ["-- Prvo izaberi vrstu robe --"], index=0, disabled=True, key="bp_roba_empty")
                f_roba = ""

            tren_izvoz = format_da_ne(val_str(stari, "Izvoz", "Ne") if stari is not None else "Ne") == "Da"
            with r2b_2:
                st.markdown("<div style='margin-top: 26px;'></div>", unsafe_allow_html=True)
                f_izvoz_chk = st.checkbox("Izvoz", value=tren_izvoz, key="bp_izvoz_chk")
            f_izvoz = "Da" if f_izvoz_chk else "Ne"

            # Red 3: Kupac (obavezan) + KupacK
            k1_c1, k1_c2 = st.columns(2)
            f_kupac = selectbox_sa_opcijom(
                k1_c1, "Kupac *:", klijenti_lista, val_str(stari, "Kupac", "") if stari is not None else "", "-- Izaberi kupca --", "bp_kupac"
            )
            mesta_kupca = mesta_za_klijenta(df_klijenti, f_kupac, sva_mesta_lista)
            f_mesto_kupca = selectbox_mesta_klijenta(
                k1_c2, "Mesto kupca *:", mesta_kupca, val_str(stari, "Mesto_kupca", "") if stari is not None else "", key="bp_mesto_kupca", podrazumevaj_prvo=bool(f_kupac)
            )
            tren_kupac_k = format_da_ne(val_str(stari, "KupacK", "Ne") if stari is not None else "Ne") == "Da"
            f_kupac_k_chk = st.checkbox("Kupac je i klijent (KupacK = Da)", value=tren_kupac_k, key="bp_kupac_k")
            f_kupac_k = "Da" if f_kupac_k_chk else "Ne"

            # Red 4: Prodavac (obavezan) + ProdavacK
            p1_c1, p1_c2 = st.columns(2)
            f_prodavac = selectbox_sa_opcijom(
                p1_c1, "Prodavac *:", klijenti_lista, val_str(stari, "Prodavac", "") if stari is not None else "", "-- Izaberi prodavca --", "bp_prodavac"
            )
            mesta_prodavca = mesta_za_klijenta(df_klijenti, f_prodavac, sva_mesta_lista)
            f_mesto_prodavca = selectbox_mesta_klijenta(
                p1_c2, "Mesto prodavca *:", mesta_prodavca, val_str(stari, "Mesto_prodavca", "") if stari is not None else "", key="bp_mesto_prodavca", podrazumevaj_prvo=bool(f_prodavac)
            )
            tren_prodavac_k = format_da_ne(val_str(stari, "ProdavacK", "Ne") if stari is not None else "Ne") == "Da"
            f_prodavac_k_chk = st.checkbox("Prodavac je i klijent (ProdavacK = Da)", value=tren_prodavac_k, key="bp_prodavac_k")
            f_prodavac_k = "Da" if f_prodavac_k_chk else "Ne"

            # Red 5: Treći par (Klijent+) — obavezan samo ako ni kupac ni prodavac nisu klijenti
            ima_kp_stari = (val_str(stari, "Klijent_plus", "") != "-") if stari is not None else False
            prikazi_kp_po_pravilu = (not f_kupac_k_chk and not f_prodavac_k_chk) or ima_kp_stari
            dodaj_klijent_plus = st.checkbox(
                "Dodaj trećeg klijenta (Klijent+)",
                value=prikazi_kp_po_pravilu,
                key="bp_dodaj_kp",
            )
            if dodaj_klijent_plus:
                kp_c1, kp_c2 = st.columns(2)
                f_klijent_plus = selectbox_sa_opcijom(
                    kp_c1, "Klijent+ *:", klijenti_lista, val_str(stari, "Klijent_plus", "") if stari is not None else "", "-- Izaberi klijenta+ --", "bp_klijent_plus"
                )
                mesta_kp = mesta_za_klijenta(df_klijenti, f_klijent_plus, sva_mesta_lista)
                f_mesto_kl_plus = selectbox_mesta_klijenta(
                    kp_c2, "Mesto klijenta+ *:", mesta_kp, val_str(stari, "Mesto_klijenta_plus", "") if stari is not None else "", key="bp_mesto_kp", podrazumevaj_prvo=bool(f_klijent_plus)
                )
            else:
                f_klijent_plus = ""
                f_mesto_kl_plus = ""

            # Red 6: Mesto kontrole + Napomena
            mk_c1, mk_c2 = st.columns(2)
            f_mesto_kont = selectbox_sa_opcijom(
                mk_c1, "Mesto kontrole *:", klijenti_lista, val_str(stari, "Mesto_kontrole", "") if stari is not None else "", "-- Izaberi mesto kontrole --", "bp_mesto_kont"
            )
            mesta_mk = mesta_za_klijenta(df_klijenti, f_mesto_kont, sva_mesta_lista)
            f_mesto = selectbox_mesta_klijenta(
                mk_c2, "Mesto *:", mesta_mk, val_str(stari, "Mesto", "") if stari is not None else "", key="bp_mesto", podrazumevaj_prvo=bool(f_mesto_kont)
            )
            f_napomena = st.text_input(
                "Napomena (opciono):",
                value=val_str(stari, "Napomena", "") if stari is not None else "",
                key="bp_napomena",
            )

            potvrdi_del = False
            if stari is not None:
                potvrdi_del = st.checkbox(f"⚠️ Potvrđujem trajno brisanje naloga {val_str(stari, 'Br_posla')} iz baze")

            if stari is not None:
                b1, b2, b3 = st.columns(3)
                sacuvaj_bp = b1.button("💾 Sačuvaj", type="primary", use_container_width=True)
                otkazi_bp = b2.button("❌ Otkaži", use_container_width=True)
                obrisi_bp = b3.button("🗑️ Obriši", use_container_width=True)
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
                if not f_kupac.strip():
                    greske.append("Kupac")
                if not f_mesto_kupca.strip():
                    greske.append("Mesto kupca")
                if not f_prodavac.strip():
                    greske.append("Prodavac")
                if not f_mesto_prodavca.strip():
                    greske.append("Mesto prodavca")
                if f_kupac_k == "Ne" and f_prodavac_k == "Ne" and not f_klijent_plus.strip():
                    greske.append("Klijent+ (obavezan ako ni Kupac ni Prodavac nisu klijenti)")
                if dodaj_klijent_plus and f_klijent_plus.strip() and not f_mesto_kl_plus.strip():
                    greske.append("Mesto klijenta+")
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
                        "Kupac": f_kupac.strip(),
                        "Mesto_kupca": f_mesto_kupca.strip(),
                        "KupacK": f_kupac_k,
                        "Prodavac": f_prodavac.strip(),
                        "Mesto_prodavca": f_mesto_prodavca.strip(),
                        "ProdavacK": f_prodavac_k,
                        "Klijent_plus": f_klijent_plus.strip() if dodaj_klijent_plus else "",
                        "Mesto_klijenta_plus": f_mesto_kl_plus.strip() if dodaj_klijent_plus else "",
                        "Mesto_kontrole": f_mesto_kont.strip(),
                        "Mesto": f_mesto.strip(),
                        "Status_naloga": "Otvoren",
                        "Izvoz": f_izvoz,
                        "Napomena": f_napomena.strip(),
                    }
                    dupl = pronadji_duplikat_naloga(df_svi, {**kandidat_podaci, "Br_posla": ""})
                    if dupl is not None:
                        st.session_state["postojeći_duplikat_nalog"] = napravi_dict_iz_reda(dupl)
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
                    ok = execute_db(
                        """UPDATE Brojevi_posla SET
                           Br_posla=%s, Datum=%s, Inspektor=%s, Vrsta_posla=%s, Vrsta_robe=%s, Roba=%s,
                           Kupac=%s, Mesto_kupca=%s, KupacK=%s,
                           Prodavac=%s, Mesto_prodavca=%s, ProdavacK=%s,
                           Klijent_plus=%s, Mesto_klijenta_plus=%s,
                           Mesto_kontrole=%s, Mesto=%s, Status_naloga=%s, Izvoz=%s, Napomena=%s, Izmena_statusa=%s
                           WHERE id=%s""",
                        (
                            f_br.strip(), f_dat, f_insp.strip(), f_vrsta_p.strip(), f_vrsta_r.strip(), f_roba.strip(),
                            f_kupac.strip(), f_mesto_kupca.strip(), f_kupac_k,
                            f_prodavac.strip(), f_mesto_prodavca.strip(), f_prodavac_k,
                            (f_klijent_plus.strip() if dodaj_klijent_plus and f_klijent_plus.strip() else None),
                            (f_mesto_kl_plus.strip() if dodaj_klijent_plus and f_mesto_kl_plus.strip() else None),
                            f_mesto_kont.strip(), f_mesto.strip(), f_status, f_izvoz, f_napomena.strip(),
                            izmena_info, int(edit_id),
                        ),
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
    "🔎 Pretraga (broj posla, kupac, prodavac, klijent+, mesto, roba, region...):",
    ""
).strip()

if not df_radni.empty and pretraga:
    delovi = [normalizuj_tekst(d) for d in pretraga.split() if normalizuj_tekst(d)]
    if delovi:
        kolone_pretraga = [
            c for c in [
                "Br_posla", "Datum", "Inspektor", "Vrsta_posla", "Vrsta_robe", "Roba",
                "Kupac", "Mesto_kupca", "Prodavac", "Mesto_prodavca",
                "Klijent_plus", "Mesto_klijenta_plus",
                "Mesto_kontrole", "Mesto", "Status_naloga", "Izvoz", "Napomena",
            ] if c in df_radni.columns
        ]
        norm_serija = df_radni[kolone_pretraga].fillna("").astype(str).agg(" ".join, axis=1).apply(normalizuj_tekst)
        reg_serija = (
            df_radni["Inspektor"].fillna("").astype(str).apply(lambda x: normalizuj_tekst(region_za_inspektora(x, mapa_regiona)))
            if "Inspektor" in df_radni.columns
            else ""
        )
        ukupno_serija = norm_serija + " " + reg_serija if isinstance(reg_serija, pd.Series) else norm_serija
        df_radni = df_radni[ukupno_serija.apply(lambda txt: all(d in txt for d in delovi))]

st.markdown("---")

klik_zatvori_grupno = False
klik_storniraj_grupno = False

if is_admin and not df_radni.empty:
    c_naslov, c_stat_btn = st.columns([3.0, 1.5])
    c_naslov.subheader(f"📋 Nalozi ({len(df_radni)})")
    if c_stat_btn.button("🔄 Izmeni status", type="primary", use_container_width=True, key="btn_pokreni_izmenu_statusa"):
        st.session_state["grupni_status_upit"] = not st.session_state["grupni_status_upit"]
        st.rerun()

    if st.session_state["grupni_status_upit"]:
        with st.container(border=True):
            st.markdown("**Izaberi novi status za selektovane naloge:**")
            g1, g2, g3 = st.columns(3)
            klik_zatvori_grupno = g1.button("Zatvoren", type="primary", use_container_width=True, key="btn_stat_zatvoren")
            klik_storniraj_grupno = g2.button("Storniran", use_container_width=True, key="btn_stat_storniran")
            if g3.button("Otkaži", use_container_width=True, key="btn_stat_otkazi"):
                st.session_state["grupni_status_upit"] = False
                st.rerun()
else:
    st.subheader(f"📋 Nalozi ({len(df_radni)})")

if df_radni.empty:
    st.warning("Nema otvorenih naloga koji odgovaraju zadatoj pretrazi.")
else:
    rezim_statusa = bool(is_admin and st.session_state.get("grupni_status_upit", False))
    selektovani_ids = []
    for _, red in df_radni.iterrows():
        bp_id = int(red["id"])
        prikazi_izgled_naloga(
            red,
            mapa_regiona,
            kljuc_prefiks=f"red_{bp_id}",
            prikazi_akcije=True,
            bp_id=bp_id,
            selektovani_ids=selektovani_ids,
            rezim_statusa=rezim_statusa,
        )

    if is_admin and klik_zatvori_grupno:
        primeni_grupni_status(selektovani_ids, "Zatvoren")
    elif is_admin and klik_storniraj_grupno:
        primeni_grupni_status(selektovani_ids, "Storniran")
