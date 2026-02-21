# Laki-agentti v3.0 — Syventävä asiantuntemus

## Tekninen määrittelydokumentti

**Tavoite:** Nostaa VeroAgentti "verokonsultin huipputasolle" yhdistämällä kirjanpidon, arvonmäärityksen ja strategisen ennakoitavuuden olemassa olevaan verotietopohjaan.

**Lähtötilanne (v2.0):**
- ChromaDB-kanta: ~5 740 dokumenttia (lait, HE:t, KHO-päätökset, Vero.fi-ohjeet)
- Embedding-malli: `paraphrase-multilingual-MiniLM-L12-v2`
- Kokoelma: `suomen_verolait_monikielinen`
- Tiedostot: `harvester_v2.py`, `mcp_vero.py`, `finlex_api.py`, `upsert_v2.py`, `paivita_chromadb.py`
- Metadata: `source`, `document_type`, `hierarkia_taso` (1–4), `vuosi`, `aihe`, `pykala`

**v3.0:n uudet tiedostot:**
| Tiedosto | Rooli |
|----------|-------|
| `harvester_v3.py` | Laajennettu harvester: Kila, IVS, KVL, DAC6-tunnistus |
| `mcp_vero_v3.py` | Päivitetty MCP-palvelin: päätöksentekopuu, reranking, disclaimer |
| `kila_harvester.py` | Kirjanpitolautakunnan yleisohjeiden ja lausuntojen hakija |
| `kvl_harvester.py` | Keskusverolautakunnan ennakkoratkaisujen hakija |

---

## 1. KIRJANPIDON JA VEROTUKSEN KOHTALONYHTEYS (Kila-integraatio)

### 1.1 Tausta ja motivaatio

EVL 54 §:n nojalla kirjanpito ja verotus ovat sidoksissa: elinkeinotoiminnan verotuksessa poistojen ja varausten vähentäminen edellyttää vastaavaa kirjausta kirjanpidossa. Tämä tarkoittaa, että verokonsultin on tunnettava myös kirjanpitosäännöt — erityisesti Kirjanpitolautakunnan (Kila) yleisohjeet ja lausunnot.

**Fokusaiheet:**
- Suunnitelman mukaiset poistot vs. verotuksen maksimipoistot (EVL 30–45 §)
- Pakolliset ja vapaaehtoiset varaukset (EVL 46–47 §, KPL 5:14)
- Jaksotuserot: kirjanpidon ja verotuksen eriaikaiset tuloutukset
- EVL 54 §:n sidonnaisuussääntö ja sen poikkeukset

### 1.2 Tietolähteet

| Lähde | URL-pohja | Formaatti | Prioriteetti |
|-------|-----------|-----------|-------------|
| Kila yleisohjeet | `https://kirjanpitolautakunta.fi/yleisohjeet` | HTML/PDF | Korkea |
| Kila lausunnot (uusimmat) | `https://kirjanpitolautakunta.fi/lausunnot` | HTML/PDF | Keskikorkea |
| KPL (Kirjanpitolaki 1336/1997) | Finlex API | XML | Korkea |
| KPA (Kirjanpitoasetus 1339/1997) | Finlex API | XML | Keskikorkea |

**Haettavat yleisohjeet (priorisoitu lista):**
1. Yleisohje suunnitelman mukaisista poistoista (voimassa oleva versio)
2. Yleisohje arvostus- ja jaksotussäännöksistä (IFRS-kytkentä)
3. Yleisohje tuloslaskelman ja taseen esittämisestä
4. Yleisohje asunto-osakeyhtiöistä (liittyy kiinteistöverotukseen)

### 1.3 Implementointi: `kila_harvester.py`

```python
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
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    
    ohjeet = []
    for link in soup.find_all("a", href=True):
        otsikko = link.get_text(strip=True)
        href = link["href"]
        # Suodatetaan vain relevantit linkit (sisältävät prioriteettisanan)
        if any(p in otsikko.lower() for p in PRIORITEETIT):
            full_url = href if href.startswith("http") else f"{KILA_BASE}{href}"
            ohjeet.append({
                "otsikko": otsikko,
                "url": full_url,
                "tyyppi": "Yleisohje",
            })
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
    url = f"{KILA_BASE}/lausunnot"
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    
    for link in soup.find_all("a", href=True):
        otsikko = link.get_text(strip=True)
        href = link["href"]
        # Yritetään poimia vuosi otsikosta tai URL:ista
        year_match = re.search(r"(\d{4})", otsikko) or re.search(r"(\d{4})", href)
        vuosi = int(year_match.group(1)) if year_match else 0
        if vuosi >= vuodesta:
            full_url = href if href.startswith("http") else f"{KILA_BASE}{href}"
            lausunnot.append({
                "otsikko": otsikko,
                "url": full_url,
                "tyyppi": "Lausunto",
                "vuosi": vuosi,
            })
    return lausunnot


def lataa_ja_chunkaa(doc_info: Dict) -> Generator[Dict, None, None]:
    """
    Lataa yksittäisen Kila-dokumentin (HTML/PDF), 
    parsii tekstisisällön ja tuottaa chunkit.

    Args:
        doc_info: {"otsikko": str, "url": str, "tyyppi": str}
    
    Yields:
        Dict: harvester_v3-yhteensopiva chunk:
              {"id": str, "text": str, "metadata": dict}
    """
    from harvester_v3 import process_document_v3  # Import v3 chunker
    
    url = doc_info["url"]
    try:
        r = requests.get(url, headers=HEADERS, timeout=30)
        r.raise_for_status()
    except requests.RequestException as e:
        print(f"  Kila: virhe ladattaessa {url}: {e}")
        return

    content_type = r.headers.get("Content-Type", "")
    
    if "pdf" in content_type.lower() or url.endswith(".pdf"):
        # PDF-käsittely: käytetään pdfplumber tai PyPDF2
        text = _parse_pdf(r.content)
    else:
        # HTML-käsittely
        soup = BeautifulSoup(r.text, "html.parser")
        # Poistetaan navigaatio, header, footer
        for tag in soup.find_all(["nav", "header", "footer", "script", "style"]):
            tag.decompose()
        text = soup.get_text(separator="\n", strip=True)

    if not text or len(text) < 100:
        print(f"  Kila: liian lyhyt sisältö ({len(text)} merkkiä): {doc_info['otsikko']}")
        return

    # Tuotetaan chunkit v3-pipelinellä
    yield from process_document_v3(
        content=text,
        source="Kila",
        document_type=doc_info["tyyppi"],           # "Yleisohje" tai "Lausunto"
        oikeuslahde_tyyppi="Ohjeistus",              # Uusi v3-metakenttä
        hierarkia_taso=3,                             # Kila = suunnilleen HE-taso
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


def harvest() -> Generator[Dict, None, None]:
    """Pääfunktio: hakee kaikki Kila-aineistot ja tuottaa chunkit."""
    print("Kila Harvester: haetaan yleisohjeet...")
    for ohje in hae_yleisohjeet():
        yield from lataa_ja_chunkaa(ohje)
    
    print("Kila Harvester: haetaan lausunnot (2020–)...")
    for lausunto in hae_lausunnot(vuodesta=2020):
        yield from lataa_ja_chunkaa(lausunto)
```

