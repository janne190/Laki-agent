"""
migrate_metadata.py — Metadatan migraatio v1/v2 → v3 skeemaan
==============================================================
Korjaa "kahdet aivot" -ongelman yhtenäistämällä kaikki dokumentit
samaan metadata-skeemaan.

Muutokset:
- v1-dokumentit (laki-kenttä, ei source): lisätään source, document_type,
  oikeuslahde_tyyppi, hierarkia_taso, vuosi, aihe
- v2-dokumentit (source, ei oikeuslahde_tyyppi): lisätään oikeuslahde_tyyppi
- Kaikille: varmistetaan yhdenmukaiset kentät
"""

import re
import time
import chromadb
from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
from typing import Dict, List, Tuple

CHROMA_PATH = "./vektorikanta_db"
COLLECTION_NAME = "suomen_verolait_monikielinen"
EMBEDDING_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"
BATCH_SIZE = 100

# v1 laki-arvon tunnistus → v3-skeema
# Nämä ovat lakinimiä, jotka tulevat vektorikanta.py:stä
LAKI_NAMES = {
    "Tuloverolaki", "Elinkeinoverolaki", "Arvonlisäverolaki",
    "Verotusmenettelylaki", "Perintö- ja lahjaverolaki", "Perintöverolaki",
    "Lähdeverolaki", "Konserniavustuslaki", "Kiinteistöverolaki",
    "Arvopaperimarkkinalaki", "Kirjanpitolaki", "Kirjanpitoasetus",
    "Varojen arvostamislaki", "Laki varojen arvostamisesta verotuksessa",
}

# v2 source → oikeuslahde_tyyppi
SOURCE_TO_TYYPPI = {
    "Finlex": "Saados",
    "KHO": "Oikeuskaytanto",
    "KVL": "Oikeuskaytanto",
    "HE": "Esityo",
    "Vero.fi": "Ohjeistus",
    "Kila": "Ohjeistus",
    "IVS": "Standardi",
}


def _parse_vuosi_from_lahdeviite(lahdeviite: str) -> int:
    """Yrittää poimia vuoden lähdeviitteestä.

    Esimerkkejä:
    - "Tuloverolaki (1535/1992), 1 §" → 1992 (laki-numero/vuosi)
    - "KHO:2024:45" → 2024
    - "HE 123/2024" → 2024
    """
    # Laki-muoto: "(numero/vuosi)" → vuosi on jälkimmäinen
    m = re.search(r"\(\d+/(\d{4})\)", lahdeviite)
    if m:
        return int(m.group(1))
    # HE-muoto: "HE 123/2024"
    m = re.search(r"HE\s+\d+/(\d{4})", lahdeviite)
    if m:
        return int(m.group(1))
    # KHO-muoto: "KHO:2024:45"
    m = re.search(r"KHO:(\d{4})", lahdeviite)
    if m:
        return int(m.group(1))
    # Yleinen: ensimmäinen nelinumeroinen luku joka näyttää vuodelta
    m = re.search(r"((?:19|20)\d{2})", lahdeviite)
    if m:
        return int(m.group(1))
    return 0


def _classify_v1_laki(laki_value: str) -> Dict:
    """Luokittelee v1:n laki-kentän arvon v3-metadataksi."""
    if laki_value == "Hallituksen esitys":
        return {
            "source": "HE",
            "document_type": "Esitys",
            "oikeuslahde_tyyppi": "Esityo",
            "hierarkia_taso": 3,
        }
    elif laki_value == "KHO-ennakkopäätös":
        return {
            "source": "KHO",
            "document_type": "Paatos",
            "oikeuslahde_tyyppi": "Oikeuskaytanto",
            "hierarkia_taso": 2,
        }
    elif laki_value in ("Verohallinnon ohje", "Verohallinto"):
        return {
            "source": "Vero.fi",
            "document_type": "Ohje",
            "oikeuslahde_tyyppi": "Ohjeistus",
            "hierarkia_taso": 4,
        }
    else:
        # Lakinimet -> Finlex-laki
        return {
            "source": "Finlex",
            "document_type": "Laki",
            "oikeuslahde_tyyppi": "Saados",
            "hierarkia_taso": 1,
        }


