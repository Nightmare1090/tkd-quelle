"""Holt Spielpläne und Tabellen der Oberligen A-D von fvb-berlin.de und schreibt data.json.

Die Saison hat zwei Phasen:
  1. Hinrunde in Oberliga A oder B (18 Spieltage).
  2. Danach spielen die Plätze 1-5 von A und B in Oberliga C (Aufstiegsrunde),
     die Plätze 6-10 in Oberliga D (Abstiegsrunde). Deren Spielpläne nennen statt
     Mannschaften Platzhalter wie "2. OL-B"; die werden aufgelöst, sobald die
     Hinrunde vorbei ist.
Das Programm findet selbst heraus, wo TEAM gerade spielt.

Läuft per GitHub Action: dienstags ab 4 Uhr (Berlin) stündlich, Mittwoch bis Sonntag
dreimal täglich. Es ruft nur ab, solange das Ergebnis des letzten Spieltags fehlt oder
noch kein künftiger Spieltag bekannt ist. Mit FORCE=true wird immer abgerufen.
"""
import io
import json
import os
import re
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pdfplumber
import requests

TEAM = "TKD Quelle (2)"
LIGEN = ["A", "B", "C", "D"]
SEITE = "https://www.fvb-berlin.de/stadt-oberliga"
BASIS = "https://www.fvb-berlin.de/"
DATEI = Path(__file__).with_name("data.json")
UA = {"User-Agent": "Mozilla/5.0 (Bowling-Tabelle Update)"}
BERLIN = ZoneInfo("Europe/Berlin")
FRUEHESTE_STUNDE = 4


def norm(s: str) -> str:
    return re.sub(r"[ \t]+", " ", unicodedata.normalize("NFKC", s)).strip()


def iso(d: str) -> str:
    t, m, j = d.split(".")
    return f"{j}-{m}-{t}"


def pdf_text(url: str) -> str:
    """Text aller Seiten (Seite 1: Ergebnisse und Tabelle, danach die Schnittliste)."""
    data = requests.get(url, headers=UA, timeout=60).content
    with pdfplumber.open(io.BytesIO(data)) as p:
        return "\n".join(norm(l) for pg in p.pages for l in (pg.extract_text() or "").splitlines())


def liga_von(text: str) -> str | None:
    m = re.search(r"Oberliga([A-D])", text.replace(" ", ""))
    return m.group(1) if m else None


def links() -> dict:
    html = requests.get(SEITE, headers=UA, timeout=60).text
    out = {}
    for l in LIGEN:
        i = html.find(f"Oberliga {l}")
        found = re.findall(r"_files/ugd/[0-9a-f_]+\.pdf", html[i:i + 20000]) if i >= 0 else []
        if len(found) >= 2:
            out[l] = (BASIS + found[0], BASIS + found[1])
    return out


def spielplan(url: str, liga: str) -> dict:
    text = pdf_text(url)
    if liga_von(text) != liga:
        raise ValueError(f"Spielplan ist nicht Oberliga {liga}")
    zeilen = text.splitlines()
    titel = next((m.group(1) for z in zeilen if (m := re.fullmatch(r"-\s*(.+?)\s*-", z))), "Hinrunde")
    kopf = next(i for i, z in enumerate(zeilen) if z.startswith("Datum Halle Start"))
    start = max(i for i, z in enumerate(zeilen[:kopf]) if "Oberliga" in z.replace(" ", "") or re.fullmatch(r"-.*-", z)) + 1
    s = " ".join(zeilen[start:kopf])
    teams, pos, k = {}, 0, 1
    while s.startswith(f"{k} ", pos):
        a = pos + len(f"{k} ")
        e = s.find(f" {k + 1} ", a)
        teams[k] = s[a:e if e >= 0 else len(s)].strip()
        if e < 0:
            break
        pos, k = e + 1, k + 1
    tage = []
    for z in zeilen[kopf + 1:]:
        m = re.fullmatch(r"\d+ (\d\d\.\d\d\.\d{4}) (.+?) (\d\d)[:.](\d\d) ((?:\d+ - \d+ ?)+)", z)
        if m:
            paare = [[int(a), int(b)] for a, b in re.findall(r"(\d+) - (\d+)", m.group(5))]
            tage.append([iso(m.group(1)), m.group(2), f"{m.group(3)}:{m.group(4)}", paare])
    if len(teams) < 4 or not tage:
        raise ValueError(f"Spielplan Oberliga {liga} nicht lesbar ({len(teams)} Teams, {len(tage)} Tage)")
    return {"liga": f"Oberliga {liga}", "titel": titel, "teams": teams, "tage": tage, "quelle": url}


