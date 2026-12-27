import re,time,requests
from bs4 import BeautifulSoup
R="https://hvberlin-handball.liga.nu"
B=R+"/cgi-bin/WebObjects/nuLigaHBDE.woa/wa/"
L="championship=HVBerlin+26%2F27&group=495108"
UA={"User-Agent":"Mozilla/5.0 (Blau-Weiss-1890-Handballseite Update)"}
def get(u):
    r=requests.get(u,headers=UA,timeout=60);time.sleep(2);print("####",r.status_code,r.url);return r.text
def mask(s): return re.sub(r"([A-ZÄÖÜ])[a-zäöüßéè]+",r"\1x",s)
h=get(B+"groupPage?displayTyp=vorrunde&displayDetail=meetings&"+L)
s=BeautifulSoup(h,"html.parser");rows=s.find("table",class_="result-set").find_all("tr")
for r in rows:
    if "210016" in r.text or "210009" in r.text or "210066" in r.text or "210000" in r.text: print(re.sub(r"\s+"," ",str(r)))
hrefs=[a["href"] for a in s.find_all("a",href=True) if "court" in a["href"].lower()]
print(hrefs[:3],"Legende:",[t for t in s.stripped_strings if "verlegt" in t.lower() or "wertung" in t.lower()][:5])
if hrefs:
    c=BeautifulSoup(get(R+hrefs[0]),"html.parser").find(id="content") or ""
    print(re.sub(r"\s+"," ",str(c))[:2500])
for r in rows:
    a=r.find("a",href=re.compile("groupMeetingReport"))
    if a and ("210031" in r.text):
        p=BeautifulSoup(get(R+a["href"]),"html.parser")
        for t in p.find_all("table"):
            print("==",len(t.find_all("tr")))
            for x in t.find_all("tr")[:9]: print([mask(c.get_text("|",strip=True))[:90] for c in x.find_all(["td","th"])])
