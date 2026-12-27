"""Holt Tabelle, Spielplan, Ansetzungen, Spielberichte und Statistik der Oberliga Frauen von nuLiga
und schreibt handball/data.json. Läuft alle 4 Stunden per GitHub Action (handball.yml).

Sicherheitsnetz: Passt etwas nicht zusammen (Prüfung in pruefe.py, fehlende Seite, umgebaute Tabelle),
bleibt data.json unverändert und das Programm endet mit einem Fehler.
Datenschutz: Spielerinnen nur als Vorname + Anfangsbuchstabe, nie volle Nachnamen (auch nicht im Protokoll).
"""
import copy
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

DATEI = Path(__file__).with_name("data.json")
SERVER = "https://hvberlin-handball.liga.nu"
BASIS = SERVER + "/cgi-bin/WebObjects/nuLigaHBDE.woa/wa/"
LIGA = "championship=HVBerlin+26%2F27&group=495108"
UA = {"User-Agent": "Mozilla/5.0 (Blau-Weiss-1890-Handballseite Update)"}

# Schreibweise bei nuLiga -> Schreibweise auf der Seite (nur, wo sie abweicht)
NAMEN = {
    "SG Hermsd.-Waidm.lust": "SG Hermsdorf-Waidmannslust",
    "Sp.Vg. Blau-Weiß 1890": "Blau-Weiß 1890",
    "Füchse Berlin Reindf. II": "Füchse Berlin Reinickendorf II",
    "SG Rotation P. B.": "SG Rotation Prenzlauer Berg",
}
# Die Spielerstatistik nennt den Verein statt der Mannschaft: Stichwort im Vereinsnamen -> Mannschaft
VEREINE = {
    "Hermsdorf": "SG Hermsdorf-Waidmannslust", "Füchse": "Füchse Berlin Reinickendorf II",
    "Blau-Weiß 1890": "Blau-Weiß 1890", "Sport-Verein 1892": "BSV 92", "Pro Sport": "Pro Sport 24",
    "Lichtenrade": "VfL Lichtenrade", "Rudow": "TSV Rudow", "Spandau": "VfV Spandau II",
    "Rotation": "SG Rotation Prenzlauer Berg", "OSC-Schöneberg": "SG OSF Berlin II",
    "Verein von 1850": "BTV 1850", "NARVA": "SG NARVA Berlin",
}


class Fehler(Exception):
    pass


def text(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ")).strip() if el else ""


def seite(url: str) -> BeautifulSoup:
    for versuch in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=60)
            r.raise_for_status()
            time.sleep(1.5)
            return BeautifulSoup(r.text, "html.parser")
        except requests.RequestException as e:
            grund = e
            if e.response is not None and e.response.status_code in (403, 429):
                break  # nuLiga lehnt ab: nicht nachbohren, der nächste geplante Lauf versucht es wieder
            time.sleep(10 * (versuch + 1))
    code = grund.response.status_code if grund.response is not None else type(grund).__name__
    raise Fehler(f"nuLiga nicht erreichbar ({code}): {url.split('/wa/')[-1]}")


def zeilen(tab) -> list:
    return [tr.find_all("td", recursive=False) for tr in tab.find_all("tr") if tr.find("td")]


def kopf(tab) -> list:
    """Letzte reine Kopfzeile einer Tabelle."""
    return next(([text(c) for c in tr.find_all("th")] for tr in reversed(tab.find_all("tr"))
                 if tr.find("th") and not tr.find("td")), [])


def finde(s: BeautifulSoup, *spalten: str) -> list:
    return [t for t in s.find_all("table", class_="result-set") if set(spalten) <= set(kopf(t))]


def mannschaft(n: str) -> str:
    return NAMEN.get(n, n)


def verein(n: str) -> str:
    treffer = {t for k, t in VEREINE.items() if k in n}
    if len(treffer) != 1:
        raise Fehler(f"Verein nicht zugeordnet: {n}")
    return treffer.pop()


