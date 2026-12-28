import calendar
import io
import json
import os
import re
from copy import copy
from datetime import datetime

import openpyxl
import pandas as pd
import requests
import streamlit as st
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from db_utils import execute_db, get_conn, run_query
from pristup import NIVO_ADMIN_NAJVISI, NIVO_SARADNIK, proveri_pristup

st.set_page_config(page_title="Evidencija Opreme", layout="wide")

st.markdown("""
    <style>
        html, body, .stMarkdown p, .stTable, .stDataFrame { font-family: 'Arial', sans-serif; }
        .stAlert { padding: 0.5rem; margin-bottom: 0.5rem; }
        [data-testid="stSidebarNav"] ul { display: none; }

        .karton-red {
            display: flex;
            flex-wrap: wrap;
            gap: 6px;
            margin: 6px 0 8px 0;
        }
        .karton-polje {
            border-radius: 8px;
            padding: 5px 9px;
            min-width: 118px;
            flex: 1 1 118px;
        }
        .karton-polje-info {
            background: #162436;
            border: 1px solid #284463;
        }
        .karton-polje-info .karton-val { color: #7cc4fa; }
        .karton-polje-ok {
            background: #122b22;
            border: 1px solid #1f5440;
        }
        .karton-polje-ok .karton-val { color: #6ee7b7; }
        .karton-lbl {
            font-size: 0.7rem;
            color: #cbd5e1;
            line-height: 1.1;
            white-space: nowrap;
        }
        .karton-val {
            font-size: 0.86rem;
            font-weight: 600;
            line-height: 1.22;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
        }

        @media (max-width: 768px) {
            .block-container {
                padding-top: 0.85rem !important;
                padding-left: 0.6rem !important;
                padding-right: 0.6rem !important;
                padding-bottom: 3rem !important;
            }
            h1 { font-size: 1.5rem !important; margin-bottom: 0.35rem !important; }
            h3 { font-size: 1.05rem !important; }
            .karton-polje {
                min-width: 46%;
                flex: 1 1 46%;
                padding: 5px 8px;
            }
            div[data-testid="stVerticalBlockBorderWrapper"] {
                padding: 0.5rem !important;
                margin-bottom: 0.5rem !important;
            }
            button[kind="secondary"], button[kind="primary"], a[data-testid="stBaseLinkButton-secondary"] {
                min-height: 40px !important;
                font-size: 0.88rem !important;
            }
            .stTabs [data-baseweb="tab-list"] {
                gap: 0.2rem;
                flex-wrap: nowrap;
                overflow-x: auto;
            }
            .stTabs [data-baseweb="tab"] {
                padding: 0.38rem 0.6rem !important;
                font-size: 0.8rem !important;
                white-space: nowrap;
            }
        }
    </style>
""", unsafe_allow_html=True)

try:
    pdfmetrics.registerFont(TTFont('Serbian', 'Arial.ttf'))
    FONT_NAME = 'Serbian'
except Exception:
    FONT_NAME = 'Helvetica'

APARATI_DRIVE_FOLDER_ID = os.getenv("APARATI_DRIVE_FOLDER_ID", "1dF6A0W4C2hLkhGd9IG310yI0HF2tXbDk")
GLAVNI_DRIVE_FOLDER_ID = os.getenv("GLAVNI_DRIVE_FOLDER_ID", "13NlAHUkiZDB3Lm-1W9TOiU6WqZ3pib9P")
SCOPES = ["https://www." + "googleapis." + "com/auth/drive"]


def normalizuj_ime(tekst):
    if tekst is None:
        return ""
    s = str(tekst).strip().lower()
    zamene = {"č": "c", "ć": "c", "ž": "z", "š": "s", "đ": "dj"}
    for k, v in zamene.items():
        s = s.replace(k, v)
    return re.sub(r"\s+", " ", s)


