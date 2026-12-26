"""Holt Tabelle, Spielplan und Torschützinnen der Oberliga Frauen von nuLiga und schreibt data.json.

Läuft per GitHub Action jeden Sonntagabend. Passt etwas nicht zusammen, bricht das
Programm ab und data.json bleibt, wie sie ist.
"""
import json
import re
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

DATEI = Path(__file__).with_name("data.json")
BASIS = "https://hvberlin-handball.liga.nu/cgi-bin/WebObjects/nuLigaHBDE.woa/wa/"
STAFFEL = "championship=HVBerlin+26%2F27&group=495108"
PLAN = BASIS + "groupPage?displayTyp=vorrunde&displayDetail=meetings&" + STAFFEL
TABELLE = BASIS + "groupPage?" + STAFFEL
TORE = BASIS + "groupMeetingStatistics?displayType=playerGoals&" + STAFFEL
ICH = "Blau-Weiß 1890"
NAMEN = {
    "Sp.Vg. Blau-Weiß 1890": ICH,
    "SG Hermsd.-Waidm.lust": "SG Hermsdorf-Waidmannslust",
    "Füchse Berlin Reindf. II": "Füchse Berlin Reinickendorf II",
    "SG Rotation P. B.": "SG Rotation Prenzlauer Berg",
}


class Zeilen(HTMLParser):
    """Sammelt alle Tabellenzeilen einer Seite als Listen von Zelltexten."""

    def __init__(self):
        super().__init__()
        self.zeilen, self.zelle = [], None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.zeilen.append([])
            self.zelle = None
        elif tag in ("td", "th") and self.zeilen:
            self.zeilen[-1].append("")
            self.zelle = True

    def handle_endtag(self, tag):
        if tag in ("td", "th", "tr"):
            self.zelle = None

    def handle_data(self, text):
        if self.zelle:
            self.zeilen[-1][-1] += text


def zeilen(html):
    p = Zeilen()
    p.feed(html)
    return [[" ".join(c.split()) for c in z] for z in p.zeilen if z]


def name(t):
    return NAMEN.get(t, t)


def lies_tabelle(zz):
    tab = []
    for z in zz:
        for i, c in enumerate(z):
            # Rang, Mannschaft, Begegnungen, S, U, N, Tore, Differenz, Punkte
            if (re.fullmatch(r"\d{1,2}", c) and len(z) >= i + 9 and all(x.isdigit() for x in z[i + 2:i + 6])
                    and re.fullmatch(r"\d+:\d+", z[i + 6])):
                tab.append([name(z[i + 1]), *map(int, z[i + 2:i + 6]), *map(int, z[i + 6].split(":"))])
                break
    return tab


def lies_plan(zz):
    spiele, datum = [], None
    for z in zz:
        nr = next((i for i, c in enumerate(z) if re.fullmatch(r"\d{6}", c)), None)
        if nr is None or len(z) < nr + 3:
            continue
        vorn = z[:nr]
        d = next((m for c in vorn if (m := re.search(r"(\d\d)\.(\d\d)\.(\d{4})", c))), None)
        if d:
            datum = f"{d[3]}-{d[2]}-{d[1]}"
        elif any("offen" in c.lower() for c in vorn):
            datum = None
        t = next((m[0] for c in vorn if (m := re.search(r"\b\d\d:\d\d\b", c))), None)
        halle = next((c for c in reversed(vorn) if re.fullmatch(r"\d{3}", c)), None)
        erg = next((c for c in z[nr + 3:] if re.fullmatch(r"\d{1,2}:\d{1,2}", c)), None)
        fest = datum and t and t != "00:01"  # 00:01 Uhr ist bei nuLiga der Platzhalter
        spiele.append(dict(nr=int(z[nr]), d=datum if fest else None, t=t if fest else None, h=halle,
                           heim=name(z[nr + 1]), gast=name(z[nr + 2]),
                           erg=list(map(int, erg.split(":"))) if erg else None))
    return spiele


def lies_tore(zz):
    out = []
    for z in zz:
        for i, c in enumerate(z):
            if ", " in c and i + 3 < len(z) and ICH in z[i + 1] and z[i + 2].isdigit() and z[i + 3].isdigit():
                nach, vor = c.split(", ", 1)
                rang = re.match(r"\d+", z[i - 1]) if i else None
                if rang:
                    # öffentlich nur Vorname und Anfangsbuchstabe
                    out.append([f"{vor.split()[0]} {nach[0]}.", int(z[i + 2]), int(z[i + 3]), int(rang[0])])
                break
    return sorted(out, key=lambda r: r[3])


def baue(alt, tab, plan, tore):
    teams = {r[0] for r in tab}
    assert len(tab) == 12 and ICH in teams, f"Tabelle unvollständig: {len(tab)} Teams"
    assert len({s["nr"] for s in plan}) == len(plan) == 132, f"Spielplan unvollständig: {len(plan)} Spiele"
    assert {s["heim"] for s in plan} | {s["gast"] for s in plan} == teams, "Mannschaftsnamen passen nicht zusammen"
    erg = [[s["d"], s["heim"], s["gast"], *s["erg"]] for s in plan if s["erg"] and s["d"]]
    assert len(erg) >= len(alt["ergebnisse"]) - 2, "Weniger Ergebnisse als vorher"
    erg.sort(key=lambda r: r[0])

    # Hinrunde = erste Partie gegen einen Gegner, Rückrunde = zweite
    gesehen, hin, rueck = set(), [], []
    for s in sorted((s for s in plan if ICH in (s["heim"], s["gast"])), key=lambda s: s["nr"]):
        gegner = s["gast"] if s["heim"] == ICH else s["heim"]
        (rueck if gegner in gesehen else hin).append(s)
        gesehen.add(gegner)
    assert len(hin) == len(rueck) == 11, "Eigene Spiele unvollständig"
    hallen, spiele = dict(alt["hallen"]), []
    for s in [x for runde in (hin, rueck) for x in sorted(runde, key=lambda s: (s["d"] is None, s["d"] or ""))]:
        h = s["h"] or next((x[2] for x in alt["spiele"] if x[3:] == [s["heim"], s["gast"]]), "651")
        hallen.setdefault(h, [f"Halle {h}", "Adresse siehe nuLiga, Berlin"])
        spiele.append([s["d"], s["t"], h, s["heim"], s["gast"]])
    stand = datetime.now(ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y")
    return dict(team=ICH, stand=stand, tabelle=tab, ergebnisse=erg, spiele=spiele, hallen=hallen,
                werferinnen=tore or alt["werferinnen"])


def hole(url):
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (Handball-Tabelle Update)"}, timeout=60)
    r.raise_for_status()
    r.encoding = "utf-8"
    return zeilen(r.text)


if __name__ == "__main__":
    alt = json.loads(DATEI.read_text(encoding="utf-8"))
    neu = baue(alt, lies_tabelle(hole(TABELLE)), lies_plan(hole(PLAN)), lies_tore(hole(TORE)))
    DATEI.write_text(json.dumps(neu, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"Stand {neu['stand']}: {len(neu['ergebnisse'])} Ergebnisse, {len(neu['werferinnen'])} Werferinnen")
