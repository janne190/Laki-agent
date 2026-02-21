"""
harvester_v3.py — Laajennettu harvester-pipeline v3.0
=====================================================
Sisältää:
- process_document_v3: Laajennettu chunking + metadata (oikeuslahde_tyyppi, lahdeviite, extra_meta)
- migrate_add_oikeuslahde_tyyppi: Migraatio v2-dokumenteille
- ingest_ivs_data: IVS-standardien tiivistelmien käsittely
- Integraatio kila_harvester ja kvl_harvester -moduuleihin
"""

import json
import time
from typing import List, Dict, Iterable

from harvester_v2 import chunk_text, generate_id


# ---------------------------------------------------------------------------
# process_document_v3
# ---------------------------------------------------------------------------

def process_document_v3(
    content: str,
    source: str,
    document_type: str,
    oikeuslahde_tyyppi: str,
    hierarkia_taso: int,
    vuosi: int,
    aihe: str,
    pykala: str,
    lahdeviite: str = "",
    extra_meta: Dict | None = None,
) -> List[Dict]:
    """
    v3-versio process_document-funktiosta.
    Lisää oikeuslahde_tyyppi -kentän ja tukee extra_meta-sanakirjaa.

    Chunking-parametrit riippuvat hierarkia_tasosta:
    - Laki (1-2): max_chars=1500, overlap=300 (lyhyemmät, tarkemmat chunkit)
    - Ohje/standardi (3-5): max_chars=3500, overlap=500 (laajempi konteksti)

    Args:
        content: Dokumentin tekstisisältö.
        source: Lähde (esim. "Finlex", "KHO", "Kila", "KVL", "IVS").
        document_type: Tarkempi tyyppi (esim. "Laki", "Ennakkopäätös", "Yleisohje").
        oikeuslahde_tyyppi: Yksi arvoista: Saados | Oikeuskaytanto | Esityo | Ohjeistus | Standardi.
        hierarkia_taso: 1-5, missä 1 = sitova laki, 5 = standardi.
        vuosi: Dokumentin vuosi.
        aihe: Dokumentin aihe/otsikko.
        pykala: Pykälänumero tai muu tunniste.
        lahdeviite: Lähdeviiteteksti.
        extra_meta: Lisämetadata-kentät (str/int/float/bool -arvot).

    Returns:
        Lista chunkkeja: [{"id": str, "text": str, "metadata": dict}]
    """
    # Eriyttävä chunking: lakiteksteille pienempi, ohjeille suurempi
    if hierarkia_taso <= 2:
        chunks = chunk_text(content, max_chars=1500, overlap=300)
    else:
        chunks = chunk_text(content, max_chars=3500, overlap=500)
    results: List[Dict] = []

    for i, ch in enumerate(chunks):
        doc_id = generate_id(source, vuosi, pykala or f"chunk{i}", ch)
        meta = {
            "source": source,
            "document_type": document_type,
            "oikeuslahde_tyyppi": oikeuslahde_tyyppi,
            "hierarkia_taso": hierarkia_taso,
            "vuosi": vuosi,
            "aihe": aihe,
            "pykala": pykala,
            "lahdeviite": lahdeviite,
        }
        # Lisää ylimääräiset metadata-kentät
        if extra_meta:
            for k, v in extra_meta.items():
                if isinstance(v, (str, int, float, bool)):
                    meta[k] = v

        results.append({"id": doc_id, "text": ch, "metadata": meta})

    return results


# ---------------------------------------------------------------------------
# IVS-standardien käsittely
# ---------------------------------------------------------------------------

def ingest_ivs_data(path: str = "ivs_periaatteet.json") -> List[Dict]:
    """Lukee IVS-periaatteet staattisesta JSON:ista ja tuottaa chunkit.

    Nämä dokumentit saavat:
    - hierarkia_taso=5 (ohjeelliset, eivät sitovia Suomessa)
    - oikeuslahde_tyyppi="Standardi"
    """
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    all_chunks: List[Dict] = []
    for item in data:
        chunks = process_document_v3(
            content=item["teksti"],
            source="IVS",
            document_type="Standardi",
            oikeuslahde_tyyppi="Standardi",
            hierarkia_taso=5,
            vuosi=2022,
            aihe=item["standardi"],
            pykala="",
            lahdeviite=item["lahdeviite"],
            extra_meta={"relevanssi_verotus": item.get("relevanssi_verotus", "")},
        )
        all_chunks.extend(chunks)
    return all_chunks


# ---------------------------------------------------------------------------
# DAC6-ohjeen haku vero.fi:stä
# ---------------------------------------------------------------------------