def kurzname(n: str) -> str:
    """'Muster, Maria' -> 'Maria M.' (auch bei 'von Muster, Maria')."""
    nach, _, vor = (x.strip() for x in n.partition(","))
    gross = re.search(r"[^\W\d_]", re.sub(r"^(?:[a-zäöüß']+\s+)+", "", nach))
    if not vor or not gross:
        raise Fehler("Name einer Spielerin nicht lesbar")
    return f"{vor.split()[0]} {gross.group(0).upper()}."  # nur der erste Vorname


def zahl(s: str) -> int:
    return int(s) if s else 0


def tabelle() -> list:
    t = finde(seite(f"{BASIS}groupPage?{LIGA}"), "Mannschaft", "Begegnungen", "Tore")
    if len(t) != 1:
        raise Fehler("Tabelle nicht gefunden")
    k, out = kopf(t[0]), []
    for z in zeilen(t[0]):
        w = dict(zip(k, map(text, z)))
        a, b = w["Tore"].split(":")
        out.append([mannschaft(w["Mannschaft"]), *(int(w[x]) for x in ("Begegnungen", "S", "U", "N")), int(a), int(b)])
    return out


def spielplan() -> list:
    """Alle Spiele der Liga als dict, in der Reihenfolge von nuLiga."""
    t = finde(seite(f"{BASIS}groupPage?displayTyp=vorrunde&displayDetail=meetings&{LIGA}"),
              "Datum", "Zeit", "Heimmannschaft", "Gastmannschaft")
    if len(t) != 1:
        raise Fehler("Spielplan nicht gefunden")
    out, datum = [], None
    for z in zeilen(t[0]):
        if len(z) < 8:
            raise Fehler("Spielplan hat einen neuen Aufbau")
        if m := re.fullmatch(r"(\d\d)\.(\d\d)\.(\d{4})", text(z[1])):
            datum = "-".join(reversed(m.groups()))
        zeit = re.match(r"\d\d:\d\d", text(z[2]))
        s = {"datum": datum, "zeit": zeit and zeit.group(0), "halle": text(z[3]), "heim": mannschaft(text(z[5])),
             "gast": mannschaft(text(z[6])), "tore": None, "sr": None, "bericht": None,
             "hallenlink": (z[3].find("a", href=True) or {}).get("href")}
        if not s["zeit"] or s["zeit"] == "00:01":  # Platzhalter: Termin offen
            s["datum"] = s["zeit"] = None
        feld = text(z[7])
        if m := re.match(r"(\d+):(\d+)\b", feld):
            s["tore"] = [int(m.group(1)), int(m.group(2))]
            s["bericht"] = (z[7].find("a", href=re.compile("groupMeetingReport")) or {}).get("href")
            if not s["datum"]:
                raise Fehler("Ergebnis ohne Datum")
        elif re.fullmatch(r"[^\W\d_][^\s/]*\.(/[^\W\d_][^\s/]*)?", feld) and z[7].find(title=True):
            s["sr"] = feld
        elif feld:
            print(f"::warning::Unbekannter Eintrag „{feld}“ im Spielplan ({s['heim']} - {s['gast']})")
        out.append(s)
    return out


def bericht(link: str, team: str, spiel: dict) -> dict | None:
    """Spielbericht für team; None, wenn er noch fehlt oder unvollständig ist."""
    s = seite(SERVER + link)
    kader = finde(s, "Trikot", "Name, Vorname", "Tore", "7M")
    rollen = finde(s, "Rolle", "Name, Vorname")
    halb = next((m.group(1) for t in s.find_all("table") for z in zeilen(t)
                 if len(z) == 2 and text(z[0]) == "Endstand" or len(z) == 2 and text(z[0]).startswith("Erg")
                 if (m := re.search(r"\((\d+:\d+)\)", text(z[1])))), None)
    if len(kader) != 2 or len(rollen) != 1 or not halb:
        return None
    sr = [text(z[1]).split(",")[0].strip()[:4] + "." for z in zeilen(rollen[0])
          if re.fullmatch(r"SR [AB]", text(z[0])) and text(z[1])]
    t = kader[0 if spiel["heim"] == team else 1]
    k = kopf(t)
    i = {x: k.index(x) for x in ("Trikot", "Name, Vorname", "Tore", "7M", "g. Karte", "1.", "2.", "3.", "o.B.", "m.B.")}
    leute = []
    for z in zeilen(t):
        w = [text(c) for c in z]
        if len(w) != len(k) or not w[i["Trikot"]].isdigit():
            continue  # Offizielle (A-D) und Summenzeilen
        sieben = [int(x) for x in w[i["7M"]].split("/")] if w[i["7M"]] else [0, 0]
        leute.append([kurzname(w[i["Name, Vorname"]]), zahl(w[i["Tore"]]), *sieben, int(bool(w[i["g. Karte"]])),
                      sum(bool(w[i[x]]) for x in ("1.", "2.", "3.")), int(bool(w[i["o.B."]] or w[i["m.B."]]))])
    if not sr or sum(p[1] for p in leute) != spiel["tore"][0 if spiel["heim"] == team else 1]:
        return None
    return {"halbzeit": halb, "schiedsrichter": "/".join(sr), "spielerinnen": leute}


