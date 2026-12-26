"""Prüft data.json vor dem Hochladen: Die Tabelle muss sich aus den Ergebnissen ergeben."""
import json
from pathlib import Path

D = json.loads(Path(__file__).with_name("data.json").read_text(encoding="utf-8"))
fehler = []
teams = [r[0] for r in D["tabelle"]]
if len(set(teams)) != 12:
    fehler.append("Tabelle hat nicht 12 Teams")
for r in D["ergebnisse"]:
    if r[1] not in teams or r[2] not in teams:
        fehler.append(f"Unbekanntes Team: {r}")
if len({(r[1], r[2]) for r in D["ergebnisse"]}) != len(D["ergebnisse"]):
    fehler.append("Doppeltes Ergebnis")
if D["ergebnisse"] != sorted(D["ergebnisse"], key=lambda r: r[0]):
    fehler.append("Ergebnisse nicht nach Datum sortiert")
for team, *soll in D["tabelle"]:
    ist = [0] * 6  # Spiele, S, U, N, Tore, Gegentore
    for _, a, b, x, y in D["ergebnisse"]:
        if team in (a, b):
            p, q = (x, y) if team == a else (y, x)
            ist[0] += 1
            ist[1 if p > q else 2 if p == q else 3] += 1
            ist[4] += p
            ist[5] += q
    if ist != soll:
        fehler.append(f"{team}: Tabelle {soll}, aus Ergebnissen {ist}")
if len(D["spiele"]) != 22:
    fehler.append("Es müssen 22 eigene Spiele sein")
for d, t, h, a, b in D["spiele"]:
    if h not in D["hallen"] or D["team"] not in (a, b) or (d is None) != (t is None):
        fehler.append(f"Spiel fehlerhaft: {[d, t, h, a, b]}")
    for r in D["ergebnisse"]:
        if (r[1], r[2]) == (a, b) and r[0] != d:
            fehler.append(f"Datum passt nicht: {a} - {b}: {d} / {r[0]}")
for datum, b in D.get("berichte", {}).items():  # [Name, Tore, 7m-Tore, 7m-Versuche, Gelb, Zeitstrafen, Rot]
    e = next((r for r in D["ergebnisse"] if r[0] == datum and D["team"] in r[1:3]), None)
    if not e:
        fehler.append(f"Bericht ohne Ergebnis: {datum}")
    elif sum(s[1] for s in b["spielerinnen"]) != (e[3] if e[1] == D["team"] else e[4]):
        fehler.append(f"Bericht {datum}: Tore der Spielerinnen passen nicht zum Ergebnis")
    if any(len(s) != 7 or s[2] > s[1] or s[2] > s[3] for s in b["spielerinnen"]):
        fehler.append(f"Bericht {datum}: Siebenmeter fehlerhaft")
if set(D.get("teamstatistik", teams)) != set(teams):
    fehler.append("Mannschaftsstatistik passt nicht zu den Teams der Tabelle")
print("\n".join(fehler) if fehler else "Alles stimmig")
raise SystemExit(bool(fehler))
