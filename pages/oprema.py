import streamlit as st
import pandas as pd
import io
import os
import re
import json
import calendar
import requests
import openpyxl
from copy import copy
from datetime import datetime
from db_utils import run_query, get_conn, execute_db
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

st.set_page_config(page_title="Evidencija Opreme", layout="wide")

st.markdown("""
    <style>
        html, body, .stMarkdown p, .stTable, .stDataFrame { font-family: 'Arial', sans-serif; }
        .stAlert { padding: 0.5rem; margin-bottom: 0.5rem; }
        [data-testid="stSidebarNav"] ul { display: none; }
    </style>
""", unsafe_allow_html=True)

try:
    pdfmetrics.registerFont(TTFont('Serbian', 'Arial.ttf'))
    FONT_NAME = 'Serbian'
except Exception:
    FONT_NAME = 'Helvetica'

GLAVNI_DRIVE_FOLDER_ID = os.getenv("GLAVNI_DRIVE_FOLDER_ID", "13NlAHUkiZDB3Lm-1W9TOiU6WqZ3pib9P")
SCOPES = ["https://www." + "googleapis." + "com/auth/drive"]
def get_drive_service():
    token_json_str = os.getenv("GOOGLE_TOKEN_JSON", "").strip()
    if not token_json_str:
        return None
    info = json.loads(token_json_str)
    creds = Credentials.from_authorized_user_info(info, SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return build("drive", "v3", credentials=creds)

def otpremi_dokument_na_drive(uploaded_file, inv_br, novo_ime_fajla):
    service = get_drive_service()
    if not service:
        return None, "GOOGLE_TOKEN_JSON nije podesen na Railway-u."
    naziv_foldera = f"Aparat_{inv_br}"
    upit = (
        f"name = '{naziv_foldera}' and '{GLAVNI_DRIVE_FOLDER_ID}' in parents "
        f"and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    )
    rez = service.files().list(q=upit, fields="files(id, webViewLink)").execute().get("files", [])
    if rez:
        prvi = next(iter(rez))
        folder_id, folder_link = prvi.get("id"), prvi.get("webViewLink")
    else:
        meta = {"name": naziv_foldera, "mimeType": "application/vnd.google-apps.folder", "parents": [GLAVNI_DRIVE_FOLDER_ID]}
        novi = service.files().create(body=meta, fields="id, webViewLink").execute()
        folder_id, folder_link = novi.get("id"), novi.get("webViewLink")

    media = MediaIoBaseUpload(io.BytesIO(uploaded_file.getvalue()), mimetype=uploaded_file.type or "application/octet-stream", resumable=False)
    service.files().create(body={"name": novo_ime_fajla, "parents": [folder_id]}, media_body=media, fields="id").execute()
    return folder_link, None

def ocisti_naziv(tekst):
    if not tekst:
        return "Oprema"
    zamene = {"č": "c", "ć": "c", "ž": "z", "š": "s", "đ": "dj", "Č": "C", "Ć": "C", "Ž": "Z", "Š": "S", "Đ": "Dj"}
    for k, v in zamene.items():
        tekst = str(tekst).replace(k, v)
    return re.sub(r"[^A-Za-z0-9_-]+", "_", tekst.strip()).strip("_") or "Oprema"

def izracunaj_rok_vazenja(datum_pocetka, period_provere):
    tekst = str(period_provere or "").lower().strip()
    m = re.search(r"(\d+)", tekst)
    broj = int(m.group(1)) if m else 1
    meseci = broj if "mesec" in tekst else (broj * 12 if ("god" in tekst or broj <= 5) else broj)
    ukupno_meseci = datum_pocetka.month - 1 + meseci
    nova_god = datum_pocetka.year + ukupno_meseci // 12
    novi_mes = ukupno_meseci % 12 + 1
    novi_dan = min(datum_pocetka.day, max(calendar.monthrange(nova_god, novi_mes)))
    return datetime(nova_god, novi_mes, novi_dan).date()
def dobij_grad_iz_gps(gps_str):
    if not gps_str or "," not in str(gps_str):
        return None
    try:
        delovi = str(gps_str).replace(" ", "").split(",")
        lat, lon = delovi.pop(0), delovi.pop(0)
        url = f"https://openstreetmap.org{lat}&lon={lon}&zoom=10&addressdetails=1"
        r = requests.get(url, headers={"User-Agent": "BV-Web-App/1.0"}, timeout=5).json()
        adr = r.get("address", {})
        return adr.get("city") or adr.get("town") or adr.get("village") or adr.get("municipality")
    except Exception:
        return None

def apply_styling(df_st):
    if 'vazi_do' not in df_st.columns:
        return df_st
    return df_st.style.map(
        lambda v: "background-color: #ff4b4b; color: white" if pd.notnull(v) and pd.to_datetime(v).date() < datetime.now().date() else "",
        subset=['vazi_do']
    )

def postavi_vrednost_pored(ws, trazeni_tekst, vrednost, pomak_kolona=1, pomak_red=0):
    val = str(vrednost).strip() if vrednost is not None and str(vrednost).strip() not in ["", "None", "nan", "NaT"] else "N/P"
    for r in range(1, ws.max_row + 1):
        for c in range(1, ws.max_column + 1):
            celija_tekst = str(ws.cell(row=r, column=c).value or "").strip()
            if trazeni_tekst.lower() in celija_tekst.lower():
                ciljni_red = r + pomak_red
                ciljna_kol = c + pomak_kolona
                # Ako je ciljna ćelija deo spojenog (Merged) opsega, nađi njenu gornju levu ćeliju
                for opseg in ws.merged_cells.ranges:
                    if (opseg.min_row <= ciljni_red <= opseg.max_row) and (opseg.min_col <= ciljna_kol <= opseg.max_col):
                        ciljni_red, ciljna_kol = opseg.min_row, opseg.min_col
                        break
                ws.cell(row=ciljni_red, column=ciljna_kol).value = val
                return

def kopiraj_stil_reda(ws, izvor_red, ciljni_red, max_kol=7):
    ws.row_dimensions[ciljni_red].height = ws.row_dimensions[izvor_red].height
    for col in range(1, max_kol + 1):
        izvor = ws.cell(row=izvor_red, column=col)
        cilj = ws.cell(row=ciljni_red, column=col)
        if izvor.has_style:
            cilj.font = copy(izvor.font)
            cilj.fill = copy(izvor.fill)
            cilj.border = copy(izvor.border)
            cilj.alignment = copy(izvor.alignment)
            cilj.number_format = izvor.number_format

def generisi_excel_karton(ins, df_s, df_e, df_b, df_k):
    wb = openpyxl.load_workbook("karton_sablon.xlsx")
    ws = wb.active

    # 1. Zaglavlje i osnovni podaci
    postavi_vrednost_pored(ws, "Interni / Inventarski broj", ins.get("inventarni_broj"), pomak_kolona=0, pomak_red=1)
    postavi_vrednost_pored(ws, "Naziv opreme:", ins.get("vrsta_opreme"), pomak_kolona=2)
    postavi_vrednost_pored(ws, "Proizvođač:", ins.get("proizvodjac"), pomak_kolona=2)
    postavi_vrednost_pored(ws, "Tip / Model:", ins.get("naziv_proizvodjac"), pomak_kolona=2)
    postavi_vrednost_pored(ws, "U upotrebi od:", ins.get("upotreba_od"), pomak_kolona=1)
    postavi_vrednost_pored(ws, "Serijski broj", ins.get("seriski_broj"), pomak_kolona=1)
    postavi_vrednost_pored(ws, "Godina proizvodnje:", ins.get("godina_proizvodnje"), pomak_kolona=1)

    # 2. Tehničke karakteristike
    postavi_vrednost_pored(ws, "Merni opseg:", ins.get("opseg_merenja"), pomak_kolona=2)
    postavi_vrednost_pored(ws, "Klasa tačnosti", ins.get("klasa_tacnosti"), pomak_kolona=2)
    podeok_tekst = ins.get("podeok") or ins.get("preciznost")
    postavi_vrednost_pored(ws, "Podeljak", podeok_tekst, pomak_kolona=1)
    postavi_vrednost_pored(ws, "Oznaka internog", ins.get("uputstvo") or ins.get("interno_uputstvo"), pomak_kolona=1)

    # 3. Interval zakonskog overavanja
    period = ins.get("period_provere")
    interval_tekst = f"Interval: {period} god." if period and str(period) not in ["None", "nan", ""] else "Interval: 1 god."
    postavi_vrednost_pored(ws, "Zakonsko overavanje", interval_tekst, pomak_kolona=2)

    # 4. Merni opsezi (Kulture)
    red_kultura_header = None
    for r in range(1, ws.max_row + 1):
        if str(ws.cell(row=r, column=1).value or "").strip() == "Kultura":
            red_kultura_header = r
            break

    if red_kultura_header:
        prvi_red_k = red_kultura_header + 1
        if not df_k.empty:
            kulture_lista = df_k.to_dict(orient="records")
            if len(kulture_lista) > 1:
                ws.insert_rows(prvi_red_k + 1, amount=len(kulture_lista) - 1)
            for idx, k_row in enumerate(kulture_lista):
                tren_r = prvi_red_k + idx
                if idx > 0:
                    kopiraj_stil_reda(ws, prvi_red_k, tren_r, max_kol=2)
                ws.cell(row=tren_r, column=1).value = str(k_row.get("kultura") or k_row.get("naziv_kulture") or "-")
                ws.cell(row=tren_r, column=2).value = str(k_row.get("opseg") or k_row.get("merni_opseg") or "-")
        else:
            ws.cell(row=prvi_red_k, column=1).value = "N/P"
            ws.cell(row=prvi_red_k, column=2).value = "N/P"

    # 5. Evidencija (Overa + Etaloniranje + Servis)
    red_evid_header = None
    for r in range(1, ws.max_row + 1):
        if str(ws.cell(row=r, column=1).value or "").strip() == "Datum":
            red_evid_header = r
            break

    if red_evid_header:
        svi_zapisi = []
        for _, b in df_b.iterrows():
            svi_zapisi.append({
                "datum": pd.to_datetime(b.get("datum_bazdarenja"), errors="coerce"),
                "vrsta": "Overa",
                "broj": b.get("broj_uverenja") or "-",
                "naziv": b.get("naziv_dokumenta") or "-"
            })
        for _, e in df_e.iterrows():
            svi_zapisi.append({
                "datum": pd.to_datetime(e.get("datum_etaloniranja"), errors="coerce"),
                "vrsta": "Etaloniranje",
                "broj": e.get("broj_sertifikata") or "-",
                "naziv": e.get("naziv_dokumenta") or "-"
            })
        for _, s in df_s.iterrows():
            svi_zapisi.append({
                "datum": pd.to_datetime(s.get("datum_servisa"), errors="coerce"),
                "vrsta": "Servis",
                "broj": s.get("broj_zapisnika") or "-",
                "naziv": s.get("naziv_dokumenta") or "-"
            })

        svi_zapisi.sort(key=lambda x: x["datum"] if pd.notnull(x["datum"]) else pd.Timestamp.min)
        prvi_red_e = red_evid_header + 1

        if svi_zapisi:
            if len(svi_zapisi) > 1:
                ws.insert_rows(prvi_red_e + 1, amount=len(svi_zapisi) - 1)
            for idx, z in enumerate(svi_zapisi):
                tren_r = prvi_red_e + idx
                if idx > 0:
                    kopiraj_stil_reda(ws, prvi_red_e, tren_r, max_kol=4)
                ws.cell(row=tren_r, column=1).value = z["datum"].strftime("%d.%m.%Y.") if pd.notnull(z["datum"]) else "-"
                ws.cell(row=tren_r, column=2).value = z["vrsta"]
                ws.cell(row=tren_r, column=3).value = str(z["broj"])
                ws.cell(row=tren_r, column=4).value = str(z["naziv"])
        else:
            ws.cell(row=prvi_red_e, column=1).value = "N/P"

    izlaz = io.BytesIO()
    wb.save(izlaz)
    return izlaz.getvalue()
def generisi_pregled_kartona_html(ins, df_s, df_e, df_b, df_k):
    def v(kljuc):
        val = ins.get(kljuc)
        return str(val).strip() if val is not None and str(val).strip() not in ["", "None", "nan", "NaT"] else "N/P"

    kulture_redovi = ""
    if not df_k.empty:
        for _, r in df_k.iterrows():
            k_naziv = r.get("kultura") or r.get("naziv_kulture") or "-"
            k_opseg = r.get("opseg") or r.get("merni_opseg") or "-"
            kulture_redovi += f"<tr><td>{k_naziv}</td><td colspan='4'>{k_opseg}</td></tr>"
    else:
        kulture_redovi = "<tr><td>N/P</td><td colspan='4'>N/P</td></tr>"

    svi_zapisi = []
    for _, b in df_b.iterrows():
        svi_zapisi.append((pd.to_datetime(b.get("datum_bazdarenja"), errors="coerce"), "Overa", b.get("broj_uverenja") or "-", b.get("naziv_dokumenta") or "-"))
    for _, e in df_e.iterrows():
        svi_zapisi.append((pd.to_datetime(e.get("datum_etaloniranja"), errors="coerce"), "Etaloniranje", e.get("broj_sertifikata") or "-", e.get("naziv_dokumenta") or "-"))
    for _, s in df_s.iterrows():
        svi_zapisi.append((pd.to_datetime(s.get("datum_servisa"), errors="coerce"), "Servis", s.get("broj_zapisnika") or "-", s.get("naziv_dokumenta") or "-"))

    svi_zapisi.sort(key=lambda x: x[0] if pd.notnull(x[0]) else pd.Timestamp.min)

    evidencija_redovi = ""
    if svi_zapisi:
        for dt, vrsta, br, naz in svi_zapisi:
            dat_str = dt.strftime("%d.%m.%Y.") if pd.notnull(dt) else "-"
            evidencija_redovi += f"<tr><td>{dat_str}</td><td>{vrsta}</td><td>{br}</td><td colspan='2'>{naz}</td></tr>"
    else:
        evidencija_redovi = "<tr><td colspan='5'>N/P</td></tr>"

    return f"""
    <div style="background: white; color: black; padding: 15px; border: 1px solid #ccc; border-radius: 6px; margin-top: 10px;">
        <table style="width: 100%; border-collapse: collapse; font-size: 13px;" border="1" cellpadding="6">
            <tr>
                <td colspan="3" style="text-align: center; font-weight: bold; font-size: 16px;">MATIČNI KARTON OPREME</td>
                <td colspan="2"><b>Oznaka:</b> BV_MK V2<br><b>Inventarski broj:</b> {v('inventarni_broj')}</td>
            </tr>
            <tr style="background: #1f4e78; color: white; font-weight: bold;"><td colspan="5">OSNOVNI PODACI I IDENTIFIKACIJA OPREME</td></tr>
            <tr><td><b>Naziv opreme:</b></td><td colspan="2">{v('vrsta_opreme')}</td><td><b>U upotrebi od:</b></td><td>{v('upotreba_od')}</td></tr>
            <tr><td><b>Proizvođač:</b></td><td colspan="2">{v('proizvodjac')}</td><td><b>Serijski broj (S/N):</b></td><td>{v('seriski_broj')}</td></tr>
            <tr><td><b>Tip / Model:</b></td><td colspan="2">{v('naziv_proizvodjac')}</td><td><b>Godina proizvodnje:</b></td><td>{v('godina_proizvodnje')}</td></tr>
            <tr style="background: #1f4e78; color: white; font-weight: bold;"><td colspan="5">TEHNIČKE I METROLOŠKE KARAKTERISTIKE</td></tr>
            <tr><td><b>Merni opseg:</b></td><td colspan="2">{v('opseg_merenja')}</td><td><b>Podeljak / Rezolucija:</b></td><td>{v('podeok') if v('podeok') != 'N/P' else v('preciznost')}</td></tr>
            <tr><td><b>Klasa tačnosti / NDG:</b></td><td colspan="2">{v('klasa_tacnosti')}</td><td><b>Oznaka internog uputstva:</b></td><td>{v('uputstvo')}</td></tr>
            <tr style="background: #1f4e78; color: white; font-weight: bold;"><td colspan="5">MERNI OPSEZI</td></tr>
            <tr style="background: #d9e1f2; font-weight: bold;"><td>Kultura</td><td colspan="4">Merni opseg</td></tr>
            {kulture_redovi}
            <tr style="background: #1f4e78; color: white; font-weight: bold;"><td colspan="5">EVIDENCIJA ETALONIRANJA, OVERAVANJA I SERVISA</td></tr>
            <tr style="background: #d9e1f2; font-weight: bold;"><td>Datum</td><td>Vrsta aktivnosti</td><td>Broj sertifikata / izveštaja</td><td colspan="2">Naziv sertifikata / izveštaja</td></tr>
            {evidencija_redovi}
        </table>
    </div>
    """
def generisi_pdf_karton_v2(ins, df_s, df_e, df_b, df_k):
    def v(kljuc):
        val = ins.get(kljuc)
        return str(val).strip() if val is not None and str(val).strip() not in ["", "None", "nan", "NaT"] else "N/P"

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=30, rightMargin=30, topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    s_naslov = styles['Title']; s_naslov.fontName = FONT_NAME; s_naslov.fontSize = 14
    s_n = styles['Normal']; s_n.fontName = FONT_NAME; s_n.fontSize = 9

    tamno_plava = colors.HexColor("#1f4e78")
    svetlo_plava = colors.HexColor("#d9e1f2")
    elements = []

    # Zaglavlje
    zag = [[
        Paragraph("<b>MATIČNI KARTON OPREME</b>", s_naslov),
        Paragraph(f"<b>Oznaka:</b> BV_MK V2<br/><b>Inventarski broj:</b> {v('inventarni_broj')}", s_n)
    ]]
    t_zag = Table(zag, colWidths=(340, 195))
    t_zag.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), 0.7, colors.black), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
    elements.append(t_zag)
    elements.append(Spacer(1, 8))

    # Osnovni podaci i Tehničke karakteristike
    podeok_val = v('podeok') if v('podeok') != 'N/P' else v('preciznost')
    podaci_tabela = [
        ["OSNOVNI PODACI I IDENTIFIKACIJA OPREME", "", "", ""],
        ["Naziv opreme:", v('vrsta_opreme'), "U upotrebi od:", v('upotreba_od')],
        ["Proizvođač:", v('proizvodjac'), "Serijski broj (S/N):", v('seriski_broj')],
        ["Tip / Model:", v('naziv_proizvodjac'), "Godina proizvodnje:", v('godina_proizvodnje')],
        ["TEHNIČKE I METROLOŠKE KARAKTERISTIKE", "", "", ""],
        ["Merni opseg:", v('opseg_merenja'), "Podeljak / Rezolucija:", podeok_val],
        ["Klasa tačnosti / NDG:", v('klasa_tacnosti'), "Oznaka internog uputstva:", v('uputstvo')],
    ]
    t_info = Table(podaci_tabela, colWidths=(125, 145, 130, 135))
    t_info.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('FONTNAME', (0, 0), (-1, -1), FONT_NAME),
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('SPAN', (0, 0), (3, 0)),
        ('BACKGROUND', (0, 0), (3, 0), tamno_plava),
        ('TEXTCOLOR', (0, 0), (3, 0), colors.white),
        ('SPAN', (0, 4), (3, 4)),
        ('BACKGROUND', (0, 4), (3, 4), tamno_plava),
        ('TEXTCOLOR', (0, 4), (3, 4), colors.white),
    ]))
    elements.append(t_info)
    elements.append(Spacer(1, 8))

    # Merni opsezi (Kulture)
    k_redovi = [["MERNI OPSEZI", ""], ["Kultura", "Merni opseg"]]
    if not df_k.empty:
        for _, r in df_k.iterrows():
            k_redovi.append([str(r.get("kultura") or r.get("naziv_kulture") or "-"), str(r.get("opseg") or r.get("merni_opseg") or "-")])
    else:
        k_redovi.append(["N/P", "N/P"])

    t_kul = Table(k_redovi, colWidths=(180, 355), repeatRows=2)
    t_kul.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('FONTNAME', (0, 0), (-1, -1), FONT_NAME),
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('SPAN', (0, 0), (1, 0)),
        ('BACKGROUND', (0, 0), (1, 0), tamno_plava),
        ('TEXTCOLOR', (0, 0), (1, 0), colors.white),
        ('BACKGROUND', (0, 1), (1, 1), svetlo_plava),
    ]))
    elements.append(t_kul)
    elements.append(Spacer(1, 8))

    # Evidencija (Overa + Etaloniranje + Servis)
    svi_zapisi = []
    for _, b in df_b.iterrows():
        svi_zapisi.append((pd.to_datetime(b.get("datum_bazdarenja"), errors="coerce"), "Overa", str(b.get("broj_uverenja") or "-"), str(b.get("naziv_dokumenta") or "-")))
    for _, e in df_e.iterrows():
        svi_zapisi.append((pd.to_datetime(e.get("datum_etaloniranja"), errors="coerce"), "Etaloniranje", str(e.get("broj_sertifikata") or "-"), str(e.get("naziv_dokumenta") or "-")))
    for _, s in df_s.iterrows():
        svi_zapisi.append((pd.to_datetime(s.get("datum_servisa"), errors="coerce"), "Servis", str(s.get("broj_zapisnika") or "-"), str(s.get("naziv_dokumenta") or "-")))
    svi_zapisi.sort(key=lambda x: x if pd.notnull(x) else pd.Timestamp.min)

    e_redovi = [
        ["EVIDENCIJA ETALONIRANJA, OVERAVANJA I SERVISA", "", "", ""],
        ["Datum", "Vrsta aktivnosti", "Broj sertifikata / izveštaja", "Naziv sertifikata / izveštaja"]
    ]
    if svi_zapisi:
        for dt, vrsta, br, naz in svi_zapisi:
            e_redovi.append([dt.strftime("%d.%m.%Y.") if pd.notnull(dt) else "-", vrsta, br, naz])
    else:
        e_redovi.append(["N/P", "N/P", "N/P", "N/P"])

    t_ev = Table(e_redovi, colWidths=(75, 95, 145, 220), repeatRows=2)
    t_ev.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('FONTNAME', (0, 0), (-1, -1), FONT_NAME),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('SPAN', (0, 0), (3, 0)),
        ('BACKGROUND', (0, 0), (3, 0), tamno_plava),
        ('TEXTCOLOR', (0, 0), (3, 0), colors.white),
        ('BACKGROUND', (0, 1), (3, 1), svetlo_plava),
    ]))
    elements.append(t_ev)
    elements.append(Spacer(1, 6))
    elements.append(Paragraph("<i>Napomena: Sva polja koja nisu primenjiva za konkretni uređaj popuniti sa 'N/P' (nije primenjivo).</i>", s_n))

    doc.build(elements)
    return buffer.getvalue()