### 1.4 Finlex API: Kirjanpitolaki ja -asetus

Lisätään `finlex_api.py`:n `TAX_LAWS`-sanakirjaan:

```python
# v3-lisäykset (kirjanpitosäännöt)
"Kirjanpitolaki": {"year": "1997", "number": "1336"},
"Kirjanpitoasetus": {"year": "1997", "number": "1339"},
```

### 1.5 Metadata-muutos

Kila-dokumentit saavat seuraavan metadata-rakenteen:

```json
{
  "source": "Kila",
  "document_type": "Yleisohje" | "Lausunto",
  "oikeuslahde_tyyppi": "Ohjeistus",
  "hierarkia_taso": 3,
  "vuosi": 2023,
  "aihe": "Yleisohje suunnitelman mukaisista poistoista",
  "pykala": "",
  "lahdeviite": "Kila Yleisohje: Yleisohje suunnitelman mukaisista poistoista"
}
```

### 1.6 Agentin ohjesääntö (mcp_vero_v3.py:n docstring)

```
KIRJANPIDON SIDONNAISUUS -SÄÄNTÖ:
Kun käyttäjä kysyy poistoista, varauksista tai jaksotuseroista, tarkista AINA sekä
verolain pykälä (EVL 30–54 §) ETTÄ kirjanpidon vastaava sääntö (KPL/Kila).
EVL 54 §:n nojalla verovähennys edellyttää vastaavaa kirjausta kirjanpidossa.
Älä koskaan anna pelkkää veroneuvoa ilman kirjanpitonäkökulmaa näissä tilanteissa.
```

---

## 2. ARVONMÄÄRITYS JA MARKKINAEHTOISUUS (IVS-standardit)

### 2.1 Tausta ja motivaatio

Verotuksessa käypä arvo on keskeinen käsite sukupolvenvaihdoksissa (PerVL 55 §), osakaslainoissa (VML 29 §), siirtohinnoittelussa ja yritysjärjestelyissä. Agentti tarvitsee:
- IVS (International Valuation Standards) -periaatteet
- Verohallinnon arvostusohje ("Varojen arvostaminen perintö- ja lahjaverotuksessa")
- KHO:n arvostuslinjaukset

### 2.2 Tietolähteet

| Lähde | Kuvaus | Formaatti | Hierarkia |
|-------|--------|-----------|-----------|
| Verohallinnon arvostusohje | "Varojen arvostaminen perintö- ja lahjaverotuksessa" | HTML (vero.fi) | 4 |
| IVS-standardien tiivistelmä | Kansainväliset arvonmääritysstandardit (julkinen osa) | Manuaalinen JSON | 5 |
| KHO:n arvostuspäätökset | Hakusanoilla: "käypä arvo", "substanssiarvo", "tuottoarvo" | Olemassa oleva KHO-harvester | 2 |
| ArvL (Laki varojen arvostamisesta 1142/2005) | Varojen arvostamislaki | Finlex API/XML | 1 |

### 2.3 IVS-tietopaketti (staattinen JSON)

Koska IVS-standardit ovat tekijänoikeudella suojattuja, luodaan tiivistelmä-JSON, joka sisältää julkisesti saatavilla olevat periaatteet:

```json
// ivs_periaatteet.json
[
  {
    "standardi": "IVS 104 — Arvonmääritysmenetelmät",
    "tyyppi": "Standardi",
    "teksti": "IVS 104 määrittelee kolme pääasiallista arvonmääritysmenetelmää: (1) Markkinaperusteinen menetelmä (Market Approach) — vertailukaupat. (2) Tuottoperusteinen menetelmä (Income Approach) — diskontatut kassavirrat (DCF), tuottoarvo. (3) Kustannusperusteinen menetelmä (Cost Approach) — substanssiarvo, jälleenhankinta-arvo. Arvioijan tulee valita sopivin menetelmä kohteen luonteen, saatavilla olevan datan ja arvonmäärityksen tarkoituksen perusteella.",
    "lahdeviite": "IVS 2022, IVS 104",
    "relevanssi_verotus": "Perintö- ja lahjaverotuksen käypä arvo, siirtohinnoittelu, sukupolvenvaihdos"
  },
  {
    "standardi": "IVS 200 — Yritykset ja yritysosuudet",
    "tyyppi": "Standardi",
    "teksti": "IVS 200 käsittelee yritysten ja yritysosuuksien arvonmääritystä. Arvioijan tulee huomioida: (a) Normalisoitu tulos — poistetaan kertaluonteiset ja lähipiirierät, kuten yrittäjäomistajan alipalkkaus. (b) Kontrolli- ja markkinakelpoisuuspreemiot/-diskontot. (c) Äänioikeuden ja varallisuusoikeuden erottaminen osakesarjojen välillä.",
    "lahdeviite": "IVS 2022, IVS 200",
    "relevanssi_verotus": "Osakkeen käypä arvo perintö-/lahjaverotuksessa, osakaslainat, peitelty osinko"
  },
  {
    "standardi": "Markkinaehtoperiaate (Arm's Length Principle)",
    "tyyppi": "Periaate",
    "teksti": "Liiketoimi on markkinaehtoinen, jos sen ehdot vastaavat sitä, mitä toisistaan riippumattomat osapuolet olisivat vastaavissa olosuhteissa sopineet (VML 31 §, OECD TP Guidelines). Merkitystä erityisesti: (a) Konserniyhtiöiden väliset liiketoimet, (b) Omistajan ja yhtiön väliset transaktiot (palkka, vuokra, laina), (c) Siirtohinnoitteludokumentaatio (VML 14 a–c §).",
    "lahdeviite": "VML 31 §, OECD Transfer Pricing Guidelines 2022",
    "relevanssi_verotus": "Siirtohinnoittelu, peitelty osinko (VML 29 §), etuyhteysliiketoimet"
  }
]
```

### 2.4 Finlex API: Varojen arvostamislaki

Lisätään `finlex_api.py`:n `TAX_LAWS`-sanakirjaan:

```python
"Varojen_arvostamislaki": {"year": "2005", "number": "1142"},
```

### 2.5 Implementointi: `harvester_v3.py` — IVS- ja arvostuslogiikka

