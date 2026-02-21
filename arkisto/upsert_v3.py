"""
upsert_v3.py — Ajaa koko v3-putken ja upsertoi ChromaDB:hen
=============================================================
1. Ajaa olemassa olevan v2-datan (oikeuslahde_tyyppi lisättynä)
2. Migroi vanhat dokumentit (lisää oikeuslahde_tyyppi)
3. Ajaa IVS-datan (ivs_periaatteet.json)
4. (Valinnainen) Ajaa kila_harvester ja kvl_harvester
5. Verifioi tietokannan tilan
"""

import os
import sys
from collections import Counter

# Varmistetaan, että projektihakemisto on PYTHONPATH:issa
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from harvester_v3 import (
    discover_existing_data_v3,
    ingest_ivs_data,
    ingest_dac6_ohje,
    ingest_verosopimukset,
    migrate_add_oikeuslahde_tyyppi,
)
from paivita_chromadb import upsert_documents

CHROMA_PATH = "./vektorikanta_db"
COLLECTION_NAME = "suomen_verolait_monikielinen"


def run_v3_pipeline(
    run_migration: bool = True,
    run_full_migration: bool = False,
    run_ivs: bool = True,
    run_kila: bool = False,
    run_kvl: bool = False,
    run_dac6: bool = False,
    run_verosopimukset: bool = False,
    run_existing: bool = True,
) -> None:
    """Ajaa v3-putken vaiheittain.

    Args:
        run_migration: Aja oikeuslahde_tyyppi -migraatio vanhoille dokumenteille.
        run_full_migration: Aja täysi v1/v2→v3 metadata-migraatio (migrate_metadata.py).
        run_ivs: Upsertoi IVS-data.
        run_kila: Aja kila_harvester (vaatii verkkoyhteyttä).
        run_kvl: Aja kvl_harvester (vaatii verkkoyhteyttä).
        run_dac6: Hae DAC6-ohje vero.fi:stä (vaatii verkkoyhteyttä).
        run_existing: Upsertoi olemassa oleva v2-data v3-metadatalla.
    """
    print("=" * 60)
    print("V3 UPSERT PIPELINE")
    print("=" * 60)
    all_items = []

    # -------- Vaihe 0: Täysi metadata-migraatio (v1/v2 → v3) --------
    if run_full_migration:
        print("\n[0/7] TÄYSI MIGRAATIO: v1/v2 → v3 skeema...")
        try:
            from migrate_metadata import migrate, verify
            result = migrate(chroma_path=CHROMA_PATH)
            print(f"      v1 migroitu: {result['v1_migrated']}, v2 paikattu: {result['v2_patched']}")
            verify(chroma_path=CHROMA_PATH)
        except Exception as e:
            print(f"      Täysi migraatio epäonnistui: {e}")
    else:
        print("\n[0/7] Täysi migraatio: ohitettu (käytä --full-migration).")

    # -------- Vaihe 1: Migraatio (vanha, vain oikeuslahde_tyyppi) --------
    if run_migration and not run_full_migration:
        print("\n[1/7] Migraatio: lisätään oikeuslahde_tyyppi vanhoihin dokumentteihin...")
        try:
            updated = migrate_add_oikeuslahde_tyyppi(CHROMA_PATH)
            print(f"      Migraatio: {updated} dokumenttia päivitetty.")
        except Exception as e:
            print(f"      Migraatiovirhe: {e}")
    else:
        print("\n[1/7] Oikeuslahde_tyyppi-migraatio: ohitettu.")

    # -------- Vaihe 2: Olemassa oleva v2-data (+ oikeuslahde_tyyppi) --------
    if run_existing:
        print("\n[2/7] Luetaan olemassa oleva v2-data v3-metadatalla...")
        try:
            v3_items = discover_existing_data_v3()
            all_items.extend(v3_items)
            print(f"      Löytyi {len(v3_items)} chunkkia.")
        except Exception as e:
            print(f"      Virhe: {e}")
    else:
        print("\n[2/7] V2-data: ohitettu.")

    # -------- Vaihe 3: IVS-data --------
    if run_ivs:
        print("\n[3/7] Luetaan IVS-data (ivs_periaatteet.json)...")
        if os.path.exists("ivs_periaatteet.json"):
            try:
                ivs_items = ingest_ivs_data("ivs_periaatteet.json")
                all_items.extend(ivs_items)
                print(f"      IVS: {len(ivs_items)} chunkkia.")
            except Exception as e:
                print(f"      IVS-virhe: {e}")
        else:
            print("      ivs_periaatteet.json ei löydy — ohitetaan.")
    else:
        print("\n[3/7] IVS-data: ohitettu.")

    # -------- Vaihe 4: Kila-harvester --------
    if run_kila:
        print("\n[4/7] Ajetaan Kila Harvester (verkko)...")
        try:
            from kila_harvester import harvest as kila_harvest
            kila_items = kila_harvest()
            all_items.extend(kila_items)
            print(f"      Kila: {len(kila_items)} chunkkia.")
        except Exception as e:
            print(f"      Kila-virhe: {e}")
    else:
        print("\n[4/7] Kila Harvester: ohitettu (käytä --kila).")

    # -------- Vaihe 5: KVL-harvester --------
    if run_kvl:
        print("\n[5/7] Ajetaan KVL Harvester (verkko)...")
        try:
            from kvl_harvester import harvest as kvl_harvest
            kvl_items = kvl_harvest()
            all_items.extend(kvl_items)
            print(f"      KVL: {len(kvl_items)} chunkkia.")
        except Exception as e:
            print(f"      KVL-virhe: {e}")
    else:
        print("\n[5/7] KVL Harvester: ohitettu (käytä --kvl).")

    # -------- Vaihe 6: DAC6-ohje --------
    if run_dac6:
        print("\n[6/8] Haetaan DAC6-ohje vero.fi:stä...")
        try:
            dac6_items = ingest_dac6_ohje()
            all_items.extend(dac6_items)
            print(f"      DAC6: {len(dac6_items)} chunkkia.")
        except Exception as e:
            print(f"      DAC6-virhe: {e}")
    else:
        print("\n[6/8] DAC6-ohje: ohitettu (käytä --dac6).")

    # -------- Vaihe 7: Verosopimukset --------
    if run_verosopimukset:
        print("\n[7/8] Haetaan kansainväliset verosopimus-ohjeet vero.fi:stä...")
        try:
            vs_items = ingest_verosopimukset()
            all_items.extend(vs_items)
            print(f"      Verosopimukset: {len(vs_items)} chunkkia.")
        except Exception as e:
            print(f"      Verosopimukset-virhe: {e}")
    else:
        print("\n[7/8] Verosopimukset: ohitettu (käytä --verosopimukset).")

    # -------- Upsert --------
    if all_items:
        src_count = Counter(it["metadata"]["source"] for it in all_items)
        print(f"\nYhteensä {len(all_items)} chunkkia upsertoidaan:")
        for src, cnt in src_count.most_common():
            print(f"  - {src}: {cnt}")

        print(f"\nUpsertoidaan {len(all_items)} chunkkia ChromaDB:hen...")
        upsert_documents(all_items, chroma_path=CHROMA_PATH)
    else:
        print("\nEi uusia chunkkeja upsertoitavaksi.")

    # -------- Verifiointi --------
    print("\n" + "=" * 60)
    print("VERIFIOINTI")
    print("=" * 60)
    try:
        import chromadb
        from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction

        client = chromadb.PersistentClient(path=CHROMA_PATH)
        ef = SentenceTransformerEmbeddingFunction(
            model_name="paraphrase-multilingual-MiniLM-L12-v2"
        )
        coll = client.get_collection(
            name=COLLECTION_NAME, embedding_function=ef
        )
        total = coll.count()
        print(f"\nChromaDB yhteensä: {total} dokumenttia")

        # Lähdejakauma
        all_data = coll.get(limit=total, include=["metadatas"])
        source_counts = Counter(
            m.get("source", "tuntematon (v1)")
            for m in all_data["metadatas"]
        )
        print("\nLähdejakauma:")
        for src, cnt in source_counts.most_common():
            print(f"  - {src}: {cnt}")

        # Oikeuslähdetyyppi-jakauma
        tyyppi_counts = Counter(
            m.get("oikeuslahde_tyyppi", "ei asetettu")
            for m in all_data["metadatas"]
        )
        print("\nOikeuslähdetyypit:")
        for t, cnt in tyyppi_counts.most_common():
            print(f"  - {t}: {cnt}")

        # IVS-tarkistus
        ivs_count = sum(
            1 for m in all_data["metadatas"] if m.get("source") == "IVS"
        )
        print(f"\nIVS-dokumentit: {ivs_count}")

    except Exception as e:
        print(f"Verifiointivirhe: {e}")

    print("\nV3 Pipeline valmis!")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="V3 Upsert Pipeline")
    parser.add_argument("--kila", action="store_true", help="Aja Kila Harvester")
    parser.add_argument("--kvl", action="store_true", help="Aja KVL Harvester")
    parser.add_argument("--dac6", action="store_true", help="Hae DAC6-ohje vero.fi:stä")
    parser.add_argument("--verosopimukset", action="store_true", help="Hae kansainväliset verosopimus-ohjeet vero.fi:stä")
    parser.add_argument(
        "--full-migration", action="store_true",
        help="Aja täysi v1/v2→v3 metadata-migraatio (migrate_metadata.py)"
    )
    parser.add_argument(
        "--no-migration", action="store_true", help="Ohita oikeuslahde_tyyppi-migraatio"
    )
    parser.add_argument(
        "--no-existing", action="store_true", help="Ohita olemassa oleva v2-data"
    )
    parser.add_argument("--no-ivs", action="store_true", help="Ohita IVS-data")
    parser.add_argument(
        "--all", action="store_true", help="Aja kaikki (kila, kvl, dac6, full-migration)"
    )
    args = parser.parse_args()

    run_all = args.all
    run_v3_pipeline(
        run_migration=not args.no_migration,
        run_full_migration=args.full_migration or run_all,
        run_ivs=not args.no_ivs,
        run_kila=args.kila or run_all,
        run_kvl=args.kvl or run_all,
        run_dac6=args.dac6 or run_all,
        run_verosopimukset=args.verosopimukset or run_all,
        run_existing=not args.no_existing,
    )
