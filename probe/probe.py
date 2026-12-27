import sys,json,copy,io,contextlib
sys.path.insert(0,"handball")
import update as u
F=u.DATEI; ORIG=F.read_text(encoding="utf-8"); O=json.loads(ORIG)
cache={}; echt=u.seite
def seite(url):
    if url not in cache: cache[url]=str(echt(url))
    return u.BeautifulSoup(cache[url],"html.parser")
u.seite=seite
def lauf(name,start,patch=None,erwarte=0,gleich=None):
    F.write_text(start if isinstance(start,str) else json.dumps(start,ensure_ascii=False,indent=0),encoding="utf-8")
    vorher=F.read_text(encoding="utf-8")
    if patch: u.seite=patch
    b=io.StringIO()
    with contextlib.redirect_stdout(b): rc=u.main()
    u.seite=seite
    n=json.loads(F.read_text(encoding="utf-8")); ok=rc==erwarte
    if erwarte: ok=ok and F.read_text(encoding="utf-8")==vorher
    if gleich is not None:
        diff=[k for k in gleich if k!="stand" and n.get(k)!=gleich[k]]; ok=ok and not diff
        for k in diff:
            a,c=gleich[k],n.get(k); print("  DIFF",k)
            if isinstance(a,dict):
                for q in sorted(set(a)|set(c)):
                    if a.get(q)!=c.get(q): print("   ",q,"\n     alt",a.get(q),"\n     neu",c.get(q))
            else:
                for x in a:
                    if x not in c: print("    alt",x)
                for x in c:
                    if x not in a: print("    neu",x)
    print("OK  " if ok else "FEHL",name,"| rc",rc,"|",b.getvalue().strip().replace("\n"," / ")); return n
lauf("1 heutiger Stand",ORIG,gleich=O)
s=copy.deepcopy(O); s["berichte"]={}
lauf("2 alle Spielberichte neu lesen",s,gleich=O)
s=copy.deepcopy(O); s["ergebnisse"]=s["ergebnisse"][:40]; s["tabelle"]=[[r[0]]+[0]*6 for r in s["tabelle"]]
s["berichte"]=dict(list(s["berichte"].items())[:5]); s["teamstatistik"]={};s["ligaspitze"]={};s["werferinnen"]=[];s["ansetzungen"]={}
s["spiele"][11][:3]=["2027-01-09","12:00","651"]; s["hallen"].pop("482")
n=lauf("3 alter Stand holt alles auf",s); print("   Abweichend:",[k for k in O if k!="stand" and n[k]!=O[k]],n["hallen"].get("482"))
def kaputt(url): raise u.Fehler("nuLiga nicht erreichbar: Test")
lauf("4 nuLiga nicht erreichbar",s,kaputt,1)
lauf("5 Seite umgebaut",s,lambda url:u.BeautifulSoup("<html><p>Wartung</p></html>","html.parser"),1)
def falsch(url):
    x=seite(url)
    if "displayTyp" in url: x=u.BeautifulSoup(str(x).replace("26:22","27:22"),"html.parser")
    return x
lauf("6 Ergebnis passt nicht zur Tabelle",s,falsch,1)
def leer(url):
    return seite(url) if "groupMeetingReport" not in url else u.BeautifulSoup("<p>-</p>","html.parser")
s2=copy.deepcopy(O); s2["berichte"].pop("2026-12-19")
n=lauf("7 Spielbericht noch nicht da",s2,leer); print("   Berichte:",len(n["berichte"]))
F.write_text(ORIG,encoding="utf-8"); print("Seiten abgerufen:",len(cache))
