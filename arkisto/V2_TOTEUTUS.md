# Laki-agentti v2.0 — Toteutusdokumentaatio

Tämä dokumentti kuvaa kaikki v2.0-suunnitelman mukaiset muutokset, jotka on toteutettu ja testattu.

---

## Yhteenveto toteutetuista muutoksista

| # | Osa-alue | Tiedosto(t) | Tila |
|---|----------|-------------|------|
| 1 | Harvester v2 (ID, chunking, metadata) | `harvester_v2.py` | ✅ Valmis & testattu |
| 2 | Upsert-pipeline (ChromaDB) | `paivita_chromadb.py` | ✅ Valmis & testattu |
| 3 | Finlex-lakien laajennus (4 uutta lakia) | `finlex_api.py` | ✅ Valmis |
| 4 | MCP-agentin strategiset säännöt | `mcp_vero.py` | ✅ Valmis & testattu |
| 5 | Testiskriptit | `test_harvester.py`, `test_pipeline.py` | ✅ Kaikki läpäisty |

---

## 1. `harvester_v2.py` — Uusi data-pipeline

### Mitä tehtiin
- **`generate_id(source, year, pykala, content)`** — Deterministinen ID (md5-pohjainen), joka estää duplikaatit.
- **`chunk_text(text, max_chars=3500, overlap=500)`** — Pilkkoo pitkät tekstit kappaleiden kohdalta, säilyttäen 500 merkin ylityksen kontekstin vuoksi.
- **`build_metadata(...)`** — Rikastettu metadata suunnitelman mukaan: `source`, `document_type`, `hierarkia_taso` (1–5), `vuosi`, `aihe`, `pykala`.
- **`ingest_from_json_file(path)`** — Tunnistaa automaattisesti JSON-tiedoston muodon (lakitietokanta, HE, KHO, vero-ohjeet) ja asettaa oikean hierarkian:
  - `hierarkia_taso=1` → Laki (Finlex)
  - `hierarkia_taso=2` → KHO-ennakkopäätös
  - `hierarkia_taso=3` → Hallituksen esitys (HE)
  - `hierarkia_taso=4` → Vero.fi-ohje
- **`discover_existing_data()`** — Löytää ja prosessoi kaikki 4 JSON-tiedostoa projektin juuresta.
- **`run_full_harvest(upsert=True)`** — Ajaa koko putken: kutsuu harvesterit, prosessoi JSON:t ja upsertoi ChromaDB:hen.

### Testitulos (18.2.2026)
```
Yhteensä 3267 chunkkia
Lähdejakauma: {'Finlex': 1352, 'KHO': 378, 'HE': 105, 'Vero.fi': 1432}
```

ChromaDB:ssä nyt yhteensä **5740 dokumenttia** (2214 v1 + 3526 v2).

Finlex-lakien pykälämäärät (XML-jäsennys korjattu 18.2.2026):
| Laki | Pykäliä |
|------|---------|
| Tuloverolaki | 242 |
| Elinkeinoverolaki | 112 |
| Arvonlisäverolaki | 500 |
| Verotusmenettelylaki | 150 |
| Perintöverolaki | 77 |
| Lähdeverolaki (UUSI) | 19 |
| Konserniavustuslaki (UUSI) | 9 |
| Kiinteistöverolaki (UUSI) | 57 |
| Arvopaperimarkkinalaki (UUSI) | 159 |

---

## 2. `paivita_chromadb.py` — Upsert-funktio

### Mitä tehtiin
- **`upsert_documents(items)`** — Ottaa vastaan `harvester_v2`:n tuottaman itemlistan ja upsertoi ChromaDB:hen erissä (100 kerrallaan).
- Käyttää ChromaDB:n `collection.upsert()`-metodia, joten sama dokumentti voidaan päivittää turvallisesti ilman duplikaatteja.
- Fallback `collection.add()`:iin, jos upsert ei ole käytettävissä.

### Testitulos
```
Upsertoi 1 testidokumentti → löytyi kannasta → siivottu onnistuneesti.
```

---