def _kartica_polje(labela, vrednost, tema="info"):
    klasa = "karton-polje-info" if tema == "info" else "karton-polje-ok"
    val_txt = str(vrednost).strip() if vrednost not in (None, "", "None", "nan") else "-"
    val_esc = (
        val_txt.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
    lbl_esc = labela.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return (
        f"<div class='karton-polje {klasa}' title='{val_esc}'>"
        f"<div class='karton-lbl'>{lbl_esc}</div>"
        f"<div class='karton-val'>{val_esc}</div>"
        f"</div>"
    )


def get_drive_service():
    token_json_str = os.getenv("GOOGLE_TOKEN_JSON", "").strip()
    if not token_json_str:
        return None
    info = json.loads(token_json_str)
    creds = Credentials.from_authorized_user_info(info, SCOPES)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return build("drive", "v3", credentials=creds)


def postavi_javni_pregled(service, file_id, blokiraj_kopiranje=True):
    if not file_id:
        return
    try:
        if blokiraj_kopiranje:
            service.files().update(
                fileId=file_id,
                body={"copyRequiresWriterPermission": True},
                fields="id"
            ).execute()
    except Exception:
        pass
    try:
        service.permissions().create(
            fileId=file_id,
            body={"type": "anyone", "role": "reader"}
        ).execute()
    except Exception:
        pass


def otpremi_dokument_na_drive(uploaded_file, inv_br, novo_ime_fajla):
    service = get_drive_service()
    if not service:
        return None, "GOOGLE_TOKEN_JSON nije podesen na Railway-u."
    naziv_foldera = f"Aparat_{inv_br}"
    upit = (
        f"name = '{naziv_foldera}' and '{APARATI_DRIVE_FOLDER_ID}' in parents "
        f"and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    )
    rez = service.files().list(q=upit, fields="files(id, webViewLink)").execute().get("files", [])
    if rez:
        prvi = next(iter(rez))
        folder_id, folder_link = prvi.get("id"), prvi.get("webViewLink")
    else:
        meta = {"name": naziv_foldera, "mimeType": "application/vnd.google-apps.folder", "parents": [APARATI_DRIVE_FOLDER_ID]}
        novi = service.files().create(body=meta, fields="id, webViewLink").execute()
        folder_id, folder_link = novi.get("id"), novi.get("webViewLink")
        postavi_javni_pregled(service, folder_id, blokiraj_kopiranje=False)

    media = MediaIoBaseUpload(
        io.BytesIO(uploaded_file.getvalue()),
        mimetype=uploaded_file.type or "application/octet-stream",
        resumable=False
    )
    kreiran = service.files().create(
        body={"name": novo_ime_fajla, "parents": [folder_id]},
        media_body=media,
        fields="id, webViewLink"
    ).execute()
    postavi_javni_pregled(service, kreiran.get("id"), blokiraj_kopiranje=True)
    return kreiran.get("webViewLink") or folder_link, None


def otpremi_uputstvo_na_drive(uploaded_file, novo_ime_fajla):
    service = get_drive_service()
    if not service:
        return None, "GOOGLE_TOKEN_JSON nije podesen na Railway-u."
    naziv_foldera = "Uputstva"
    upit = (
        f"name = '{naziv_foldera}' and '{GLAVNI_DRIVE_FOLDER_ID}' in parents "
        f"and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    )
    rez = service.files().list(q=upit, fields="files(id)").execute().get("files", [])
    if rez:
        folder_id = next(iter(rez)).get("id")
    else:
        meta = {"name": naziv_foldera, "mimeType": "application/vnd.google-apps.folder", "parents": [GLAVNI_DRIVE_FOLDER_ID]}
        folder_id = service.files().create(body=meta, fields="id").execute().get("id")
        postavi_javni_pregled(service, folder_id, blokiraj_kopiranje=False)

    media = MediaIoBaseUpload(
        io.BytesIO(uploaded_file.getvalue()),
        mimetype=uploaded_file.type or "application/octet-stream",
        resumable=False
    )
    fajl = service.files().create(
        body={"name": novo_ime_fajla, "parents": [folder_id]},
        media_body=media,
        fields="id, webViewLink"
    ).execute()
    postavi_javni_pregled(service, fajl.get("id"), blokiraj_kopiranje=True)
    return fajl.get("webViewLink"), None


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


def apply_styling(df_st):
    if 'vazi_do' not in df_st.columns:
        return df_st
    return df_st.style.map(
        lambda v: "background-color: #ff4b4b; color: white" if pd.notnull(v) and pd.to_datetime(v).date() < datetime.now().date() else "",
        subset=['vazi_do']
    )


def bez_kvacica(tekst):
    if tekst is None:
        return "N/P"
    s = str(tekst).strip()
    if s in ["", "None", "nan", "NaT"]:
        return "N/P"
    zamene = {"č": "c", "ć": "c", "ž": "z", "š": "s", "đ": "dj", "Č": "C", "Ć": "C", "Ž": "Z", "Š": "S", "Đ": "Dj"}
    for k, v in zamene.items():
        s = s.replace(k, v)
    return s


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


def upisi_u_celiju(ws, red, kol, vrednost):
    for opseg in list(ws.merged_cells.ranges):
        if (opseg.min_row <= red <= opseg.max_row) and (opseg.min_col <= kol <= opseg.max_col):
            red, kol = opseg.min_row, opseg.min_col
            break
    ws.cell(row=red, column=kol).value = vrednost


def otkloni_spojene_u_redu(ws, red):
    for opseg in list(ws.merged_cells.ranges):
        if opseg.min_row <= red <= opseg.max_row:
            ws.unmerge_cells(str(opseg))


def formatiraj_interval_overavanja(period_provere):
    if period_provere is None:
        return "N/P"
    s = str(period_provere).strip().lower()
    if s in ["", "none", "nan", "nat", "n/p"]:
        return "N/P"
    m = re.search(r"(\d+)", s)
    if not m:
        return str(period_provere).strip()
    broj = int(m.group(1))
    if broj == 0:
        return "po potrebi/zahtevu"
    if broj == 1:
        return "1 godina"
    return f"{broj} godine"


def pronadji_korisnicko_uputstvo_fajl(ins):
    model_ap = str(ins.get("naziv_proizvodjac") or "").strip()
    vrsta_ap = str(ins.get("vrsta_opreme") or "").strip()

    try:
        if model_ap and vrsta_ap:
            df_u = run_query(
                "SELECT naziv_uputstva, naziv_fajla FROM uputstva_aparata "
                "WHERE LOWER(TRIM(naziv_proizvodjac)) = LOWER(TRIM(%s)) "
                "AND LOWER(TRIM(vrsta_opreme)) = LOWER(TRIM(%s)) "
                "ORDER BY id DESC",
                (model_ap, vrsta_ap),
            )
        elif model_ap:
            df_u = run_query(
                "SELECT naziv_uputstva, naziv_fajla FROM uputstva_aparata "
                "WHERE LOWER(TRIM(naziv_proizvodjac)) = LOWER(TRIM(%s)) "
                "ORDER BY id DESC",
                (model_ap,),
            )
        else:
            df_u = None

        if df_u is not None and not df_u.empty:
            for _, r in df_u.iterrows():
                naz_up = re.sub(r"\s+", " ", bez_kvacica(r.get("naziv_uputstva") or "").strip().lower())
                naz_fajla = str(r.get("naziv_fajla") or "").strip()
                if naz_up == "korisnicko uputstvo" and naz_fajla and naz_fajla.lower() not in ["none", "nan", "nat"]:
                    return naz_fajla
    except Exception:
        pass

    fallback_uputstvo = str(ins.get("uputstvo") or "").strip()
    if fallback_uputstvo and fallback_uputstvo.lower() not in ["none", "nan", "nat"]:
        return fallback_uputstvo
    return "N/P"


def generisi_excel_karton(ins, df_s, df_e, df_b, df_k):
    def v(kljuc):
        val = ins.get(kljuc)
        return str(val).strip() if val is not None and str(val).strip() not in ["", "None", "nan", "NaT"] else "N/P"

    putanja_sablon = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "karton_sablon.xlsx")
    if not os.path.exists(putanja_sablon):
        putanja_sablon = "karton_sablon.xlsx"
    wb = openpyxl.load_workbook(putanja_sablon)
    ws = wb["sablon"] if "sablon" in wb.sheetnames else wb.active

    upisi_u_celiju(ws, 3, 6, v("inventarni_broj"))
    upisi_u_celiju(ws, 6, 3, v("vrsta_opreme"))
    upisi_u_celiju(ws, 7, 3, v("proizvodjac"))
    upisi_u_celiju(ws, 8, 3, v("naziv_proizvodjac"))
    upisi_u_celiju(ws, 6, 6, v("upotreba_od"))
    upisi_u_celiju(ws, 7, 6, v("seriski_broj"))
    upisi_u_celiju(ws, 8, 6, v("godina_proizvodnje"))

    upisi_u_celiju(ws, 11, 3, v("opseg_merenja"))
    upisi_u_celiju(ws, 12, 3, v("klasa_tacnosti"))
    podeok_tekst = v("podeok") if v("podeok") != "N/P" else v("preciznost")
    upisi_u_celiju(ws, 11, 6, podeok_tekst)
    upisi_u_celiju(ws, 12, 6, pronadji_korisnicko_uputstvo_fajl(ins))

    interval_overa = formatiraj_interval_overavanja(ins.get("period_provere"))
    upisi_u_celiju(ws, 15, 3, f"Interval: {interval_overa}")

    prvi_red_k = 21
    otkloni_spojene_u_redu(ws, prvi_red_k)
    dodato_redova_k = 0

    if not df_k.empty:
        kulture_lista = df_k.to_dict(orient="records")
        if len(kulture_lista) > 1:
            dodato_redova_k = len(kulture_lista) - 1
            ws.insert_rows(prvi_red_k + 1, amount=dodato_redova_k)
        for idx, k_row in enumerate(kulture_lista):
            tren_r = prvi_red_k + idx
            otkloni_spojene_u_redu(ws, tren_r)
            if idx > 0:
                kopiraj_stil_reda(ws, prvi_red_k, tren_r, max_kol=7)
            upisi_u_celiju(ws, tren_r, 1, str(k_row.get("kultura") or "-"))
            vlaga_val = k_row.get("opseg_vlage")
            prot_val = k_row.get("protein")
            upisi_u_celiju(ws, tren_r, 2, str(vlaga_val).strip() if vlaga_val and str(vlaga_val) not in ["None", "nan", ""] else "N/P")
            upisi_u_celiju(ws, tren_r, 3, str(prot_val).strip() if prot_val and str(prot_val) not in ["None", "nan", ""] else "N/P")
    else:
        upisi_u_celiju(ws, prvi_red_k, 1, "N/P")
        upisi_u_celiju(ws, prvi_red_k, 2, "N/P")
        upisi_u_celiju(ws, prvi_red_k, 3, "N/P")

    prvi_red_e = 25 + dodato_redova_k
    otkloni_spojene_u_redu(ws, prvi_red_e)

    svi_zapisi = []
    for _, b in df_b.iterrows():
        svi_zapisi.append({"datum": pd.to_datetime(b.get("datum_bazdarenja"), errors="coerce"), "vrsta": "Overa", "broj": b.get("broj_uverenja") or "-", "naziv": b.get("naziv_dokumenta") or "-"})
    for _, e in df_e.iterrows():
        svi_zapisi.append({"datum": pd.to_datetime(e.get("datum_etaloniranja"), errors="coerce"), "vrsta": "Etaloniranje", "broj": e.get("broj_sertifikata") or "-", "naziv": e.get("naziv_dokumenta") or "-"})
    for _, s in df_s.iterrows():
        svi_zapisi.append({"datum": pd.to_datetime(s.get("datum_servisa"), errors="coerce"), "vrsta": "Servis", "broj": s.get("broj_zapisnika") or "-", "naziv": s.get("naziv_dokumenta") or "-"})

    svi_zapisi.sort(key=lambda x: x["datum"] if pd.notnull(x["datum"]) else pd.Timestamp.min)

    if svi_zapisi:
        if len(svi_zapisi) > 1:
            ws.insert_rows(prvi_red_e + 1, amount=len(svi_zapisi) - 1)
        for idx, z in enumerate(svi_zapisi):
            tren_r = prvi_red_e + idx
            otkloni_spojene_u_redu(ws, tren_r)
            if idx > 0:
                kopiraj_stil_reda(ws, prvi_red_e, tren_r, max_kol=7)
            upisi_u_celiju(ws, tren_r, 1, z["datum"].strftime("%d.%m.%Y.") if pd.notnull(z["datum"]) else "-")
            upisi_u_celiju(ws, tren_r, 2, z["vrsta"])
            upisi_u_celiju(ws, tren_r, 3, str(z["broj"]))
            upisi_u_celiju(ws, tren_r, 4, str(z["naziv"]))
    else:
        upisi_u_celiju(ws, prvi_red_e, 1, "N/P")

    izlaz = io.BytesIO()
    wb.save(izlaz)
    return izlaz.getvalue()


def generisi_pregled_kartona_html(ins, df_s, df_e, df_b, df_k):
    def v(kljuc):
        return bez_kvacica(ins.get(kljuc))

    uputstvo_txt = bez_kvacica(pronadji_korisnicko_uputstvo_fajl(ins))
    interval_overa = bez_kvacica(formatiraj_interval_overavanja(ins.get("period_provere")))

    kulture_redovi = ""
    if not df_k.empty:
        for _, r in df_k.iterrows():
            k_naziv = bez_kvacica(r.get("kultura"))
            k_vlaga = bez_kvacica(r.get("opseg_vlage"))
            k_prot = bez_kvacica(r.get("protein"))
            kulture_redovi += f"<tr><td>{k_naziv}</td><td>{k_vlaga}</td><td colspan='3'>{k_prot}</td></tr>"
    else:
        kulture_redovi = "<tr><td>N/P</td><td>N/P</td><td colspan='3'>N/P</td></tr>"

    svi_zapisi = []
    for _, b in df_b.iterrows():
        svi_zapisi.append((pd.to_datetime(b.get("datum_bazdarenja"), errors="coerce"), "Overa", bez_kvacica(b.get("broj_uverenja")), bez_kvacica(b.get("naziv_dokumenta"))))
    for _, e in df_e.iterrows():
        svi_zapisi.append((pd.to_datetime(e.get("datum_etaloniranja"), errors="coerce"), "Etaloniranje", bez_kvacica(e.get("broj_sertifikata")), bez_kvacica(e.get("naziv_dokumenta"))))
    for _, s in df_s.iterrows():
        svi_zapisi.append((pd.to_datetime(s.get("datum_servisa"), errors="coerce"), "Servis", bez_kvacica(s.get("broj_zapisnika")), bez_kvacica(s.get("naziv_dokumenta"))))

    svi_zapisi.sort(key=lambda x: x[0] if pd.notnull(x[0]) else pd.Timestamp.min)

    evidencija_redovi = ""
    if svi_zapisi:
        for dt, vrsta, br, naz in svi_zapisi:
            dat_str = dt.strftime("%d.%m.%Y.") if pd.notnull(dt) else "-"
            evidencija_redovi += f"<tr><td>{dat_str}</td><td>{vrsta}</td><td>{br}</td><td colspan='2'>{naz}</td></tr>"
    else:
        evidencija_redovi = "<tr><td colspan='5'>N/P</td></tr>"

    return f"""
    <div style="background: white; color: black; padding: 12px; border: 1px solid #ccc; border-radius: 6px; margin-top: 10px; overflow-x: auto;">
        <table style="width: 100%; min-width: 560px; border-collapse: collapse; font-size: 13px;" border="1" cellpadding="6">
            <tr>
                <td colspan="3" style="text-align: center; font-weight: bold; font-size: 16px;">MATICNI KARTON OPREME</td>
                <td colspan="2"><b>Oznaka:</b> BV_MK V2<br><b>Inventarski broj:</b> {v('inventarni_broj')}</td>
            </tr>
            <tr style="background: #1f4e78; color: white; font-weight: bold;"><td colspan="5">OSNOVNI PODACI I IDENTIFIKACIJA OPREME</td></tr>
            <tr><td><b>Naziv opreme:</b></td><td colspan="2">{v('vrsta_opreme')}</td><td><b>U upotrebi od:</b></td><td>{v('upotreba_od')}</td></tr>
            <tr><td><b>Proizvodjac:</b></td><td colspan="2">{v('proizvodjac')}</td><td><b>Serijski broj (S/N):</b></td><td>{v('seriski_broj')}</td></tr>
            <tr><td><b>Tip / Model:</b></td><td colspan="2">{v('naziv_proizvodjac')}</td><td><b>Godina proizvodnje:</b></td><td>{v('godina_proizvodnje')}</td></tr>
            <tr style="background: #1f4e78; color: white; font-weight: bold;"><td colspan="5">TEHNICKE I METROLOSKE KARAKTERISTIKE</td></tr>
            <tr><td><b>Merni opseg:</b></td><td colspan="2">{v('opseg_merenja')}</td><td><b>Podeljak / Rezolucija:</b></td><td>{v('podeok') if v('podeok') != 'N/P' else v('preciznost')}</td></tr>
            <tr><td><b>Klasa tacnosti / NDG:</b></td><td colspan="2">{v('klasa_tacnosti')}</td><td><b>Oznaka internog uputstva:</b></td><td>{uputstvo_txt}</td></tr>
            <tr style="background: #1f4e78; color: white; font-weight: bold;"><td colspan="5">PLANIRANI REZIM METROLOSKE SLEDIVOSTI I PROVERA</td></tr>
            <tr><td><b>Zakonsko overavanje (zigosanje)</b></td><td colspan="2">Interval: {interval_overa}</td><td colspan="2">Telo: DMDM / Ovlašćeno telo</td></tr>
            <tr><td><b>Etaloniranje</b></td><td colspan="2">Interval: ako postoji potreba</td><td colspan="2">Telo: DMDM / Ovlašćeno telo</td></tr>
            <tr><td><b>Interna provera / Medjuprovera</b></td><td colspan="2">Interval: Prema upurstvu za internu proveru</td><td colspan="2">Metoda: Referentni uzorak</td></tr>
            <tr style="background: #1f4e78; color: white; font-weight: bold;"><td colspan="5">MERNI OPSEZI</td></tr>
            <tr style="background: #d9e1f2; font-weight: bold;"><td>Kultura</td><td>Vlaga</td><td colspan="3">Protein</td></tr>
            {kulture_redovi}
            <tr style="background: #1f4e78; color: white; font-weight: bold;"><td colspan="5">EVIDENCIJA ETALONIRANJA, OVERAVANJA I SERVISA</td></tr>
            <tr style="background: #d9e1f2; font-weight: bold;"><td>Datum</td><td>Vrsta aktivnosti</td><td>Broj sertifikata / izvestaja</td><td colspan="2">Naziv sertifikata / izvestaja</td></tr>
            {evidencija_redovi}
        </table>
    </div>
    """


def generisi_pdf_karton_v2(ins, df_s, df_e, df_b, df_k):
    def v(kljuc):
        return bez_kvacica(ins.get(kljuc))

    uputstvo_txt = bez_kvacica(pronadji_korisnicko_uputstvo_fajl(ins))
    interval_overa = bez_kvacica(formatiraj_interval_overavanja(ins.get("period_provere")))

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=35, rightMargin=35, topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    s_naslov = styles['Title']; s_naslov.fontName = "Helvetica-Bold"; s_naslov.fontSize = 14
    s_n = styles['Normal']; s_n.fontName = "Helvetica"; s_n.fontSize = 9

    tamno_plava = colors.HexColor("#1f4e78")
    svetlo_plava = colors.HexColor("#d9e1f2")
    elements = []

    zag = [[
        Paragraph("MATICNI KARTON OPREME", s_naslov),
        Paragraph(f"Oznaka: BV_MK V2<br/>Inventarski broj: {v('inventarni_broj')}", s_n)
    ]]
    t_zag = Table(zag, colWidths=(345, 180))
    t_zag.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), 0.7, colors.black), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
    elements.append(t_zag)
    elements.append(Spacer(1, 8))

    podeok_val = v('podeok') if v('podeok') != 'N/P' else v('preciznost')
    podaci_tabela = [
        ["OSNOVNI PODACI I IDENTIFIKACIJA OPREME", "", "", ""],
        ["Naziv opreme:", v('vrsta_opreme'), "U upotrebi od:", v('upotreba_od')],
        ["Proizvodjac:", v('proizvodjac'), "Serijski broj (S/N):", v('seriski_broj')],
        ["Tip / Model:", v('naziv_proizvodjac'), "Godina proizvodnje:", v('godina_proizvodnje')],
        ["TEHNICKE I METROLOSKE KARAKTERISTIKE", "", "", ""],
        ["Merni opseg:", v('opseg_merenja'), "Podeljak / Rezolucija:", podeok_val],
        ["Klasa tacnosti / NDG:", v('klasa_tacnosti'), "Oznaka internog uputstva:", uputstvo_txt],
    ]
    t_info = Table(podaci_tabela, colWidths=(120, 145, 130, 130))
    t_info.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('FONTNAME', (0, 0), (-1, -1), "Helvetica"),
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

    sledivost_tabela = [
        ["PLANIRANI REZIM METROLOSKE SLEDIVOSTI I PROVERA", "", ""],
        ["Zakonsko overavanje (zigosanje)", f"Interval: {interval_overa}", "Telo: DMDM / Ovlasteno telo"],
        ["Etaloniranje", "Interval: ako postoji potreba", "Telo: DMDM / Ovlasteno telo"],
        ["Interna provera / Medjuprovera", "Interval: Prema upurstvu za internu proveru", "Metoda: Referentni uzorak"],
    ]
    t_sled = Table(sledivost_tabela, colWidths=(165, 195, 165))
    t_sled.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('FONTNAME', (0, 0), (-1, -1), "Helvetica"),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('SPAN', (0, 0), (2, 0)),
        ('BACKGROUND', (0, 0), (2, 0), tamno_plava),
        ('TEXTCOLOR', (0, 0), (2, 0), colors.white),
    ]))
    elements.append(t_sled)
    elements.append(Spacer(1, 8))

    k_redovi = [["MERNI OPSEZI", "", ""], ["Kultura", "Vlaga", "Protein"]]
    if not df_k.empty:
        for _, r in df_k.iterrows():
            k_redovi.append([bez_kvacica(r.get("kultura")), bez_kvacica(r.get("opseg_vlage")), bez_kvacica(r.get("protein"))])
    else:
        k_redovi.append(["N/P", "N/P", "N/P"])

    t_kul = Table(k_redovi, colWidths=(175, 175, 175), repeatRows=2)
    t_kul.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('FONTNAME', (0, 0), (-1, -1), "Helvetica"),
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('SPAN', (0, 0), (2, 0)),
        ('BACKGROUND', (0, 0), (2, 0), tamno_plava),
        ('TEXTCOLOR', (0, 0), (2, 0), colors.white),
        ('BACKGROUND', (0, 1), (2, 1), svetlo_plava),
    ]))
    elements.append(t_kul)
    elements.append(Spacer(1, 8))

    svi_zapisi = []
    for _, b in df_b.iterrows():
        svi_zapisi.append((pd.to_datetime(b.get("datum_bazdarenja"), errors="coerce"), "Overa", bez_kvacica(b.get("broj_uverenja")), bez_kvacica(b.get("naziv_dokumenta"))))
    for _, e in df_e.iterrows():
        svi_zapisi.append((pd.to_datetime(e.get("datum_etaloniranja"), errors="coerce"), "Etaloniranje", bez_kvacica(e.get("broj_sertifikata")), bez_kvacica(e.get("naziv_dokumenta"))))
    for _, s in df_s.iterrows():
        svi_zapisi.append((pd.to_datetime(s.get("datum_servisa"), errors="coerce"), "Servis", bez_kvacica(s.get("broj_zapisnika")), bez_kvacica(s.get("naziv_dokumenta"))))
    svi_zapisi.sort(key=lambda x: x[0] if pd.notnull(x[0]) else pd.Timestamp.min)

    e_redovi = [
        ["EVIDENCIJA ETALONIRANJA, OVERAVANJA I SERVISA", "", "", ""],
        ["Datum", "Vrsta aktivnosti", "Broj sertifikata / izvestaja", "Naziv sertifikata / izvestaja"]
    ]
    if svi_zapisi:
        for dt, vrsta, br, naz in svi_zapisi:
            e_redovi.append([dt.strftime("%d.%m.%Y.") if pd.notnull(dt) else "-", vrsta, br, naz])
    else:
        e_redovi.append(["N/P", "N/P", "N/P", "N/P"])

    t_ev = Table(e_redovi, colWidths=(70, 85, 130, 240), repeatRows=2)
    t_ev.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('FONTNAME', (0, 0), (-1, -1), "Helvetica"),
        ('FONTSIZE', (0, 0), (-1, -1), 7.5),
        ('SPAN', (0, 0), (3, 0)),
        ('BACKGROUND', (0, 0), (3, 0), tamno_plava),
        ('TEXTCOLOR', (0, 0), (3, 0), colors.white),
        ('BACKGROUND', (0, 1), (3, 1), svetlo_plava),
    ]))
    elements.append(t_ev)
    elements.append(Spacer(1, 6))
    elements.append(Paragraph("Napomena: Sva polja koja nisu primenjiva za konkretni uredjaj popuniti sa 'N/P' (nije primenjivo).", s_n))

    doc.build(elements)
    return buffer.getvalue()


