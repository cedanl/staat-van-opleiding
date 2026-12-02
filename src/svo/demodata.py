"""Verzonnen 1CHO-bestanden voor de voorbeelden: een wo-instelling en een hogeschool.

Alles is verzonnen: geen echte personen, geen echte studentdata, geen bestaande instelling of BRIN.
De opleidingen hebben generieke namen; de CROHO-codes komen uit de DUO-studielasttabel (juiste niveau en
studielast), maar de koppeling van code en naam is verzonnen. De parameters zijn gekalibreerd op openbare
landelijke cijfers; bronnen en doelwaarden staan in `docs/demodata.md`.

Deterministisch: dezelfde seed geeft hetzelfde bestand (alleen `random.Random`, geen numpy).

Opbouw per student: een persoon (geslacht, vooropleiding, eindcijfer, leeftijd, herkomst, postcode) met een
verborgen "aanleg" die samenhangt met het eindcijfer. Na het eerste jaar: uitval uit het ho, switch naar een
andere instelling (zichtbaar als uitval, want de student staat niet meer bij de instelling), switch binnen de
instelling (eerstejaars in een andere opleiding) of doorstuderen. Doorstudeerders halen het diploma binnen de
nominale duur, een jaar later, nog later, of stoppen alsnog. Wo-bachelors stromen door naar masters van de
eigen instelling, Ad's naar een verwante hbo-bachelor. Kansen hangen af van opleiding, cohort (trend, ruis,
de coronajaren), vooropleiding, geslacht en aanleg.
"""

from __future__ import annotations

import csv
import math
import random
from dataclasses import dataclass, field
from pathlib import Path

from .inlezen import DEMO_INSTELLINGEN, HOOFD, KOLOMMEN

SEED = 20261202
L = 2024  # laatste inschrijvingsjaar in de bestanden (peildatum 1 oktober 2024)
EERSTE_BA = 2011  # eerste instroomjaar van bachelors en Ad's
EERSTE_MA = 2012  # eerste instroomjaar van masters

SOORT = {"wo": "wetenschappelijk onderwijs", "hbo": "hoger beroepsonderwijs"}
NIVEAU_1CHO = {
    "wo_ba": "bachelor-opleiding",
    "hbo_ba": "bachelor-opleiding",
    "ad": "associate degree",
    "wo_ma": "master-opleiding",
    "hbo_ma": "master-opleiding",
}
FASE = {"wo_ba": "bachelor", "hbo_ba": "bachelor", "ad": "associate degree", "wo_ma": "master",
        "hbo_ma": "master"}  # fmt: skip
DIPLOMA = {
    "wo_ba": "Hoofd-bachelor-diploma binnen de actuele instelling",
    "hbo_ba": "Hoofd-bachelor-diploma binnen de actuele instelling",
    "ad": "Hoofd-associate degree-diploma binnen de actuele instelling",
    "wo_ma": "Hoofd-master-diploma binnen de actuele instelling",
    "hbo_ma": "Hoofd-master-diploma binnen de actuele instelling",
}
NOMINAAL = {"wo_ba": 3, "hbo_ba": 4, "ad": 2}
# Wie niet binnen nominaal + 1 slaagt en niet stopt: kans op een diploma later (anders alsnog gestopt).
# hbo: van 51% na 5 naar 71% na 8 jaar (VH); wo en Ad: kleinere inhaalslag (schatting).
LAAT = {"wo_ba": 0.55, "hbo_ba": 0.86, "ad": 0.30, "wo_ma": 0.86, "hbo_ma": 0.86}
BUITENLAND = "woonachtig elders in het buitenland"

# DUO-omschrijvingen van de hoogste vooropleiding voor het ho (zoals in 1CHO), met gewicht
VO_OMS = {
    "vwo": [("vwo profiel natuur & gezondheid", 24), ("vwo profiel economie & maatschappij", 24),
            ("vwo profiel natuur/techniek & natuur/gezondheid", 18), ("vwo profiel cultuur & maatschappij", 12),
            ("vwo profiel natuur & techniek", 8), ("vwo algemeen", 8),
            ("vwo profiel economie/maatschappij & cultuur/maatschappij", 6)],
    "havo": [("havo profiel economie & maatschappij", 38), ("havo profiel cultuur & maatschappij", 18),
             ("havo profiel natuur & gezondheid", 16), ("havo profiel natuur & techniek", 12),
             ("havo profiel natuur/techniek & natuur/gezondheid", 8), ("havo algemeen", 8)],
    "mbo": [("mbo economie niveau 4", 40), ("mbo techniek niveau 4", 25), ("mbo zorg en welzijn niveau 4", 28),
            ("mbo landbouw niveau 4", 4), ("mbo algemeen niveau 4", 3)],
    "overig": [("overig coll.doc./ vooropl.onderzoek / besch.CvB / verkl.toets.cie ma-opl", 60),
               ("overig beschikking College van Bestuur", 30), ("overig toelatingsexamen", 10)],
    "buitenlands": [("overig buitenlands diploma / Europees baccalaureaat", 1)],
    "onbekend": [("vooropleiding onbekend", 1)],
}  # fmt: skip