## 3. `finlex_api.py` — Uudet lait + XML-jäsennyksen korjaus

Lisätty 4 uutta lakia v2-suunnitelman mukaisesti:

| Laki | Vuosi/Numero |
|------|--------------|
| Lähdeverolaki | 1551/1995 |
| Konserniavustuslaki | 825/1986 |
| Kiinteistöverolaki | 654/1992 |
| Arvopaperimarkkinalaki | 746/2012 |

**Kriittinen XML-korjaus (18.2.2026):** Alkuperäinen jäsennys etsi vain `<paragraph>`-tageja,
mutta useimmat Finlex XML:t käyttävät `<subsection>` → `<content>` → `<p>` -rakennetta.
Korjauksen jälkeen esim. Tuloverolaki nousi 59 → 242 pykälään, eli aiemmin **yli 75% sisällöstä puuttui**.

Nämä haetaan `finlex_api.main()`:n yhteydessä ja tallennetaan `lakiagentti_tietokanta.json`:iin.

---

## 4. `mcp_vero.py` — Agenttimäinen strateginen logiikka

### Mitä tehtiin

#### A. System Instructions (lain henki -analyysi)
Agentin `hae_verolaki`-funktion palautukseen lisätty system-ohjeet:
- Lähdehierarkia: laki → KHO → HE → ohje
- Tulkinnanvaraisissa tilanteissa ohjeistus etsiä HE:n perusteluita ja KHO-ratkaisuja
- Ei hallusinaatioita: merkittävä lähteet ja oletukset

#### B. Tulkinnanvaraisuuden tunnistus
- Sanapohjainen analyysi: `veronkiert`, `onko tämä`, `tulkinta`, `risk`, `peitelty`
- Jos tunnistetaan → lisätään huomautus: "Tämä vaikuttaa tulkinnanvaraiselta. Käytä HE/KHO-lähteitä."

#### C. CFO-proaktiivisuus (palkka vs. osinko)
- Tunnistaa avainsanoilla: `osinko`, `palkka`, `nosto`, `jakaminen`, `verotehokka`
- Tarjoaa laskentapohjan (vaihtoehto A: palkka, vaihtoehto B: osinko)
- Hakee kannasta yhteisöveroprosentit automaattisesti
- Pyytää käyttäjältä puuttuvat numerot ennen lopullista suositusta

#### D. Pakolliset muistisäännöt (docstringissä)
- Kaksinkertainen verotus (osinko)
- YEL vs. TyEL -ero
- ALV läpikulkuerä

### Testitulos
```
Peruskysely: 24528 merkkiä, löytyi lähteitä       ✅
CFO-kysely:  29330 merkkiä, PROAKTIIVINEN NEUVO    ✅
Tulkintakysely: 19208 merkkiä, tulkinnanvaraisuus  ✅
```

---

## 5. Testiskriptit

| Testi | Tiedosto | Tulos |
|-------|----------|-------|
| `test_generate_id` | `test_harvester.py` | ✅ |
| `test_chunk_text` | `test_harvester.py` | ✅ |
| `test_process_document` | `test_harvester.py` | ✅ |
| `test_discover` (2143 chunkkia) | `test_harvester.py` | ✅ |
| `test_upsert_pipeline` | `test_pipeline.py` | ✅ |
| `test_hae_verolaki` (3 kyselyä) | `test_pipeline.py` | ✅ |

### Testien ajaminen
```powershell
.\.venv\Scripts\Activate.ps1
python test_harvester.py
python test_pipeline.py
```

---

## Seuraavat mahdolliset askeleet

1. **Aja `finlex_api.py`** uudelleen ladataksesi 4 uutta lakia tietokantaan
2. **Aja `harvester_v2.run_full_harvest(upsert=True)`** upsertoidaksesi kaikki chunkit ChromaDB:hen
3. **Laajenna KVL-ratkaisujen hakeminen** (ei vielä toteutettu — Finlex API ei tarjoa suoraa rajapintaa)
4. **Lisää veroprosenttirekisteri** (kovakoodatut vuosikohtaiset prosentit agentille)