def nadji_link_dokumenta(red, ins=None):
    for kol in ["link_dokumenta", "drive_link", "link", "url", "putanja_dokumenta"]:
        if kol in red and pd.notna(red[kol]):
            val = str(red[kol]).strip()
            if val and val.lower() not in ["none", "nan", "nat", "-"]:
                return val
    naz_dok = red.get("naziv_dokumenta") if "naziv_dokumenta" in red else None
    if naz_dok and pd.notna(naz_dok) and str(naz_dok).strip() not in ["", "None", "nan", "NaT", "-"]:
        putanja_f = ins.get("putanja_folder") if ins else None
        if putanja_f and str(putanja_f).strip() not in ["", "None", "nan", "NaT"]:
            return str(putanja_f).strip()
    return None


nivo = proveri_pristup(NIVO_SARADNIK)
is_admin = nivo >= NIVO_ADMIN_NAJVISI
ime_korisnika = st.session_state.get('ime_korisnika', 'Korisnik')

if "oprema_izabrani_inv" not in st.session_state:
    st.session_state["oprema_izabrani_inv"] = ""

st.markdown("<h1 style='text-align: center;'>Oprema</h1>", unsafe_allow_html=True)

st.sidebar.markdown(f"👤 Prijavljeni: **{ime_korisnika}**")

