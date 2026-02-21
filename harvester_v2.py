import os
import re
import uuid
import hashlib
from typing import List, Dict, Iterable, Tuple


def generate_id(source: str, year: int, pykala: str, content: str) -> str:
    """Generoi deterministisen ID:n dokumentille tai chunkille.

    Muoto: <Source>_<Year>_<pykala>_<md5>
    """
    base = f"{source}_{year}_{pykala}"
    digest = hashlib.md5(content.encode("utf-8")).hexdigest()[:8]
    return f"{base}_{digest}"


def chunk_text(text: str, max_chars: int = 3500, overlap: int = 500) -> List[str]:
    """Pilko teksti järkeviin chunkkeihin kappaleiden kohdalta.

    Säilyttää noin `overlap` merkin ylitykset kontekstin vuoksi.
    """
    paragraphs = [p.strip() for p in re.split(r"\n\n+", text) if p.strip()]
    chunks: List[str] = []
    current = ""
    for p in paragraphs:
        if not current:
            current = p
            continue
        if len(current) + 2 + len(p) <= max_chars:
            current = current + "\n\n" + p
        else:
            chunks.append(current)
            # start new chunk with overlap from the end of current
            if overlap > 0:
                overlap_text = current[-overlap:]
                current = overlap_text + "\n\n" + p
            else:
                current = p
    if current:
        chunks.append(current)
    # Final pass: ensure chunks are not larger than max_chars by hard split
    final_chunks: List[str] = []
    for c in chunks:
        if len(c) <= max_chars:
            final_chunks.append(c)
            continue
        # hard split on whitespace
        start = 0
        while start < len(c):
            end = min(start + max_chars, len(c))
            final_chunks.append(c[start:end])
            start = end - overlap if end < len(c) else end
    return final_chunks


def build_metadata(source: str, document_type: str, hierarkia_taso: int, vuosi: int, aihe: str, pykala: str) -> Dict:
    return {
        "source": source,
        "document_type": document_type,
        "hierarkia_taso": hierarkia_taso,
        "vuosi": vuosi,
        "aihe": aihe,
        "pykala": pykala,
    }


def process_document(content: str, source: str, document_type: str, hierarkia_taso: int, vuosi: int, aihe: str, pykala: str) -> List[Dict]:
    """Palauttaa listan chunkkeja, joilla on id, text ja metadata."""
    chunks = chunk_text(content)
    results: List[Dict] = []
    for i, ch in enumerate(chunks):
        doc_id = generate_id(source, vuosi, pykala or f"chunk{i}", ch)
        meta = build_metadata(source, document_type, hierarkia_taso, vuosi, aihe, pykala)
        results.append({"id": doc_id, "text": ch, "metadata": meta})
    return results


def ingest_from_json_file(path: str) -> Iterable[Dict]:
    """Lukee JSON-tiedoston ja palauttaa chunkatut dokumentit metadatoineen.

    Tunnistaa automaattisesti tiedostomuodon (HE, KHO, vero-ohjeet, lakitietokanta)
    ja asettaa oikean hierarkia_tason ja lähdetiedon.
    """
    import json

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    filename = os.path.basename(path).lower()

    # Lakitietokanta: lista lakeja, joissa pykalat-lista
    if isinstance(data, list) and data and "pykalat" in data[0]:
        for laki in data:
            laki_nimi = laki.get("laki", "")
            for pyk in laki.get("pykalat", []):
                text = pyk.get("teksti", "")
                if not text:
                    continue
                for item in process_document(
                    text,
                    source="Finlex",
                    document_type="Laki",
                    hierarkia_taso=1,
                    vuosi=int(laki.get("vuosi", 0)),
                    aihe=laki_nimi,
                    pykala=pyk.get("pykala", ""),
                ):
                    item["metadata"]["lahdeviite"] = pyk.get("lahdeviite", "")
                    yield item
        return

    if not isinstance(data, list):
        return

    for doc in data:
        text = doc.get("teksti") or doc.get("text") or doc.get("content") or ""
        if not text:
            continue

        tyyppi = doc.get("tyyppi", "").lower()
        lahdeviite = doc.get("lahdeviite", "")
        otsikko = doc.get("otsikko", "")

        # Päättele hierarkia, source, document_type
        if "kho" in filename or "kho" in tyyppi:
            source = "KHO"
            document_type = "Paatos"
            hierarkia_taso = 2
        elif "he" in filename or "hallituksen" in tyyppi.lower() or "hallituksen" in filename:
            source = "HE"
            document_type = "Esitys"
            hierarkia_taso = 3
        elif "vero_ohje" in filename or "ohje" in tyyppi:
            source = "Vero.fi"
            document_type = "Ohje"
            hierarkia_taso = 4
        else:
            source = "unknown"
            document_type = "unknown"
            hierarkia_taso = 5

        # Yritä poimia vuosi lahdeviitteestä
        vuosi = 0
        year_match = re.search(r"(\d{4})", lahdeviite)
        if year_match:
            vuosi = int(year_match.group(1))

        aihe = doc.get("kategoria", otsikko)

        for item in process_document(text, source, document_type, hierarkia_taso, vuosi, aihe, otsikko):
            item["metadata"]["lahdeviite"] = lahdeviite
            item["metadata"]["otsikko"] = otsikko
            if doc.get("asiasanat"):
                item["metadata"]["asiasanat"] = ", ".join(doc["asiasanat"][:5])
            yield item