def rangliste(art: str) -> list:
    t = finde(seite(f"{BASIS}groupMeetingStatistics?displayType={art}&{LIGA}"), "Rang", "Spieler", "Verein")
    if len(t) != 1:
        raise Fehler(f"Statistik {art} nicht gefunden")
    k = kopf(t[0])
    return [dict(zip(k, map(text, z))) for z in zeilen(t[0])]


def teamstatistik() -> dict:
    out = {}
    for t in seite(f"{BASIS}groupMeetingStatistics?displayType=groupAndTeams&{LIGA}").find_all("table", class_="result-set"):
        m = re.fullmatch(r"(.+) \((\d+)/22 Spiele\)", text(t.find("th")))
        if m:
            w = {text(z[0]): text(z[1]) for z in zeilen(t) if len(z) >= 2}
            out[mannschaft(m.group(1))] = [zahl(w[x]) for x in (
                "7m-Tore", "7m-Versuche", "Gelbe Karten", "Zeitstrafen gesamt", "Rote Karten")] + [int(m.group(2))]
    return out


def halle(link: str | None) -> list:
    if not link:
        raise Fehler("Neue Halle ohne Adresse")
    s = seite(SERVER + link)
    name = re.sub(r"\s*\(\d+\).*", "", text(s.find("h1")))
    h2 = next((h for h in s.find_all("h2") if text(h) == "Hallenadresse"), None)
    teile = [re.sub(r"\s+", " ", x) for x in h2.find_next("p").stripped_strings] if h2 else []
    ort = next((n for n, x in enumerate(teile) if re.match(r"\d{5} ", x)), None)
    if not name or not ort:
        raise Fehler("Adresse einer neuen Halle nicht lesbar")
    return [name, ", ".join(teile[:ort + 1])]


def summen_passen(d: dict) -> bool:
    """Ergeben die Spielberichte 7m, Zeitstrafen und Rote Karten der Mannschaftsstatistik?"""
    b, ts = d["berichte"], d["teamstatistik"].get(d["team"])
    if not ts or ts[5] != len(b):
        return True  # Berichte und Statistik sind verschieden weit, nicht vergleichbar
    p = [s for x in b.values() for s in x["spielerinnen"]]
    return [sum(s[n] for s in p) for n in (2, 3, 5, 6)] == [ts[0], ts[1], ts[3], ts[4]]


