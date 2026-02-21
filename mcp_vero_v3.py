"""
MCP Server for Laki-agent (VeroAgentti) — v3.0 PRO+ Strateginen versio
======================================================================
Yhdistää Claude Desktopin laajaan verotietokantaan (~8 000+ dokumenttia).
Sisältää: Lait, HE:t, KHO-päätökset, KVL-ennakkoratkaisut, Kila-ohjeet,
IVS-standardit ja syventävät vero-ohjeet.

v3.0 uudet ominaisuudet:
- DAC6-raportointivaroitus (aggressiivisen verosuunnittelun tunnistus)
- Ennakkoratkaisu-strategia (päätöksentekopuu)
- Arvonmäärityksen tunnistus ja ohjeistus
- Kirjanpidon sidonnaisuussääntö (EVL 54 §)
- Reranking-pisteytys (hierarkia, tuoreus, oikeuslähdetyyppi)
- Metadata-suodatus kontekstin perusteella
"""

import os
import re
import time
from mcp.server.fastmcp import FastMCP
import chromadb
from chromadb.utils import embedding_functions

# ============================================================================
# 1. Alustetaan FastMCP-palvelin
# ============================================================================
mcp = FastMCP("VeroAgentti")

# 2. Yhdistetään ChromaDB-kantaan
_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vektorikanta_db")
chroma_client = chromadb.PersistentClient(
    path=_DB_PATH
)
multi_ef = embedding_functions.SentenceTransformerEmbeddingFunction(
    model_name="paraphrase-multilingual-MiniLM-L12-v2"
)
collection = chroma_client.get_collection(
    name="suomen_verolait_monikielinen",
    embedding_function=multi_ef,
)

# ============================================================================
# DAC6 / AGGRESSIIVISEN VEROSUUNNITTELUN TUNNISTUS
# ============================================================================

