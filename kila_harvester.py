"""
kila_harvester.py — Kirjanpitolautakunnan aineiston hakija
==========================================================
Hakee Kila:n yleisohjeet ja lausunnot kirjanpitolautakunta.fi-sivustolta.
Tuottaa harvester_v3-yhteensopivat chunkit metadatoineen.
"""

import requests
from bs4 import BeautifulSoup
import re
from typing import List, Dict, Generator

KILA_BASE = "https://kirjanpitolautakunta.fi"
HEADERS = {"User-Agent": "LakiAgentti/3.0"}

# Priorisoitavat yleisohjeet (otsikko-hakusanat)
PRIORITEETIT = [
    "poisto",
    "arvostus",
    "jaksotus",
    "tuloslaskelma",
    "tase",
    "asunto-osakeyhtiö",
    "varaus",
    "sidonnaisuus",
]


def hae_yleisohjeet() -> List[Dict]:
    """
    Hakee Kila:n yleisohjesivulta kaikki yleisohjeet (otsikko + linkki).

    Returns:
        List[Dict]: [{"otsikko": str, "url": str, "tyyppi": "Yleisohje"}]
    """
    url = f"{KILA_BASE}/yleisohjeet"
    try:
        r = requests.get(url, headers=HEADERS, timeout=30)
        r.raise_for_status()
    except requests.RequestException as e:
        print(f"  Kila yleisohjeet: virhe: {e}")
        return []

    soup = BeautifulSoup(r.text, "html.parser")

    ohjeet = []
    for link in soup.find_all("a", href=True):
        otsikko = link.get_text(strip=True)
        href = link["href"]
        # Suodatetaan vain relevantit linkit (sisältävät prioriteettisanan)
        if any(p in otsikko.lower() for p in PRIORITEETIT):
            full_url = href if href.startswith("http") else f"{KILA_BASE}{href}"
            ohjeet.append(
                {
                    "otsikko": otsikko,
                    "url": full_url,
                    "tyyppi": "Yleisohje",
                }
            )
    return ohjeet


def hae_lausunnot(vuodesta: int = 2020) -> List[Dict]:
    """
    Hakee Kila:n lausunnot vuodesta `vuodesta` alkaen.

    Args:
        vuodesta: Varhaisin vuosi jolta lausuntoja haetaan.

    Returns:
        List[Dict]: [{"otsikko": str, "url": str, "tyyppi": "Lausunto", "vuosi": int}]
    """
    lausunnot = []
    url = f"{KILA_BASE}/lausunnot-ja-poikkeusluvat"
    try:
        r = requests.get(url, headers=HEADERS, timeout=30)
        r.raise_for_status()
    except requests.RequestException as e:
        print(f"  Kila lausunnot: virhe: {e}")
        return []

    soup = BeautifulSoup(r.text, "html.parser")

    for link in soup.find_all("a", href=True):
        otsikko = link.get_text(strip=True)
        href = link["href"]
        # Ohita navigaatio-/sosiaalisen median linkit
        if len(otsikko) < 10 or "sähköposti" in otsikko.lower() or "jaa" in otsikko.lower():
            continue
        # Yritetään poimia vuosi otsikosta tai URL:ista
        year_match = re.search(r"(20\d{2})", otsikko) or re.search(r"(20\d{2})", href)
        vuosi = int(year_match.group(1)) if year_match else 0
        if vuosi >= vuodesta and vuosi <= 2030:
            full_url = href if href.startswith("http") else f"{KILA_BASE}{href}"
            lausunnot.append(
                {
                    "otsikko": otsikko,
                    "url": full_url,
                    "tyyppi": "Lausunto",
                    "vuosi": vuosi,
                }
            )
    return lausunnot