def neu(alt: dict) -> dict:
    d = copy.deepcopy(alt)
    team = d["team"]
    plan = spielplan()
    teams = {r[0] for r in d["tabelle"]}
    if len(plan) != 132 or {s["heim"] for s in plan} != teams:
        raise Fehler(f"Spielplan unvollständig oder unbekannte Mannschaft ({len(plan)} Spiele)")
    gespielt = sorted((s for s in plan if s["tore"]), key=lambda s: s["datum"])
    d["ergebnisse"] = [[s["datum"], s["heim"], s["gast"], *s["tore"]] for s in gespielt]
    if len(d["ergebnisse"]) < len(alt["ergebnisse"]):
        raise Fehler("nuLiga zeigt weniger Ergebnisse als bisher")
    d["tabelle"] = tabelle()

    eigene = {(s["heim"], s["gast"]): s for s in plan if team in (s["heim"], s["gast"])}
    d["spiele"] = [[s["datum"], s["zeit"], s["halle"], h, g] for *_, h, g in alt["spiele"] for s in [eigene[h, g]]]
    for s in eigene.values():
        if s["halle"] not in d["hallen"]:
            d["hallen"][s["halle"]] = halle(s["hallenlink"])
    d["ansetzungen"] = {s["datum"]: s["sr"] for s in sorted(eigene.values(), key=lambda s: s["datum"] or "")
                        if s["sr"] and s["datum"]}

    meine = [s for s in gespielt if team in (s["heim"], s["gast"])]

    def berichte(vorhanden: dict) -> dict:
        out = {}
        for s in meine:
            b = vorhanden.get(s["datum"])
            if b and sum(p[1] for p in b["spielerinnen"]) != s["tore"][0 if s["heim"] == team else 1]:
                b = None  # Ergebnis wurde nachträglich geändert
            b = b or (bericht(s["bericht"], team, s) if s["bericht"] else None)
            if b:
                out[s["datum"]] = b
            else:
                print(f"Spielbericht vom {s['datum']} fehlt noch, nächster Lauf versucht es wieder")
        return out

    d["berichte"] = berichte(alt.get("berichte", {}))
    # Auch ohne neues Ergebnis abrufen: nuLiga trägt Statistik und Korrekturen oft später nach.
    d["teamstatistik"] = teamstatistik()
    if set(d["teamstatistik"]) != teams:
        raise Fehler("Mannschaftsstatistik unvollständig")
    if not summen_passen(d):
        print("Berichte passen nicht zur Statistik, alle Berichte werden neu geholt")
        d["berichte"] = berichte({})
        if not summen_passen(d):
            raise Fehler("Spielberichte und Mannschaftsstatistik widersprechen sich")
    tore, sieben = rangliste("playerGoals"), rangliste("playerSevenMeterGoals")
    d["werferinnen"] = [[kurzname(r["Spieler"]), int(r["Tore"]), int(r["Spiele"]), int(r["Rang"].rstrip("."))]
                        for r in tore if verein(r["Verein"]) == team]
    d["ligaspitze"] = {
        "tore": [[kurzname(r["Spieler"]), verein(r["Verein"]), int(r["Tore"]), int(r["Spiele"])] for r in tore[:5]],
        "siebenmeter": [[kurzname(r["Spieler"]), verein(r["Verein"]), int(r["7m-Tore"]), int(r["7m-Versuche"])]
                        for r in sieben[:5]]}
    if not d["werferinnen"] or any(len(x) != 5 for x in d["ligaspitze"].values()):
        raise Fehler("Torschützenliste unvollständig")
    return d


def main() -> int:
    roh = DATEI.read_text(encoding="utf-8")
    alt = json.loads(roh)
    if len(alt.get("berichte", {})) == 22 and len(alt["ergebnisse"]) == 132:
        print("Saison ist komplett eingetragen. Dieser Zeitplan kann abgeschaltet werden.")
        return 0
    try:
        d = neu(alt)
    except Fehler as e:
        print(f"::error::{e}. data.json bleibt unverändert.")
        return 1
    except Exception as e:  # noqa: BLE001 - z. B. umgebaute Seite; nur die Art nennen, keine Namen
        print(f"::error::nuLiga-Seite nicht lesbar ({type(e).__name__}, Zeile {e.__traceback__.tb_next.tb_lineno if e.__traceback__.tb_next else '?'}). data.json bleibt unverändert.")
        return 1
    if d == alt:
        print("Nichts Neues")
        return 0
    print("Neu:", ", ".join(k for k in d if d[k] != alt.get(k)))
    d["stand"] = datetime.now(ZoneInfo("Europe/Berlin")).strftime("%d.%m.%Y")
    DATEI.write_text(json.dumps(d, ensure_ascii=False, indent=0) + ("\n" if roh.endswith("\n") else ""), encoding="utf-8")
    p = subprocess.run([sys.executable, str(DATEI.with_name("pruefe.py"))], capture_output=True, text=True)
    print(p.stdout.strip())
    if p.returncode:
        DATEI.write_text(roh, encoding="utf-8")
        print("::error::Prüfung nicht bestanden. data.json bleibt unverändert.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
