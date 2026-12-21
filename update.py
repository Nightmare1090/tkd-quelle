"""Holt die aktuelle Tabelle der Oberliga B von fvb-berlin.de und schreibt data.json.

Läuft automatisch per GitHub Action. Ergebnisse früherer Spieltage bleiben in
data.json erhalten, neue kommen dazu.
"""
import io
import json
import re
import sys
import unicodedata
from pathlib import Path

import pdfplumber
import requests

LIGA = "Oberliga B"
SEITE = "https://www.fvb-berlin.de/stadt-oberliga"
BASIS = "https://www.fvb-berlin.de/"
DATEI = Path(__file__).with_name("data.json")
UA = {"User-Agent": "Mozilla/5.0 (Bowling-Tabelle Update)"}

# Teamnummern wie im Spielplan der Saison 2026/27
TEAMS = {
    1: "FG Südwest",
    2: "Greenhorn 72 (4)",
    3: "CityRillas Berlin Hasenheide (2)",
    4: "Bundesdruckerei",
    5: "SV Weißblau Allianz",
    6: "BowlHouse Berlin 2001",
    7: "TKD Quelle (2)",
    8: "Team MV",
    9: "Team Iratus",
    10: "Team Bowling World (3)",
}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    return re.sub(r"\s+", " ", s).strip()


# längste Namen zuerst, damit "Team Bowling World (3)" nicht als Teil eines anderen erkannt wird
NAMEN = sorted(((norm(n), nr) for nr, n in TEAMS.items()), key=lambda x: -len(x[0]))
NAME_RE = "|".join(re.escape(n) for n, _ in NAMEN)
NR = dict(NAMEN)


def tabelle_url() -> str:
    html = requests.get(SEITE, headers=UA, timeout=60).text
    i = html.find(LIGA)
    if i < 0:
        raise SystemExit(f"'{LIGA}' nicht auf {SEITE} gefunden")
    links = re.findall(r"_files/ugd/[0-9a-f_]+\.pdf", html[i:i + 20000])
    if len(links) < 2:
        raise SystemExit("PDF-Links nicht gefunden")
    return BASIS + links[1]  # erster Link = Spielplan, zweiter = Tabelle


def lesen(url: str) -> dict:
    pdf = requests.get(url, headers=UA, timeout=60).content
    with pdfplumber.open(io.BytesIO(pdf)) as p:
        text = norm(p.pages[0].extract_text() or "")
    if LIGA.replace(" ", "") not in text.replace(" ", ""):
        raise SystemExit("PDF ist nicht die Tabelle der " + LIGA)

    m = re.search(r"Ergebnisse vom (\d+)\. Spieltag am (\d\d\.\d\d\.\d{4})", text)
    if not m:
        raise SystemExit("Spieltag/Datum nicht gefunden")
    spieltag, datum = int(m.group(1)), m.group(2)

    teil_erg = text[m.end():text.find("Tabellenstand")]
    erg = []
    for z in re.finditer(rf"({NAME_RE}) \d+ ({NAME_RE}) \d+ (\d+:\d+) (\d+:\d+)", teil_erg):
        erg.append([NR[z.group(1)], NR[z.group(2)], z.group(3), z.group(4)])

    teil_tab = text[text.find("Tabellenstand"):text.find("Ligarekorde")]
    tab = []
    for z in re.finditer(
        rf"(\d+)\. (\d+)\. ({NAME_RE}) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+,\d+) (\d+) (\d+)", teil_tab
    ):
        g = z.groups()
        tab.append([int(g[0]), int(g[1]), NR[g[2]], int(g[3]), int(g[4]), int(g[5]), int(g[6]),
                    int(g[7]), g[8], int(g[9]), int(g[10])])

    if len(tab) != len(TEAMS) or len(erg) != len(TEAMS) // 2:
        raise SystemExit(f"Unerwartetes PDF-Format: {len(tab)} Tabellenzeilen, {len(erg)} Ergebnisse")
    return {"spieltag": spieltag, "datum": datum, "tabelle": tab, "ergebnisse": erg, "quelle": url}


def main() -> None:
    neu = lesen(tabelle_url())
    alt = json.loads(DATEI.read_text("utf-8")) if DATEI.exists() else {}
    ergebnisse = alt.get("ergebnisse", {})
    ergebnisse[str(neu["spieltag"])] = neu["ergebnisse"]
    daten = {
        "stand": {"spieltag": neu["spieltag"], "datum": neu["datum"]},
        "tabelle": neu["tabelle"],
        "ergebnisse": dict(sorted(ergebnisse.items(), key=lambda kv: int(kv[0]))),
        "quelle": neu["quelle"],
    }
    if daten == alt:
        print("Keine Änderung")
        return
    DATEI.write_text(json.dumps(daten, ensure_ascii=False, indent=1) + "\n", "utf-8")
    print(f"Aktualisiert: {neu['spieltag']}. Spieltag vom {neu['datum']}")


if __name__ == "__main__":
    sys.exit(main())
