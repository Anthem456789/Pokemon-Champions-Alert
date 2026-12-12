import os, re, json, hashlib
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

WEBHOOK=os.environ["DISCORD_WEBHOOK"]
STATE=Path("state.json")
SOURCES=[
    "https://champions.pokemon.com/en-us/news/",
    "https://champions-news.pokemon-home.com/en/list?page=1",
]
KEYWORDS=(
    "regulation update",
    "regulation set",
    "new regulation",
    "new regulations",
    "maintenance completion notice",
    "regulations announced",
    "newly eligible",
    "newly available pokemon",
    "newly available pokémon",
    "pokemon eligibility",
    "pokémon eligibility",
    "eligible pokemon added",
    "eligible pokémon added",
    "move changes",
    "moves updated",
    "new moves",
    "move update",
    "held item changes",
    "held items updated",
    "item changes",
)

def load():
 try: return json.loads(STATE.read_text(encoding="utf-8"))
 except (FileNotFoundError,json.JSONDecodeError): return {"pages":{},"initialized":False}
     
def save(s): STATE.write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding="utf-8")
    
def official(u):
 h=(urlparse(u).hostname or "").lower()
 return h=="pokemon.com" or h.endswith(".pokemon.com") or h=="pokemon-home.com" or h.endswith(".pokemon-home.com")
    
def canon(u):
 p=urlparse(u); return f"{p.scheme}://{p.netloc}{p.path}".rstrip("/")
    
def text_of(html):
 soup=BeautifulSoup(html,"html.parser")
 for x in soup(["script","style","noscript","svg","header","footer","nav"]): x.decompose()
 return "\n".join(x.strip() for x in soup.get_text("\n").splitlines() if x.strip())[:60000]
    
def kinds(title, body):
    s = (title + " " + body).lower()
    out = []

    # Nuovi Regolamenti
    if any(x in s for x in (
        "regulation update",
        "regulation set",
        "new regulation",
        "new regulations",
        "regulations announced",
        "regulation begins",
        "regulation starts"
    )):
        out.append("🗞️ Nuovi Regolamenti")

    # Nuovi Pokémon Ammessi
    if any(x in s for x in (
        "newly eligible",
        "newly available pokemon",
        "newly available pokémon",
        "pokemon eligibility",
        "pokémon eligibility",
        "eligible pokemon added",
        "eligible pokémon added",
        "pokemon added to the eligible list",
        "pokémon added to the eligible list"
    )):
        out.append("❓ Nuovi Pokémon Ammessi")

    # Modifiche a Mosse e Strumenti
    if any(x in s for x in (
        "move changes",
        "moves updated",
        "new moves",
        "move update",
        "held item changes",
        "held items updated",
        "item changes",
        "moves have been changed",
        "held items have been changed"
    )):
        out.append("⚖️ Mosse-Regole-Strumenti")

    return out

def send(title,url,detail,cats):
 r=requests.post(WEBHOOK,json={"embeds":[{"title":title[:250],"url":url,"description":detail[:3500],"color":0xE6B422,"fields":[{"name":"Categoria","value":" • ".join(cats),"inline":False}],"footer":{"text":"Pokémon Champions Alert • Fonte ufficiale"}}]},timeout=20)
 r.raise_for_status()


def main():
    s = load()
    session = requests.Session()
    session.headers["User-Agent"] = "PokemonChampionsAlert/1.0"
    found = {}

    # Primo ciclo: cerca i collegamenti nelle fonti ufficiali
    for src in SOURCES:
        try:
            r = session.get(src, timeout=25)
            r.raise_for_status()

            blocked_text = r.text.lower()
            if any(x in blocked_text for x in (
                "request unsuccessful",
                "incapsula incident",
                "incident id"
            )):
                print("Fonte bloccata, ignorata:", src)
                continue

            r.encoding = r.apparent_encoding
            soup = BeautifulSoup(r.text, "html.parser") 
            print("FONTE:", src)
            print("TITOLO PAGINA:", soup.title.get_text(strip=True) if soup.title else "Nessun titolo")
            print("NUMERO COLLEGAMENTI:", len(soup.find_all("a", href=True)))

            for a in soup.find_all("a", href=True):
                t = a.get_text(" ", strip=True)
                if "maintenance" in t.lower() or "/page/" in a["href"]:
                    print("LINK TROVATO:", t, a["href"])

            for a in soup.find_all("a", href=True):
                title = " ".join(a.get_text(" ", strip=True).split())
                url = urljoin(src, a["href"])

                if title and official(url) and any(
                    k in (title + " " + url).lower()
                    for k in KEYWORDS
                ):
                    found[canon(url)] = title

        except requests.RequestException as e:
            print("Fonte non raggiungibile:", src, e)

    # Secondo ciclo: controlla le pagine individuate
    for url, linktitle in found.items():
        try:
            r = session.get(url, timeout=25)
            r.raise_for_status()

            blocked_text = r.text.lower()
            if any(x in blocked_text for x in (
                "request unsuccessful",
                "incapsula incident",
                "incident id"
            )):
                print("Pagina bloccata, ignorata:", url)
                continue

            r.encoding = r.apparent_encoding
            soup = BeautifulSoup(r.text, "html.parser")

            title = linktitle
            
            body = text_of(r.text)

            if len(body) < 80:
                continue

            digest = hashlib.sha256(body.encode()).hexdigest()
            old = s["pages"].get(url)

            if old is None:
                if s.get("initialized", False):
                    categories = kinds(title, body)

                    if categories:
                        send(
                            title,
                            url,
                            body[:3000],
                            categories
                        )
                        print("Nuova notizia pertinente:", url)
                    else:
                        print("Nuova pagina fuori tema:", url)
                else:
                    print("Prima registrazione, nessuna notifica:", url)

            elif any(x in old.get("text", "").lower() for x in (
                "request unsuccessful",
                "incapsula incident",
                "incident id"
            )):
                categories = kinds(title, body)

                if categories:
                    send(title, url, body[:3000], categories)
                    print("Pagina recuperata e pertinente:", url)
                else:
                    print("Pagina recuperata ma fuori tema:", url)
            else:
                print("Notizia già conosciuta, ignorata:", url)

            s["pages"][url] = {
                "hash": digest,
                "text": body
            }

        except Exception as e:
            print("Errore durante il controllo:", url, e)
        
    s["initialized"] = True
    save(s)
    print("Controllo completato:", len(found), "pagine candidate")

if __name__=="__main__": main()