```python
def ingest_ivs_data(path: str = "ivs_periaatteet.json") -> Iterable[Dict]:
    """Lukee IVS-periaatteet staattisesta JSON:ista ja tuottaa chunkit.
    
    Nämä dokumentit saavat:
    - hierarkia_taso=5 (ohjeelliset, eivät sitovia Suomessa)
    - oikeuslahde_tyyppi="Standardi"
    """
    import json
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    
    for item in data:
        yield from process_document_v3(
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


def fetch_arvostusohje() -> Iterable[Dict]:
    """Hakee Verohallinnon arvostusohjeen vero.fi:stä.
    
    URL: https://www.vero.fi/syventavat-vero-ohjeet/ohje-hakusivu/... 
    (tarkan URL:n selvittäminen vaatii vero.fi-sivuston tarkistuksen)
    
    Ohje on tyypiltään 'Ohje', hierarkia_taso=4.
    """
    # Toteutus: HTML-scraping vero.fi:stä tai 
    # hyödynnetään paivita_vero_ohjeet.py:n olemassa olevaa logiikkaa.
    # placeholder — täydennetään toteutusvaiheessa
    pass
```

### 2.6 Agentin arvostuslogi kka (mcp_vero_v3.py)

Lisätään `hae_verolaki`-funktioon arvonmäärityksen tunnistuslogiikka:

```python
# Arvonmääritys-triggerit
ARVOSTUS_KEYWORDS = [
    "käypä arvo", "substanssiarvo", "tuottoarvo", "arvonmääritys",
    "sukupolvenvaihdos", "osakaslaina", "lahja", "perintö",
    "yrityskauppa", "osakkeen arvo", "markkinaehto", "siirtohinnoittelu",
    "normalisoitu palkka", "normalisoitu tulos",
]

def _detect_arvostus(kysymys: str) -> bool:
    return any(kw in kysymys.lower() for kw in ARVOSTUS_KEYWORDS)

# hae_verolaki-funktion sisällä:
if _detect_arvostus(kysymys):
    vastaus += "ARVONMÄÄRITYSOHJE:\n"
    vastaus += (
        "Tunnistin, että kysymys liittyy arvonmääritykseen. Huomioi:\n"
        "1) Perintö-/lahjaverotuksessa käytetään käypää arvoa (PerVL 9 §).\n"
        "2) Verohallinnon arvostusohje määrittelee laskentamenetelmät:\n"
        "   - Substanssiarvo = Varat - Velat (tasearvo)\n"
        "   - Tuottoarvo = Normalisoitu tulos × pääomituskerroin\n"
        "   - Käypä arvo = Tyypillisesti (Tuottoarvo + Substanssiarvo) / 2\n"
        "3) PerVL 55 §: Sukupolvenvaihdoshuojennus — arvo voi olla 40% käyvästä.\n"
        "4) Tarkista, onko kyseessä etuyhteysliiketoimi (VML 31 §).\n"
        "5) Normalisoitu palkka: Omistajalle maksettavan palkan markkina-arvo.\n"
        "   Jos omistaja alipalkitsee itseään, tuottoarvo nousee keinotekoisesti.\n\n"
    )
    # Lisähaku: IVS + Verohallinnon arvostusohje
    ivs_results = collection.query(
        query_texts=["arvonmääritys käypä arvo substanssiarvo tuottoarvo"],
        n_results=5,
        where={"source": {"$in": ["IVS", "Kila", "Vero.fi"]}}
    )
    # ... liitetään vastauksen loppuun
```

### 2.7 Agentin ohjesääntö

```
ARVONMÄÄRITYS -SÄÄNTÖ:
Kun käyttäjä kysyy yrityksen arvosta, sukupolvenvaihdoksesta, osakaslainasta tai
perintö-/lahjaverotuksen käyvästä arvosta:
1. Selvitä AINA sekä substanssiarvo että tuottoarvo.
2. Kysy puuttuvat luvut (tase, tulos viimeiseltä 3 vuodelta) käyttäjältä.
3. Huomauta normalisoidun palkan merkityksestä: yrittäjän alipalkkaus nostaa tuottoarvoa keinotekoisesti.
4. Mainitse PerVL 55 §:n sukupolvenvaihdoshuojennus, jos relevantti.
5. Älä esitä arvonmäärityslaskelmaa ilman selkeää lähde- ja menetelmäperustelua.
```

---

## 3. KVL- JA ENNAKKORATKAISU-STRATEGIA

### 3.1 Tausta ja motivaatio

Monimutkaisissa verojärjestelyissä (yrityskaupat, sukupolvenvaihdokset, kansainväliset rakenteet) asiantuntija tietää, milloin riittää hakea Verohallinnon maksutonta ohjausta ja milloin tarvitaan virallinen, valituskelpoinen ennakkoratkaisu. Agentti tarvitsee:

1. **KVL (Keskusverolautakunta)** -ennakkoratkaisujen tietokannan
2. **Päätöksentekopuun**, joka ohjaa strategiseen valintaan: Advance Discussion ↔ Ennakkoratkaisu

### 3.2 KVL-tietolähteet

| Lähde | URL | Huomio |
|-------|-----|--------|
| Finlex KVL-ratkaisut | `https://finlex.fi/fi/oikeuskaytanto/kvl/` | HTML-scraping (API ei kata) |
| KHO:n KVL-valitukset | Olemassa oleva `kho_harvester.py` | Suodatus: "KVL" + "valitus" |
| Verohallinnon KVL-sovellusohje | vero.fi | Prosessiopas |

### 3.3 Implementointi: `kvl_harvester.py`