def discover_existing_data(base_dir: str | None = None) -> Iterable[Dict]:
    """Etsi kaikki tunnetut JSON-tietolähteet projektin juuresta ja palauta chunkit.

    Käsittelee: lakiagentti_tietokanta.json, kho_paatokset.json,
    hallituksen_esitykset.json ja vero_ohjeet.json.
    """
    if base_dir is None:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        "lakiagentti_tietokanta.json",
        "kho_paatokset.json",
        "hallituksen_esitykset.json",
        "vero_ohjeet.json",
    ]
    for fname in candidates:
        p = os.path.join(base_dir, fname)
        if os.path.exists(p):
            print(f"  discover: luetaan {fname}...")
            try:
                yield from ingest_from_json_file(p)
            except Exception as e:
                print(f"  discover: virhe tiedostossa {fname}: {e}")


def call_other_harvesters() -> Iterable[Dict]:
    """Yritä kutsua olemassa olevia harvester-moduuleja, jos ne löytyvät.

    Tämä funktio ei ole pakollinen, mutta mahdollistaa asteittaisen integraation.
    """
    results = []
    try:
        import he_harvester

        if hasattr(he_harvester, "harvest"):
            for doc in he_harvester.harvest():
                results.append(doc)
    except Exception:
        pass
    try:
        import kho_harvester

        if hasattr(kho_harvester, "harvest"):
            for doc in kho_harvester.harvest():
                results.append(doc)
    except Exception:
        pass
    return results


def main_demo() -> None:
    """Pieni demo, joka tarkoitus on ajaa harvesterin osia manuaalisesti.

    Tämä funktio ei suorita mitään ulkoista tallennusta, vaan näyttää miten
    data muotoutuu ennen upserttia vektorikantaan.
    """
    # Esimerkkilähde: etsi json-tiedostoja ja prosessoi
    items = []
    for it in discover_existing_data():
        items.append(it)
    # Kokeile kutsua vanhoja harvester-moduuleja
    for it in call_other_harvesters():
        items.append(it)

    print(f"Found {len(items)} items (first 3 shown):")
    for i, it in enumerate(items[:3]):
        print(i + 1, it.get("id"), it.get("metadata"))


if __name__ == "__main__":
    main_demo()


def run_full_harvest(run_he: bool = True, run_kho: bool = True, upsert: bool = False) -> List[Dict]:
    """Ajaa olemassa olevat harvesterit (HE, KHO), lukee niiden tuottamat JSON:t,
    prosessoi chunkit ja palauttaa upserttikelpoiset itemit.

    Jos `upsert=True`, yritetään kutsua `paivita_chromadb.upsert_documents`.
    """
    items: List[Dict] = []
    # Aja ulkoiset harvestersit, jos saatavilla
    if run_he:
        try:
            import he_harvester

            if hasattr(he_harvester, "main"):
                print("Ajetaan he_harvester.main()...")
                he_harvester.main()
        except Exception as e:
            print("he_harvester ei suostu ajamaan:", e)

    if run_kho:
        try:
            import kho_harvester

            if hasattr(kho_harvester, "main"):
                print("Ajetaan kho_harvester.main()...")
                kho_harvester.main()
        except Exception as e:
            print("kho_harvester ei suostu ajamaan:", e)

    # Nyt luetaan generoituja JSON-tiedostoja ja prosessoidaan
    cwd = os.path.dirname(__file__) or '.'
    possible = [
        os.path.join(cwd, "hallituksen_esitykset.json"),
        os.path.join(cwd, "kho_paatokset.json"),
        os.path.join(cwd, "vero_ohjeet.json"),
    ]
    for p in possible:
        if os.path.exists(p):
            try:
                for it in ingest_from_json_file(p):
                    items.append(it)
            except Exception as e:
                print(f"Virhe prosessoidessa {p}: {e}")

    # Kokeillaan myös vanhoja harvester-kutsuja, jos ne palauttavat docit
    try:
        other = call_other_harvesters()
        for it in other:
            items.append(it)
    except Exception:
        pass

    print(f"run_full_harvest: valmis, löytyi {len(items)} chunkkia")

    if upsert:
        try:
            from paivita_chromadb import upsert_documents

            upsert_documents(items)
        except Exception as e:
            print("Upsert epäonnistui:", e)

    return items


# CLI helper
def cli_run_and_upsert():
    print("Harvester_v2: käynnistetään koko putki (HE + KHO) ja upsertoidaan ChromaDB:hen...")
    items = run_full_harvest(run_he=True, run_kho=True, upsert=True)
    print(f"Valmis: upsertoitu {len(items)} itemiä (tai yritetty).")