def lataa_ja_chunkaa(doc_info: Dict) -> List[Dict]:
    """
    Lataa yksittäisen Kila-dokumentin (HTML/PDF),
    parsii tekstisisällön ja tuottaa chunkit.
    
    Kila-sivuilla varsinainen sisältö on usein PDF-liitteissä.
    Tämä funktio:
    1. Lataa HTML-sivun
    2. Etsii PDF-linkit sivulta
    3. Lataa ja parsii PDF:t (pdfplumber)
    4. Fallback: käyttää HTML-tekstiä jos PDF:iä ei löydy

    Args:
        doc_info: {"otsikko": str, "url": str, "tyyppi": str}

    Returns:
        List[Dict]: harvester_v3-yhteensopivat chunkit.
    """
    from harvester_v3 import process_document_v3

    url = doc_info["url"]
    try:
        r = requests.get(url, headers=HEADERS, timeout=30)
        r.raise_for_status()
    except requests.RequestException as e:
        print(f"  Kila: virhe ladattaessa {url}: {e}")
        return []

    content_type = r.headers.get("Content-Type", "")
    all_chunks: List[Dict] = []

    if "pdf" in content_type.lower() or url.endswith(".pdf"):
        # Suora PDF-linkki
        text = _parse_pdf(r.content)
        if text and len(text) >= 100:
            all_chunks.extend(_make_chunks(text, doc_info))
        return all_chunks

    # HTML-sivu: etsi PDF-linkit
    soup = BeautifulSoup(r.text, "html.parser")
    pdf_links = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if ".pdf" in href.lower():
            full_url = href if href.startswith("http") else f"{KILA_BASE}{href}"
            pdf_links.append(full_url)

    # Lataa kaikki PDF:t
    if pdf_links:
        print(f"  Kila: {doc_info['otsikko'][:50]} — {len(pdf_links)} PDF-liitettä")
        for pdf_url in pdf_links:
            try:
                pr = requests.get(pdf_url, headers=HEADERS, timeout=60)
                pr.raise_for_status()
                text = _parse_pdf(pr.content)
                if text and len(text) >= 100:
                    all_chunks.extend(_make_chunks(text, doc_info))
                    print(f"    PDF: {len(text)} merkkiä -> {len(all_chunks)} chunkkia")
            except Exception as e:
                print(f"    PDF-virhe ({pdf_url[:60]}): {e}")

    # Fallback: HTML-teksti jos ei PDF:iä tai PDF oli tyhjä
    if not all_chunks:
        for tag in soup.find_all(["nav", "header", "footer", "script", "style"]):
            tag.decompose()
        text = soup.get_text(separator="\n", strip=True)
        if text and len(text) >= 100:
            all_chunks.extend(_make_chunks(text, doc_info))

    return all_chunks


def _make_chunks(text: str, doc_info: Dict) -> List[Dict]:
    """Tuottaa chunkit process_document_v3:lla."""
    from harvester_v3 import process_document_v3
    return process_document_v3(
        content=text,
        source="Kila",
        document_type=doc_info["tyyppi"],
        oikeuslahde_tyyppi="Ohjeistus",
        hierarkia_taso=4,
        vuosi=doc_info.get("vuosi", 0),
        aihe=doc_info["otsikko"],
        pykala="",
        lahdeviite=f"Kila {doc_info['tyyppi']}: {doc_info['otsikko']}",
    )


def _parse_pdf(content: bytes) -> str:
    """Parsii PDF-sisällön tekstiksi. Vaatii pdfplumber-kirjaston."""
    try:
        import pdfplumber
        import io

        text_parts = []
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text_parts.append(page_text)
        return "\n\n".join(text_parts)
    except ImportError:
        print("  VAROITUS: pdfplumber ei asennettu. Asenna: pip install pdfplumber")
        return ""


def harvest() -> List[Dict]:
    """Pääfunktio: hakee kaikki Kila-aineistot ja tuottaa chunkit."""
    all_chunks: List[Dict] = []

    print("Kila Harvester: haetaan yleisohjeet...")
    for ohje in hae_yleisohjeet():
        chunks = lataa_ja_chunkaa(ohje)
        all_chunks.extend(chunks)

    print("Kila Harvester: haetaan lausunnot (2020–)...")
    for lausunto in hae_lausunnot(vuodesta=2020):
        chunks = lataa_ja_chunkaa(lausunto)
        all_chunks.extend(chunks)

    print(f"Kila Harvester: yhteensä {len(all_chunks)} chunkkia.")
    return all_chunks


if __name__ == "__main__":
    print("=" * 60)
    print("Kila Harvester — Testaus")
    print("=" * 60)
    
    print("\nTestataan yhteys kirjanpitolautakunta.fi...")
    try:
        ohjeet = hae_yleisohjeet()
        print(f"  Yleisohjeet löydetty: {len(ohjeet)} kpl")
        for o in ohjeet[:3]:
            print(f"    - {o['otsikko']}")
    except Exception as e:
        print(f"  Virhe yhteydenottossa: {e}")

    try:
        lausunnot = hae_lausunnot(vuodesta=2020)
        print(f"  Lausunnot löydetty: {len(lausunnot)} kpl")
        for l in lausunnot[:3]:
            print(f"    - {l['otsikko']} ({l['vuosi']})")
    except Exception as e:
        print(f"  Virhe lausunnoissa: {e}")

    print("\nValmis!")