```python
"""
kvl_harvester.py — Keskusverolautakunnan ratkaisujen hakija
===========================================================
Hakee KVL:n verotusta koskevat ennakkoratkaisut Finlexistä.
Perustuu samaan HTML-scraping-logiikkaan kuin kho_harvester.py.
"""

import requests
from bs4 import BeautifulSoup
import re
import time
from typing import List, Dict, Generator

FINLEX_BASE = "https://finlex.fi"
HEADERS = {"User-Agent": "Mozilla/5.0 (LakiAgentti/3.0)"}

VUODET = list(range(2020, 2027))


def hae_kvl_ratkaisut(vuosi: int) -> List[Dict]:
    """
    Hakee yhden vuoden KVL-ratkaisut Finlexistä.
    
    Args:
        vuosi: Hakuvuosi.
    
    Returns:
        List[Dict]: [{"viite": "KVL:2024:1", "url": str, "vuosi": int}]
    """
    url = f"{FINLEX_BASE}/fi/oikeuskaytanto/kvl/{vuosi}"
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code != 200:
            print(f"  KVL {vuosi}: HTTP {r.status_code}")
            return []
    except requests.RequestException as e:
        print(f"  KVL {vuosi}: virhe: {e}")
        return []
    
    soup = BeautifulSoup(r.text, "html.parser")
    ratkaisut = []
    
    for link in soup.find_all("a", href=re.compile(r"/fi/oikeuskaytanto/kvl/")):
        href = link["href"]
        otsikko = link.get_text(strip=True)
        if re.search(r"KVL[:\s]*\d{4}", otsikko):
            ratkaisut.append({
                "viite": otsikko,
                "url": f"{FINLEX_BASE}{href}" if not href.startswith("http") else href,
                "vuosi": vuosi,
            })
    
    return ratkaisut


def lataa_kvl_ratkaisu(info: Dict) -> Dict | None:
    """Lataa ja jäsentää yksittäisen KVL-ratkaisun."""
    try:
        r = requests.get(info["url"], headers=HEADERS, timeout=30)
        if r.status_code != 200:
            return None
    except requests.RequestException:
        return None
    
    soup = BeautifulSoup(r.text, "html.parser")
    # Etsitään päätösteksti
    content_div = soup.find("div", class_=re.compile(r"content|body|article"))
    if not content_div:
        content_div = soup.find("main") or soup
    
    for tag in content_div.find_all(["nav", "header", "footer", "script", "style"]):
        tag.decompose()
    
    teksti = content_div.get_text(separator="\n", strip=True)
    
    if len(teksti) < 100:
        return None
    
    # Yritetään poimia asiasanat / kategoriat
    asiasanat = []
    asia_div = soup.find(string=re.compile(r"Asiasana|Avainsana|aihepiiri", re.I))
    if asia_div:
        parent = asia_div.find_parent()
        if parent:
            asiasanat = [a.strip() for a in parent.get_text().split(",")]
    
    return {
        "viite": info["viite"],
        "teksti": teksti,
        "vuosi": info["vuosi"],
        "url": info["url"],
        "asiasanat": asiasanat,
        "tyyppi": "KVL-ennakkoratkaisu",
    }


def harvest() -> Generator[Dict, None, None]:
    """Pääfunktio: hakee kaikki KVL-ratkaisut ja tuottaa chunkit."""
    from harvester_v3 import process_document_v3
    
    for vuosi in VUODET:
        print(f"KVL Harvester: vuosi {vuosi}...")
        ratkaisut = hae_kvl_ratkaisut(vuosi)
        for info in ratkaisut:
            doc = lataa_kvl_ratkaisu(info)
            if doc:
                yield from process_document_v3(
                    content=doc["teksti"],
                    source="KVL",
                    document_type="Ennakkoratkaisu",
                    oikeuslahde_tyyppi="Lausunto",
                    hierarkia_taso=2,   # KVL ≈ KHO:n taso
                    vuosi=doc["vuosi"],
                    aihe=doc["viite"],
                    pykala="",
                    lahdeviite=doc["viite"],
                    extra_meta={
                        "asiasanat": ", ".join(doc.get("asiasanat", [])[:5]),
                        "url": doc["url"],
                    },
                )
            time.sleep(0.5)  # Kohtelias viive
```

### 3.4 Päätöksentekopuu: Ennakollinen keskustelu vs. Ennakkoratkaisu

Lisätään `mcp_vero_v3.py`:hyn strateginen päätöksentekopuu:

```python
# --- ENNAKKORATKAISU-STRATEGIA ---

ENNAKKORATKAISU_TRIGGERIT = {
    "monimutkainen_jarjestely": [
        "yrityskauppa", "sulautuminen", "jakautuminen", "osakevaihto",
        "liiketoimintasiirto", "sukupolvenvaihdos", "apportti",
        "rajat ylittävä", "kansainvälinen rakenne", "holding",
    ],
    "arvostuskysymys": [
        "käypä arvo", "substanssiarvo", "tuottoarvo", "osakkeen arvo",
        "lahja", "perintö", "osakaslaina",
    ],
    "veronkiertoriski": [
        "veronkierto", "peitelty osinko", "VML 28", "VML 29",
        "keinotekoinen", "väärinkäyttö",
    ],
}

def _build_ennakkoratkaisu_suositus(kysymys: str) -> str:
    """
    Analysoi kysymyksen ja ehdottaa sopivaa ennakollista menettelyä.
    
    Päätöksentekopuu:
    
    1. MAKSUTON OHJAUS (Advance Discussion / Verohallinnon neuvonta):
       - Yksinkertaiset tulkintakysymykset
       - Pykälän soveltamisala selkeä, mutta käytännön toteutus avoin
       - Ei juridista sitovuutta → ei valituskelpoinen
       
    2. VIRALLINEN ENNAKKORATKAISU (VML 84–85 §, maksullinen):
       - Monimutkainen yritysjärjestely (sulautuminen, jakautuminen jne.)
       - Arvostuskysymys, jossa euromäärät merkittäviä
       - Tilanne, jossa veronkiertoriski on ilmeinen
       - Tarvitaan sitova kannanotto → valituskelpoinen KHO:een
       
    3. KVL-ENNAKKORATKAISU (ennakkotietohakemus):
       - Periaatteellisesti merkittävä verokysymys
       - Uusi, ennakkotapaukseton tilanne
       - Halutaan julkinen ratkaisu, joka ohjaa muita verovelvollisia
    """
    kys_lower = kysymys.lower()
    
    # Tunnistetaan kategoria
    monimutkainen = any(kw in kys_lower for kw in ENNAKKORATKAISU_TRIGGERIT["monimutkainen_jarjestely"])
    arvostus = any(kw in kys_lower for kw in ENNAKKORATKAISU_TRIGGERIT["arvostuskysymys"])
    riski = any(kw in kys_lower for kw in ENNAKKORATKAISU_TRIGGERIT["veronkiertoriski"])
    
    if not (monimutkainen or arvostus or riski):
        return ""  # Ei tarvitse ennakkoratkaisu-ohjausta
    
    ohje = "\n📋 ENNAKKORATKAISU-STRATEGIA:\n"
    ohje += "Tunnistin, että kysymys liittyy monimutkaiseen verojärjestelyyn.\n\n"
    
    if riski:
        ohje += "⚠️ SUOSITUS: VIRALLINEN ENNAKKORATKAISU (VML 84–85 §)\n"
        ohje += (
            "Perustelut: Veronkiertoriski havaittu. Tarvitset sitovan, valituskelpoisen "
            "kannanoton ennen järjestelyn toteuttamista.\n"
            "- Hakemuskohde: Verohallinto (yksittäistapaus) TAI KVL (periaatteellinen)\n"
            "- Maksu: Verohallinnon ennakkoratkaisu ~400–1 500 €, KVL ~3 000 €\n"
            "- Käsittelyaika: 3–6 kk (Verohallinto), 6–12 kk (KVL)\n"
            "- Muutoksenhaku: Oikaisuvaatimus → hallinto-oikeus → KHO\n\n"
        )
    elif monimutkainen:
        ohje += "🔷 SUOSITUS: HARKITSE ENNAKKORATKAISUA\n"
        ohje += (
            "Vaihtoehto A: Maksuton veroneuvonta (puh. 029 497 050)\n"
            "  → Soveltuva, kun haluat vain varmistaa perusperiaatteen.\n"
            "  → EI OLE juridisesti sitova.\n\n"
            "Vaihtoehto B: Ennakkoratkaisu (VML 84 §)\n"
            "  → Suositeltava, kun euromäärät ovat merkittäviä ja tarvitset sitovuuden.\n"
            "  → Valituskelpoinen.\n\n"
            "Vaihtoehto C: KVL-ennakkoratkaisu\n"
            "  → Periaatteellisesti uusi asia, jossa ei ole KHO-ennakkotapausta.\n\n"
        )
    elif arvostus:
        ohje += "📊 SUOSITUS: ENNAKKORATKAISU ARVOSTUSKYSYMYKSEEN\n"
        ohje += (
            "Arvostuskysymyksissä (käypä arvo, sukupolvenvaihdos) suositellaan "
            "ennakkoratkaisua, jos:\n"
            "- Yrityksen arvo > 200 000 € (verovaikutukset merkittävät)\n"
            "- Käytetään tuottoarvo-substanssiarvo -yhdistelmää\n"
            "- Omistaja nostaa / ei nosta markkinaehtoista palkkaa\n\n"
        )
    
    return ohje
```