if 'ulogovan' not in st.session_state or not st.session_state['ulogovan']:
    st.switch_page("glavna.py")
    st.stop()

is_admin = int(st.session_state.get('is_premium', 0)) == 1
ime_korisnika = st.session_state.get('ime_korisnika', 'Korisnik')

st.markdown("<h1 style='text-align: center;'>Oprema</h1>", unsafe_allow_html=True)

st.sidebar.markdown(f"👤 Prijavljeni: **{ime_korisnika}**")

# 1. Odjavi se i Otvori Mapu na vrhu
if st.sidebar.button("🚪 Odjavi se", use_container_width=True):
    st.session_state['ulogovan'] = False
    if "sesija" in st.query_params:
        del st.query_params["sesija"]
    st.rerun()

if st.sidebar.button("🗺️ Otvori Mapu", use_container_width=True):
    st.switch_page("pages/mapa_opreme.py")

# 2. Mali razmak pa Inventarski broj
st.sidebar.markdown("<div style='margin-top: 35px;'></div>", unsafe_allow_html=True)
izabrani_broj = st.sidebar.text_input("🔢 Inventarski br. (za KARTON):", "").strip()

# 3. Malo veći razmak pa Admin opcije (Izbor tabele i Uvoz Excela)
tabela_opcije = {
    "Glavna Oprema": "oprema",
    "Istorija Servisa": "istorija_servisa",
    "Etaloniranje": "istorija_etaloniranja",
    "Baždarenje": "istorija_bazdarenja",
    "Kulture": "kulture_opsezi"
}