# Vooropleiding van de Nederlandse (niet-internationale) instroom per type en vorm.
MIX = {
    "wo_ba": {"vwo": 0.89, "havo": 0.08, "overig": 0.03},  # havo = via een hbo-propedeuse
    "hbo_ba": {"havo": 0.59, "vwo": 0.11, "mbo": 0.28, "overig": 0.02},
    "hbo_ba_deeltijd": {"havo": 0.35, "vwo": 0.05, "mbo": 0.50, "overig": 0.10},
    "ad": {"mbo": 0.56, "havo": 0.36, "vwo": 0.03, "overig": 0.05},
    "wo_ma": {"vwo": 0.82, "havo": 0.15, "mbo": 0.03},
    "hbo_ma": {"havo": 0.55, "mbo": 0.35, "vwo": 0.10},
}
# Relatief risico op uitval (uit het ho) na 1 jaar per vooropleiding, genormaliseerd per opleiding.
# hbo: VH 2025/2026 (vwo 5,8%, havo 11,4%, mbo 17,6% bij 12,7% gemiddeld).
RR_UITVAL = {
    "wo_ba": {"vwo": 0.9, "havo": 1.5, "overig": 2.0, "buitenlands": 1.3, "onbekend": 1.6},
    "hbo_ba": {"vwo": 0.46, "havo": 0.90, "mbo": 1.39, "overig": 1.4, "buitenlands": 1.2, "onbekend": 1.4},
    "ad": {"vwo": 0.8, "havo": 1.1, "mbo": 0.95, "overig": 1.2, "buitenlands": 1.2, "onbekend": 1.2},
}  # fmt: skip
# Odds-ratio op diploma (doorstudeerders) per vooropleiding: vwo'ers halen vaker en sneller hun diploma.
OR_REND = {"vwo": 1.8, "havo": 1.0, "mbo": 0.95, "overig": 0.8, "buitenlands": 0.9, "onbekend": 0.8}
# Geslacht: mannen vallen vaker uit en halen minder vaak (op tijd) een diploma (VH 2025/2026).
RR_UITVAL_MAN = {"wo_ba": 1.15, "hbo_ba": 1.25, "ad": 1.15}
OR_REND_VROUW = {"wo_ba": 1.35, "hbo_ba": 1.9, "ad": 1.4, "wo_ma": 1.2, "hbo_ma": 1.2}
# Coronajaren: minder uitval in cohort 2019 en 2020 (DUO, Trendrapport ho 2025, 1.3.1), iets meer in 2021.
CORONA = {2019: 0.8, 2020: 0.82, 2021: 1.08}


@dataclass
class Opl:
    """Parameters van een (verzonnen) opleiding. Kansen gelden voor de gemiddelde student."""

    naam: str
    code: str
    type: str  # wo_ba, hbo_ba, ad, wo_ma, hbo_ma
    n: int  # eerstejaars (voltijd) in L, zonder ruis
    groei: float = 0.0  # verandering van de instroom per jaar
    uitval: float = 0.08  # uitval uit het ho na 1 jaar (bachelor, Ad)
    sw_ext: float = 0.09  # switch naar een andere instelling na 1 jaar (in 1CHO van de instelling: uitval)
    sw_int: float = 0.08  # switch naar een andere opleiding van de instelling na 1 jaar
    rend: float = 0.68  # bachelor/Ad: diploma binnen nominaal + 1 van de doorstudeerders; master: van alle
    snel: float = 0.45  # deel van `rend` dat al binnen de nominale duur slaagt
    stop: float = 0.07  # doorstudeerders (master: alle) die later alsnog zonder diploma stoppen
    laat: float | None = None  # van de rest: diploma na nominaal + 1 (standaard per type, LAAT)
    vrouw: float = 0.55
    intl: float = 0.1
    trend: float = 0.0  # verandering van de uitval per cohort (relatief, log)
    nom: int | None = None  # nominale duur (masters; bachelors en Ad's volgen het type)
    deeltijd: int = 0  # eerstejaars in een deeltijdvariant (zelfde code)
    door: tuple[tuple[str, float], ...] = ()  # vervolgopleidingen bij de instelling (naam, gewicht)
    p_door: float | None = None  # kans op directe doorstroom na het diploma (standaard per type)
    mix: dict | None = None  # afwijkende vooropleiding van de Nederlandse instroom
    afwijking: dict = field(default_factory=dict)  # opvallende dingen (zie `_jaar1` en `_diploma`)

    @property
    def nominaal(self) -> int:
        return self.nom if self.nom is not None else NOMINAAL[self.type]


@dataclass
class Instelling:
    naam: str
    code: str  # verzonnen BRIN (bestaat niet)
    sector: str  # "wo" of "hbo"
    regio: list[tuple[tuple[int, int], float]]  # postcodebereiken met gewicht
    opleidingen: list[Opl]
    andere: dict[str, str]  # verzonnen codes van andere instellingen (herkomst masters)


# ---- de twee instellingen -----------------------------------------------------------------------------------------
REGIO_WO = [((3500, 3585), 40), ((3400, 3999), 14), ((2200, 3399), 14), ((1000, 1299), 8),
            ((6500, 7399), 8), ((4000, 4199), 4), ((4600, 5299), 5), ((7400, 7699), 3),
            ((9700, 9799), 2), ((5800, 6499), 1), ((8000, 8199), 1)]  # fmt: skip
REGIO_HBO = [((5600, 5659), 36), ((4600, 5299), 18), ((5400, 5799), 17), ((5800, 6499), 13),
             ((6500, 7399), 8), ((4000, 4199), 3), ((3400, 3999), 2), ((2200, 3399), 2),
             ((1000, 1299), 1)]  # fmt: skip

WO_MA1 = {"type": "wo_ma", "nom": 1, "rend": 0.77, "snel": 0.50, "stop": 0.05}
WO_MA2 = {"type": "wo_ma", "nom": 2, "rend": 0.78, "snel": 0.55, "stop": 0.05}