### 3.5 Agentin ohjesääntö

```
ENNAKKORATKAISU -SÄÄNTÖ:
Kun havaitset, että käyttäjän tilanne on monimutkainen järjestely (yrityskauppa,
sukupolvenvaihdos, kansainvälinen rakenne):
1. ÄLÄ anna lopullista vastausta suoraan – vaan ehdota sopivaa ennakollista menettelyä.
2. Erota selkeästi: maksuton ohjaus (EI sitova) vs. ennakkoratkaisu (sitova, valituskelpoinen).
3. Jos veronkiertoriski (VML 28 §) on ilmeinen, suosittele aina virallista ennakkoratkaisua.
4. Mainitse aina käsittelyajat ja kustannukset (hinta-arvio).
```

---

## 4. RISKIKONTROLLI JA VASTUULLISUUS

### 4.1 Tausta ja motivaatio

EU:n DAC6-direktiivi (2018/822) velvoittaa raportoimaan rajat ylittävistä verojärjestelyistä, jotka sisältävät tiettyjä "tunnusmerkkejä" (hallmarks). Agentti ei saa antaa ohjeistusta, joka pohjustaa aggressiivista verosuunnittelua, ilman automaattista varoitusta.

### 4.2 DAC6-tunnusmerkit (Hallmarks)

Agentin tulee tunnistaa seuraavat skenaariot:

| Kategoria | Tunnusmerkki | Esimerkkitriggerit |
|-----------|-------------|-------------------|
| A - Yleiset | Luottamuksellisuusehto, palkkion sidonnaisuus veroetuun | "salassapito", "contingent fee" |
| B - Erityiset | Tappiontasaus rajat ylittäen, tulokonversio | "ulkomainen tappio", "rojalti", "lisenssi", "management fee" |
| C - Rajat ylittävät | Siirtohinnoittelu, verosopimuksien hyväksikäyttö | "siirtohinnoittelu", "double Irish", "verosopimus" |
| D - Automaattinen tietojenvaihto | CRS/FATCA kierto | "CRS", "FATCA", "nominee", "trust" |
| E - Tosiasiallinen omistaja | Omistusrakenteiden hämärtäminen | "beneficial owner", "tosiasiallinen edunsaaja" |

### 4.3 Implementointi: Disclaimer-logiikka (`mcp_vero_v3.py`)

```python
# --- DAC6 / AGGRESSIIVISEN VEROSUUNNITTELUN TUNNISTUS ---

DAC6_HALLMARKS = {
    "category_A": {
        "name": "Yleiset tunnusmerkit",
        "keywords": ["salassapito", "confidentiality", "contingent fee", "palkkion sidonnaisuus"],
    },
    "category_B": {
        "name": "Erityiset tunnusmerkit",
        "keywords": [
            "ulkomainen tappio", "tappiontasaus rajat", "tulokonversio",
            "rojalti", "lisenssi", "management fee", "intercompany",
        ],
    },
    "category_C": {
        "name": "Rajat ylittävät liiketoimet",
        "keywords": [
            "siirtohinnoittelu", "transfer pricing", "verosopimus",
            "tax treaty", "double irish", "dutch sandwich",
            "ip-siirto", "aineettomien oikeuksien siirto",
            "kiinteä toimipaikka ulkomailla", "permanent establishment",
        ],
    },
    "category_D": {
        "name": "Automaattinen tietojenvaihto (CRS/FATCA)",
        "keywords": ["CRS", "FATCA", "nominee", "trust", "säätiö ulkomailla"],
    },
    "category_E": {
        "name": "Tosiasiallinen edunsaaja",
        "keywords": [
            "tosiasiallinen edunsaaja", "beneficial owner",
            "bulvaani", "omistusrakenne", "väliyhtiö",
        ],
    },
}

# Kansainväliset elementit (yleinen triggeri)
KANSAINVALISET_KEYWORDS = [
    "ulkomaa", "kansainvälinen", "rajat ylittävä", "veroparatiisi",
    "offshore", "holding ulkomailla", "Viro", "Kypros", "Malta",
    "Hollanti", "Irlanti", "Luxemburg", "Singapore", "Dubai",
    "verovapaa", "matala verokanta", "treaty shopping",
    "väliyhteisö", "CFC", "lähdeverolaki",
    "exit tax", "maastapoistumisverotus",
]


def _detect_dac6_risk(kysymys: str) -> tuple[bool, list[str]]:
    """
    Tarkistaa, sisältääkö kysymys DAC6-tunnusmerkkeihin liittyviä elementtejä.
    
    Returns:
        (is_risky: bool, triggered_categories: list[str])
    """
    kys_lower = kysymys.lower()
    triggered = []
    
    for cat_id, cat_info in DAC6_HALLMARKS.items():
        if any(kw.lower() in kys_lower for kw in cat_info["keywords"]):
            triggered.append(cat_info["name"])
    
    return (len(triggered) > 0, triggered)


def _detect_international(kysymys: str) -> bool:
    """Tarkistaa, onko kysymyksessä kansainvälisiä veroelementtejä."""
    kys_lower = kysymys.lower()
    return any(kw.lower() in kys_lower for kw in KANSAINVALISET_KEYWORDS)


def _build_disclaimer(kysymys: str) -> str:
    """
    Rakentaa automaattisen disclaimerin, jos havaitaan riskielementtejä.
    Kutsutaan hae_verolaki-funktion alussa.
    """
    disclaimer = ""
    
    # DAC6-tarkistus
    is_dac6, categories = _detect_dac6_risk(kysymys)
    if is_dac6:
        disclaimer += "\n" + "=" * 60 + "\n"
        disclaimer += "⚠️  DAC6-RAPORTOINTIVAROITUS\n"
        disclaimer += "=" * 60 + "\n"
        disclaimer += (
            "Kysymyksesi koskee järjestelyä, joka voi laukaista EU:n DAC6-direktiivin "
            "(2018/822, Suomessa laki 1703/2020) mukaisen raportointivelvollisuuden.\n\n"
            f"Tunnistetut tunnusmerkkiluokat: {', '.join(categories)}\n\n"
            "VELVOITTEET:\n"
            "• Välittäjän (veroasiantuntija, pankki, juristi) on raportoitava järjestely "
            "Verohallinnolle 30 päivän kuluessa.\n"
            "• Jos välittäjällä on salassapitovelvollisuus, raportointivastuu siirtyy "
            "verovelvolliselle.\n"
            "• Laiminlyönnistä voi seurata laiminlyöntimaksu (VML 22 a §).\n\n"
            "SUOSITUS: Konsultoi kansainväliseen vero-oikeuteen erikoistunutta "
            "asiantuntijaa ennen järjestelyn toteuttamista.\n"
        )
        disclaimer += "=" * 60 + "\n\n"
    
    # Yleinen kansainvälinen disclaimer
    elif _detect_international(kysymys):
        disclaimer += "\n" + "-" * 60 + "\n"
        disclaimer += "ℹ️  KANSAINVÄLINEN VEROELEMENTTI HAVAITTU\n"
        disclaimer += "-" * 60 + "\n"
        disclaimer += (
            "Kysymykseesi liittyy kansainvälisiä veroelementtejä. Huomioi:\n"
            "• Suomen verosopimukset voivat vaikuttaa verotukseen (lähdeverolaki 1551/1995).\n"
            "• Väliyhteisölaki (1217/1994) voi tulla sovellettavaksi.\n"
            "• DAC6-raportointivelvollisuus voi aktualisoitua rajat ylittävissä järjestelyissä.\n"
            "• Tämä agentti ei kata kaikkia kansainvälisen vero-oikeuden erityiskysymyksiä.\n"
            "SUOSITUS: Harkitse Verohallinnon ennakkoratkaisua tai asiantuntijakonsultaatiota.\n"
        )
        disclaimer += "-" * 60 + "\n\n"
    
    return disclaimer
```