def tabelle(url: str, liga: str) -> dict:
    text = pdf_text(url)
    if liga_von(text) != liga:
        raise ValueError(f"Tabelle ist nicht Oberliga {liga}")
    m = re.search(r"Ergebnisse vom (\d+)\. Spieltag am (\d\d\.\d\d\.\d{4})", text)
    if not m:
        raise ValueError(f"Spieltag in Tabelle Oberliga {liga} nicht gefunden")
    zeilen = text.splitlines()
    tab = []
    for z in zeilen:
        r = re.fullmatch(r"(\d+)\. (\d+)\. (.+?) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+,\d+) (\d+) (\d+)", z)
        if r:
            g = r.groups()
            tab.append([int(g[0]), int(g[1]), g[2], int(g[3]), int(g[4]), int(g[5]), int(g[6]),
                        int(g[7]), g[8], int(g[9]), int(g[10])])
    namen = sorted({r[2] for r in tab} | {"ohne Gegner"}, key=len, reverse=True)
    nre = "|".join(re.escape(n) for n in namen)
    erg = []
    for z in zeilen:
        r = re.fullmatch(rf"({nre}) \d+ ({nre}) \d+ (\d+:\d+) (\d+:\d+)", z)
        if r:
            erg.append(list(r.groups()))
    if len(tab) < 4 or not erg:
        raise ValueError(f"Tabelle Oberliga {liga} nicht lesbar ({len(tab)} Zeilen, {len(erg)} Ergebnisse)")
    # Schnittliste: Pl. Name BSG Sp. Pins Ø b.Sp. b.Ser. | Sp. Pins am letzten Spieltag
    schnitt = []
    for z in zeilen:
        r = re.fullmatch(rf"(\d+)\. (.+?) ({nre}) (\d+) (\d+) (\d+,\d\d) (\d+) (\d+) (\d+) (\d+)", z)
        if r:
            g = r.groups()
            schnitt.append([int(g[0]), g[1], g[2], int(g[3]), int(g[4]), g[5], int(g[6]), int(g[7]),
                            int(g[8]), int(g[9])])
    return {"spieltag": int(m.group(1)), "datum": m.group(2), "tabelle": tab, "ergebnisse": erg,
            "schnitt": schnitt, "quelle": url}


def fertig(sp: dict, tb: dict | None) -> bool:
    """Ist die Phase durchgespielt (Tabelle vom letzten Spieltag des Plans)?"""
    return bool(tb) and iso(tb["datum"]) == sp["tage"][-1][0]


