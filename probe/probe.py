import re,requests
r=requests.get("https://hvberlin-handball.liga.nu/cgi-bin/WebObjects/nuLigaHBDE.woa/wa/groupPage?championship=HVBerlin+26%2F27&group=495108",headers={"User-Agent":"Mozilla/5.0 (Blau-Weiss-1890-Handballseite Update)"},timeout=60)
print(r.status_code,{k:v for k,v in r.headers.items() if k.lower()!="set-cookie"})
print(re.sub(r"\s+"," ",re.sub(r"<(style|script).*?</\1>|<[^>]+>"," ",r.text,flags=re.S))[:900] if r.status_code!=200 else "Seite kommt normal")