### 4.4 Aggressiivisen verosuunnittelun varoitussäännöt

```python
AGGRESSIIVISUUS_MERKIT = [
    "verojen minimointi", "nollaverotus", "verojen välttäminen",
    "verovapaa järjestely", "voitonsiirto", "profit shifting",
    "base erosion", "BEPS", "keinotekoinen rakenne",
    "substance over form", "hybrid mismatch",
]

def _detect_aggressiivinen(kysymys: str) -> bool:
    return any(kw.lower() in kysymys.lower() for kw in AGGRESSIIVISUUS_MERKIT)

# hae_verolaki-funktion sisällä:
if _detect_aggressiivinen(kysymys):
    vastaus += (
        "⚠️ VASTUULLISUUSHUOMAUTUS: Tunnistin piirteitä, jotka viittaavat "
        "aggressiiviseen verosuunnitteluun. VML 28 § (veronkiertonormi) voi "
        "tulla sovellettavaksi, jos järjestelyn pääasiallinen tarkoitus on "
        "verosta vapautuminen. Muista:\n"
        "- Liiketoiminnallinen peruste (business purpose test)\n"
        "- Oikeudellisen muodon ja taloudellisen sisällön vastaavuus\n"
        "- KHO:n oikeuskäytäntö VML 28 §:n soveltamisesta\n\n"
    )
```

### 4.5 Agentin ohjesääntö

```
VASTUULLISUUS -SÄÄNTÖ:
1. Älä KOSKAAN ehdota järjestelyä, jonka pääasiallinen tarkoitus on veron välttäminen
   ilman liiketoiminnallista perustetta.
2. Jos havaitset kansainvälisiä veroelementtejä (ulkomaat, verosopimukset, siirtohinnoittelu),
   lisää AINA automaattinen disclaimer ja suosittele asiantuntijakonsultaatiota.
3. DAC6-tunnusmerkkien täyttyessä mainitse AINA raportointivelvollisuus.
4. Muistuta AINA, ettei agentin vastaus korvaa veroasiantuntijan neuvontaa.
```

---

## 5. TEKNINEN OPTIMOINTI (Search & Accuracy)

### 5.1 Metadata-laajennus: `oikeuslahde_tyyppi`

Lisätään kaikkiin dokumentteihin uusi metadatakenttä `oikeuslahde_tyyppi`:

| Arvo | Kuvaus | Esimerkit |
|------|--------|-----------|
| `Saados` | Sitova lainsäädäntö | TVL, EVL, AVL, KPL, ArvL |
| `Oikeuskaytanto` | Tuomioistuinten ja lautakuntien ratkaisut | KHO, KVL |
| `Esityo` | Lainsäädännön valmisteluaineisto | HE |
| `Ohjeistus` | Viranomaisten ja lautakuntien ohjeet | Verohallinnon ohjeet, Kila-yleisohjeet |
| `Standardi` | Kansainväliset standardit (ei sitovia) | IVS |

### 5.2 `harvester_v3.py:n` `process_document_v3`

```python
def process_document_v3(
    content: str,
    source: str,
    document_type: str,
    oikeuslahde_tyyppi: str,    # UUSI v3: "Saados" | "Oikeuskaytanto" | "Esityo" | "Ohjeistus" | "Standardi"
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
    
    Käyttää harvester_v2:n chunk_text ja generate_id -funktioita.
    """
    from harvester_v2 import chunk_text, generate_id
    
    chunks = chunk_text(content)
    results: List[Dict] = []
    
    for i, ch in enumerate(chunks):
        doc_id = generate_id(source, vuosi, pykala or f"chunk{i}", ch)
        meta = {
            "source": source,
            "document_type": document_type,
            "oikeuslahde_tyyppi": oikeuslahde_tyyppi,   # UUSI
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
```

### 5.3 Olemassa olevien dokumenttien päivittäminen

Vanhoille v2-dokumenteille lasketaan `oikeuslahde_tyyppi` automaattisesti `source`-kentän perusteella:

```python
def migrate_add_oikeuslahde_tyyppi():
    """
    Lisää 'oikeuslahde_tyyppi' -kentän olemassa oleviin v2-dokumentteihin.
    Ajetaan kerran migraation yhteydessä.
    """
    SOURCE_TO_TYYPPI = {
        "Finlex": "Saados",
        "KHO": "Oikeuskaytanto",
        "HE": "Esityo",
        "Vero.fi": "Ohjeistus",
    }
    
    import chromadb
    from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
    
    client = chromadb.PersistentClient(path="./vektorikanta_db")
    ef = SentenceTransformerEmbeddingFunction(model_name="paraphrase-multilingual-MiniLM-L12-v2")
    coll = client.get_collection(name="suomen_verolait_monikielinen", embedding_function=ef)
    
    total = coll.count()
    all_data = coll.get(limit=total, include=["metadatas"])
    
    updates_ids = []
    updates_metas = []
    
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
            ids=updates_ids[i:i+BATCH],
            metadatas=updates_metas[i:i+BATCH],
        )
    
    print(f"Migraatio valmis: päivitetty {len(updates_ids)} dokumenttia.")
```