def sammeln() -> dict:
    sp, tb = {}, {}
    for l, (u_sp, u_tb) in links().items():
        try:
            sp[l] = spielplan(u_sp, l)
        except Exception as e:  # noqa: BLE001 - andere Ligen dürfen fehlen
            print(f"Warnung: {e}")
        try:
            tb[l] = tabelle(u_tb, l)
        except Exception as e:  # noqa: BLE001
            print(f"Warnung: {e}")

    # Tabellen nur verwenden, wenn sie zu diesem Spielplan gehören (nicht Vorsaison)
    for l in list(tb):
        if l not in sp or iso(tb[l]["datum"]) not in {t[0] for t in sp[l]["tage"]}:
            tb.pop(l)

    erste = next((l for l in ("A", "B") if l in sp and TEAM in sp[l]["teams"].values()), None)
    if not erste:
        raise SystemExit(f"{TEAM} in keinem Spielplan von Oberliga A/B gefunden")
    phasen = [(erste, sp[erste])]

    # Platzhalter "n. OL-X" auflösen, wo die Hinrunde von X fertig ist
    endplatz = {}
    for l in ("A", "B"):
        if l in sp and fertig(sp[l], tb.get(l)):
            for r in tb[l]["tabelle"]:
                endplatz[f"{r[0]}. OL-{l}"] = r[2]
    hinweis = []
    for l in ("C", "D"):
        if l not in sp:
            continue
        roh = sp[l]["teams"]
        plaetze = sorted({int(m.group(1)) for v in roh.values() if (m := re.match(rf"(\d+)\. OL-{erste}$", v))})
        if plaetze:
            hinweis.append(f"Plätze {plaetze[0]}–{plaetze[-1]} → Oberliga {l} ({sp[l]['titel']})")
        sp[l]["teams"] = {k: endplatz.get(v, v) for k, v in roh.items()}
        if TEAM in sp[l]["teams"].values():
            phasen.append((l, sp[l]))

    out = []
    for l, p in phasen:
        t = tb.get(l)
        out.append({
            "liga": p["liga"], "titel": p["titel"],
            "teams": {str(k): v for k, v in p["teams"].items()},
            "tage": p["tage"],
            "tabelle": t["tabelle"] if t else None,
            "stand": {"spieltag": t["spieltag"], "datum": t["datum"]} if t else None,
            "quellen": [p["quelle"]] + ([t["quelle"]] if t else []),
            "_erg": (iso(t["datum"]), t["ergebnisse"]) if t else None,
        })
    # Spielerstatistik aus der Schnittliste der jüngsten Phase mit Tabelle
    spieler = None
    for l, p in reversed(phasen):
        t = tb.get(l)
        if t and t["schnitt"]:
            spieler = {"liga": p["liga"], "datum": t["datum"], "spieltag": t["spieltag"],
                       "anzahl": len(t["schnitt"]),
                       "liste": [[r[0], r[1]] + r[3:] for r in t["schnitt"] if r[2] == TEAM],
                       # alle Spieler der Liga (für Gegner-Check und Ligaschnitt):
                       # [Pl., Name, Mannschaft, Sp., Pins, Ø, b.Spiel, b.Serie, Sp. am Spieltag, Pins am Spieltag]
                       "alle": t["schnitt"]}
            break
    return {"phasen": out, "hinweis": " · ".join(hinweis), "spieler": spieler}


def daten_aktuell(alt: dict, heute: date) -> bool:
    tage = sorted(t[0] for p in alt.get("phasen", []) for t in p["tage"])
    if not tage:
        return False
    vorbei = [d for d in tage if d < heute.isoformat()]
    kuenftig = [d for d in tage if d >= heute.isoformat()]
    if not kuenftig:
        return False  # nächste Phase noch unbekannt -> nachsehen
    return not vorbei or vorbei[-1] in alt.get("ergebnisse", {})