izabrana_tabela = "oprema"
if is_admin:
    st.sidebar.markdown("<div style='margin-top: 75px;'></div>", unsafe_allow_html=True)
    izbor_prikaza = st.sidebar.selectbox("Izaberi tabelu za rad:", list(tabela_opcije.keys()))
    izabrana_tabela = tabela_opcije[izbor_prikaza]
    df_export = run_query(f"SELECT * FROM {izabrana_tabela}")
    if not df_export.empty:
        excel_buffer = io.BytesIO()
        with pd.ExcelWriter(excel_buffer, engine="xlsxwriter") as writer:
            df_export.to_excel(writer, index=False, sheet_name=izabrana_tabela[:31])
        st.sidebar.download_button(
            label=f"📥 Izvezi celu tabelu (.xlsx)",
            data=excel_buffer.getvalue(),
            file_name=f"{izabrana_tabela}_{datetime.now().strftime('%Y-%m-%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )
    uploaded_file = st.sidebar.file_uploader("Uvezi Excel (Update)", type=["xlsx"])
    if uploaded_file and st.sidebar.button("🚀 POKRENI UVOZ", use_container_width=True):
        try:
            new_data = pd.read_excel(uploaded_file)
            conn = get_conn(); cur = conn.cursor()
            cols = [c.strip().lower() for c in new_data.columns]
            update_part = ", ".join([f"{c} = VALUES({c})" for c in cols])
            placeholders = ", ".join(["%s"] * len(cols))
            sql = f"INSERT INTO {izabrana_tabela} ({','.join(cols)}) VALUES ({placeholders}) ON DUPLICATE KEY UPDATE {update_part}"
            for _, row in new_data.iterrows():
                cur.execute(sql, [None if pd.isna(x) else x for x in row])
            conn.commit(); conn.close(); st.sidebar.success("Podaci osveženi!"); st.rerun()
        except Exception as e:
            st.sidebar.error(f"Greška: {e}")
try:
    if izabrana_tabela == "oprema":
        upit_oprema = (
            "SELECT o.*, GREATEST(COALESCE(o.vazi_do, '1900-01-01'), "
            "COALESCE((SELECT MAX(b.vazi_do) FROM istorija_bazdarenja b WHERE b.inventarni_broj = o.inventarni_broj), '1900-01-01')) AS max_vazi_do "
            "FROM oprema o"
        )
        df_raw = run_query(upit_oprema)
        if not df_raw.empty:
            df = df_raw.copy()
            df.columns = [c.strip().lower() for c in df.columns]
            df['vazi_do'] = pd.to_datetime(df['max_vazi_do'], errors='coerce').dt.date
            df.loc[df['vazi_do'] == datetime(1900, 1, 1).date(), 'vazi_do'] = pd.NaT
            
            if 'vrsta_opreme' in df.columns:
                vrste = ["SVE", "⚠️ ISTEKLO BAŽDARENJE"] + sorted(df['vrsta_opreme'].dropna().unique().tolist())
                izabrana_vrsta = st.selectbox("📁 Filtriraj po vrsti aparata:", vrste)
                if izabrana_vrsta == "⚠️ ISTEKLO BAŽDARENJE":
                    df = df[df['vazi_do'].notna() & (df['vazi_do'] < datetime.now().date())]
                elif izabrana_vrsta != "SVE":
                    df = df[df['vrsta_opreme'] == izabrana_vrsta]

            red_kolona = ['inventarni_broj', 'sektor', 'vrsta_opreme', 'proizvodjac', 'naziv_proizvodjac', 'seriski_broj', 'trenutni_radnik', 'zadnja_lokacija', 'vazi_do', 'napomena']
            df_prikaz = df[[c for c in red_kolona if c in df.columns]]

            pretraga = st.text_input("🔍 Pretraga baze:", "").lower()
            if pretraga:
                df_prikaz = df_prikaz[df_prikaz.astype(str).apply(lambda x: x.str.lower().str.contains(pretraga)).any(axis=1)]

            st.dataframe(apply_styling(df_prikaz), use_container_width=True, hide_index=True)
    else:
        df_raw = run_query(f"SELECT * FROM {izabrana_tabela}")
        if not df_raw.empty:
            df_prikaz = df_raw.drop(columns=[c for c in ['id', 'link_dokumenta'] if c in df_raw.columns])
            pretraga = st.text_input("🔍 Pretraga tabele:", "").lower()
            if pretraga:
                df_prikaz = df_prikaz[df_prikaz.astype(str).apply(lambda x: x.str.lower().str.contains(pretraga)).any(axis=1)]
            st.dataframe(apply_styling(df_prikaz), use_container_width=True, hide_index=True)
    if izabrani_broj:
        st.markdown("---")
        res = run_query("SELECT * FROM oprema WHERE inventarni_broj = %s", (izabrani_broj,))
        if not res.empty:
            ins = next(iter(res.to_dict(orient='records')))
            st.subheader(f"📑 Matični karton: {ins.get('naziv_proizvodjac')} - {izabrani_broj}")

            c1, c2, c3, c4, c5 = st.columns(5)
            c1.info(f"**Proizvođač:**\n\n{ins.get('proizvodjac', '-')}")
            c2.info(f"**Model:**\n\n{ins.get('naziv_proizvodjac', '-')}")
            c3.info(f"**Godina pr.:**\n\n{ins.get('godina_proizvodnje', '-')}")
            c4.info(f"**U upotrebi od:**\n\n{ins.get('upotreba_od', '-')}")
            c5.info(f"**Period provere:**\n\n{ins.get('period_provere', '1')} god.")

            tech_cols = [("Opseg merenja", "opseg_merenja"), ("Klasa tačnosti", "klasa_tacnosti"), ("Preciznost", "preciznost"), ("Podeok", "podeok"), ("Radna temp.", "radna_temperatura"), ("Rel. vlažnost", "rel_vlaznost")]
            cols_tech = st.columns(len(tech_cols))
            for i, (naslov, kljuc) in enumerate(tech_cols):
                vrednost = ins.get(kljuc)
                if vrednost and str(vrednost).strip() not in ['None', '', 'nan']:
                    cols_tech[i].success(f"**{naslov}:**\n\n{vrednost}")
            col_d1, col_d2 = st.columns(2)
            with col_d1:
                putanja = ins.get('putanja_folder')
                if putanja and str(putanja) != 'None':
                    st.link_button("📂 OTVORI DRIVE FOLDER", putanja, type="primary", use_container_width=True)
                else:
                    st.link_button("🔍 PRETRAŽI DRIVE", f"https://google.com_{izabrani_broj}", use_container_width=True)

            kljuc_karton = f"prikazi_karton_{izabrani_broj}"
            if kljuc_karton not in st.session_state:
                st.session_state[kljuc_karton] = False

            with col_d2:
                if st.button("🖨️ PRIPREMI MATIČNI KARTON", use_container_width=True):
                    st.session_state[kljuc_karton] = not st.session_state[kljuc_karton]

            if st.session_state[kljuc_karton]:
                df_s = run_query("SELECT * FROM istorija_servisa WHERE inventarni_broj = %s", (izabrani_broj,))
                df_e = run_query("SELECT * FROM istorija_etaloniranja WHERE inventarni_broj = %s", (izabrani_broj,))
                df_b = run_query("SELECT * FROM istorija_bazdarenja WHERE inventarni_broj = %s", (izabrani_broj,))
                df_k = run_query("SELECT * FROM kulture_opsezi WHERE naziv_proizvodjac = %s", (ins.get('naziv_proizvodjac'),))

                col_dl, col_chk = st.columns((3, 1))
                with col_chk:
                    st.markdown("<div style='margin-top: 8px;'></div>", unsafe_allow_html=True)
                    kao_pdf = st.checkbox("Preuzmi kao PDF", key=f"chk_pdf_{izabrani_broj}")

                with col_dl:
                    if kao_pdf:
                        pdf_bin = generisi_pdf_karton_v2(ins, df_s, df_e, df_b, df_k)
                        st.download_button(
                            label="📥 PREUZMI PDF KARTON (.pdf)",
                            data=pdf_bin,
                            file_name=f"Maticni_karton_{izabrani_broj}.pdf",
                            mime="application/pdf",
                            type="primary",
                            use_container_width=True
                        )
                    else:
                        excel_bin = generisi_excel_karton(ins, df_s, df_e, df_b, df_k)
                        st.download_button(
                            label="📥 PREUZMI EXCEL KARTON (.xlsx)",
                            data=excel_bin,
                            file_name=f"Maticni_karton_{izabrani_broj}.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            type="primary",
                            use_container_width=True
                        )

                st.markdown(generisi_pregled_kartona_html(ins, df_s, df_e, df_b, df_k), unsafe_allow_html=True)

            t1, t2, t3, t4 = st.tabs(["🔧 Servis", "🧪 Etaloniranje", "📐 Baždarenje", "🌿 Kulture"])
            konfig = [
                (t1, "istorija_servisa", "datum_servisa", "Servis"),
                (t2, "istorija_etaloniranja", "datum_etaloniranja", "Etaloniranje"),
                (t3, "istorija_bazdarenja", "datum_bazdarenja", "Baždarenje"),
            ]

            for tab, tab_ime, kol_dat, nasl in konfig:
                with tab:
                    df_h = run_query(f"SELECT * FROM {tab_ime} WHERE inventarni_broj = %s ORDER BY {kol_dat} DESC", (izabrani_broj,))
                    if not df_h.empty:
                        df_h_prikaz = df_h.drop(columns=[c for c in ['id', 'inventarni_broj', 'link_dokumenta'] if c in df_h.columns])
                        st.dataframe(apply_styling(df_h_prikaz), use_container_width=True, hide_index=True)
                    else:
                        st.info(f"Nema zabeleženih podataka za {nasl.lower()}.")

                    if is_admin:
                        kljuc_forma = f"prikazi_formu_{tab_ime}_{izabrani_broj}"
                        if kljuc_forma not in st.session_state:
                            st.session_state[kljuc_forma] = False

                        if st.button(f"➕ Ubaci novo {nasl}", key=f"btn_{tab_ime}_{izabrani_broj}"):
                            st.session_state[kljuc_forma] = not st.session_state[kljuc_forma]

                        if st.session_state[kljuc_forma]:
                            with st.form(f"form_{tab_ime}_{izabrani_broj}"):
                                st.markdown(f"#### Unos: {nasl} (Aparat {izabrani_broj})")
                                d_rada = st.date_input(f"Datum ({nasl}):", value=datetime.now().date())
                                predlozeni_rok = izracunaj_rok_vazenja(d_rada, ins.get('period_provere', 1))

                                if nasl == "Baždarenje":
                                    br_dok = st.text_input("Broj uverenja / zapisnika:")
                                    d_vazi = st.date_input("Važi do:", value=predlozeni_rok)
                                elif nasl == "Etaloniranje":
                                    br_dok = st.text_input("Broj sertifikata:")
                                    lab = st.text_input("Laboratorija:")
                                    d_vazi = st.date_input("Važi do:", value=predlozeni_rok)
                                else:
                                    br_dok = st.text_input("Broj zapisnika / radnog naloga:")
                                    opis = st.text_area("Opis intervencije:")
                                    serviser = st.text_input("Izvršio servis:")
                                    novi_status = st.selectbox("Status aparata nakon servisa:", ["Ne menjaj", "U radu", "Neispravno"])

                                prilozeni_fajl = st.file_uploader("Priloži dokument (PDF, JPG, PNG):", type=["pdf", "jpg", "jpeg", "png"])

                                if st.form_submit_button(f"💾 Sačuvaj {nasl}", type="primary"):
                                    naziv_fajla_db = None
                                    if prilozeni_fajl is not None:
                                        _, ekst = os.path.splitext(prilozeni_fajl.name)
                                        ekst = ekst.lower()

                                        vrsta_cisto = ocisti_naziv(ins.get('vrsta_opreme'))
                                        tip_cisto = ocisti_naziv(nasl)
                                        broj_cisto = re.sub(r"[^A-Za-z0-9-]+", "-", br_dok.strip()).strip("-") or "dok"
                                        naziv_fajla_db = f"{tip_cisto}_{vrsta_cisto}_{broj_cisto}_{d_rada}{ekst}"

                                        folder_link, greska_drive = otpremi_dokument_na_drive(prilozeni_fajl, izabrani_broj, naziv_fajla_db)
                                        if greska_drive:
                                            st.warning(f"Dokument nije poslat na Drive ({greska_drive}), ali zapis je upisan u bazu.")
                                        elif folder_link and not (ins.get('putanja_folder') or '').strip():
                                            execute_db("UPDATE oprema SET putanja_folder = %s WHERE inventarni_broj = %s", (folder_link, izabrani_broj))

                                    if nasl == "Baždarenje":
                                        execute_db(
                                            "INSERT INTO istorija_bazdarenja (datum_bazdarenja, broj_uverenja, vazi_do, inventarni_broj, naziv_dokumenta) VALUES (%s, %s, %s, %s, %s)",
                                            (d_rada, br_dok, d_vazi, izabrani_broj, naziv_fajla_db)
                                        )
                                        execute_db(
                                            "UPDATE oprema SET datum_bazdarenja = %s, vazi_do = GREATEST(COALESCE(vazi_do, '1900-01-01'), %s) WHERE inventarni_broj = %s",
                                            (d_rada, d_vazi, izabrani_broj)
                                        )
                                    elif nasl == "Etaloniranje":
                                        execute_db(
                                            "INSERT INTO istorija_etaloniranja (datum_etaloniranja, broj_sertifikata, vazi_do, laboratorija, inventarni_broj, naziv_dokumenta) VALUES (%s, %s, %s, %s, %s, %s)",
                                            (d_rada, br_dok, d_vazi, lab, izabrani_broj, naziv_fajla_db)
                                        )
                                    else:
                                        execute_db(
                                            "INSERT INTO istorija_servisa (datum_servisa, broj_zapisnika, opis_intervencije, izvrsio_servis, inventarni_broj, naziv_dokumenta) VALUES (%s, %s, %s, %s, %s, %s)",
                                            (d_rada, br_dok, opis, serviser, izabrani_broj, naziv_fajla_db)
                                        )
                                        if novi_status != "Ne menjaj":
                                            execute_db("UPDATE oprema SET status = %s WHERE inventarni_broj = %s", (novi_status, izabrani_broj))

                                    st.session_state[kljuc_forma] = False
                                    st.success(f"{nasl} uspešno sačuvano!")
                                    st.rerun()

            with t4:
                model_ap = ins.get('naziv_proizvodjac')
                if model_ap:
                    df_k = run_query("SELECT * FROM kulture_opsezi WHERE naziv_proizvodjac = %s", (model_ap,))
                    if not df_k.empty:
                        df_k_prikaz = df_k.drop(columns=[c for c in ['id'] if c in df_k.columns])
                        st.dataframe(df_k_prikaz, use_container_width=True, hide_index=True)
                    else:
                        st.info(f"Nema kultura za model {model_ap}")
except Exception as e:
    st.error(f"Greška: {e}")
