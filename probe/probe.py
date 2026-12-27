import re,time,requests
from bs4 import BeautifulSoup
B="https://hvberlin-handball.liga.nu/cgi-bin/WebObjects/nuLigaHBDE.woa/wa/"
L="championship=HVBerlin+26%2F27&group=495108"
UA={"User-Agent":"Mozilla/5.0 (Blau-Weiss-1890-Handballseite Update)"}
def get(u):
    r=requests.get(u,headers=UA,timeout=60);time.sleep(2)
    print("\n#####",r.status_code,len(r.text),r.encoding,r.headers.get("content-type"),r.url);return r.text
def mask(s): return re.sub(r"([A-ZÄÖÜ])[a-zäöüßéè]+",r"\1x",s)
def dump(html,m,n=9):
    for i,t in enumerate(BeautifulSoup(html,"html.parser").find_all("table")):
        rows=t.find_all("tr");print("== table",i,t.get("class"),len(rows))
        for r in rows[:n]+rows[-2:]:
            print([(c.name,c.get("colspan"),(mask if m and c.name=="td" else str)(c.get_text("|",strip=True))[:70]) for c in r.find_all(["td","th"])])
print(get("https://hvberlin-handball.liga.nu/robots.txt")[:800])
h=get(B+"groupPage?"+L);dump(h,0,14)
h=get(B+"teamPortrait?teamtable=2242643&pageState=vorrunde&"+L);dump(h,1,30)
print(set(re.findall(r'href="([^"]*pageState[^"]*)"',h)))
h=get(B+"groupPage?displayTyp=vorrunde&displayDetail=meetings&"+L);dump(h,0,40)
print(set(re.findall(r'href="([^"]*display[^"]*)"',h)))
ids=re.findall(r'href="([^"]*groupMeetingReport[^"]*)"',h);print(ids[:3],len(ids))
h=get(B+"groupPage?displayTyp=gesamt&displayDetail=meetings&"+L);dump(h,0,3)
for d in ("playerGoals","playerSevenMeterGoals","groupAndTeams"):
    h=get(B+"groupMeetingStatistics?displayType="+d+"&"+L);dump(h,d!="groupAndTeams",16)
if ids:
    h=get("https://hvberlin-handball.liga.nu"+ids[0].replace("&amp;","&"));dump(h,1,30)
    s=BeautifulSoup(h,"html.parser")
    print([mask(x.get_text("|",strip=True))[:200] for x in s.find_all(["h1","h2","h3"])])