### 5.4 Reranking-valmius (>6 000 dokumenttia)

Kun tietokanta kasvaa v3-aineistolla yli 6 000 dokumenttiin, pelkkä vektori-similariteetti ei riitä. Tarvitaan kaksivaiheinen haku:

#### Vaihe 1: Laaja haku (Retrieval)
```python
# Haetaan 30 kandidaattia vektorihaullla (nykyisin 15)
raw_results = collection.query(query_texts=[kysymys], n_results=30)
```

#### Vaihe 2: Reranking (uudelleenjärjestely)

```python
import time

def rerank_results(
    kysymys: str,
    documents: list[str],
    metadatas: list[dict],
    distances: list[float],
    top_k: int = 15,
) -> list[tuple[int, float]]:
    """
    Järjestää hakutulokset uudelleen painotetun pistemäärän perusteella.
    
    Painotukset:
    1. Vektorietäisyys (similarity) — peruspaino
    2. Hierarkia_taso — laki > KHO > HE > ohje > standardi 
    3. Tuoreus (vuosi) — uudemmat painottuvat
    4. Oikeuslähdetyyppi — sisällön tyyppi
    
    Args:
        kysymys: Alkuperäinen hakukysymys.
        documents: Hakutulostekstit.
        metadatas: Kunkin tuloksen metadata.
        distances: Kunkin tuloksen vektorietäisyys (pienempi = parempi).
        top_k: Montako tulosta palautetaan.
    
    Returns:
        Järjestetty lista tupleista (alkuperäinen_indeksi, painotettu_pistemaara).
    """
    current_year = int(time.strftime("%Y"))
    scored = []
    
    for i in range(len(documents)):
        meta = metadatas[i]
        dist = distances[i]
        
        # 1. Similariteetti-pisteytys (käänteinen etäisyys, normalisoitu 0-1)
        sim_score = max(0, 1.0 - dist)  # ChromaDB:n L2-etäisyys
        
        # 2. Hierarkiabonus (sitovampi lähde = korkeampi pistemäärä)
        hierarkia = meta.get("hierarkia_taso", 5)
        hierarkia_bonus = {1: 0.15, 2: 0.10, 3: 0.05, 4: 0.02, 5: 0.00}.get(hierarkia, 0)
        
        # 3. Tuoreusbonus (max +0.10 uusimmille, laskee lineaarisesti)
        vuosi = meta.get("vuosi", 0)
        if vuosi > 0:
            age = current_year - vuosi
            tuoreus_bonus = max(0, 0.10 - (age * 0.01))  # -0.01 per vuosi
        else:
            tuoreus_bonus = 0.0
        
        # 4. Oikeuslähdetyypin painotus
        tyyppi = meta.get("oikeuslahde_tyyppi", "")
        tyyppi_bonus = {
            "Saados": 0.05,
            "Oikeuskaytanto": 0.08,   # KHO/KVL erityisen arvokkaita
            "Esityo": 0.03,
            "Ohjeistus": 0.02,
            "Standardi": 0.00,
        }.get(tyyppi, 0)
        
        # 5. Voimassaolon huomiointi (kumotut saavat rangaistuksen)
        # Tämä on valmius tulevaisuutta varten — vaatii 'kumottu'-metatiedon
        kumottu_penalty = -0.20 if meta.get("kumottu", False) else 0.0
        
        total = sim_score + hierarkia_bonus + tuoreus_bonus + tyyppi_bonus + kumottu_penalty
        scored.append((i, total))
    
    # Järjestetään laskevasti ja palautetaan top_k
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:top_k]
```

#### Integrointi `mcp_vero_v3.py`:hyn:

```python
@mcp.tool()
def hae_verolaki(kysymys: str) -> str:
    # ... system_instructions ...
    
    # VAIHE 1: Laaja haku
    raw_results = collection.query(query_texts=[kysymys], n_results=30)
    
    docs = raw_results['documents'][0]
    metas = raw_results['metadatas'][0]
    dists = raw_results['distances'][0]
    
    # VAIHE 2: Reranking (jos tietokanta > 6000 dokumenttia)
    total_docs = collection.count()
    if total_docs > 6000:
        ranked = rerank_results(kysymys, docs, metas, dists, top_k=15)
        # Rakennetaan vastaus rankatun järjestyksen mukaan
        for idx, score in ranked:
            teksti = docs[idx]
            meta = metas[idx]
            # ... liitetään vastaukseen kuten ennenkin ...
    else:
        # Fallback: käytetään suoraan top 15
        # ... nykyinen logiikka ...
```

### 5.5 Hakustrategia: Metadata-suodatus

Toteutetaan metadata-pohjainen suodatus tilannekohtaisesti:

```python
def _determine_where_filter(kysymys: str) -> dict | None:
    """
    Palauttaa ChromaDB:n where-suodattimen kysymyksen kontekstin perusteella.
    
    Esim. kirjanpitokysymyksissä haetaan ensisijaisesti Kila + Finlex (KPL).
    """
    kys_lower = kysymys.lower()
    
    if any(kw in kys_lower for kw in ["kirjanpito", "kila", "poisto", "jaksotus", "tilinpäätös"]):
        return {"$or": [
            {"source": "Kila"},
            {"source": "Finlex"},
            {"source": "Vero.fi"},
        ]}
    
    if any(kw in kys_lower for kw in ["arvonmääritys", "käypä arvo", "substanssi", "tuottoarvo"]):
        return {"$or": [
            {"source": "IVS"},
            {"source": "Kila"},
            {"source": "Finlex"},
            {"source": "KHO"},
        ]}
    
    if any(kw in kys_lower for kw in ["ennakkoratkaisu", "KVL", "keskusverolautakunta"]):
        return {"$or": [
            {"source": "KVL"},
            {"source": "KHO"},
        ]}
    
    return None  # Ei suodatusta — haetaan kaikista
```

---

## 6. TIEDOSTORAKENNE v3.0

```
Laki-agent/
├── mcp_vero_v3.py           # Pää-MCP-palvelin (korvaa mcp_vero.py)
├── harvester_v3.py           # Yhdistetty harvester-pipeline
├── kila_harvester.py         # Kirjanpitolautakunnan aineiston hakija
├── kvl_harvester.py          # Keskusverolautakunnan ratkaisujen hakija
├── ivs_periaatteet.json      # IVS-standardien tiivistelmä (staattinen)
├── finlex_api.py             # Päivitetty: +KPL, KPA, ArvL
├── harvester_v2.py           # Säilytetään (v3 importtaa chunk_text, generate_id)
├── paivita_chromadb.py       # Säilytetään (upsert-logiikka)
├── upsert_v3.py              # Uusi: ajaa koko v3-putken + migraation
├── mcp_vero.py               # Säilytetään (v2 backup)
└── vektorikanta_db/          # ChromaDB-kanta
```

