"""
kvl_harvester.py — Keskusverolautakunnan ratkaisujen hakija
===========================================================
KVL-ratkaisut eivät ole enää suoraan saatavilla Finlexissä.
Tämä harvester:
1. Poimii KHO-päätöksistä KVL-viittaukset (kho_paatokset.json)
2. Hakee KHO:n oikeuskäytännöstä KVL-valituspäätökset (Finlex scraping)
3. Tuottaa harvester_v3-yhteensopivat chunkit
"""

import requests
from bs4 import BeautifulSoup
import re
import time
import json
from typing import List, Dict
from pathlib import Path

FINLEX_BASE = "https://www.finlex.fi"
HEADERS = {"User-Agent": "Mozilla/5.0 (LakiAgentti/3.0)"}


def hae_kvl_viittaukset_kho() -> List[Dict]:
    """
    Poimii KHO-päätöksistä ne jotka viittaavat KVL-ratkaisuihin.
    Lähde: kho_paatokset.json (olemassa oleva data).
    """
    kho_file = Path("kho_paatokset.json")
    if not kho_file.exists():
        print("  KVL: kho_paatokset.json ei löydy")
        return []

    with open(kho_file, "r", encoding="utf-8") as f:
        kho_data = json.load(f)

    kvl_hits = []
    for item in kho_data:
        text = json.dumps(item, ensure_ascii=False).lower()
        if "kvl" in text or "keskusvero" in text or "ennakkoratkaisu" in text:
            viite = item.get("otsikko", item.get("viite", item.get("id", "")))
            teksti = item.get("teksti", item.get("sisalto", ""))
            vuosi_match = re.search(r"(20\d{2})", str(viite))
            vuosi = int(vuosi_match.group(1)) if vuosi_match else 0

            if teksti and len(teksti) >= 100:
                kvl_hits.append({
                    "viite": f"KHO/KVL: {viite}",
                    "teksti": teksti,
                    "vuosi": vuosi,
                    "url": item.get("url", ""),
                    "tyyppi": "KVL-ennakkoratkaisu (KHO-valitus)",
                })
    return kvl_hits


def hae_kho_kvl_finlex() -> List[Dict]:
    """
    Hakee Finlexin KHO-hakusivulta päätöksiä joissa mainitaan KVL.
    """
    results = []

    search_url = f"{FINLEX_BASE}/fi/oikeuskaytanto/korkein-hallinto-oikeus"
    params = {
        "search[type]": "pika",
        "search[all]": "keskusverolautakunta ennakkoratkaisu",
        "search[kieli]": "fi",
    }

    try:
        r = requests.get(search_url, params=params, headers=HEADERS, timeout=30)
        if r.status_code != 200:
            print(f"  KVL/KHO Finlex-haku: HTTP {r.status_code}")
            return []
    except requests.RequestException as e:
        print(f"  KVL/KHO Finlex-haku: virhe: {e}")
        return []

    soup = BeautifulSoup(r.text, "html.parser")

    for link in soup.find_all("a", href=True):
        href = link["href"]
        text = link.get_text(strip=True)
        if "/oikeuskaytanto/korkein-hallinto-oikeus/" in href and re.search(r"KHO\s", text):
            full_url = href if href.startswith("http") else f"{FINLEX_BASE}{href}"
            vuosi_match = re.search(r"(20\d{2})", text)
            vuosi = int(vuosi_match.group(1)) if vuosi_match else 0
            results.append({
                "viite": text,
                "url": full_url,
                "vuosi": vuosi,
            })

    return results


def lataa_kho_paatos(info: Dict) -> Dict | None:
    """Lataa yksittäisen KHO-päätöksen Finlexistä."""
    try:
        r = requests.get(info["url"], headers=HEADERS, timeout=30)
        if r.status_code != 200:
            return None
    except requests.RequestException:
        return None

    soup = BeautifulSoup(r.text, "html.parser")
    content_div = soup.find("div", class_=re.compile(r"content|body|article"))
    if not content_div:
        content_div = soup.find("main") or soup

    for tag in content_div.find_all(["nav", "header", "footer", "script", "style"]):
        tag.decompose()

    teksti = content_div.get_text(separator="\n", strip=True)

    if len(teksti) < 100:
        return None

    if "kvl" not in teksti.lower() and "keskusvero" not in teksti.lower():
        return None

    return {
        "viite": info["viite"],
        "teksti": teksti,
        "vuosi": info["vuosi"],
        "url": info["url"],
        "tyyppi": "KVL-ennakkoratkaisu (KHO-valitus)",
    }


def harvest() -> List[Dict]:
    """Pääfunktio: hakee KVL-aineistot ja tuottaa chunkit."""
    from harvester_v3 import process_document_v3

    all_chunks: List[Dict] = []
    seen_viitteet = set()

    # 1) KHO-päätöksistä KVL-viittaukset (kho_paatokset.json)
    print("KVL Harvester: poimitaan KVL-viittaukset KHO-päätöksistä...")
    kho_kvl = hae_kvl_viittaukset_kho()
    print(f"  Löydettiin {len(kho_kvl)} KHO-päätöstä KVL-viittauksilla")

    for doc in kho_kvl:
        if doc["viite"] in seen_viitteet:
            continue
        seen_viitteet.add(doc["viite"])
        chunks = process_document_v3(
            content=doc["teksti"],
            source="KVL",
            document_type="Ennakkoratkaisu",
            oikeuslahde_tyyppi="Oikeuskaytanto",
            hierarkia_taso=2,
            vuosi=doc["vuosi"],
            aihe=doc["viite"],
            pykala="",
            lahdeviite=doc["viite"],
            extra_meta={
                "url": doc.get("url", ""),
                "alkuperainen_lahde": "KHO/KVL",
            },
        )
        all_chunks.extend(chunks)

    # 2) Finlex-haku: KHO + KVL
    print("KVL Harvester: haetaan Finlexistä KHO/KVL-päätöksiä...")
    finlex_hits = hae_kho_kvl_finlex()
    print(f"  Finlex-hakutuloksia: {len(finlex_hits)} kpl")

    for info in finlex_hits:
        if info["viite"] in seen_viitteet:
            continue
        seen_viitteet.add(info["viite"])
        doc = lataa_kho_paatos(info)
        if doc:
            chunks = process_document_v3(
                content=doc["teksti"],
                source="KVL",
                document_type="Ennakkoratkaisu",
                oikeuslahde_tyyppi="Oikeuskaytanto",
                hierarkia_taso=2,
                vuosi=doc["vuosi"],
                aihe=doc["viite"],
                pykala="",
                lahdeviite=doc["viite"],
                extra_meta={
                    "url": doc.get("url", ""),
                    "alkuperainen_lahde": "Finlex/KHO",
                },
            )
            all_chunks.extend(chunks)
        time.sleep(0.5)

    print(f"KVL Harvester: yhteensä {len(all_chunks)} chunkkia.")
    return all_chunks


if __name__ == "__main__":
    print("=" * 60)
    print("KVL Harvester — Testaus")
    print("=" * 60)

    print("\n1) KHO/KVL-viittaukset kho_paatokset.json:sta...")
    kho_kvl = hae_kvl_viittaukset_kho()
    print(f"  Löydettiin: {len(kho_kvl)} kpl")
    for d in kho_kvl[:3]:
        print(f"    - {d['viite']}")

    print("\n2) Finlex KHO/KVL-haku...")
    finlex = hae_kho_kvl_finlex()
    print(f"  Löydettiin: {len(finlex)} kpl")
    for d in finlex[:3]:
        print(f"    - {d['viite']}")

    print("\nValmis!")