UNIVERSITEIT = Instelling(
    naam=DEMO_INSTELLINGEN["99DU"],
    code="99DU",
    sector="wo",
    regio=REGIO_WO,
    andere={"wo": "99XA", "wo2": "99XB", "hbo": "99XH"},
    opleidingen=[
        # ---- wo-bachelors (eerstejaars 2024 van ~12 tot ~390) ----
        Opl("B Psychologie", "50001", "wo_ba", 390, groei=0.01, uitval=0.075, sw_ext=0.10,
            sw_int=0.07, rend=0.70, vrouw=0.76, intl=0.42, trend=-0.05,
            door=(("M Psychologie", 1),)),  # uitval daalt over de jaren
        Opl("B Rechtsgeleerdheid", "50002", "wo_ba", 360, groei=-0.01, uitval=0.075, sw_ext=0.09,
            sw_int=0.08, rend=0.66, vrouw=0.64, intl=0.03,
            door=(("M Rechtsgeleerdheid", 1),), afwijking={"man_uitval": 2.2}),
        Opl("B Economie en Bedrijfseconomie", "50003", "wo_ba", 300, uitval=0.10, sw_ext=0.10,
            sw_int=0.09, rend=0.64, vrouw=0.34, intl=0.35,
            door=(("M Economie", 3), ("M Bedrijfskunde", 1))),
        Opl("B Bedrijfskunde", "50004", "wo_ba", 250, uitval=0.08, sw_ext=0.09, sw_int=0.08,
            rend=0.68, vrouw=0.42, intl=0.15, door=(("M Bedrijfskunde", 1),)),
        Opl("B International Business", "50005", "wo_ba", 260, groei=0.03, uitval=0.07,
            sw_ext=0.08, sw_int=0.05, rend=0.80, snel=0.60, vrouw=0.48, intl=0.68,
            door=(("M Bedrijfskunde", 2), ("M Economie", 1))),  # rendement duidelijk hoger
        Opl("B Biomedische Wetenschappen", "50006", "wo_ba", 170, uitval=0.04, sw_ext=0.09,
            sw_int=0.06, rend=0.74, vrouw=0.68, intl=0.20,
            door=(("M Biomedical Sciences", 1),), p_door=0.6),
        Opl("B Informatica", "50007", "wo_ba", 230, groei=0.04, uitval=0.08, sw_ext=0.10,
            sw_int=0.08, rend=0.67, vrouw=0.18, intl=0.30,
            door=(("M Computer Science", 3), ("M Data Science", 1)),
            afwijking={"uitval_nieuwste": 2.3}),  # nieuwste cohort valt veel vaker uit
        Opl("B Data Science", "50008", "wo_ba", 150, groei=0.16, uitval=0.07, sw_ext=0.08,
            sw_int=0.07, rend=0.68, vrouw=0.30, intl=0.40,
            door=(("M Data Science", 3), ("M Computer Science", 1)),
            afwijking={"instroom_nieuwste": 1.25}),  # instroom groeit hard
        Opl("B Communicatiewetenschap", "50009", "wo_ba", 200, uitval=0.07, sw_ext=0.09,
            sw_int=0.08, rend=0.70, vrouw=0.72, intl=0.25, door=(("M Communicatiewetenschap", 1),)),
        Opl("B Bestuurskunde", "50010", "wo_ba", 150, uitval=0.08, sw_ext=0.09, sw_int=0.08,
            rend=0.67, vrouw=0.55, intl=0.05, door=(("M Bestuurskunde", 1),)),
        Opl("B Sociologie", "50011", "wo_ba", 85, groei=-0.02, uitval=0.10, sw_ext=0.09,
            sw_int=0.09, rend=0.63, vrouw=0.62, intl=0.12, door=(("M Bestuurskunde", 1),)),
        Opl("B Pedagogische Wetenschappen", "50012", "wo_ba", 140, uitval=0.07, sw_ext=0.08,
            sw_int=0.08, rend=0.71, vrouw=0.90, intl=0.03,
            door=(("M Pedagogische Wetenschappen", 1),)),
        Opl("B Geschiedenis", "50013", "wo_ba", 110, groei=-0.01, uitval=0.10, sw_ext=0.08,
            sw_int=0.07, rend=0.60, vrouw=0.48, intl=0.05, door=(("M Geschiedenis", 1),),
            p_door=0.03),
        Opl("B Natuurkunde", "50014", "wo_ba", 95, uitval=0.06, sw_ext=0.10, sw_int=0.13,
            rend=0.62, vrouw=0.25, intl=0.15, door=(("M Physics", 1),), p_door=0.7),
        Opl("B Scheikunde", "50015", "wo_ba", 80, uitval=0.06, sw_ext=0.10, sw_int=0.09,
            rend=0.64, vrouw=0.40, intl=0.15, door=(("M Physics", 1),), p_door=0.25),
        Opl("B Nederlandse Taal en Cultuur", "50016", "wo_ba", 30, groei=-0.04, uitval=0.10,
            sw_ext=0.07, sw_int=0.08, rend=0.62, vrouw=0.62, intl=0.0,
            door=(("M Geschiedenis", 1),), p_door=0.05),
        Opl("B Wijsbegeerte", "50017", "wo_ba", 26, uitval=0.14, sw_ext=0.10, sw_int=0.10,
            rend=0.55, vrouw=0.45, intl=0.10, door=(("M Geschiedenis", 1),), p_door=0.05),
        Opl("B Klassieke Talen", "50018", "wo_ba", 8, uitval=0.08, sw_ext=0.06, sw_int=0.07,
            rend=0.70, vrouw=0.55, intl=0.0, door=(("M Geschiedenis", 1),), p_door=0.05),
        # ---- wo-masters: 8 van 60 EC (een heel kleine), 4 van 120 EC ----
        Opl("M Psychologie", "60001", n=260, vrouw=0.78, intl=0.35, **WO_MA1),
        Opl("M Rechtsgeleerdheid", "60002", n=250, vrouw=0.65, intl=0.05, **WO_MA1),
        Opl("M Economie", "60003", n=190, vrouw=0.35, intl=0.38, rend=0.70, snel=0.40,
            stop=0.08, type="wo_ma", nom=1),  # minder vaak op tijd klaar
        Opl("M Bedrijfskunde", "60006", n=230, groei=0.02, vrouw=0.45, intl=0.30, **WO_MA1),
        Opl("M Communicatiewetenschap", "60007", n=120, vrouw=0.72, intl=0.30, **WO_MA1),
        Opl("M Bestuurskunde", "60011", n=95, vrouw=0.55, intl=0.10, **WO_MA1),
        Opl("M Pedagogische Wetenschappen", "60014", n=80, vrouw=0.80, intl=0.03, **WO_MA1),
        Opl("M Geschiedenis", "60016", n=7, vrouw=0.50, intl=0.10, **WO_MA1),
        Opl("M Computer Science", "60012", n=140, groei=0.04, vrouw=0.20, intl=0.45, **WO_MA2),
        Opl("M Data Science", "60013", n=90, groei=0.12, vrouw=0.30, intl=0.50, **WO_MA2),
        Opl("M Biomedical Sciences", "60021", n=110, vrouw=0.66, intl=0.30, **WO_MA2),
        Opl("M Physics", "60024", n=60, vrouw=0.25, intl=0.40, **WO_MA2),
    ],
)