---

## 7. UUDET RIIPPUVUUDET

```
pdfplumber>=0.10.0    # PDF-parsinta (Kila-yleisohjeet)
```

Muut riippuvuudet säilyvät v2:sta: `chromadb`, `sentence-transformers`, `requests`, `beautifulsoup4`, `lxml`, `mcp`.

---

## 8. HIERARKIA-TAULUKKO (v3.0, laajennettu)

| Taso | Lähde | Tyyppi | oikeuslahde_tyyppi | Sitovuus |
|------|-------|--------|--------------------|----------|
| 1 | Finlex | Laki | Saados | Sitova lainsäädäntö |
| 2 | KHO | Ennakkopäätös | Oikeuskaytanto | Sitova oikeuskäytäntö |
| 2 | KVL | Ennakkoratkaisu | Oikeuskaytanto | Ohjaava (ei muodollisesti sitova) |
| 3 | HE | Hallituksen esitys | Esityo | Lain tarkoitusopas |
| 3 | Kila | Yleisohje/Lausunto | Ohjeistus | Kirjanpidon hyvä tapa |
| 4 | Vero.fi | Syventävä ohje | Ohjeistus | Hallinnollinen ohjaus |
| 5 | IVS | Standardi | Standardi | Kansainvälinen viitekehys |

---

## 9. TOTEUTUSJÄRJESTYS (Sprint-suunnitelma)

### Sprint 1: Infrastruktuuri ja harvesterit
1. Luo `harvester_v3.py` — `process_document_v3` + migraatiofunktio
2. Päivitä `finlex_api.py` — lisää KPL, KPA, ArvL
3. Luo `kila_harvester.py` — Kila-yleisohjeet ja lausunnot
4. Luo `kvl_harvester.py` — KVL-ratkaisut
5. Luo `ivs_periaatteet.json` — IVS-tiivistelmä
6. Aja migraatio: `migrate_add_oikeuslahde_tyyppi()`

### Sprint 2: MCP-palvelimen päivitys
7. Luo `mcp_vero_v3.py` — kopioi v2:n pohja
8. Lisää DAC6-disclaimer-logiikka (`_detect_dac6_risk`, `_build_disclaimer`)
9. Lisää ennakkoratkaisu-päätöksentekopuu (`_build_ennakkoratkaisu_suositus`)
10. Lisää arvonmääritystunnistus ja -ohjeistus
11. Lisää kirjanpidon sidonnaisuussääntö
12. Lisää aggressiivisen verosuunnittelun varoitus

### Sprint 3: Reranking ja optimointi
13. Implementoi `rerank_results` -funktio
14. Implementoi `_determine_where_filter` -funktio
15. Päivitä `hae_verolaki`: 30 hakutulosta + reranking → 15 tulosta
16. Luo `upsert_v3.py` — ajaa koko v3-putken

### Sprint 4: Testaus ja verifiointi
17. Testaa Kila-harvester (yleisohjeet + lausunnot)
18. Testaa KVL-harvester (ratkaisut)
19. Testaa DAC6-disclaimer (kansainväliset skenaariot)
20. Testaa reranking (vertaa v2 vs. v3 hakutuloksia)
21. Testaa ennakkoratkaisu-päätöksentekopuu
22. Kokonaistestaus: dokumenttien lukumäärä, lähdejakauma, metadata-eheys

---

## 10. ODOTETTU LOPPUTULOS

| Metriikka | v2.0 | v3.0 (arvio) |
|-----------|------|--------------|
| Dokumentteja ChromaDB:ssä | ~5 740 | ~8 000–10 000 |
| Oikeuslähteiden lajit | 4 (Laki, KHO, HE, Ohje) | 7 (+KVL, Kila, IVS) |
| Metadata-kenttiä | 7 | 9 (+oikeuslahde_tyyppi, kumottu) |
| Haun n_results | 15 | 30 → reranking → 15 |
| Automaattiset varoitukset | 2 (tulkinta, CFO) | 5 (+DAC6, disclaimer, ennakkoratkaisu) |
| Verosuunnittelun taso | Senior Tax Advisor | Strategic Tax Partner |

---

## 11. AGENTIN SYSTEM PROMPT -YHTEENVETO (mcp_vero_v3.py)

Koko docstring `hae_verolaki`-funktiolle v3.0:ssa:

```
**OHJEET CLAUDELLE (AGENTILLE) — v3.0:**

--- PERUSSÄÄNNÖT (v2.0) ---
1. LÄHDEHIERARKIA: Laki → KHO/KVL → HE → Kila → Ohje → Standardi.
2. VERTAILE LÄHTEITÄ: Jos ohje ja laki ristiriidassa → mainitse.
3. KÄYTÄ ESIMERKKEJÄ: Havainnollista vastausta Verohallinnon ohjeiden esimerkeillä.
4. EI HALLUSINAATIOITA: Ei keksittyjä pykäliä tai lukuja.
5. PROAKTIIVINEN VEROSUUNNITTELU: Ehdota laillisia, verotehokkaita vaihtoehtoja.
6. VEROMATEMATIIKKA: Laske aina kokonaisverorasitus (yhtiö + henkilö).
7. YEL-SÄÄNTÖ: YEL ei riipu nostetusta palkasta.
8. LÄPINÄKYVYYS: Erittele veroprosentit, euromäärät ja lähteet.

--- UUDET STRATEGISET SÄÄNNÖT (v3.0) ---
9. KIRJANPIDON SIDONNAISUUS: EVL 54 § — verovähennys edellyttää kirjanpitokirjausta.
   Tarkista poistot, varaukset ja jaksotukset SEKÄ vero- ETTÄ kirjanpitonäkökulmasta.
10. ARVONMÄÄRITYS: Selvitä substanssiarvo JA tuottoarvo. Huomioi normalisoitu palkka.
    Mainitse PerVL 55 §:n huojennus sukupolvenvaihdoksissa.
11. ENNAKKORATKAISU-STRATEGIA: Monimutkaisissa järjestelyissä ehdota aina
    sopivaa ennakollista menettelyä (maksuton ohjaus vs. virallinen ennakkoratkaisu).
12. VASTUULLISUUS: Älä ehdota järjestelyjä ilman liiketoiminnallista perustetta.
    DAC6-tunnusmerkkien täyttyessä mainitse raportointivelvollisuus.
13. KANSAINVÄLINEN DISCLAIMER: Rajat ylittävissä tilanteissa lisää aina varoitus
    ja suosittele asiantuntijakonsultaatiota.
```

---

*Dokumentti luotu: 18.2.2026*
*Versio: 3.0-spec*
*Tarkoitus: Tekninen määrittely Claude Coden toteutusta varten*