def ingest_dac6_ohje() -> List[Dict]:
    """Hakee Verohallinnon DAC6-syventävän ohjeen vero.fi:stä ja tuottaa chunkit.

    DAC6 = Ilmoitusvelvollisuus kansainvälisistä veronkiertojärjestelyistä.
    """
    import requests
    from bs4 import BeautifulSoup

    # Verohallinnon DAC6-ohje
    url = "https://www.vero.fi/syventavat-vero-ohjeet/ohje-hakusivu/84830/raportoitavat-rajat-ylittavat-jarjestelyt2/"
    headers = {"User-Agent": "LakiAgentti/3.0"}

    try:
        r = requests.get(url, headers=headers, timeout=30)
        r.raise_for_status()
    except Exception as e:
        print(f"DAC6: virhe ladattaessa ohjetta: {e}")
        # Fallback: kokeillaan hakua
        try:
            search_url = "https://www.vero.fi/syventavat-vero-ohjeet/ohje-hakusivu/?query=DAC6"
            r = requests.get(search_url, headers=headers, timeout=30)
            r.raise_for_status()
        except Exception as e2:
            print(f"DAC6: hakukin epäonnistui: {e2}")
            return []

    soup = BeautifulSoup(r.text, "html.parser")
    # Poistetaan navigaatio ym.
    for tag in soup.find_all(["nav", "header", "footer", "script", "style"]):
        tag.decompose()
    text = soup.get_text(separator="\n", strip=True)

    if len(text) < 200:
        print("DAC6: sivulta saatu teksti on liian lyhyt, ohitetaan.")
        return []

    chunks = process_document_v3(
        content=text,
        source="Vero.fi",
        document_type="Ohje",
        oikeuslahde_tyyppi="Ohjeistus",
        hierarkia_taso=4,
        vuosi=2024,
        aihe="DAC6 — Raportoitavat rajat ylittävät järjestelyt",
        pykala="",
        lahdeviite="Verohallinnon ohje: Raportoitavat rajat ylittävät järjestelyt (DAC6)",
    )
    print(f"DAC6: {len(chunks)} chunkkia tuotettu.")
    return chunks


# ---------------------------------------------------------------------------
# Kansainväliset verosopimus-ohjeet (Vero.fi)
# ---------------------------------------------------------------------------

def ingest_verosopimukset() -> List[Dict]:
    """Hakee Verohallinnon kriittiset kansainväliset verosopimus-ohjeet vero.fi:stä.

    Korjaa Dubai-virheen (sopimuslista) ja Espanja-virheen (3v poikkeus).

    Sisältää ohjeet:
    1. Voimassa olevat verosopimukset (Master-lista maista, mm. UAE)
    2. Luovutusvoittojen verotus kv-tilanteissa (Espanjan 3v sääntö)
    3. Yleinen ja rajoitettu verovelvollisuus (asuinvaltion määräytyminen)
    """
    import requests
    from bs4 import BeautifulSoup

    base_url = "https://www.vero.fi/syventavat-vero-ohjeet/ohje-hakusivu"
    urls = [
        ("Voimassa olevat verosopimukset",
         f"{base_url}/49062/"),
        ("Luovutusvoittojen verotus kansainvälisissä tilanteissa",
         f"{base_url}/341268/"),
        ("Yleinen ja rajoitettu verovelvollisuus — luonnolliset henkilöt",
         f"{base_url}/48999/"),
    ]
    headers = {"User-Agent": "LakiAgentti/3.0"}
    all_chunks: List[Dict] = []

    print(f"\n[Verosopimukset] Aloitetaan {len(urls)} kriittisen ohjeen haku...")

    for title, url in urls:
        print(f"  Haetaan '{title}'...")
        try:
            r = requests.get(url, headers=headers, timeout=30)
            r.raise_for_status()
        except Exception as e:
            print(f"  FAILED: '{title}': {e}")
            continue

        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup.find_all(["nav", "header", "footer", "script", "style"]):
            tag.decompose()
        text = soup.get_text(separator="\n", strip=True)

        if len(text) < 200:
            print(f"  '{title}' — teksti liian lyhyt, ohitetaan.")
            continue

        # hierarkia_taso=3 nostaa nämä perusohjeiden (4) yläpuolelle
        chunks = process_document_v3(
            content=text,
            source="Vero.fi",
            document_type="Kansainvälinen sopimusohje",
            oikeuslahde_tyyppi="Ohjeistus",
            hierarkia_taso=3,
            vuosi=2025,
            aihe=title,
            pykala="",
            lahdeviite=f"Vero.fi: {title}",
        )
        all_chunks.extend(chunks)
        print(f"  -> '{title}' — {len(chunks)} chunkkia.")

    print(f"[Verosopimukset] Valmis. {len(all_chunks)} chunkkia yhteensä.")
    return all_chunks