def migrate(chroma_path: str = CHROMA_PATH, dry_run: bool = False) -> Dict:
    """
    Suorittaa metadatan migraation v1/v2 → v3 skeemaan.

    Args:
        chroma_path: ChromaDB-kannan polku.
        dry_run: Jos True, ei päivitä kantaa, vain raportoi.

    Returns:
        Dict: {"v1_migrated": int, "v2_patched": int, "already_ok": int, "total": int}
    """
    client = chromadb.PersistentClient(path=chroma_path)
    ef = SentenceTransformerEmbeddingFunction(model_name=EMBEDDING_MODEL)
    coll = client.get_collection(name=COLLECTION_NAME, embedding_function=ef)

    total = coll.count()
    print(f"Migraatio: {total} dokumenttia kannassa")

    if total == 0:
        print("Kanta on tyhjä.")
        return {"v1_migrated": 0, "v2_patched": 0, "already_ok": 0, "total": 0}

    # Hae kaikki dokumentit metadatoineen
    all_data = coll.get(limit=total, include=["metadatas"])

    v1_ids: List[str] = []
    v1_metas: List[Dict] = []
    v2_ids: List[str] = []
    v2_metas: List[Dict] = []
    already_ok = 0

    for doc_id, meta in zip(all_data["ids"], all_data["metadatas"]):
        has_source = "source" in meta
        has_laki = "laki" in meta
        has_tyyppi = "oikeuslahde_tyyppi" in meta

        if has_source and has_tyyppi:
            # Korjausmigraatio: tarkista v1-dokumentit joiden laki-kentta
            # viittaa ohjeeseen mutta jotka on aiemmin migroitu vaarin
            if has_laki and meta.get("laki") in ("Verohallinnon ohje", "Verohallinto"):
                if meta.get("source") != "Vero.fi":
                    v3_fields = _classify_v1_laki(meta["laki"])
                    meta["source"] = v3_fields["source"]
                    meta["document_type"] = v3_fields["document_type"]
                    meta["oikeuslahde_tyyppi"] = v3_fields["oikeuslahde_tyyppi"]
                    meta["hierarkia_taso"] = v3_fields["hierarkia_taso"]
                    v1_ids.append(doc_id)
                    v1_metas.append(meta)
                    continue
            already_ok += 1
            continue

        if not has_source and has_laki:
            # v1-dokumentti: laki-kenttä mutta ei source-kenttää
            laki_value = meta["laki"]
            v3_fields = _classify_v1_laki(laki_value)

            # Säilytä alkuperäinen laki-arvo aihe-kentässä
            meta["source"] = v3_fields["source"]
            meta["document_type"] = v3_fields["document_type"]
            meta["oikeuslahde_tyyppi"] = v3_fields["oikeuslahde_tyyppi"]
            meta["hierarkia_taso"] = v3_fields["hierarkia_taso"]

            if "aihe" not in meta:
                meta["aihe"] = laki_value

            if "vuosi" not in meta:
                lahdeviite = meta.get("lahdeviite", "")
                meta["vuosi"] = _parse_vuosi_from_lahdeviite(lahdeviite)

            v1_ids.append(doc_id)
            v1_metas.append(meta)

        elif has_source and not has_tyyppi:
            # v2-dokumentti: source on, mutta oikeuslahde_tyyppi puuttuu
            source = meta.get("source", "")
            meta["oikeuslahde_tyyppi"] = SOURCE_TO_TYYPPI.get(source, "Ohjeistus")
            v2_ids.append(doc_id)
            v2_metas.append(meta)

    print(f"  v1-dokumentteja migroitavana: {len(v1_ids)}")
    print(f"  v2-dokumentteja paikattavana: {len(v2_ids)}")
    print(f"  Jo v3-skeemalla: {already_ok}")

    if dry_run:
        print("DRY RUN: ei päivitetä kantaa.")
        # Näytä esimerkkejä
        if v1_ids:
            print(f"\n  Esimerkki v1-migraatiosta (ID: {v1_ids[0]}):")
            print(f"    {v1_metas[0]}")
        if v2_ids:
            print(f"\n  Esimerkki v2-paikkauksesta (ID: {v2_ids[0]}):")
            print(f"    {v2_metas[0]}")
    else:
        # Päivitä v1-dokumentit
        for i in range(0, len(v1_ids), BATCH_SIZE):
            coll.update(
                ids=v1_ids[i : i + BATCH_SIZE],
                metadatas=v1_metas[i : i + BATCH_SIZE],
            )
            print(f"  v1: päivitetty {min(i + BATCH_SIZE, len(v1_ids))}/{len(v1_ids)}")

        # Päivitä v2-dokumentit
        for i in range(0, len(v2_ids), BATCH_SIZE):
            coll.update(
                ids=v2_ids[i : i + BATCH_SIZE],
                metadatas=v2_metas[i : i + BATCH_SIZE],
            )
            print(f"  v2: päivitetty {min(i + BATCH_SIZE, len(v2_ids))}/{len(v2_ids)}")

        print(f"\nMigraatio valmis!")

    return {
        "v1_migrated": len(v1_ids),
        "v2_patched": len(v2_ids),
        "already_ok": already_ok,
        "total": total,
    }


def verify(chroma_path: str = CHROMA_PATH) -> bool:
    """Tarkistaa, että kaikilla dokumenteilla on v3-skeeman pakolliset kentät."""
    client = chromadb.PersistentClient(path=chroma_path)
    ef = SentenceTransformerEmbeddingFunction(model_name=EMBEDDING_MODEL)
    coll = client.get_collection(name=COLLECTION_NAME, embedding_function=ef)

    total = coll.count()
    all_data = coll.get(limit=total, include=["metadatas"])

    required_fields = ["source", "hierarkia_taso", "oikeuslahde_tyyppi"]
    missing = {f: 0 for f in required_fields}

    for doc_id, meta in zip(all_data["ids"], all_data["metadatas"]):
        for field in required_fields:
            if field not in meta:
                missing[field] += 1

    ok = all(v == 0 for v in missing.values())
    print(f"Verifiointi: {total} dokumenttia")
    for field, count in missing.items():
        status = "OK" if count == 0 else f"PUUTTUU {count} dokumentista"
        print(f"  {field}: {status}")

    if ok:
        print("Kaikki kentät kunnossa!")
    else:
        print("VIRHE: Joitain kenttiä puuttuu. Aja migraatio uudelleen.")
    return ok


if __name__ == "__main__":
    import sys

    if "--dry-run" in sys.argv:
        print("=" * 60)
        print("MIGRAATIO -- DRY RUN")
        print("=" * 60)
        result = migrate(dry_run=True)
    elif "--verify" in sys.argv:
        print("=" * 60)
        print("MIGRAATIO -- VERIFIOINTI")
        print("=" * 60)
        verify()
    else:
        print("=" * 60)
        print("METADATAN MIGRAATIO v1/v2 -> v3")
        print("=" * 60)
        result = migrate(dry_run=False)
        print()
        verify()