if st.sidebar.button("🏠 Početna strana", width="stretch"):
    st.switch_page("pages/pocetna.py")

if st.sidebar.button("🗺️ Otvori Mapu", width="stretch"):
    st.switch_page("pages/mapa_opreme.py")

tabela_opcije = {
    "Glavna Oprema": "oprema",
    "Istorija Servisa": "istorija_servisa",
    "Etaloniranje": "istorija_etaloniranja",
    "Baždarenje": "istorija_bazdarenja",
    "Kulture": "kulture_opsezi"
}

izabrana_tabela = "oprema"
if is_admin:
    st.sidebar.markdown("<div style='margin-top: 24px;'></div>", unsafe_allow_html=True)
    izbor_prikaza = st.sidebar.selectbox("Izaberi tabelu za rad:", list(tabela_opcije.keys()))
    izabrana_tabela = tabela_opcije[izbor_prikaza]
    df_export = run_query(f"SELECT * FROM {izabrana_tabela}")
    if not df_export.empty:
        excel_buffer = io.BytesIO()
        with pd.ExcelWriter(excel_buffer, engine="xlsxwriter") as writer:
            df_export.to_excel(writer, index=False, sheet_name=izabrana_tabela[:31])
        st.sidebar.download_button(
            label="📥 Izvezi celu tabelu (.xlsx)",
            data=excel_buffer.getvalue(),
            file_name=f"{izabrana_tabela}_{datetime.now().strftime('%Y-%m-%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch"
        )
    uploaded_file = st.sidebar.file_uploader("Uvezi Excel (Update)", type=["xlsx"])
    if uploaded_file and st.sidebar.button("🚀 POKRENI UVOZ", width="stretch"):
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

            f_col1, f_col2, f_col3 = st.columns([2, 2, 1.3])
            with f_col1:
                if 'vrsta_opreme' in df.columns:
                    vrste = ["SVE", "⚠️ ISTEKLO BAŽDARENJE"] + sorted(df['vrsta_opreme'].dropna().unique().tolist())
                    izabrana_vrsta = st.selectbox("📁 Vrsta aparata:", vrste)
                    if izabrana_vrsta == "⚠️ ISTEKLO BAŽDARENJE":
                        df = df[df['vazi_do'].notna() & (df['vazi_do'] < datetime.now().date())]
                    elif izabrana_vrsta != "SVE":
                        df = df[df['vrsta_opreme'] == izabrana_vrsta]

            with f_col2:
                pretraga = st.text_input("🔍 Pretraga baze:", "").lower()

            with f_col3:
                st.markdown("<div style='height: 1.65rem;'></div>", unsafe_allow_html=True)
                samo_moji = st.checkbox("👤 Samo moji instrumenti", value=True)

            if samo_moji and 'trenutni_radnik' in df.columns and ime_korisnika:
                korisnik_norm = normalizuj_ime(ime_korisnika)
                df_moji = df[df['trenutni_radnik'].apply(lambda x: normalizuj_ime(x) == korisnik_norm)]
                if not df_moji.empty:
                    df = df_moji
                else:
                    st.caption(f"Nema instrumenata direktno vezanih za '{ime_korisnika}' — isključi 'Samo moji instrumenti' za punu listu.")
                    df = df.iloc[0:0]

            red_kolona = [
                'inventarni_broj', 'vrsta_opreme', 'proizvodjac', 'naziv_proizvodjac',
                'seriski_broj', 'trenutni_radnik', 'zadnja_lokacija', 'vazi_do', 'napomena'
            ]
            df_prikaz = df[[c for c in red_kolona if c in df.columns]].reset_index(drop=True)

            if pretraga:
                df_prikaz = df_prikaz[
                    df_prikaz.astype(str).apply(lambda x: x.str.lower().str.contains(pretraga, na=False)).any(axis=1)
                ].reset_index(drop=True)

            st.caption("Klikni na red u tabeli da otvoriš matični karton ispod.")
            event = st.dataframe(
                apply_styling(df_prikaz),
                width="stretch",
                hide_index=True,
                on_select="rerun",
                selection_mode="single-row",
                key="tabela_oprema_select",
            )

            selected_rows = event.selection.rows if event and hasattr(event, "selection") else []
            if selected_rows and 'inventarni_broj' in df_prikaz.columns:
                sel_inv = str(df_prikaz.iloc[selected_rows[0]]["inventarni_broj"]).strip()
                if sel_inv:
                    st.session_state["oprema_izabrani_inv"] = sel_inv

            if is_admin:
                for klj in ["prikazi_dodaj_ap", "prikazi_izmeni_ap"]:
                    if klj not in st.session_state:
                        st.session_state[klj] = False

                col_ap1, col_ap2 = st.columns(2)
                with col_ap1:
                    if st.button("➕ Dodaj novi aparat", width="stretch"):
                        st.session_state["prikazi_dodaj_ap"] = not st.session_state["prikazi_dodaj_ap"]
                        st.session_state["prikazi_izmeni_ap"] = False
                with col_ap2:
                    if st.button("✏️ Izmeni postojeći aparat", width="stretch"):
                        st.session_state["prikazi_izmeni_ap"] = not st.session_state["prikazi_izmeni_ap"]
                        st.session_state["prikazi_dodaj_ap"] = False

                if st.session_state["prikazi_dodaj_ap"]:
                    with st.form("form_dodaj_novi_aparat"):
                        st.markdown("#### ➕ Unos novog aparata")
                        c_a1, c_a2, c_a3 = st.columns(3)
                        n_inv = c_a1.text_input("Inventarni broj *:")
                        n_sektor = c_a2.text_input("Sektor:")
                        n_vrsta = c_a3.text_input("Vrsta opreme (npr. Vlagomer):")

                        c_b1, c_b2, c_b3 = st.columns(3)
                        n_proizv = c_b1.text_input("Proizvođač:")
                        n_model = c_b2.text_input("Model (naziv_proizvodjac):")
                        n_serijski = c_b3.text_input("Serijski broj:")

                        c_c1, c_c2, c_c3 = st.columns(3)
                        n_radnik = c_c1.text_input("Trenutni radnik:")
                        n_lokacija = c_c2.text_input("Zadnja lokacija:")
                        n_period = c_c3.text_input("Period provere (god.):", value="1")

                        c_d1, c_d2 = st.columns(2)
                        n_vazi = c_d1.date_input("Važi do:", value=datetime.now().date())
                        n_status = c_d2.selectbox("Status:", ["U radu", "Neispravno", "Na servisu"])
                        n_napomena = st.text_input("Napomena:")

                        col_sub1, col_sub2 = st.columns(2)
                        sacuvaj_novi = col_sub1.form_submit_button("💾 Sačuvaj novi aparat", type="primary", width="stretch")
                        otkazi_novi = col_sub2.form_submit_button("❌ Otkaži", width="stretch")

                        if otkazi_novi:
                            st.session_state["prikazi_dodaj_ap"] = False
                            st.rerun()

                        if sacuvaj_novi:
                            if not n_inv.strip():
                                st.error("Inventarni broj je obavezan!")
                            else:
                                ok = execute_db(
                                    "INSERT INTO oprema (inventarni_broj, sektor, vrsta_opreme, proizvodjac, naziv_proizvodjac, seriski_broj, trenutni_radnik, zadnja_lokacija, period_provere, vazi_do, status, napomena) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                                    (n_inv.strip(), n_sektor, n_vrsta, n_proizv, n_model, n_serijski, n_radnik, n_lokacija, n_period, n_vazi, n_status, n_napomena)
                                )
                                if ok:
                                    st.session_state["prikazi_dodaj_ap"] = False
                                    st.success(f"Aparat {n_inv} uspešno dodat!")
                                    st.rerun()

                if st.session_state["prikazi_izmeni_ap"]:
                    svi_ap_lista = df_raw.to_dict(orient="records")
                    mapa_ap = {f"{r.get('inventarni_broj')} | {r.get('vrsta_opreme', '')} {r.get('naziv_proizvodjac', '')}": r for r in svi_ap_lista}
                    izbor_edit_ap = st.selectbox("Izaberi aparat za izmenu:", list(mapa_ap.keys()))
                    stari = mapa_ap.get(izbor_edit_ap, {})

                    with st.form("form_izmeni_postojeci_aparat"):
                        st.markdown(f"#### ✏️ Izmena aparata: {stari.get('inventarni_broj')}")
                        c_e1, c_e2, c_e3 = st.columns(3)
                        e_inv = c_e1.text_input("Inventarni broj:", value=str(stari.get("inventarni_broj") or ""))
                        e_sektor = c_e2.text_input("Sektor:", value=str(stari.get("sektor") or ""))
                        e_vrsta = c_e3.text_input("Vrsta opreme:", value=str(stari.get("vrsta_opreme") or ""))

                        c_f1, c_f2, c_f3 = st.columns(3)
                        e_proizv = c_f1.text_input("Proizvođač:", value=str(stari.get("proizvodjac") or ""))
                        e_model = c_f2.text_input("Model:", value=str(stari.get("naziv_proizvodjac") or ""))
                        e_serijski = c_f3.text_input("Serijski broj:", value=str(stari.get("seriski_broj") or ""))

                        c_g1, c_g2, c_g3 = st.columns(3)
                        e_radnik = c_g1.text_input("Trenutni radnik:", value=str(stari.get("trenutni_radnik") or ""))
                        e_lokacija = c_g2.text_input("Zadnja lokacija:", value=str(stari.get("zadnja_lokacija") or ""))
                        e_period = c_g3.text_input("Period provere:", value=str(stari.get("period_provere") or "1"))

                        c_h1, c_h2 = st.columns(2)
                        stari_vazi = pd.to_datetime(stari.get("vazi_do"), errors="coerce")
                        e_vazi = c_h1.date_input("Važi do:", value=stari_vazi.date() if pd.notnull(stari_vazi) else datetime.now().date())
                        statusi = ["U radu", "Neispravno", "Na servisu"]
                        tren_st = str(stari.get("status") or "U radu")
                        if tren_st not in statusi:
                            statusi.insert(0, tren_st)
                        e_status = c_h2.selectbox("Status:", statusi, index=statusi.index(tren_st))
                        e_napomena = st.text_input("Napomena:", value=str(stari.get("napomena") or ""))

                        potvrdi_brisanje_ap = st.checkbox(f"⚠️ Potvrđujem trajno brisanje aparata {stari.get('inventarni_broj')} iz baze")
                        col_ed1, col_ed2, col_ed3 = st.columns(3)
                        sacuvaj_izmenu = col_ed1.form_submit_button("💾 Sačuvaj izmene", type="primary", width="stretch")
                        otkazi_izmenu = col_ed2.form_submit_button("❌ Otkaži", width="stretch")
                        obrisi_aparat = col_ed3.form_submit_button("🗑️ Obriši iz baze", width="stretch")

                        if otkazi_izmenu:
                            st.session_state["prikazi_izmeni_ap"] = False
                            st.rerun()

                        if obrisi_aparat:
                            if not potvrdi_brisanje_ap:
                                st.warning("⚠️ Prvo štikliraj kvačicu iznad za potvrdu brisanja!")
                            else:
                                ok = execute_db("DELETE FROM oprema WHERE id = %s", (int(stari.get("id")),))
                                if ok:
                                    st.session_state["prikazi_izmeni_ap"] = False
                                    st.success(f"Aparat {stari.get('inventarni_broj')} je obrisan iz baze!")
                                    st.rerun()

                        if sacuvaj_izmenu:
                            ok = execute_db(
                                "UPDATE oprema SET inventarni_broj=%s, sektor=%s, vrsta_opreme=%s, proizvodjac=%s, naziv_proizvodjac=%s, seriski_broj=%s, trenutni_radnik=%s, zadnja_lokacija=%s, period_provere=%s, vazi_do=%s, status=%s, napomena=%s WHERE id=%s",
                                (e_inv.strip(), e_sektor, e_vrsta, e_proizv, e_model, e_serijski, e_radnik, e_lokacija, e_period, e_vazi, e_status, e_napomena, int(stari.get("id")))
                            )
                            if ok:
                                st.session_state["prikazi_izmeni_ap"] = False
                                st.success(f"Izmene za aparat {e_inv} su sačuvane!")
                                st.rerun()

    else:
        df_raw = run_query(f"SELECT * FROM {izabrana_tabela}")
        if not df_raw.empty:
            df_prikaz = df_raw.drop(columns=[c for c in ['id', 'link_dokumenta'] if c in df_raw.columns])
            pretraga = st.text_input("🔍 Pretraga tabele:", "").lower()
            if pretraga:
                df_prikaz = df_prikaz[df_prikaz.astype(str).apply(lambda x: x.str.lower().str.contains(pretraga, na=False)).any(axis=1)]
            st.dataframe(apply_styling(df_prikaz), width="stretch", hide_index=True)

    izabrani_broj = st.session_state.get("oprema_izabrani_inv", "").strip()
    if izabrani_broj:
        st.markdown("---")
        res = run_query("SELECT * FROM oprema WHERE inventarni_broj = %s", (izabrani_broj,))
        if not res.empty:
            ins = next(iter(res.to_dict(orient='records')))
            hdr_c1, hdr_c2 = st.columns([6, 1.1])
            hdr_c1.markdown(
                f"<h3 style='margin:0;padding-top:4px;'>📑 Matični karton: {ins.get('naziv_proizvodjac')} - {izabrani_broj}</h3>",
                unsafe_allow_html=True,
            )
            if hdr_c2.button("✖ Zatvori", key="zatvori_karton_btn", width="stretch"):
                st.session_state["oprema_izabrani_inv"] = ""
                st.rerun()

            osnovna_polja = [
                ("Proizvođač", ins.get("proizvodjac")),
                ("Model", ins.get("naziv_proizvodjac")),
                ("Godina pr.", ins.get("godina_proizvodnje")),
                ("U upotrebi od", ins.get("upotreba_od")),
                ("Period provere", f"{ins.get('period_provere', '1')} god."),
            ]
            st.markdown(
                "<div class='karton-red'>"
                + "".join(_kartica_polje(l, v, "info") for l, v in osnovna_polja)
                + "</div>",
                unsafe_allow_html=True,
            )

            tech_cols = [
                ("Opseg merenja", "opseg_merenja"),
                ("Klasa tačnosti", "klasa_tacnosti"),
                ("Preciznost", "preciznost"),
                ("Podeok", "podeok"),
                ("Radna temp.", "radna_temperatura"),
                ("Rel. vlažnost", "rel_vlaznost"),
            ]
            aktivni_tech = [
                (naslov, ins.get(kljuc))
                for naslov, kljuc in tech_cols
                if ins.get(kljuc) and str(ins.get(kljuc)).strip() not in ['None', '', 'nan']
            ]
            if aktivni_tech:
                st.markdown(
                    "<div class='karton-red'>"
                    + "".join(_kartica_polje(l, v, "ok") for l, v in aktivni_tech)
                    + "</div>",
                    unsafe_allow_html=True,
                )

            kljuc_karton = f"prikazi_karton_{izabrani_broj}"
            if kljuc_karton not in st.session_state:
                st.session_state[kljuc_karton] = False

            df_s = run_query("SELECT * FROM istorija_servisa WHERE inventarni_broj = %s ORDER BY datum_servisa DESC", (izabrani_broj,))
            df_e = run_query("SELECT * FROM istorija_etaloniranja WHERE inventarni_broj = %s ORDER BY datum_etaloniranja DESC", (izabrani_broj,))
            df_b = run_query("SELECT * FROM istorija_bazdarenja WHERE inventarni_broj = %s ORDER BY datum_bazdarenja DESC", (izabrani_broj,))
            df_k = run_query("SELECT * FROM kulture_opsezi WHERE naziv_proizvodjac = %s", (ins.get('naziv_proizvodjac'),))

            if is_admin:
                col_d1, col_d2 = st.columns(2)
                with col_d1:
                    putanja = ins.get('putanja_folder')
                    if putanja and str(putanja) != 'None':
                        st.link_button("📂 OTVORI DRIVE FOLDER", putanja, type="primary", width="stretch")
                with col_d2:
                    if st.button("🖨️ PRIPREMI MATIČNI KARTON", width="stretch"):
                        st.session_state[kljuc_karton] = not st.session_state[kljuc_karton]
                        st.rerun()

                if st.session_state[kljuc_karton]:
                    st.markdown(generisi_pregled_kartona_html(ins, df_s, df_e, df_b, df_k), unsafe_allow_html=True)

                    c_dl1, c_dl2 = st.columns(2)
                    try:
                        pdf_bytes = generisi_pdf_karton_v2(ins, df_s, df_e, df_b, df_k)
                        c_dl1.download_button(
                            label="⬇️ Preuzmi PDF karton",
                            data=pdf_bytes,
                            file_name=f"Maticni_karton_{ocisti_naziv(izabrani_broj)}.pdf",
                            mime="application/pdf",
                            key=f"dl_pdf_{izabrani_broj}",
                            width="stretch",
                        )
                    except Exception as e_pdf:
                        c_dl1.warning(f"Greška pri generisanju PDF-a: {e_pdf}")

                    try:
                        xlsx_bytes = generisi_excel_karton(ins, df_s, df_e, df_b, df_k)
                        c_dl2.download_button(
                            label="⬇️ Preuzmi Excel karton (.xlsx)",
                            data=xlsx_bytes,
                            file_name=f"Maticni_karton_{ocisti_naziv(izabrani_broj)}.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            key=f"dl_xlsx_{izabrani_broj}",
                            width="stretch",
                        )
                    except Exception as e_xl:
                        c_dl2.warning(f"Greška pri generisanju Excel kartona: {e_xl}")

            t1, t2, t3, t4, t5 = st.tabs(["🔧 Servis", "🧪 Etaloniranje", "📐 Baždarenje", "🌿 Kulture", "📖 Uputstva"])
            konfig = [
                (t1, "istorija_servisa", "datum_servisa", "Servis", df_s),
                (t2, "istorija_etaloniranja", "datum_etaloniranja", "Etaloniranje", df_e),
                (t3, "istorija_bazdarenja", "datum_bazdarenja", "Baždarenje", df_b),
            ]

            for tab, tab_ime, kol_dat, nasl, df_h in konfig:
                with tab:
                    kljuc_forma = f"prikazi_formu_{tab_ime}_{izabrani_broj}"
                    kljuc_edit = f"prikazi_edit_{tab_ime}_{izabrani_broj}"
                    kljuc_edit_id = f"edit_zapis_id_{tab_ime}_{izabrani_broj}"

                    for klj, podrazumevano in [(kljuc_forma, False), (kljuc_edit, False), (kljuc_edit_id, None)]:
                        if klj not in st.session_state:
                            st.session_state[klj] = podrazumevano

                    if df_h is not None and not df_h.empty:
                        for idx_r, red_z in df_h.iterrows():
                            z_id = red_z.get("id", idx_r)
                            link_dok = nadji_link_dokumenta(red_z, ins)
                            dat_p = pd.to_datetime(red_z.get(kol_dat), errors="coerce")
                            dat_txt = dat_p.strftime("%Y-%m-%d") if pd.notnull(dat_p) else "-"

                            if nasl == "Baždarenje":
                                br_txt = str(red_z.get("broj_uverenja") or "-")
                                vazi_p = pd.to_datetime(red_z.get("vazi_do"), errors="coerce")
                                vazi_txt = vazi_p.strftime("%Y-%m-%d") if pd.notnull(vazi_p) else "-"
                                isteklo = pd.notnull(vazi_p) and vazi_p.date() < datetime.now().date()
                                vazi_prikaz = f"<span style='background:#ff4b4b;color:white;padding:2px 6px;border-radius:4px;'>{vazi_txt}</span>" if isteklo else vazi_txt
                                polja_kolone = [("Datum", dat_txt), ("Broj uverenja", br_txt), ("Važi do", vazi_prikaz)]
                            elif nasl == "Etaloniranje":
                                br_txt = str(red_z.get("broj_sertifikata") or "-")
                                lab_txt = str(red_z.get("laboratorija") or "-")
                                vazi_p = pd.to_datetime(red_z.get("vazi_do"), errors="coerce")
                                vazi_txt = vazi_p.strftime("%Y-%m-%d") if pd.notnull(vazi_p) else "-"
                                polja_kolone = [("Datum", dat_txt), ("Broj sertifikata", br_txt), ("Laboratorija", lab_txt), ("Važi do", vazi_txt)]
                            else:
                                br_txt = str(red_z.get("broj_zapisnika") or "-")
                                serv_txt = str(red_z.get("izvrsio_servis") or "-")
                                opis_txt = str(red_z.get("opis_intervencije") or "-")
                                polja_kolone = [("Datum", dat_txt), ("Broj zapisnika", br_txt), ("Serviser", serv_txt), ("Opis", opis_txt)]

                            with st.container(border=True):
                                sirine = [1.4] * len(polja_kolone) + ([1.9] if is_admin else [1.1])
                                r_cols = st.columns(sirine)
                                for i_p, (naz_k, val_k) in enumerate(polja_kolone):
                                    r_cols[i_p].markdown(f"**{naz_k}:**<br>{val_k}", unsafe_allow_html=True)

                                with r_cols[-1]:
                                    if is_admin:
                                        a_c1, a_c2 = st.columns(2)
                                        with a_c1:
                                            if link_dok:
                                                st.link_button("👁️ Pregled", link_dok, width="stretch")
                                            else:
                                                st.caption("-")
                                        with a_c2:
                                            if st.button("✏️ Izmeni", key=f"row_edit_{tab_ime}_{izabrani_broj}_{z_id}_{idx_r}", width="stretch"):
                                                st.session_state[kljuc_edit_id] = int(z_id) if pd.notnull(z_id) else idx_r
                                                st.session_state[kljuc_edit] = True
                                                st.session_state[kljuc_forma] = False
                                                st.rerun()
                                    else:
                                        if link_dok:
                                            st.link_button("👁️ Pregled", link_dok, width="stretch")
                                        else:
                                            st.caption("-")
                    else:
                        st.info(f"Nema zabeleženih podataka za {nasl.lower()}.")

                    if is_admin:
                        if st.button(f"➕ Ubaci novo {nasl}", key=f"btn_{tab_ime}_{izabrani_broj}", width="stretch"):
                            st.session_state[kljuc_forma] = not st.session_state[kljuc_forma]
                            st.session_state[kljuc_edit] = False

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

                                col_ns1, col_ns2 = st.columns(2)
                                sacuvaj_novi_z = col_ns1.form_submit_button(f"💾 Sačuvaj {nasl}", type="primary", width="stretch")
                                otkazi_novi_z = col_ns2.form_submit_button("❌ Otkaži", width="stretch")

                                if otkazi_novi_z:
                                    st.session_state[kljuc_forma] = False
                                    st.rerun()

                                if sacuvaj_novi_z:
                                    naziv_fajla_db = None
                                    link_dok_db = None
                                    if prilozeni_fajl is not None:
                                        _, ekst = os.path.splitext(prilozeni_fajl.name)
                                        ekst = ekst.lower()
                                        vrsta_cisto = ocisti_naziv(ins.get('vrsta_opreme'))
                                        tip_cisto = ocisti_naziv(nasl)
                                        broj_cisto = re.sub(r"[^A-Za-z0-9-]+", "-", br_dok.strip()).strip("-") or "dok"
                                        naziv_fajla_db = f"{tip_cisto}_{vrsta_cisto}_{broj_cisto}_{d_rada}{ekst}"

                                        link_dok_db, greska_drive = otpremi_dokument_na_drive(prilozeni_fajl, izabrani_broj, naziv_fajla_db)
                                        if greska_drive:
                                            st.warning(f"Dokument nije poslat na Drive ({greska_drive}), ali zapis je upisan u bazu.")
                                        elif link_dok_db and not (ins.get('putanja_folder') or '').strip():
                                            folder_url = link_dok_db.split("/view")[0] if "/view" in link_dok_db else link_dok_db
                                            execute_db("UPDATE oprema SET putanja_folder = %s WHERE inventarni_broj = %s", (folder_url, izabrani_broj))

                                    if nasl == "Baždarenje":
                                        execute_db(
                                            "INSERT INTO istorija_bazdarenja (datum_bazdarenja, broj_uverenja, vazi_do, inventarni_broj, naziv_dokumenta, link_dokumenta) VALUES (%s, %s, %s, %s, %s, %s)",
                                            (d_rada, br_dok, d_vazi, izabrani_broj, naziv_fajla_db, link_dok_db)
                                        )
                                        execute_db(
                                            "UPDATE oprema SET datum_bazdarenja = %s, vazi_do = GREATEST(COALESCE(vazi_do, '1900-01-01'), %s) WHERE inventarni_broj = %s",
                                            (d_rada, d_vazi, izabrani_broj)
                                        )
                                    elif nasl == "Etaloniranje":
                                        execute_db(
                                            "INSERT INTO istorija_etaloniranja (datum_etaloniranja, broj_sertifikata, vazi_do, laboratorija, inventarni_broj, naziv_dokumenta, link_dokumenta) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                                            (d_rada, br_dok, d_vazi, lab, izabrani_broj, naziv_fajla_db, link_dok_db)
                                        )
                                    else:
                                        execute_db(
                                            "INSERT INTO istorija_servisa (datum_servisa, broj_zapisnika, opis_intervencije, izvrsio_servis, inventarni_broj, naziv_dokumenta, link_dokumenta) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                                            (d_rada, br_dok, opis, serviser, izabrani_broj, naziv_fajla_db, link_dok_db)
                                        )
                                        if novi_status != "Ne menjaj":
                                            execute_db("UPDATE oprema SET status = %s WHERE inventarni_broj = %s", (novi_status, izabrani_broj))

                                    st.session_state[kljuc_forma] = False
                                    st.success(f"{nasl} uspešno sačuvano!")
                                    st.rerun()

                        if st.session_state[kljuc_edit] and df_h is not None and not df_h.empty:
                            zapisi_lista = df_h.to_dict(orient="records")
                            ciljani_id = st.session_state.get(kljuc_edit_id)
                            stari_z = next((z for z in zapisi_lista if z.get("id") == ciljani_id), zapisi_lista[0])

                            with st.form(f"form_edit_{tab_ime}_{izabrani_broj}"):
                                st.markdown(f"#### ✏️ Izmena zapisa ID {stari_z.get('id')} ({nasl})")
                                stari_d = pd.to_datetime(stari_z.get(kol_dat), errors="coerce")
                                ed_rada = st.date_input(f"Datum ({nasl}):", value=stari_d.date() if pd.notnull(stari_d) else datetime.now().date())

                                if nasl == "Baždarenje":
                                    ed_br = st.text_input("Broj uverenja / zapisnika:", value=str(stari_z.get("broj_uverenja") or ""))
                                    stari_v = pd.to_datetime(stari_z.get("vazi_do"), errors="coerce")
                                    ed_vazi = st.date_input("Važi do:", value=stari_v.date() if pd.notnull(stari_v) else datetime.now().date())
                                elif nasl == "Etaloniranje":
                                    ed_br = st.text_input("Broj sertifikata:", value=str(stari_z.get("broj_sertifikata") or ""))
                                    ed_lab = st.text_input("Laboratorija:", value=str(stari_z.get("laboratorija") or ""))
                                    stari_v = pd.to_datetime(stari_z.get("vazi_do"), errors="coerce")
                                    ed_vazi = st.date_input("Važi do:", value=stari_v.date() if pd.notnull(stari_v) else datetime.now().date())
                                else:
                                    ed_br = st.text_input("Broj zapisnika / radnog naloga:", value=str(stari_z.get("broj_zapisnika") or ""))
                                    ed_opis = st.text_area("Opis intervencije:", value=str(stari_z.get("opis_intervencije") or ""))
                                    ed_serviser = st.text_input("Izvršio servis:", value=str(stari_z.get("izvrsio_servis") or ""))

                                novi_fajl_edit = st.file_uploader("Zameni dokument (opciono - ostavi prazno ako zadržavaš stari):", type=["pdf", "jpg", "jpeg", "png"])

                                potvrdi_brisanje_z = st.checkbox(f"⚠️ Potvrđujem trajno brisanje zapisa ID {stari_z.get('id')} iz baze")
                                col_ez1, col_ez2, col_ez3 = st.columns(3)
                                sacuvaj_edit_z = col_ez1.form_submit_button("💾 Sačuvaj izmene", type="primary", width="stretch")
                                otkazi_edit_z = col_ez2.form_submit_button("❌ Otkaži", width="stretch")
                                obrisi_edit_z = col_ez3.form_submit_button("🗑️ Obriši iz baze", width="stretch")

                                if otkazi_edit_z:
                                    st.session_state[kljuc_edit] = False
                                    st.rerun()

                                if obrisi_edit_z:
                                    if not potvrdi_brisanje_z:
                                        st.warning("⚠️ Prvo štikliraj kvačicu iznad za potvrdu brisanja!")
                                    else:
                                        ok = execute_db(f"DELETE FROM {tab_ime} WHERE id = %s", (int(stari_z.get("id")),))
                                        if ok:
                                            st.session_state[kljuc_edit] = False
                                            st.success("Zapis je obrisan iz baze!")
                                            st.rerun()

                                if sacuvaj_edit_z:
                                    ime_dok_db = stari_z.get("naziv_dokumenta")
                                    link_dok_db = stari_z.get("link_dokumenta")
                                    if novi_fajl_edit is not None:
                                        _, ekst = os.path.splitext(novi_fajl_edit.name)
                                        ekst = ekst.lower()
                                        vrsta_cisto = ocisti_naziv(ins.get('vrsta_opreme'))
                                        tip_cisto = ocisti_naziv(nasl)
                                        broj_cisto = re.sub(r"[^A-Za-z0-9-]+", "-", ed_br.strip()).strip("-") or "dok"
                                        ime_dok_db = f"{tip_cisto}_{vrsta_cisto}_{broj_cisto}_{ed_rada}{ekst}"
                                        novi_link_dok, _ = otpremi_dokument_na_drive(novi_fajl_edit, izabrani_broj, ime_dok_db)
                                        if novi_link_dok:
                                            link_dok_db = novi_link_dok

                                    zapis_id = int(stari_z.get("id"))
                                    if nasl == "Baždarenje":
                                        execute_db(
                                            "UPDATE istorija_bazdarenja SET datum_bazdarenja=%s, broj_uverenja=%s, vazi_do=%s, naziv_dokumenta=%s, link_dokumenta=%s WHERE id=%s",
                                            (ed_rada, ed_br, ed_vazi, ime_dok_db, link_dok_db, zapis_id)
                                        )
                                    elif nasl == "Etaloniranje":
                                        execute_db(
                                            "UPDATE istorija_etaloniranja SET datum_etaloniranja=%s, broj_sertifikata=%s, vazi_do=%s, laboratorija=%s, naziv_dokumenta=%s, link_dokumenta=%s WHERE id=%s",
                                            (ed_rada, ed_br, ed_vazi, ed_lab, ime_dok_db, link_dok_db, zapis_id)
                                        )
                                    else:
                                        execute_db(
                                            "UPDATE istorija_servisa SET datum_servisa=%s, broj_zapisnika=%s, opis_intervencije=%s, izvrsio_servis=%s, naziv_dokumenta=%s, link_dokumenta=%s WHERE id=%s",
                                            (ed_rada, ed_br, ed_opis, ed_serviser, ime_dok_db, link_dok_db, zapis_id)
                                        )

                                    st.session_state[kljuc_edit] = False
                                    st.success("Zapis uspešno izmenjen!")
                                    st.rerun()

            with t4:
                model_ap = ins.get('naziv_proizvodjac')
                if model_ap:
                    df_k_tab = run_query("SELECT * FROM kulture_opsezi WHERE naziv_proizvodjac = %s", (model_ap,))
                    if not df_k_tab.empty:
                        df_k_prikaz = df_k_tab.drop(columns=[c for c in ['id'] if c in df_k_tab.columns])
                        st.dataframe(df_k_prikaz, width="stretch", hide_index=True)
                    else:
                        st.info(f"Nema kultura za model {model_ap}")

            with t5:
                model_ap = ins.get('naziv_proizvodjac')
                vrsta_ap = ins.get('vrsta_opreme')
                df_up = run_query(
                    "SELECT * FROM uputstva_aparata WHERE naziv_proizvodjac = %s ORDER BY datum_dodavanja DESC, id DESC",
                    (model_ap,)
                )
                if not df_up.empty:
                    for _, u_row in df_up.iterrows():
                        cu1, cu2 = st.columns((4, 1.4))
                        cu1.markdown(f"📄 **{u_row.get('naziv_uputstva')}**")
                        cu2.link_button("👁️ Pregled", str(u_row.get('link_dokumenta')), width="stretch")
                else:
                    st.info(f"Nema unetih uputstava za model {model_ap or '-'}.")

                if is_admin:
                    st.markdown("---")
                    kljuc_up_dodaj = f"prikazi_dodaj_up_{izabrani_broj}"
                    if kljuc_up_dodaj not in st.session_state:
                        st.session_state[kljuc_up_dodaj] = False

                    if st.button("➕ Dodaj novo uputstvo", key=f"btn_add_up_{izabrani_broj}"):
                        st.session_state[kljuc_up_dodaj] = not st.session_state[kljuc_up_dodaj]

                    if st.session_state[kljuc_up_dodaj]:
                        with st.form(f"form_add_up_{izabrani_broj}"):
                            st.markdown(f"#### Novo uputstvo za model: {model_ap}")
                            naziv_up = st.text_input("Naziv uputstva (npr. Korisničko uputstvo / Kalibracija):")
                            fajl_up = st.file_uploader("Izaberi fajl (PDF, Word, Excel):", type=["pdf", "doc", "docx", "xls", "xlsx"])
                            c_u1, c_u2 = st.columns(2)
                            sacuvaj_up = c_u1.form_submit_button("💾 Sačuvaj uputstvo", type="primary", width="stretch")
                            otkazi_up = c_u2.form_submit_button("❌ Otkaži", width="stretch")

                            if otkazi_up:
                                st.session_state[kljuc_up_dodaj] = False
                                st.rerun()

                            if sacuvaj_up:
                                if not naziv_up.strip() or fajl_up is None:
                                    st.error("Unesi naziv i izaberi fajl!")
                                else:
                                    _, ekst = os.path.splitext(fajl_up.name)
                                    novo_ime = f"Uputstvo_{ocisti_naziv(model_ap)}_{ocisti_naziv(naziv_up)}{ekst.lower()}"
                                    link_up, greska_up = otpremi_uputstvo_na_drive(fajl_up, novo_ime)
                                    if greska_up:
                                        st.error(f"Greška pri slanju na Drive: {greska_up}")
                                    else:
                                        execute_db(
                                            "INSERT INTO uputstva_aparata (vrsta_opreme, naziv_proizvodjac, naziv_uputstva, naziv_fajla, link_dokumenta, datum_dodavanja) VALUES (%s, %s, %s, %s, %s, %s)",
                                            (vrsta_ap, model_ap, naziv_up.strip(), novo_ime, link_up, datetime.now().date())
                                        )
                                        st.session_state[kljuc_up_dodaj] = False
                                        st.success("Uputstvo uspešno dodato!")
                                        st.rerun()

                    if not df_up.empty:
                        opcije_brisanje_up = {f"ID {r['id']} | {r['naziv_uputstva']}": int(r['id']) for _, r in df_up.iterrows()}
                        c_del1, c_del2 = st.columns((3, 1.2))
                        izbor_del_up = c_del1.selectbox("Obriši uputstvo:", list(opcije_brisanje_up.keys()), key=f"sel_del_up_{izabrani_broj}", label_visibility="collapsed")
                        if c_del2.button("🗑️ Obriši uputstvo", key=f"btn_del_up_{izabrani_broj}", width="stretch"):
                            execute_db("DELETE FROM uputstva_aparata WHERE id = %s", (opcije_brisanje_up[izbor_del_up],))
                            st.success("Uputstvo je obrisano!")
                            st.rerun()

except Exception as e:
    st.error(f"Greška: {e}")