# ---------------------------------------------------------------------------
# Migraatio: oikeuslahde_tyyppi v2-dokumenteille
# ---------------------------------------------------------------------------

SOURCE_TO_TYYPPI = {
    "Finlex": "Saados",
    "KHO": "Oikeuskaytanto",
    "HE": "Esityo",
    "Vero.fi": "Ohjeistus",
}


def migrate_add_oikeuslahde_tyyppi(chroma_path: str = "./vektorikanta_db") -> int:
    """
    Lisää 'oikeuslahde_tyyppi' -kentän olemassa oleviin v2-dokumentteihin.
    Ajetaan kerran migraation yhteydessä.

    Returns:
        Päivitettyjen dokumenttien lukumäärä.
    """
    import chromadb
    from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

    client = chromadb.PersistentClient(path=chroma_path)
    ef = SentenceTransformerEmbeddingFunction(
        model_name="paraphrase-multilingual-MiniLM-L12-v2"
    )
    coll = client.get_collection(
        name="suomen_verolait_monikielinen", embedding_function=ef
    )

    total = coll.count()
    if total == 0:
        print("Migraatio: kanta on tyhjä, ei tehtävää.")
        return 0

    all_data = coll.get(limit=total, include=["metadatas"])

    updates_ids: List[str] = []
    updates_metas: List[Dict] = []

    for doc_id, meta in zip(all_data["ids"], all_data["metadatas"]):
        if "oikeuslahde_tyyppi" not in meta:
            source = meta.get("source", meta.get("laki", ""))
            tyyppi = SOURCE_TO_TYYPPI.get(source, "Ohjeistus")
            # v1-dokumentit (doc_1, doc_2...) ovat lakeja
            if doc_id.startswith("doc_"):
                tyyppi = "Saados"
            meta["oikeuslahde_tyyppi"] = tyyppi
            updates_ids.append(doc_id)
            updates_metas.append(meta)

    # Päivitetään erissä
    BATCH = 100
    for i in range(0, len(updates_ids), BATCH):
        coll.update(
            ids=updates_ids[i : i + BATCH],
            metadatas=updates_metas[i : i + BATCH],
        )

    print(f"Migraatio valmis: päivitetty {len(updates_ids)}/{total} dokumenttia.")
    return len(updates_ids)


# ---------------------------------------------------------------------------
# Apufunktio: v2-data oikeuslähdetyypillä
# ---------------------------------------------------------------------------

def discover_existing_data_v3() -> List[Dict]:
    """Lukee v2:n discover_existing_data ja lisää oikeuslahde_tyyppi -kentän."""
    from harvester_v2 import discover_existing_data

    items: List[Dict] = []
    for item in discover_existing_data():
        meta = item.get("metadata", {})
        if "oikeuslahde_tyyppi" not in meta:
            source = meta.get("source", "")
            meta["oikeuslahde_tyyppi"] = SOURCE_TO_TYYPPI.get(source, "Ohjeistus")
        items.append(item)
    return items


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 60)
    print("Harvester v3 — Testaus")
    print("=" * 60)

    # 1) Testaa process_document_v3
    test_chunks = process_document_v3(
        content="Tämä on testiteksti. " * 50,
        source="Testi",
        document_type="Testi",
        oikeuslahde_tyyppi="Saados",
        hierarkia_taso=1,
        vuosi=2025,
        aihe="Testilaki",
        pykala="1 §",
        lahdeviite="Testilaki 1/2025",
        extra_meta={"testikentta": "arvo"},
    )
    print(f"\n1) process_document_v3: {len(test_chunks)} chunkkia")
    if test_chunks:
        print(f"   Ensimmäisen chunkin metadata: {test_chunks[0]['metadata']}")

    # 2) Testaa IVS-datan lukua
    import os
    if os.path.exists("ivs_periaatteet.json"):
        ivs_chunks = ingest_ivs_data()
        print(f"\n2) IVS-data: {len(ivs_chunks)} chunkkia")
    else:
        print("\n2) IVS-data: ivs_periaatteet.json ei löydy (luo se ensin)")

    # 3) Testaa migraatio (kuiva-ajo)
    print("\n3) Migraatio-tarkistus...")
    try:
        updated = migrate_add_oikeuslahde_tyyppi()
        print(f"   Päivitetty: {updated} dokumenttia")
    except Exception as e:
        print(f"   Migraatiovirhe: {e}")

    print("\nValmis!")
