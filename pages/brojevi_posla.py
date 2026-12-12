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
            padding: 0.55rem 0.85rem !important;
            margin-bottom: 0.45rem !important;
            border-radius: 10px !important;
        }
        div[data-testid="stVerticalBlockBorderWrapper"] p {
            margin-bottom: 0.1rem !important;
            line-height: 1.25 !important;
            font-size: 0.9rem !important;
        }
        .akcije-grupa .stButton > button {
            white-space: nowrap !important;
            min-width: fit-content !important;
            padding: 0.25rem 0.65rem !important;
            font-size: 0.82rem !important;
            line-height: 1.2 !important;
            height: 32px !important;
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


def je_dupla_nominacija(klijent, klijent_2):
    k1 = (klijent or "").strip()
    k2 = (klijent_2 or "").strip()
    return bool(k1 and k1 != "-" and k2 and k2 != "-")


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


def napravi_tekst_naloga(podaci, br_posla):
    dt_p = pd.to_datetime(podaci.get("Datum"), errors="coerce")
    datum_txt = dt_p.strftime("%d.%m.%Y.") if pd.notnull(dt_p) else "-"
    klijent_val = (podaci.get("Klijent") or "").strip()
    klijent_2_val = (podaci.get("Klijent_2") or "").strip()
    mesto_kl_2_val = (podaci.get("Mesto_klijenta_2") or "").strip()
    dupla = je_dupla_nominacija(klijent_val, klijent_2_val)

    klijent_txt = format_par_naziv_mesto(klijent_val, podaci.get("Mesto_klijenta"))
    mk_txt = format_par_naziv_mesto(podaci.get("Mesto_kontrole"), podaci.get("Mesto"))
    izvoz_txt = format_izvoz_da_ne(podaci.get("Izvoz"))

    linije = [
        f"Nalog br: {br_posla}",
    ]
    if dupla:
        linije.append("Dupla nominacija: Da")

    linije.append(f"Klijent: {klijent_txt}")
    if dupla or klijent_2_val or mesto_kl_2_val:
        k2_txt = format_par_naziv_mesto(klijent_2_val, mesto_kl_2_val)
        linije.append(f"Klijent 2: {k2_txt}")

    linije.extend([
        f"Mesto kontrole: {mk_txt}",
        f"Vrsta posla: {podaci.get('Vrsta_posla') or '-'}",
        f"Roba: {podaci.get('Roba') or '-'}",
        f"Izvoz: {izvoz_txt}",
    ])
    if podaci.get("Napomena") and str(podaci.get("Napomena")).strip() != "-":
        linije.append(f"Napomena: {str(podaci.get('Napomena')).strip()}")

    return "\n".join(linije)


def dugme_kopiraj_u_memoriju(tekst_za_kopiranje, kljuc="kopiraj"):
    siguran_kljuc = re.sub(r"[^a-zA-Z0-9_]", "_", str(kljuc))
    tekst_json = json.dumps(tekst_za_kopiranje or "", ensure_ascii=False)
    html_kod = f"""
    <div style="display:inline-flex; align-items:center; gap:5px; font-family:sans-serif;">
        <button id="btn_{siguran_kljuc}" type="button" onclick="kopirajTekst_{siguran_kljuc}()"
            title="Kopiraj tekst naloga u memoriju"
            style="display:inline-flex; align-items:center; justify-content:center; width:32px; height:32px;
                   border-radius:0.45rem; border:1px solid rgba(49, 51, 63, 0.2);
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
                msg.textContent = "Kopirano";
                setTimeout(() => {{ msg.textContent = ""; }}, 1800);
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
    components.html(html_kod, height=36)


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