def neue_rekorde(alt: dict, sp: dict | None, phasen: list) -> list:
    """Neue Saisonbestwerte (Spiel/Serie) von Spielern und Team am jüngsten Spieltag.

    Eintrag: [ISO-Datum, Name, "Spiel" | "Serie", Wert, vorher oder None]
    """
    rekorde = [list(r) for r in alt.get("rekorde", [])]
    if not sp:
        return rekorde
    a_sp = alt.get("spieler") or {}
    neu_tag = a_sp.get("datum") != sp["datum"]
    gleiche_liga = a_sp.get("liga") == sp["liga"]
    if not neu_tag:
        return rekorde
    tag = iso(sp["datum"])
    vorher = {r[1]: r for r in a_sp.get("liste", [])} if gleiche_liga else {}
    funde = []
    # liste: [Pl., Name, Sp., Pins, Ø, b.Spiel, b.Serie, Sp. am Spieltag, Pins am Spieltag]
    for r in sp["liste"]:
        if r[7] == 0:
            continue
        p = vorher.get(r[1])
        if p and r[5] > p[5]:
            funde.append([tag, r[1], "Spiel", r[5], p[5]])
        if (p and r[6] > p[6]) or (not p and r[7] == 3 and r[8] == r[6] and a_sp):
            funde.append([tag, r[1], "Serie", r[6], p[6] if p else None])
    # Team-Bestwerte aus der Tabelle
    alt_tab = next((p.get("tabelle") for p in alt.get("phasen", []) if p.get("liga") == sp["liga"]), None)
    neu_tab = next((p.get("tabelle") for p in phasen if p.get("liga") == sp["liga"]), None)
    if alt_tab and neu_tab:
        a = next((r for r in alt_tab if r[2] == TEAM), None)
        n = next((r for r in neu_tab if r[2] == TEAM), None)
        if a and n:
            if n[9] > a[9]:
                funde.append([tag, TEAM, "Spiel", n[9], a[9]])
            if n[10] > a[10]:
                funde.append([tag, TEAM, "Serie", n[10], a[10]])
    for f in funde:
        if f[:3] not in [r[:3] for r in rekorde]:
            rekorde.append(f)
    return rekorde


def main() -> None:
    alt = json.loads(DATEI.read_text("utf-8")) if DATEI.exists() else {}
    jetzt = datetime.now(BERLIN)
    if os.environ.get("FORCE") != "true":
        if jetzt.hour < FRUEHESTE_STUNDE:
            print(f"Noch vor {FRUEHESTE_STUNDE} Uhr in Berlin, kein Versuch")
            return
        if daten_aktuell(alt, jetzt.date()):
            print("Schon aktuell, kein Abruf nötig")
            return

    neu = sammeln()
    # nur Einträge im Datumsformat übernehmen (ältere data.json zählte nach Spieltagsnummer)
    ergebnisse = {k: v for k, v in alt.get("ergebnisse", {}).items() if re.fullmatch(r"\d{4}-\d\d-\d\d", k)}
    for p in neu["phasen"]:
        if p["_erg"]:
            ergebnisse[p["_erg"][0]] = p["_erg"][1]
        del p["_erg"]
    # Serien je Spieltag sammeln (FVB zeigt immer nur den letzten Spieltag)
    serien = dict(alt.get("serien", {}))
    sp = neu["spieler"]
    if sp:
        # liste: [Pl., Name, Sp., Pins, Ø, b.Spiel, b.Serie, Sp. am Spieltag, Pins am Spieltag]
        tag = {r[1]: [r[7], r[8]] for r in sp["liste"] if r[7] > 0}
        if tag:
            serien[iso(sp["datum"])] = tag
    rekorde = neue_rekorde(alt, sp, neu["phasen"])
    daten = {"team": TEAM, "hinweis": neu["hinweis"], "phasen": neu["phasen"],
             "ergebnisse": dict(sorted(ergebnisse.items())),
             "spieler": sp, "serien": dict(sorted(serien.items())), "rekorde": rekorde}
    if daten == alt:
        print("Keine Änderung")
        return
    DATEI.write_text(json.dumps(daten, ensure_ascii=False, indent=1) + "\n", "utf-8")
    aktuell = next((p for p in reversed(daten["phasen"]) if p["stand"]), None)
    print("Aktualisiert:", ", ".join(p["liga"] + " (" + p["titel"] + ")" for p in daten["phasen"]),
          "| Stand", aktuell["stand"]["datum"] if aktuell else "-")


if __name__ == "__main__":
    sys.exit(main())
