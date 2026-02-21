# Laki-agentti — Finnish Tax Law AI Assistant

> **Agentic RAG** -järjestelmä Suomen verolainsäädännön ja oikeuskäytännön tekoälyavusteiseen tulkintaan.  
> Toimii Claude Desktopin MCP-palvelimena.
---
[![Laki-agentti Demo](https://img.youtube.com/vi/8kHcg-269OA/maxresdefault.jpg)](https://www.youtube.com/watch?v=8kHcg-269OA)
## Sisällysluettelo

- [Ominaisuudet](#ominaisuudet)
- [Arkkitehtuuri](#arkkitehtuuri)
- [Tiedostorakenne](#tiedostorakenne)
- [Asennus](#asennus)
- [Tietokannan valmistelu](#tietokannan-valmistelu)
- [Claude Desktop -konfiguraatio](#claude-desktop--konfiguraatio)
- [Käyttö](#käyttö)
- [Tietolähteet](#tietolähteet)

---

## Ominaisuudet

- **Lakihaku Finlexistä** — hakee verolait XML-muodossa Finlexin avoimesta datasta
- **Hallituksen esitykset (HE)** — vuosilta 2023–2026, lain hengen tulkintaan
- **KHO-ennakkopäätökset** — Korkeimman hallinto-oikeuden verotusta koskevat linjaukset
- **Verohallinnon ohjeet** — syventävät ohjeet suoraan Vero.fi:stä
- **Vektoritietokanta** — paikallinen ChromaDB, ~5 700 dokumenttia
- **Monikielinen upotus** — `paraphrase-multilingual-MiniLM-L12-v2`
- **MCP-palvelin** — Claude Desktop käyttää tietokantaa suoraan luonnollisella kielellä
- **Strateginen veroanalyysi** — proaktiiviset neuvot, palkka vs. osinko -laskelmat, lähdeviitteet

---

## Arkkitehtuuri

```mermaid
graph TD
    Finlex[Finlex API & Web] -->|XML / HTML| Harvesters[Harvester-skriptit]
    Harvesters -->|JSON| JSON[JSON-välitiedostot]

    subgraph Tiedonjalostus
        JSON -->|Lataus & Pilkkominen| Vectorizer[paivita_chromadb.py]
        Vectorizer -->|Vektorisointi MiniLM| ChromaDB[(ChromaDB)]
    end

    subgraph Käyttöliittymä
        ChromaDB <-->|Haku| MCP[MCP-palvelin mcp_vero.py]
        MCP <-->|Model Context Protocol| Claude[Claude Desktop]
        Claude <-->|Kyselyt & Vastaukset| User([Käyttäjä])
    end
```

---

## Tiedostorakenne

```
laki-agentti/
│
├── mcp_vero.py              # MCP-palvelin — Claude Desktopin pääyhteyspiste
├── mcp_vero_v3.py           # MCP-palvelin v3 — laajennettu (Kila, KVL, DAC6)
│
├── finlex_api.py            # Finlex REST API -asiakas (lakien XML-haku)
├── vektorikanta.py          # ChromaDB:n alustus peruslaeilla
├── paivita_chromadb.py      # JSON-datatiedostojen upsert vektorikantaan
│
├── harvester_v2.py          # Pääpipeline: chunkkaus, ID-generointi, metadata
├── he_harvester.py          # Hallituksen esitysten (HE) hakija
├── kho_harvester.py         # KHO-ennakkopäätösten hakija (web scraping)
├── kila_harvester.py        # Kirjanpitolautakunnan aineiston hakija (v3)
├── kvl_harvester.py         # Keskusverolautakunnan ratkaisujen hakija (v3)
├── harvester_v3.py          # Laajennettu harvester v3
├── yrityslait_harvester.py  # Yrityslainsäädännön hakija
├── paivita_veronumerot.py   # Verohallinnon päätösten päivitys
├── paivita_vero_ohjeet.py   # Verohallinnon ohjeiden päivitys
│
├── test_harvester.py        # Yksikkötestit harvesterille
├── test_pipeline.py         # Integraatiotestit pipeline:lle
│
├── lakiagentti_tietokanta.json  # Seed-data: peruslait (ei generoitu)
│
├── requirements.txt         # Python-riippuvuudet
├── SETUP.md                 # Yksityiskohtainen käyttöönotto-opas
└── arkisto/                 # Kehitysaikaiset dokumentit ja vanhentunut koodi
```

> **Huom:** `vektorikanta_db/` (ChromaDB) ja harvesterien tuottamat JSON-tiedostot  
> ovat `.gitignore`ssa — ne generoidaan paikallisesti alla olevilla komennoilla.

---

## Asennus

### Esivaatimukset

- Python 3.10 tai uudempi ([python.org](https://www.python.org/downloads/))
- [Claude Desktop](https://claude.ai/download)

### 1. Kloonaa repositorio

```powershell
git clone https://github.com/janne190/laki-agentti.git
cd laki-agentti
```

### 2. Luo virtuaaliympäristö ja asenna riippuvuudet

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

---

## Tietokannan valmistelu

Aja skriptit järjestyksessä ennen ensimmäistä käyttöä:

```powershell
# 1. Alusta ChromaDB peruslaeilla
python vektorikanta.py

# 2. Hae uusin data verkosta
python he_harvester.py          # Hallituksen esitykset
python kho_harvester.py         # KHO-ennakkopäätökset
python paivita_veronumerot.py   # Verohallinnon päätökset

# 3. Vektorisoi data ChromaDB:hen
python paivita_chromadb.py
```

Onnistuneen ajon jälkeen `vektorikanta_db/`-kansio sisältää ~5 700 dokumenttia.

---

## Claude Desktop -konfiguraatio

Etsi Claude Desktopin konfiguraatiotiedosto:

- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`

Lisää `mcpServers`-osioon:

```json
{
  "mcpServers": {
    "veroagentti": {
      "command": "C:/Polku/Projektiisi/.venv/Scripts/python.exe",
      "args": [
        "C:/Polku/Projektiisi/mcp_vero.py"
      ]
    }
  }
}
```

> Korvaa `C:/Polku/Projektiisi/` omalla asennuspolullasi.  
> Käytä `.venv`-ympäristön Python-tulkkia, jotta kaikki riippuvuudet löytyvät.

Katso lisätiedot tiedostosta [SETUP.md](SETUP.md).

---

## Käyttö

1. Käynnistä Claude Desktop uudelleen konfiguraation jälkeen.
2. 🔌-ikoni ilmestyy — MCP-palvelin on aktiivinen.
3. Kysy vapaasti:

```
Mikä on verovapaa matkakustannusten korvaus vuonna 2025?
Mitä KHO on linjannut peitellystä osingosta?
Mikä on tehokkain tapa nostaa varoja yhtiöstä — palkka vai osinko?
Miten EVL 54 § vaikuttaa poistoihin kirjanpidossa?
```

Järjestelmä hakee vastauksen ChromaDB:stä, viittaa lakipykäliin, HE-perusteluihin  
ja KHO-ratkaisuihin, sekä tarjoaa proaktiivisia verosuunnitteluneuvoja.

---

## Tietolähteet

| Lähde | Sisältö | Tiedosto |
|-------|---------|----------|
| [Finlex.fi](https://www.finlex.fi) — Statute API | Verolait (TVL, EVL, AVL, VML, PerVL, LähdeVL, KonsAvL, KiinteistöVL) | `finlex_api.py` |
| [Finlex.fi](https://www.finlex.fi) | Hallituksen esitykset 2023–2026 | `he_harvester.py` |
| [Finlex.fi](https://www.finlex.fi) | KHO-veropäätökset 2023–2026 | `kho_harvester.py` |
| [Vero.fi](https://www.vero.fi) | Syventävät ohjeet ja päätökset | `paivita_veronumerot.py` |
| [Kirjanpitolautakunta.fi](https://kirjanpitolautakunta.fi) | Kila-yleisohjeet ja lausunnot (v3) | `kila_harvester.py` |