DAC6_HALLMARKS = {
    "category_A": {
        "name": "Yleiset tunnusmerkit",
        "keywords": [
            "salassapito", "confidentiality", "contingent fee",
            "palkkion sidonnaisuus",
        ],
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

KANSAINVALISET_KEYWORDS = [
    "ulkomaa", "kansainvälinen", "rajat ylittävä", "veroparatiisi",
    "offshore", "holding ulkomailla", "Viro", "Kypros", "Malta",
    "Hollanti", "Irlanti", "Luxemburg", "Singapore", "Dubai",
    "verovapaa", "matala verokanta", "treaty shopping",
    "väliyhteisö", "CFC", "lähdeverolaki",
    "exit tax", "maastapoistumisverotus",
]

AGGRESSIIVISUUS_MERKIT = [
    "verojen minimointi", "nollaverotus", "verojen välttäminen",
    "verovapaa järjestely", "voitonsiirto", "profit shifting",
    "base erosion", "BEPS", "keinotekoinen rakenne",
    "substance over form", "hybrid mismatch",
]


def _detect_dac6_risk(kysymys: str) -> tuple[bool, list[str]]:
    """Tarkistaa DAC6-tunnusmerkkeihin liittyvät elementit."""
    kys_lower = kysymys.lower()
    triggered = []
    for cat_id, cat_info in DAC6_HALLMARKS.items():
        if any(kw.lower() in kys_lower for kw in cat_info["keywords"]):
            triggered.append(cat_info["name"])
    return (len(triggered) > 0, triggered)


def _detect_international(kysymys: str) -> bool:
    """Tarkistaa kansainväliset veroelementit."""
    kys_lower = kysymys.lower()
    return any(kw.lower() in kys_lower for kw in KANSAINVALISET_KEYWORDS)


def _detect_aggressiivinen(kysymys: str) -> bool:
    """Tarkistaa aggressiivisen verosuunnittelun merkit."""
    return any(kw.lower() in kysymys.lower() for kw in AGGRESSIIVISUUS_MERKIT)


def _build_disclaimer(kysymys: str) -> str:
    """Rakentaa automaattisen disclaimerin riskielementtien perusteella."""
    disclaimer = ""

    # DAC6-tarkistus
    is_dac6, categories = _detect_dac6_risk(kysymys)
    if is_dac6:
        disclaimer += "\n" + "=" * 60 + "\n"
        disclaimer += "⚠️  DAC6-RAPORTOINTIVAROITUS\n"
        disclaimer += "=" * 60 + "\n"
        disclaimer += (
            f"Tunnistetut tunnusmerkkiluokat: {', '.join(categories)}\n\n"
            "AGENTIN TARKISTUSLISTA — hae alla olevista lähteistä:\n"
            "[ ] Tarkista EU:n DAC6-direktiivin Suomen kansallisen täytäntöönpanolain "
            "soveltamisala: mitkä järjestelyt ovat raportointivelvollisuuden piirissä.\n"
            "[ ] Selvitä raportointivelvollisen taho (välittäjä vai verovelvollinen) "
            "ja raportointiaikataulu lähteistä — älä oleta määräaikaa.\n"
            "[ ] Hae laiminlyönnin seuraamussäännös VML:stä — "
            "tarkista laiminlyöntimaksua koskeva pykälä lähteistä.\n"
            "[ ] Tarkista, onko käsillä Category A–E tunnusmerkki vai jokin niiden yhdistelmä — "
            "hae tunnusmerkistön sisältö lähteistä.\n"
            "SUOSITUS KÄYTTÄJÄLLE: Konsultoi kansainväliseen vero-oikeuteen erikoistunutta "
            "asiantuntijaa ennen järjestelyn toteuttamista.\n"
        )
        disclaimer += "=" * 60 + "\n\n"

    elif _detect_international(kysymys):
        disclaimer += "\n" + "-" * 60 + "\n"
        disclaimer += "ℹ️  KANSAINVÄLINEN VEROELEMENTTI HAVAITTU\n"
        disclaimer += "-" * 60 + "\n"
        disclaimer += (
            "Kysymykseesi liittyy kansainvälisiä veroelementtejä. "
            "AGENTIN TARKISTUSLISTA — hae alla olevista lähteistä:\n"
            "[ ] Onko kyseisellä maalla verosopimus Suomen kanssa — "
            "etsi 'voimassa olevat verosopimukset' lähteistä.\n"
            "[ ] Jos verosopimus on, tarkista sen prioriteetti suhteessa Suomen sisäiseen lakiin.\n"
            "[ ] Voiko väliyhteisösäännöstö tulla sovellettavaksi — hae edellytykset lähteistä.\n"
            "[ ] Voiko DAC6-raportointivelvollisuus aktualisoitua — hae tunnusmerkit lähteistä.\n"
            "HUOMIO: Tämä agentti ei kata kohdemaan sisäistä lainsäädäntöä. "
            "Kehota käyttäjää tarkistamaan kohdemaan velvoitteet paikalliselta asiantuntijalta.\n"
        )
        disclaimer += "-" * 60 + "\n\n"

    return disclaimer


# ============================================================================
# ENNAKKORATKAISU-STRATEGIA
# ============================================================================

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
    """Analysoi kysymyksen ja ehdottaa sopivaa ennakollista menettelyä."""
    kys_lower = kysymys.lower()

    monimutkainen = any(
        kw in kys_lower
        for kw in ENNAKKORATKAISU_TRIGGERIT["monimutkainen_jarjestely"]
    )
    arvostus = any(
        kw in kys_lower for kw in ENNAKKORATKAISU_TRIGGERIT["arvostuskysymys"]
    )
    riski = any(
        kw in kys_lower for kw in ENNAKKORATKAISU_TRIGGERIT["veronkiertoriski"]
    )

    if not (monimutkainen or arvostus or riski):
        return ""

    ohje = "\n📋 ENNAKKORATKAISU-STRATEGIA — TARKISTUSLISTA AGENTILLE:\n"
    ohje += "Tunnistin monimutkaiseen verojärjestelyyn viittaavia piirteitä.\n\n"

    if riski:
        ohje += "⚠️ VERONKIERTORISKI HAVAITTU — ohjaa käyttäjä harkitsemaan virallista ennakkoratkaisua.\n"
        ohje += (
            "[ ] Hae VML 84-85 §:stä virallisen ennakkoratkaisun edellytykset ja menettely.\n"
            "[ ] Selvitä lähteistä: kumpi on sopivampi hakemuskohde — "
            "Verohallinto (yksittäistapaus) vai KVL (periaatteellinen kysymys)?\n"
            "[ ] Hae voimassa olevat käsittelymaksut ja -ajat Verohallinnon ohjeesta — "
            "älä ilmoita lukuja, joita ei löydy lähteistä.\n"
            "[ ] Selvitä muutoksenhakureitti ennakkoratkaisusta lähteistä.\n\n"
        )
    elif monimutkainen:
        ohje += "🔷 MONIMUTKAINEN JÄRJESTELY — ohjaa käyttäjä harkitsemaan ennakollista menettelyä.\n"
        ohje += (
            "[ ] Vaihtoehto A: Maksuton veroneuvonta — hae Verohallinnon yhteystiedot "
            "ja palvelun rajoitukset (sitovuus, valituskelpoisuus) lähteistä.\n"
            "[ ] Vaihtoehto B: Virallinen ennakkoratkaisu (VML 84 §) — "
            "hae edellytykset, hinta ja käsittelyaika lähteistä.\n"
            "[ ] Vaihtoehto C: KVL-ennakkoratkaisu — hae milloin KVL on oikea foorumi lähteistä.\n"
            "[ ] Suosittele menettelyä perustuen löydettyihin lähteisiin, "
            "älä ohjaile euromääräisillä kynnysarvoilla joita ei löydy lähteistä.\n\n"
        )
    elif arvostus:
        ohje += "📊 ARVOSTUSKYSYMYS — ohjaa käyttäjä harkitsemaan ennakkoratkaisua.\n"
        ohje += (
            "[ ] Hae lähteistä milloin arvostuskysymyksessä suositellaan ennakkoratkaisua.\n"
            "[ ] Selvitä onko yrityksen koko tai euromääräinen kynnysarvo mainittu "
            "Verohallinnon ohjeessa — älä mainitse kynnysarvoa, jota ei löydy lähteistä.\n"
            "[ ] Tarkista onko tuottoarvo-substanssiarvo -yhdistelmä erityistilanne "
            "jonka osalta ennakkoratkaisu on tyypillinen — hae ohje lähteistä.\n\n"
        )

    return ohje


# ============================================================================
# ARVONMÄÄRITYS-TUNNISTUS
# ============================================================================

ARVOSTUS_KEYWORDS = [
    "käypä arvo", "substanssiarvo", "tuottoarvo", "arvonmääritys",
    "sukupolvenvaihdos", "osakaslaina", "lahja", "perintö",
    "yrityskauppa", "osakkeen arvo", "markkinaehto", "siirtohinnoittelu",
    "normalisoitu palkka", "normalisoitu tulos",
]


def _detect_arvostus(kysymys: str) -> bool:
    return any(kw in kysymys.lower() for kw in ARVOSTUS_KEYWORDS)


def _build_arvostusohje(kysymys: str) -> str:
    """Rakentaa arvonmääritys-tarkistuslistan, joka ohjaa agentin tietokantaan."""
    if not _detect_arvostus(kysymys):
        return ""

    return (
        "\n📊 ARVONMÄÄRITYS — TARKISTUSLISTA AGENTILLE:\n"
        "Tunnistin arvonmääritykseen liittyvän kysymyksen. "
        "Etsi alla olevista lähteistä vastaukset seuraaviin kohtiin:\n"
        "[ ] Mikä arvostusperuste soveltuu tähän tilanteeseen? "
        "Hae PerVL 9 §:n käyvän arvon määritelmä lähteistä.\n"
        "[ ] Mitä arvonmääritysmenetelmiä Verohallinnon arvostusohje ja ArvL edellyttävät "
        "tässä omaisuuslajissa? (substanssiarvo, tuottoarvo, vertailukaupat — "
        "hae menetelmä ja kaavat lähteistä, älä oleta.)\n"
        "[ ] Soveltuuko sukupolvenvaihdoshuojennus — tarkista PerVL 55 §:n edellytykset "
        "ja arvostustaso lähteistä.\n"
        "[ ] Onko kyseessä etuyhteysliiketoimi — hae VML 31 §:n markkinaehtoperiaate lähteistä.\n"
        "[ ] Jos omistaja maksaa itselleen alle markkinaehtoisen palkan: "
        "tarkista normalisoidun palkan vaikutus tuottoarvoon Verohallinnon ohjeesta.\n"
        "MUISTUTUS: Älä käytä kaavoja tai prosenttilukuja, joita ei löydy alla olevista lähteistä.\n\n"
    )


# ============================================================================
# KIRJANPIDON SIDONNAISUUS (EVL 54 §)
# ============================================================================

KIRJANPITO_KEYWORDS = [
    "poisto", "suunnitelman mukainen", "varaus", "jaksotus",
    "kirjanpito", "kila", "tilinpäätös", "tase", "tuloslaskelma",
    "EVL 54", "EVL 30", "KPL",
]

# ============================================================================
# LUOVUTUSVOITTO / KOTI-IRTAIMISTO -TUNNISTUS
# ============================================================================

LUOVUTUSVOITTO_KEYWORDS = [
    "luovutusvoitto", "luovutustappio", "myyntivoitto", "myyntitappio",
    "koti-irtaimisto", "irtaimisto", "auto", "vene", "moottoripyörä",
    "5 000", "5000", "tavanomainen", "yksityiskäyttö",
]


def _build_luovutusvoitto_ohje(kysymys: str) -> str:
    """Rakentaa luovutusvoitto-tarkistuslistan, joka ohjaa agentin tietokantaan."""
    if not any(kw in kysymys.lower() for kw in LUOVUTUSVOITTO_KEYWORDS):
        return ""
    return (
        "\n📋 LUOVUTUSVOITTO — TARKISTUSLISTA AGENTILLE:\n"
        "Tunnistin luovutusvoittoon liittyvän kysymyksen. "
        "Etsi alla olevista lähteistä vastaukset seuraaviin kohtiin:\n"
        "[ ] Onko omaisuus tavanomaista koti-irtaimistoa vai muuta irtainta — "
        "tarkista raja-arvo ja omaisuuslajin määritelmä TVL 48 §:stä.\n"
        "[ ] Soveltuuko euromääräinen pienten luovutusten verovapaus — "
        "tarkista kynnysarvo TVL 48 §:stä.\n"
        "[ ] Jos omaisuus on ollut yksityiskäytössä (esim. ajoneuvo, vene): "
        "onko syntynyt voitto vai tappio? Hae säännöt TVL 50 §:stä "
        "(tappioiden vähennyskelpoisuus) ja TVL 45 §:stä (voiton veronalaisuus).\n"
        "[ ] Jos henkilö on muuttamassa tai muuttanut ulkomaille: "
        "tarkista TVL 10 §:n säännöt Suomen verotusoikeudesta "
        "irtaimen omaisuuden luovutusvoitoille.\n"
        "[ ] Etsi Verohallinnon ohje aiheesta 'Kokonaan tai osittain verovapaat "
        "luovutusvoitot' alla olevista lähteistä — sieltä löytyvät esimerkit.\n"
        "MUISTUTUS: Älä käytä tätä listaa vastauksena. "
        "Perusta vastauksesi yksinomaan alla olevista lähteistä löytyvään tekstiin.\n\n"
    )


def _detect_kirjanpito(kysymys: str) -> bool:
    return any(kw.lower() in kysymys.lower() for kw in KIRJANPITO_KEYWORDS)


def _build_kirjanpito_ohje(kysymys: str) -> str:
    """Rakentaa kirjanpidon sidonnaisuus -tarkistuslistan."""
    if not _detect_kirjanpito(kysymys):
        return ""

    return (
        "\n📖 KIRJANPITO JA VEROTUS — TARKISTUSLISTA AGENTILLE:\n"
        "Tunnistin kirjanpitoon tai jaksotukseen liittyvän kysymyksen. "
        "Etsi alla olevista lähteistä vastaukset seuraaviin kohtiin:\n"
        "[ ] Kirjanpidon sidonnaisuus: tarkista EVL 54 §:stä, edellyttääkö "
        "suunniteltu verovähennys vastaavaa kirjanpitokirjausta, "
        "ja mitä poikkeuksia säännökseen mahdollisesti liittyy.\n"
        "[ ] Poistot: vertaile suunnitelman mukainen poisto (kirjanpito, KPL/Kila) "
        "vs. verotuksessa sallittu enimmäispoisto — hae enimmäismäärä EVL:n "
        "poistojen pykälistä lähteistä.\n"
        "[ ] Varaukset: selvitä onko kyseessä pakollinen vai vapaaehtoinen varaus "
        "— hae edellytykset EVL:n varaussäännöksistä ja KPL:n vastaavasta kohdasta lähteistä.\n"
        "[ ] Jaksotuserot: jos kirjanpidon ja verotuksen tuloutusajankohdat eroavat, "
        "hae Kila-ohjeet tilinpäätöskäytännöstä lähteistä.\n"
        "[ ] Käytä SEKÄ verolain ETTÄ Kila-lähteistä löytyvää ohjeistusta — "
        "anna kummallekin perspektiiville tilaa vastauksessa.\n"
        "MUISTUTUS: Älä viittaa pykälänumeroihin tai prosenttirajoihin, "
        "joita ei löydy alla olevista lähteistä.\n\n"
    )


# ============================================================================
# RERANKING (painotettu hakutulosten uudelleenjärjestely)
# ============================================================================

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

    Returns:
        Järjestetty lista tupleista (alkuperäinen_indeksi, painotettu_pistemaara).
    """
    current_year = int(time.strftime("%Y"))
    scored = []

    for i in range(len(documents)):
        meta = metadatas[i]
        dist = distances[i]

        # 1. Similariteetti-pisteytys
        sim_score = max(0, 1.0 - dist)

        # 2. Hierarkiabonus
        hierarkia = meta.get("hierarkia_taso", 5)
        hierarkia_bonus = {1: 0.15, 2: 0.10, 3: 0.05, 4: 0.02, 5: 0.00}.get(
            hierarkia, 0
        )

        # 3. Tuoreusbonus
        vuosi = meta.get("vuosi", 0)
        if vuosi > 0:
            age = current_year - vuosi
            tuoreus_bonus = max(0, 0.10 - (age * 0.01))
        else:
            tuoreus_bonus = 0.0

        # 4. Oikeuslähdetyypin painotus
        tyyppi = meta.get("oikeuslahde_tyyppi", "")
        tyyppi_bonus = {
            "Saados": 0.05,
            "Oikeuskaytanto": 0.08,
            "Esityo": 0.03,
            "Ohjeistus": 0.02,
            "Standardi": 0.00,
        }.get(tyyppi, 0)

        # 5. Kumotun rangaistus
        kumottu_penalty = -0.20 if meta.get("kumottu", False) else 0.0

        total = sim_score + hierarkia_bonus + tuoreus_bonus + tyyppi_bonus + kumottu_penalty
        scored.append((i, total))

    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:top_k]


# ============================================================================
# METADATA-SUODATUS
# ============================================================================

def _determine_where_filter(kysymys: str) -> dict | None:
    """Palauttaa ChromaDB:n where-suodattimen kontekstin perusteella.

    Priorisoi lakitekstiä kun kysymys viittaa suoraan lakiin/säännökseen.
    """
    kys_lower = kysymys.lower()

    # Laki-priorisointi: "mitä laki sanoo", "lain mukaan", "säännös", "pykälä"
    if any(kw in kys_lower for kw in [
        "mitä laki sanoo", "lain mukaan", "säännös", "pykälän mukaan",
        "laissa säädetään", "laki edellyttää", "laki määrää",
    ]):
        return {"hierarkia_taso": {"$lte": 2}}

    if any(kw in kys_lower for kw in ["kirjanpito", "kila", "jaksotus", "tilinpäätös"]):
        return {
            "$or": [
                {"source": "Kila"},
                {"source": "Finlex"},
                {"source": "Vero.fi"},
            ]
        }

    if any(kw in kys_lower for kw in ["arvonmääritys", "käypä arvo", "substanssi", "tuottoarvo"]):
        return {
            "$or": [
                {"source": "IVS"},
                {"source": "Kila"},
                {"source": "Finlex"},
                {"source": "KHO"},
            ]
        }

    if any(kw in kys_lower for kw in ["ennakkoratkaisu", "kvl", "keskusverolautakunta"]):
        return {
            "$or": [
                {"source": "KVL"},
                {"source": "KHO"},
            ]
        }

    # Luovutusvoitto/irtaimisto: varmistetaan, että Vero.fi-ohjeet ovat mukana
    if any(kw in kys_lower for kw in LUOVUTUSVOITTO_KEYWORDS):
        return {
            "$or": [
                {"source": "Finlex"},
                {"source": "Vero.fi"},
                {"source": "KHO"},
            ]
        }

    return None  # Ei suodatusta — haetaan kaikista


# ============================================================================
# PÄÄTYÖKALU: hae_verolaki v3.0
# ============================================================================

@mcp.tool()
def hae_verolaki(kysymys: str) -> str:
    """
    Hakee relevantit tiedot Suomen verotuksesta: Lait, KHO-ennakkopäätökset,
    KVL-ennakkoratkaisut, Hallituksen esitykset (HE), Kila-ohjeet,
    IVS-standardit ja Verohallinnon syventävät ohjeet.

    Args:
        kysymys (str): Käyttäjän kysymys tai verotuksellinen ongelma.

    **OHJEET CLAUDELLE (AGENTILLE) — v3.0:**

    --- PERUSSÄÄNNÖT (v2.0) ---
    1. **LÄHDEHIERARKIA:** Laki → KHO/KVL → HE → Kila → Ohje → Standardi.
    2. **VERTAILE LÄHTEITÄ:** Jos ohje ja laki ristiriidassa → mainitse.
    3. **KÄYTÄ ESIMERKKEJÄ:** Havainnollista vastausta Verohallinnon ohjeiden esimerkeillä.
    4. **EI HALLUSINAATIOITA:** Ei keksittyjä pykäliä tai lukuja.
    5. **PROAKTIIVINEN VEROSUUNNITTELU:** Ehdota laillisia, verotehokkaita vaihtoehtoja.
    6. **VEROMATEMATIIKKA:** Laske aina kokonaisverorasitus (yhtiö + henkilö).
    7. **YEL-SÄÄNTÖ:** YEL ei riipu nostetusta palkasta.
    8. **LÄPINÄKYVYYS:** Erittele veroprosentit, euromäärät ja lähteet.

    --- UUDET STRATEGISET SÄÄNNÖT (v3.0) ---
    9. **KIRJANPIDON SIDONNAISUUS:** Kun kysymys koskee poistoja, varauksia tai jaksotuksia,
       tarkista sekä EVL:n jaksotussäännökset ETTÄ KPL/Kila-vaatimukset lähteistä.
       EVL 54 § on relevantti pykälä — hae sen sisältö lähteistä.
    10. **ARVONMÄÄRITYS:** Hae substanssiarvon, tuottoarvon ja käyvän arvon laskentaperusteet
        lähteistä. Hae normalisoidun palkan käsittely ja PerVL 55 §:n edellytykset lähteistä.
        Älä oleta kaavoja tai prosenttilukuja joita ei löydy lähteistä.
    11. **ENNAKKORATKAISU-STRATEGIA:** Monimutkaisissa järjestelyissä ehdota aina
        sopivaa ennakollista menettelyä (maksuton ohjaus vs. virallinen ennakkoratkaisu).
    12. **VASTUULLISUUS:** Älä ehdota järjestelyjä ilman liiketoiminnallista perustetta.
        DAC6-tunnusmerkkien täyttyessä mainitse raportointivelvollisuus.
    13. **KANSAINVÄLINEN DISCLAIMER:** Rajat ylittävissä tilanteissa lisää aina varoitus
        ja suosittele asiantuntijakonsultaatiota.
    """

    system_instructions = (
        "KANSAINVÄLINEN PRIORITEETTI: "
        "1) Tarkista AINA ensin, onko maalla verosopimus Suomen kanssa "
        "(hae 'voimassa olevat verosopimukset' lähteistä). "
        "2) Jos verosopimus on, tarkista sen prioriteetti suhteessa Suomen sisäiseen lakiin — "
        "hae etusijajärjestys lähteistä, älä oleta. "
        "3) Maakohtaiset poikkeukset (esim. osakkeita tai eläketuloa koskevat erityissäännöt) "
        "vaihtelevat sopimuksittain — etsi kyseisen sopimuksen artiklat lähteistä. "
        "Noudata lisäksi seuraavia sääntöjä: "
        "1) Lähdehierarkia: laki -> KHO/KVL -> HE -> Kila -> ohje -> standardi. "
        "2) Jos kysymys on tulkinnanvarainen, etsi HE:n perusteluita ja KHO-ratkaisuja lain hengen selvittämiseksi. "
        "3) Älä keksitä pykäliä tai lukuja; merkitse kaikki oletukset ja lähteet. "
        "4) Jos aihe liittyy osinkoon tai palkan jakoon, tarjoa verotehokkuusmalli ja laskentapohja. "
        "5) Poistot ja varaukset: tarkista EVL:n jaksotussäännökset JA kirjanpidon vastaavat vaatimukset lähteistä. "
        "6) Arvonmääritys: hae substanssiarvon ja tuottoarvon laskentaperusteet sekä normalisoidun palkan merkitys lähteistä. "
        "7) Monimutkaisissa järjestelyissä ehdota ennakkoratkaisua — hae menettely ja edellytykset lähteistä. "
        "8) KANSAINVÄLISET RAJOITTEET: Jos kysymys koskee muuttoa ulkomaille tai ulkomaista tuloa: "
        "a) Tarkista kyseisen maan verosopimuksen maakohtaiset poikkeusartiklat lähteistä — älä oleta sisältöä. "
        "b) DISCLAIMER: Mainitse selkeästi, että tunnet vain SUOMEN verotuksen ja verosopimusten pääsäännöt. "
        "Et tunne kohdemaan sisäistä lainsäädäntöä tai ilmoitusmenettelyjä. "
        "Kehota käyttäjää tarkistamaan kohdemaan velvoitteet paikalliselta asiantuntijalta."
    )

    # --- Vaihe 1: Laaja haku (30 tulosta) ---
    total_docs = collection.count()
    n_raw = 30 if total_docs > 3000 else 15

    # Metadata-suodatus
    where_filter = _determine_where_filter(kysymys)
    query_kwargs = {"query_texts": [kysymys], "n_results": n_raw}
    if where_filter:
        try:
            query_kwargs["where"] = where_filter
            results = collection.query(**query_kwargs)
            # Fallback: jos filtteröity haku tuottaa liian vähän tuloksia
            result_docs = results.get("documents", [[]])[0]
            if len(result_docs) < 5:
                results = collection.query(query_texts=[kysymys], n_results=n_raw)
        except Exception:
            # Fallback: hae ilman suodatusta
            results = collection.query(query_texts=[kysymys], n_results=n_raw)
    else:
        results = collection.query(**query_kwargs)

    docs = results.get("documents", [[]])[0]
    metas = results.get("metadatas", [[]])[0]
    dists = results.get("distances", [[]])[0]

    # --- Vaihe 2: Reranking (jos tietokanta > 3000 dokumenttia) ---
    if total_docs > 3000 and len(docs) > 15:
        ranked = rerank_results(kysymys, docs, metas, dists, top_k=15)
        display_indices = [idx for idx, _ in ranked]
    else:
        display_indices = list(range(len(docs)))

    # --- Rakenna vastaus ---
    kys_lower = kysymys.lower()

    vastaus = system_instructions + "\n\n"
    vastaus += (
        "TÄRKEÄÄ: Alla on dataa useista eri lähteistä "
        "(Laki, KHO, KVL, HE, Kila, Ohjeet, IVS). "
        "Noudata system-ohjeita ja merkitse lähteet.\n\n"
    )

    # --- DAC6/Kansainvälinen disclaimer ---
    disclaimer = _build_disclaimer(kysymys)
    if disclaimer:
        vastaus += disclaimer

    # --- Aggressiivisen verosuunnittelun varoitus ---
    if _detect_aggressiivinen(kysymys):
        vastaus += (
            "⚠️ VASTUULLISUUSHUOMAUTUS — TARKISTUSLISTA AGENTILLE:\n"
            "Tunnistin piirteitä, jotka voivat viitata aggressiiviseen verosuunnitteluun.\n"
            "[ ] Hae VML 28 §:n veronkiertonormin soveltamisedellytykset lähteistä — "
            "älä oleta sen sisältöä.\n"
            "[ ] Etsi KHO:n ratkaisuja VML 28 §:n soveltamisesta alla olevista lähteistä.\n"
            "[ ] Tarkista, löytyykö lähteistä liiketoiminnallisen perusteen vaatimuksesta "
            "tai oikeudellisen muodon ja taloudellisen sisällön suhteesta ohjeistusta.\n"
            "[ ] Jos DAC6-tunnusmerkkejä havaittu: tarkista raportointivelvollisuus lähteistä.\n\n"
        )

    # --- Arvonmääritysohje ---
    arvostusohje = _build_arvostusohje(kysymys)
    if arvostusohje:
        vastaus += arvostusohje

    # --- Kirjanpidon sidonnaisuusohje ---
    kirjanpito_ohje = _build_kirjanpito_ohje(kysymys)
    if kirjanpito_ohje:
        vastaus += kirjanpito_ohje

    # --- Luovutusvoitto-erityisohje ---
    luovutusvoitto_ohje = _build_luovutusvoitto_ohje(kysymys)
    if luovutusvoitto_ohje:
        vastaus += luovutusvoitto_ohje

    # --- Ennakkoratkaisu-strategia ---
    ennakko_ohje = _build_ennakkoratkaisu_suositus(kysymys)
    if ennakko_ohje:
        vastaus += ennakko_ohje

    # --- Lähteet hakutuloksista ---
    for i in display_indices:
        teksti = docs[i]
        meta = metas[i]

        lahde = meta.get("lahdeviite", "Tuntematon lähde")
        tyyppi = meta.get("document_type", meta.get("laki", "Määrittelemätön"))
        pykala = meta.get("pykala", "")
        oikeuslahde = meta.get("oikeuslahde_tyyppi", "")

        prefix = f"[{tyyppi}]"
        if pykala:
            prefix += f" {pykala}"
        if oikeuslahde:
            prefix += f" ({oikeuslahde})"

        vastaus += f"--- {prefix} LÄHDE: {lahde} ---\n"
        vastaus += f"{teksti[:2000]}\n"
        vastaus += "-------------------------------------------\n\n"

    # --- CFO-proaktiivisuus (v2-ominaisuus, säilytetty) ---
    cfo_keywords = [
        "osinko", "palkka", "palkan", "nosto", "jakaminen", "cfo", "verotehokka",
    ]
    if any(k in kys_lower for k in cfo_keywords):
        vastaus += "PROAKTIIVINEN NEUVO (CFO-tyyli):\n"
        vastaus += (
            "Tunnistin, että kysymys liittyy palkan tai osingon jakoon. "
            "Ennen lopullista suositusta tarvitsen seuraavat luvut: "
            "1) Netto-/bruttopalkkaehdotus tai yhtiön voittoeuromäärä, "
            "2) Osakkaan omistusosuus, "
            "3) Mahdolliset vähennykset/yrityskulut.\n"
        )
        vastaus += (
            "Annan tässä laskentamallin (esimerkki ilman oletuksia):\n"
            "- Vaihtoehto A: Maksetaan palkkaa X euroa -> yhtiö vähentää X, "
            "osakas maksaa henkilökohtaisen verotuksen.\n"
            "- Vaihtoehto B: Jaetaan osinkoa Y euroa -> osinko maksetaan "
            "yhtiön voitosta, josta yhteisö on jo maksanut veroa.\n"
        )
        try:
            tax_search = collection.query(
                query_texts=["yhteisövero"], n_results=3
            )
            percents = []
            for t in tax_search.get("documents", [[]])[0]:
                m = re.search(r"(\d{1,2})\s?%", t)
                if m:
                    percents.append(m.group(1) + "%")
            if percents:
                vastaus += (
                    f"Kannasta löytyneet veroprosenttiviitteet: "
                    f"{', '.join(sorted(set(percents)))}. "
                    "Käytä näitä tai vahvista oikeat prosentit.\n"
                )
        except Exception:
            pass
        vastaus += (
            "Kun annat numerot, laske/vertailen kokonaisverorasituksen "
            "(yhtiö + henkilö) ja ehdotan verotuksellisesti järkevintä mallia.\n\n"
        )

    # --- Tulkinnanvaraisuuden tunnistus (v2-ominaisuus, säilytetty) ---
    tulkinnanvaraiset_avainsanat = [
        "veronkiert", "onko tämä", "tulkinta", "risk", "peitelty",
    ]
    if any(s in kys_lower for s in tulkinnanvaraiset_avainsanat):
        vastaus += (
            "HUOM: Tämä vaikuttaa tulkinnanvaraiselta. Tarkastelen erityisesti "
            "Hallituksen esityksen (HE) perusteluita ja KHO:n vastaavia ratkaisuja "
            "lain hengen selvittämiseksi. "
            "Tarkista seuraavat HE/KHO-lähteet yllä ja ilmoita, haluatko että "
            "laadin lyhyen tulkinta-argumentaation (lähteiden perusteella).\n"
        )

    return vastaus


if __name__ == "__main__":
    mcp.run()