HBO_MA = {"type": "hbo_ma", "nom": 1, "rend": 0.68, "snel": 0.45, "stop": 0.12}
AD = {"snel": 0.70, "stop": 0.12}

HOGESCHOOL = Instelling(
    naam=DEMO_INSTELLINGEN["99DH"],
    code="99DH",
    sector="hbo",
    regio=REGIO_HBO,
    andere={"hbo": "99XK", "hbo2": "99XL", "wo": "99XA"},
    opleidingen=[
        # ---- hbo-bachelors ----
        Opl("B Verpleegkunde", "30001", "hbo_ba", 320, uitval=0.12, sw_ext=0.07, sw_int=0.08,
            rend=0.66, vrouw=0.86, intl=0.02, deeltijd=45, door=(("M Advanced Nursing", 1),)),
        Opl("B Commerciële Economie", "30002", "hbo_ba", 280, groei=-0.05, uitval=0.15,
            sw_ext=0.09, sw_int=0.12, rend=0.60, vrouw=0.40, intl=0.05),  # instroom daalt
        Opl("B Social Work", "30003", "hbo_ba", 290, uitval=0.13, sw_ext=0.08, sw_int=0.09,
            rend=0.64, vrouw=0.80, intl=0.01, deeltijd=40, door=(("M Social Work", 1),)),
        Opl("B Pedagogiek", "30007", "hbo_ba", 160, uitval=0.12, sw_ext=0.08, sw_int=0.09,
            rend=0.64, vrouw=0.90, intl=0.01, deeltijd=35, door=(("M Leren en Innoveren", 1),)),
        Opl("B Leraar Basisonderwijs", "30008", "hbo_ba", 220, uitval=0.13, sw_ext=0.08,
            sw_int=0.09, rend=0.62, vrouw=0.80, intl=0.0, mix={"havo": 0.62, "vwo": 0.08,
            "mbo": 0.28, "overig": 0.02}, door=(("M Leren en Innoveren", 1),),
            afwijking={"uitval_nieuwste": 1.9}),  # nieuwste cohort valt vaker uit
        Opl("B HBO-ICT", "30009", "hbo_ba", 350, groei=0.02, uitval=0.15, sw_ext=0.09,
            sw_int=0.10, rend=0.58, vrouw=0.15, intl=0.08,
            mix={"havo": 0.50, "vwo": 0.10, "mbo": 0.38, "overig": 0.02},
            afwijking={"mbo_uitval": 1.6}),  # mbo'ers vallen veel vaker uit
        Opl("B Werktuigbouwkunde", "30010", "hbo_ba", 150, uitval=0.13, sw_ext=0.09,
            sw_int=0.09, rend=0.60, vrouw=0.08, intl=0.06),
        Opl("B Elektrotechniek", "30011", "hbo_ba", 90, uitval=0.13, sw_ext=0.09, sw_int=0.09,
            rend=0.60, vrouw=0.07, intl=0.08),
        Opl("B Bouwkunde", "30012", "hbo_ba", 110, uitval=0.13, sw_ext=0.08, sw_int=0.08,
            rend=0.62, vrouw=0.25, intl=0.04),
        Opl("B Communicatie", "30013", "hbo_ba", 230, uitval=0.13, sw_ext=0.09, sw_int=0.11,
            rend=0.63, vrouw=0.70, intl=0.04, afwijking={"switch_nieuwste": 2.0}),
        Opl("B International Business", "30014", "hbo_ba", 260, uitval=0.14, sw_ext=0.10,
            sw_int=0.09, rend=0.62, vrouw=0.48, intl=0.45),
        Opl("B Logistiek", "30015", "hbo_ba", 100, uitval=0.15, sw_ext=0.09, sw_int=0.09,
            rend=0.60, vrouw=0.22, intl=0.06),
        Opl("B Fysiotherapie", "30016", "hbo_ba", 180, uitval=0.06, sw_ext=0.06, sw_int=0.05,
            rend=0.80, snel=0.70, vrouw=0.60, intl=0.03,
            mix={"havo": 0.62, "vwo": 0.25, "mbo": 0.12, "overig": 0.01}),  # rendement hoog
        Opl("B Toegepaste Psychologie", "30017", "hbo_ba", 200, uitval=0.12, sw_ext=0.09,
            sw_int=0.10, rend=0.64, vrouw=0.80, intl=0.04),
        Opl("B Finance en Control", "30018", "hbo_ba", 120, uitval=0.14, sw_ext=0.09,
            sw_int=0.10, rend=0.62, vrouw=0.35, intl=0.05, deeltijd=30),
        Opl("B Creative Media and Game Technologies", "30020", "hbo_ba", 150, groei=0.08,
            uitval=0.13, sw_ext=0.09, sw_int=0.08, rend=0.62, vrouw=0.25, intl=0.12),
        Opl("B Chemie", "30021", "hbo_ba", 45, uitval=0.13, sw_ext=0.09, sw_int=0.09,
            rend=0.62, vrouw=0.45, intl=0.06),
        Opl("B Facility Management", "30022", "hbo_ba", 24, groei=-0.03, uitval=0.14,
            sw_ext=0.08, sw_int=0.10, rend=0.62, vrouw=0.60, intl=0.03),
        # ---- Ad's (2 jaar) ----
        Opl("Ad Ondernemen", "80001", "ad", 120, groei=0.06, uitval=0.19, sw_ext=0.03,
            sw_int=0.03, rend=0.60, vrouw=0.40, intl=0.01, **AD,
            door=(("B Commerciële Economie", 1),), p_door=0.2,
            afwijking={"instroom_nieuwste": 1.15}),  # instroom groeit
        Opl("Ad Pedagogisch Educatief Professional", "80002", "ad", 80, uitval=0.17,
            sw_ext=0.03, sw_int=0.04, rend=0.64, vrouw=0.88, intl=0.0, **AD,
            door=(("B Pedagogiek", 2), ("B Leraar Basisonderwijs", 1)), p_door=0.25),
        Opl("Ad Software Development", "80004", "ad", 90, groei=0.04, uitval=0.20, sw_ext=0.03,
            sw_int=0.04, rend=0.58, vrouw=0.12, intl=0.02, **AD,
            door=(("B HBO-ICT", 1),), p_door=0.2),
        # ---- hbo-masters (deeltijd, 60 EC) ----
        Opl("M Advanced Nursing", "40019", n=0, deeltijd=34, vrouw=0.85, intl=0.0, **HBO_MA),
        Opl("M Social Work", "40042", n=0, deeltijd=30, vrouw=0.80, intl=0.0, **HBO_MA),
        Opl("M Leren en Innoveren", "40043", n=0, deeltijd=40, vrouw=0.75, intl=0.0, **HBO_MA),
    ],
)

INSTELLINGEN = (UNIVERSITEIT, HOGESCHOOL)


def bestandsnaam(inst: Instelling) -> str:
    """Bestandsnaam met "demo" erin: het pakket herkent zo demodata (markering op elke pagina)."""
    return f"DEMO_{inst.sector}_{inst.code}_1cho.csv"


# ---- hulpfuncties ---------------------------------------------------------------------------------------------------
def _kies(rng: random.Random, opties: list[tuple]) -> object:
    waarden, gewichten = zip(*opties, strict=True)
    return rng.choices(waarden, weights=gewichten)[0]


def _met_odds(p: float, factor: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    o = p / (1 - p) * factor
    return o / (1 + o)


@dataclass
class Persoon:
    pnr: str
    geslacht: str
    vo: str  # categorie: vwo, havo, mbo, overig, buitenlands, onbekend
    vo_oms: str
    eindcijfer: str
    aanleg: float
    intl: bool
    eer: str
    pc4: str
    leeftijd0: int  # leeftijd op 1 oktober van `jaar0`
    jaar0: int
    eerste_ho: int
    ho_voor: str = ""
    ho_voor_inst: str = ""

    def leeftijd(self, jaar: int) -> int:
        return self.leeftijd0 + jaar - self.jaar0


class Generator:
    def __init__(self, inst: Instelling, seed: int = SEED):
        self.inst = inst
        self.rng = random.Random(f"{seed}-{inst.code}")
        self.rijen: list[list[str]] = []
        self.volgnr = 0
        # vervolgopleiding -> [(student, instroomjaar)]
        self.doorstroom: dict[str, list[tuple[Persoon, int]]] = {}

    # ---- personen ---------------------------------------------------------------------------------------------------
    def _pnr(self) -> str:
        self.volgnr += 1
        basis = 1_000_000 if self.inst.sector == "wo" else 5_000_000
        return str(basis + self.volgnr * 7 + self.rng.randrange(7))

    def _pc4(self, intl: bool) -> str:
        if intl and self.rng.random() < 0.12:
            return BUITENLAND
        if self.rng.random() < 0.015:
            return ""  # onbekend
        lo, hi = _kies(self.rng, self.inst.regio)
        return str(self.rng.randint(lo, hi))

    def _mix(self, o: Opl, vorm: str) -> dict:
        if o.mix:
            return o.mix
        if o.type == "hbo_ba" and vorm == "deeltijd":
            return MIX["hbo_ba_deeltijd"]
        return MIX[o.type]

    def persoon(self, o: Opl, vorm: str, jaar: int, p_intl: float | None = None) -> Persoon:
        rng = self.rng
        intl = rng.random() < (o.intl if p_intl is None else p_intl)
        if intl:
            vo = "buitenlands" if rng.random() < 0.88 else "onbekend"
        else:
            vo = _kies(rng, list(self._mix(o, vorm).items()))
        aanleg = rng.gauss(0, 1)
        eindcijfer = ""
        if vo in ("vwo", "havo"):
            c = 6.6 + (0.15 if vo == "vwo" else 0) + 0.35 * aanleg + rng.gauss(0, 0.25)
            eindcijfer = f"{round(min(max(c, 5.8), 8.9) * 10):03d}"
        deeltijd = vorm == "deeltijd"
        if deeltijd:
            leeftijd = int(min(max(rng.gauss(31, 7), 21), 55))
        elif o.type == "wo_ba":
            leeftijd = _kies(rng, [(18, 45), (19, 36), (20, 12), (21, 7)])
            leeftijd += 2 if vo in ("havo", "overig") else 0
            leeftijd += 1 if intl and rng.random() < 0.4 else 0
        elif o.type == "hbo_ba":
            if vo == "mbo":
                leeftijd = int(min(max(rng.gauss(20.8, 1.6), 18), 30))
            else:
                leeftijd = _kies(rng, [(17, 14), (18, 40), (19, 28), (20, 12), (21, 6)])
                leeftijd += 1 if vo == "vwo" else 0
        elif o.type == "ad":
            leeftijd = int(min(max(rng.gauss(21.5 if vo == "mbo" else 19.5, 2.2), 17), 40))
        else:  # master zonder eigen bachelor
            leeftijd = int(min(max(rng.gauss(23.5, 1.8), 21), 35))
        eerste_ho = jaar
        if o.type in ("wo_ma", "hbo_ma"):
            eerste_ho = jaar if intl else jaar - rng.randint(3, 6 if not deeltijd else 15)
        elif o.type == "wo_ba" and vo == "havo":
            eerste_ho = jaar - 1  # via een hbo-propedeuse
        elif deeltijd and rng.random() < 0.35:
            eerste_ho = jaar - rng.randint(3, 12)
        elif o.type in ("hbo_ba", "ad") and rng.random() < 0.10:
            eerste_ho = jaar - rng.randint(1, 3)  # eerder (elders) in het ho
        return Persoon(
            pnr=self._pnr(),
            geslacht="vrouw" if rng.random() < o.vrouw else "man",
            vo=vo,
            vo_oms=_kies(rng, VO_OMS[vo]),
            eindcijfer=eindcijfer,
            aanleg=aanleg,
            intl=intl,
            eer=("EER-student" if not intl or rng.random() < 0.65 else "niet-EER-student"),
            pc4=self._pc4(intl),
            leeftijd0=leeftijd,
            jaar0=jaar,
            eerste_ho=eerste_ho,
        )

    # ---- rijen --------------------------------------------------------------------------------------------------------
    def inschrijven(self, p: Persoon, o: Opl, vorm: str, start: int, laatste: int,
                    dj: int | None) -> None:  # fmt: skip
        """Een hoofdinschrijving per jaar van `start` t/m `laatste` (en het diplomajaar)."""
        tot = min(max(laatste, dj or 0), L)
        sector = "wo" if o.type.startswith("wo") else "hbo"
        for jaar in range(start, tot + 1):
            rij = {k: "" for k in KOLOMMEN}
            rij.update(
                persoonsgebonden_nummer=p.pnr,
                inschrijvingsjaar=str(jaar),
                opleidingscode=o.code,
                opleiding_actueel_equivalent=o.code,
                opleidingscode_naam_opleiding=o.naam,
                opleidingsvorm=vorm,
                opleidingsfase_actueel=FASE[o.type],
                type_hoger_onderwijs_binnen_soort_hoger_onderwijs=NIVEAU_1CHO[o.type],
                soort_hoger_onderwijs=SOORT[sector],
                soort_inschrijving_actuele_instelling=HOOFD,
                verblijfsjaar_actuele_opleiding_instelling=f"{jaar - start + 1:02d}",
                datum_uitschrijving=f"{jaar + 1}0831",
                actuele_instelling=self.inst.code,
                geslacht=p.geslacht,
                leeftijd_per_peildatum_1_oktober=f"{p.leeftijd(jaar):03d}",
                indicatie_internationale_student=(
                    "internationale student" if p.intl else "geen internationale student"
                ),
                indicatie_eer_actueel=p.eer,
                eerste_jaar_in_het_hoger_onderwijs=str(p.eerste_ho),
                hoogste_vooropleiding_voor_het_ho_omschrijving_vooropleiding=p.vo_oms,
                gem_eindcijfer_vo_van_de_hoogste_vooropl_voor_het_ho=p.eindcijfer,
                hoogste_vooropleiding_binnen_het_ho=p.ho_voor or "0",
                instelling_van_de_hoogste_vooropl_binnen_het_ho=p.ho_voor_inst,
                postcodecijfers_student_op_1_oktober=p.pc4,
            )
            if dj is not None and jaar == dj:
                datum = f"{dj + 1}{self.rng.choice(['0131', '0228', '0630', '0715', '0731', '0831'])}"
                rij.update(
                    diplomajaar=str(dj),
                    soort_diploma_instelling=DIPLOMA[o.type],
                    datum_tekening_diploma=datum,
                    datum_uitschrijving=datum,
                )
            self.rijen.append([rij[k] for k in KOLOMMEN])

    # ---- kansen --------------------------------------------------------------------------------------------------------
    def _norm(self, o: Opl, vorm: str) -> tuple[float, float]:
        """Gemiddeld relatief risico (uitval) en gemiddelde odds-ratio (diploma) in de opleiding."""
        mix = {k: v * (1 - o.intl) for k, v in self._mix(o, vorm).items()}
        mix["buitenlands"] = mix.get("buitenlands", 0) + 0.88 * o.intl
        mix["onbekend"] = mix.get("onbekend", 0) + 0.12 * o.intl
        rr = RR_UITVAL.get(o.type, {})
        e_rr = sum(w * rr.get(k, 1.0) for k, w in mix.items())
        man = RR_UITVAL_MAN.get(o.type, 1.0)
        e_rr *= o.vrouw + (1 - o.vrouw) * man
        e_or = math.exp(sum(w * math.log(OR_REND.get(k, 1.0)) for k, w in mix.items()))
        e_or *= math.exp(o.vrouw * math.log(OR_REND_VROUW.get(o.type, 1.0)))
        return e_rr, e_or

    def _jaar1(self, p: Persoon, o: Opl, vorm: str, cohort: int) -> str:
        """Uitkomst na 1 jaar: uitval, extern, intern of door."""
        e_rr, _ = self._norm(o, vorm)
        rr = RR_UITVAL.get(o.type, {}).get(p.vo, 1.0)
        if p.geslacht == "man":
            rr *= RR_UITVAL_MAN.get(o.type, 1.0)
        rr /= e_rr
        a = o.afwijking
        if p.vo == "mbo" and "mbo_uitval" in a:
            rr *= a["mbo_uitval"]
        man = 1.0
        if "man_uitval" in a:  # geldt ook voor vertrek naar een andere instelling
            man = (a["man_uitval"] if p.geslacht == "man" else 1.0) / (
                o.vrouw + (1 - o.vrouw) * a["man_uitval"]
            )
            rr *= man
        cohortfactor = math.exp(o.trend * (cohort - 2019)) * CORONA.get(cohort, 1.0)
        if cohort == L - 1 and "uitval_nieuwste" in a:
            cohortfactor *= a["uitval_nieuwste"]
        aanleg = math.exp(-0.35 * p.aanleg - 0.06)
        deeltijd = 1.6 if vorm == "deeltijd" else 1.0
        u = min(0.7, o.uitval * rr * cohortfactor * aanleg * deeltijd)
        se = o.sw_ext * math.exp(-0.15 * p.aanleg) * (0.6 if vorm == "deeltijd" else 1.0) * man
        si = o.sw_int * math.exp(-0.15 * p.aanleg) * (0.5 if vorm == "deeltijd" else 1.0)
        if cohort == L - 1 and "switch_nieuwste" in a:
            si *= a["switch_nieuwste"]
        if p.vo == "havo" and o.type == "hbo_ba":
            si *= 1.25  # havisten wisselen het vaakst (VH)
        r = self.rng.random()
        if r < u:
            return "uitval"
        if r < u + se:
            return "extern"
        if r < u + se + si:
            return "intern"
        return "door"

    def _diploma(self, p: Persoon, o: Opl, vorm: str, start: int, nom: int | None = None,
                 bonus: float = 1.0) -> tuple[int, int | None]:  # fmt: skip
        """Laatste inschrijvingsjaar en diplomajaar (of None) voor een student die doorstudeert."""
        nom = nom or o.nominaal
        snel = o.snel + (0.08 if o.type == "hbo_ba" else 0.0)
        _, e_or = self._norm(o, vorm)
        f = OR_REND.get(p.vo, 1.0) / e_or if o.type not in ("wo_ma", "hbo_ma") else 1.0
        if p.geslacht == "vrouw":
            f *= OR_REND_VROUW.get(o.type, 1.0)
        f *= math.exp(0.45 * p.aanleg) * bonus
        f *= 0.55 if vorm == "deeltijd" and o.type not in ("wo_ma", "hbo_ma") else 1.0
        p_rend = _met_odds(o.rend, f)
        p_snel = _met_odds(snel, math.exp(0.3 * p.aanleg))
        p_stop = o.stop * (1.0 / f) ** 0.5
        r = self.rng.random()
        if r < p_rend:
            dj = start + nom - 1 if self.rng.random() < p_snel else start + nom
            return dj, dj
        if r < p_rend + p_stop:
            return start + self.rng.randint(1 if nom > 1 else 0, nom), None
        r2 = self.rng.random()
        laat = o.laat if o.laat is not None else LAAT[o.type]
        if r2 < laat * 0.84:
            return start + nom + 1, start + nom + 1
        if r2 < laat:
            return start + nom + 2, start + nom + 2
        return start + nom + self.rng.randint(1, 2), None

    # ---- opleidingen ----------------------------------------------------------------------------------------------------
    def _aantal(self, o: Opl, n: int, jaar: int) -> int:
        """Eerstejaars in `jaar`: groei, ruis, coronabult in 2020 en een afwijkend nieuwste cohort."""
        x = n * (1 + o.groei) ** (jaar - L) * math.exp(self.rng.gauss(0, 0.06))
        x *= 1.08 if jaar == 2020 else 1.0
        if jaar == L and "instroom_nieuwste" in o.afwijking:
            x *= o.afwijking["instroom_nieuwste"]
        return max(0, round(x))

    def _switch_doel(self, o: Opl, vorm: str) -> Opl | None:
        kandidaten = [
            (x, x.n if vorm == "voltijd" else x.deeltijd)
            for x in self.inst.opleidingen
            if x.type == o.type and x is not o and (x.n if vorm == "voltijd" else x.deeltijd) > 0
        ]
        return _kies(self.rng, kandidaten) if kandidaten else None

    def _na_diploma(self, p: Persoon, o: Opl, vorm: str, dj: int) -> None:
        """Doorstroom na het diploma naar een vervolgopleiding van de instelling."""
        if not o.door or vorm != "voltijd":
            return
        standaard = {"wo_ba": 0.45, "hbo_ba": 0.02, "ad": 0.2}.get(o.type, 0.0)
        p_door = o.p_door if o.p_door is not None else standaard
        r = self.rng.random()
        if r < p_door:
            start = dj + 1
        elif o.type == "wo_ba" and r < p_door * 1.25:
            start = dj + 2  # na een tussenjaar
        else:
            return
        if start > L:
            return
        naam = _kies(self.rng, list(o.door))
        p.ho_voor = "906" if o.type == "wo_ba" else ("804" if o.type == "hbo_ba" else "")
        p.ho_voor_inst = self.inst.code
        self.doorstroom.setdefault(naam, []).append((p, start))

    def bachelor(self, o: Opl, vorm: str, n: int) -> None:
        for cohort in range(EERSTE_BA, L + 1):
            for _ in range(self._aantal(o, n, cohort)):
                p = self.persoon(o, vorm, cohort)
                self._volg(p, o, vorm, cohort)

    def _volg(self, p: Persoon, o: Opl, vorm: str, start: int, nom: int | None = None,
              switcher: bool = False) -> None:  # fmt: skip
        """Een student in een bachelor of Ad, vanaf `start` (eerstejaars opleiding)."""
        uit = "door" if switcher else self._jaar1(p, o, vorm, start)
        if switcher and self.rng.random() < o.uitval * 0.6:
            uit = "uitval"
        if uit in ("uitval", "extern"):
            self.inschrijven(p, o, vorm, start, start, None)
            return
        if uit == "intern":
            doel = self._switch_doel(o, vorm)
            if doel is not None:
                self.inschrijven(p, o, vorm, start, start, None)
                if start + 1 <= L:
                    self._volg(p, doel, vorm, start + 1, switcher=True)
                return
        laatste, dj = self._diploma(p, o, vorm, start, nom=nom)
        self.inschrijven(p, o, vorm, start, laatste, dj)
        if dj is not None and dj <= L:
            self._na_diploma(p, o, vorm, dj)

    def doorstroom_ad(self) -> None:
        """Ad-gediplomeerden in een verwante hbo-bachelor: eerstejaars opleiding, met vrijstellingen."""
        for o in self.inst.opleidingen:
            if o.type != "hbo_ba":
                continue
            for p, start in self.doorstroom.pop(o.naam, []):
                p.ho_voor, p.ho_voor_inst = "", ""
                self._volg(p, o, "voltijd", start, nom=2, switcher=True)

    def master(self, o: Opl) -> None:
        vorm = "voltijd" if o.n > 0 else "deeltijd"
        n = o.n or o.deeltijd
        intern: dict[int, list[Persoon]] = {}
        for p, start in self.doorstroom.pop(o.naam, []):
            intern.setdefault(start, []).append(p)
        andere = self.inst.andere
        for cohort in range(EERSTE_MA, L + 1):
            eigen = intern.get(cohort, [])
            doel = self._aantal(o, n, cohort)
            extern = max(doel - len(eigen), round(0.15 * doel))
            for p in eigen:
                self._master_volg(p, o, vorm, cohort, bonus=1.25)
            # het aandeel internationaal geldt voor de hele instroom, eigen doorstromers meegeteld
            n_intl = o.intl * (len(eigen) + extern) - sum(p.intl for p in eigen)
            p_intl = min(0.9, max(0.05 * o.intl, n_intl / extern)) if extern else 0.0
            for _ in range(extern):
                p = self.persoon(o, vorm, cohort, p_intl)
                if not p.intl:
                    if o.type == "wo_ma":
                        r = self.rng.random()
                        p.ho_voor, p.ho_voor_inst = (
                            ("906", _kies(self.rng, [(andere["wo"], 3), (andere["wo2"], 2)]))
                            if r < 0.72
                            else ("804", andere["hbo"])
                        )
                    else:
                        p.ho_voor = "804"
                        p.ho_voor_inst = _kies(self.rng, [(andere["hbo"], 3), (andere["hbo2"], 1)])
                self._master_volg(p, o, vorm, cohort)

    def _master_volg(self, p: Persoon, o: Opl, vorm: str, start: int, bonus: float = 1.0) -> None:
        laatste, dj = self._diploma(p, o, vorm, start, bonus=bonus)
        self.inschrijven(p, o, vorm, start, laatste, dj)

    def maak(self) -> list[list[str]]:
        bachelors = [o for o in self.inst.opleidingen if o.type in ("wo_ba", "hbo_ba", "ad")]
        # Ad's eerst: hun gediplomeerden stromen door naar een hbo-bachelor
        for o in sorted(bachelors, key=lambda x: x.type != "ad"):
            if o.n:
                self.bachelor(o, "voltijd", o.n)
            if o.deeltijd:
                self.bachelor(o, "deeltijd", o.deeltijd)
        self.doorstroom_ad()
        for o in self.inst.opleidingen:
            if o.type in ("wo_ma", "hbo_ma"):
                self.master(o)
        # volgorde zoals een 1CHO-export: per student, per jaar
        self.rijen.sort(key=lambda r: (int(r[0]), int(r[1])))
        return self.rijen


def schrijf(inst: Instelling, map_: str | Path, seed: int = SEED) -> Path:
    pad = Path(map_) / bestandsnaam(inst)
    pad.parent.mkdir(parents=True, exist_ok=True)
    rijen = Generator(inst, seed).maak()
    with pad.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";", lineterminator="\n")
        w.writerow(KOLOMMEN)
        w.writerows(rijen)
    return pad


def maak_demodata(map_: str | Path, seed: int | None = None) -> list[Path]:
    """Schrijf beide demobestanden naar `map_` en geef de paden."""
    seed = SEED if seed is None else seed
    return [schrijf(inst, map_, seed) for inst in INSTELLINGEN]
