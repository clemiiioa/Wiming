#!/usr/bin/env python3
"""
Télécharge une image par composant du dico wimingComponents, en cherchant PARTOUT
et en vérifiant que c'est bien le bon composant.

À placer à la RACINE du projet Wiming-1 et à lancer depuis ce dossier :

    python3 telecharger_composants.py --dry-run               (liste sans télécharger)
    python3 telecharger_composants.py --maj-dico              (télécharge + met à jour dictionary.js)
    python3 telecharger_composants.py --refaire --maj-dico    (repart de zéro, garde les anciennes images à part)
    python3 telecharger_composants.py --souple --maj-dico     (2e passe moins stricte pour les échecs)

Sources (pour chaque composant, on s'arrête dès qu'une image fiable est trouvée) :
    Tour 1, tout EN MÊME TEMPS : Wikipédia + Wikimedia Commons + recherche d'images Bing
    Puis, seulement si rien de fiable : DuckDuckGo, puis les boutiques (amazon, ldlc, materiel.net,
    topachat, newegg, techpowerup, cdiscount) en UNE seule requête, puis l'occasion (ebay,
    leboncoin, vinted, reddit) en UNE seule requête.
Chaque composant a un temps maximum (--budget, 30 s par défaut). Les sites sont interrogés VIA
les moteurs de recherche (pas de scraping direct de leurs pages, ce qu'ils bloquent et interdisent).
    --rapide : Wikipédia + Commons + 1 recherche web seulement (le plus rapide)

FIABILITÉ : une image n'est gardée que si le TITRE (ou l'adresse) de sa page correspond au
composant : même numéro de modèle, aucune variante en trop (Ti, Super, XT, X3D, Pro...).
Les images trop petites sont refusées. À la fin, une page verification.html montre toutes
les images avec leur nom et leur source pour contrôler d'un coup d'œil.

Aucune dépendance : uniquement la bibliothèque standard Python 3.8+.
"""
import argparse
import html
import json
import os
import re
import shutil
import ssl
import struct
import sys
import threading
import time
import urllib.parse
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed

UA = "ComponentImageFetcher/4.0 (usage perso; script Python)"
UA_NAV = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
THUMB_WIDTH = 600
TAILLE_MIN = 150   # pixels (côté le plus petit)

DICO_DEFAUT = os.path.join("assets", "js", "dictionary.js")
OUT_DEFAUT = os.path.join("assets", "img", "composants")

BOUTIQUES = ["techpowerup.com", "amazon.fr", "amazon.com", "ldlc.com", "materiel.net",
             "topachat.com", "newegg.com", "cdiscount.com"]
OCCASION = ["ebay.fr", "leboncoin.fr", "vinted.fr", "reddit.com"]

CAT_RE = re.compile(r'^\s*([A-Za-z_]\w*)\s*:\s*\{\s*$')
ENTREE_RE = re.compile(r'^\s*"((?:[^"\\]|\\.)+)"\s*:\s*\[')
IMG_RE = re.compile(r'^(\s*)"\.?/?assets/img/[^"]*"(,?)\s*$')

verrou = threading.Lock()
eng_sem = threading.Semaphore(8)   # requêtes simultanées vers les moteurs

# --- vérification de pertinence ---
MAKERS = {"intel", "amd", "nvidia", "apple"}   # souvent absents des titres ("GeForce RTX 4090")
VARIANTS = {"ti", "super", "xt", "xtx", "gre", "x3d", "ultra", "max", "pro", "plus", "evo", "kf", "ks"}
ALIAS = [("western digital", "wd")]
# mots que les boutiques omettent souvent ("GTX 1060" au lieu de "GeForce GTX 1060") : non obligatoires
GENERIQUES = {"core", "geforce", "radeon", "ryzen", "xeon", "series", "processor", "cpu", "gpu",
              "graphics", "card", "ssd", "hdd", "nvme", "ram", "memory", "desktop", "gaming"}


def jetons(s):
    s = s.lower()
    for a, b in ALIAS:
        s = s.replace(a, b)
    return re.findall(r"[a-z0-9]+", s)


def correspond(nom, texte, souple=False):
    """Le texte (titre / chemin d'URL) décrit-il bien CE composant, pas une variante ni une famille ?"""
    nt = jetons(requete_courte(nom))
    if len(nt) > 1 and nt[0] in MAKERS:
        nt = nt[1:]
    if not nt or not texte:
        return False
    ts = set(jetons(texte))
    if souple:
        chiffres = [t for t in nt if any(c.isdigit() for c in t)]
        if chiffres:
            return all(t in ts for t in chiffres)
        return sum(t in ts for t in nt) / len(nt) >= 0.6
    requis = [t for t in nt if t not in GENERIQUES] or nt
    if not all(t in ts for t in requis):
        return False
    return not any(t in VARIANTS and t not in nt for t in ts)


def accepte(nom, titre, page, souple):
    """Titre OU adresse de la page (sans le nom de domaine) doit correspondre."""
    if correspond(nom, titre, souple):
        return True
    chemin = urllib.parse.unquote(urllib.parse.urlparse(page or "").path)
    return bool(chemin) and correspond(nom, chemin, souple)


# ---------- lecture du dico ----------
def charger_composants(chemin):
    taches, cat = [], None
    with open(chemin, encoding="utf-8") as f:
        for ligne in f:
            m = CAT_RE.match(ligne)
            if m:
                cat = m.group(1)
                continue
            m = ENTREE_RE.match(ligne)
            if m and cat:
                taches.append((cat, m.group(1)))
    return taches


def nom_fichier(s):
    s = re.sub(r'[\\/:*?"<>|#]', "_", s).strip()
    return re.sub(r"\s+", " ", s)


def requete_courte(nom):
    """'Corsair Vengeance LPX 16 Go DDR4-3200 MHz CL16' -> 'Corsair Vengeance LPX'"""
    m = re.search(r"\s\d+(\.\d+)?\s*(Go|To)\b|\sDDR\d", nom)
    court = nom[:m.start()].strip() if m else nom
    return court if len(court.split()) >= 2 else nom


# ---------- HTTP / images ----------
def http_get(url, headers=None, timeout=12, essais=2):
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    for i in range(essais):
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                time.sleep(2 * (i + 1))
                continue
            return None
        except Exception:
            time.sleep(0.7 * (i + 1))
    return None


def get_json(url, headers=None, essais=2):
    data = http_get(url, headers, essais=essais)
    if not data:
        return None
    try:
        return json.loads(data.decode("utf-8"))
    except Exception:
        return None


def type_image(contenu):
    if not contenu or len(contenu) < 3000:
        return None
    if contenu[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if contenu[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    return None


def dimensions(c):
    """(largeur, hauteur) lues dans l'en-tête JPEG / PNG, ou None."""
    try:
        if c[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", c[16:24])
        if c[:3] == b"\xff\xd8\xff":
            i = 2
            while i < len(c) - 9:
                if c[i] != 0xFF:
                    i += 1
                    continue
                m = c[i + 1]
                if m == 0xFF:
                    i += 1
                    continue
                if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
                    i += 2
                    continue
                if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">HH", c[i + 5:i + 9])
                    return w, h
                i += 2 + struct.unpack(">H", c[i + 2:i + 4])[0]
    except Exception:
        pass
    return None


def test_connexion():
    try:
        urllib.request.urlopen(urllib.request.Request(
            "https://en.wikipedia.org/w/api.php?action=query&format=json",
            headers={"User-Agent": UA}), timeout=15).read()
        return True
    except Exception as e:
        raison = getattr(e, "reason", e)
        print("\nImpossible de joindre Wikipédia :", raison)
        if isinstance(raison, ssl.SSLError) or "CERTIFICATE" in str(raison).upper():
            print("-> Problème de certificats Python sur Mac : lance 'Install Certificates.command'")
            print("   (Applications > dossier Python 3.x), puis relance le script.")
        else:
            print("-> Vérifie ta connexion internet / ton VPN.")
        return False


# ---------- sources : chacune retourne une liste de (url_image, titre, url_page) ----------
def src_wikipedia(requete):
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": requete, "gsrlimit": 8, "gsrnamespace": 0,
        "prop": "pageimages", "piprop": "thumbnail", "pithumbsize": THUMB_WIDTH,
    }
    data = get_json("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params))
    if not data or "query" not in data:
        return []
    pages = sorted(data["query"]["pages"].values(), key=lambda p: p.get("index", 99))
    return [(p["thumbnail"]["source"], p.get("title", ""),
             "https://en.wikipedia.org/wiki/" + urllib.parse.quote(p.get("title", "").replace(" ", "_")))
            for p in pages
            if p.get("thumbnail") and ".svg" not in p["thumbnail"]["source"].lower()]


def src_commons(requete):
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": requete, "gsrlimit": 10, "gsrnamespace": 6,
        "prop": "imageinfo", "iiprop": "url|mime", "iiurlwidth": THUMB_WIDTH,
    }
    data = get_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params))
    if not data or "query" not in data:
        return []
    pages = sorted(data["query"]["pages"].values(), key=lambda p: p.get("index", 99))
    res = []
    for p in pages:
        for ii in p.get("imageinfo", []):
            if ii.get("mime") in ("image/jpeg", "image/png"):
                u = ii.get("thumburl") or ii.get("url")
                if u:
                    res.append((u, p.get("title", ""),
                                "https://commons.wikimedia.org/wiki/" +
                                urllib.parse.quote(p.get("title", "").replace(" ", "_"))))
    return res


def src_ddg(requete, hd=False):
    """Moteur d'images DuckDuckGo (non officiel, peut changer ou limiter)."""
    with eng_sem:
        try:
            html_page = http_get("https://duckduckgo.com/?" + urllib.parse.urlencode({"q": requete}),
                                 {"User-Agent": UA_NAV}, timeout=10, essais=1)
            if not html_page:
                return []
            m = re.search(r'vqd=["\']?([\d-]+)', html_page.decode("utf-8", "ignore"))
            if not m:
                return []
            params = {"l": "us-en", "o": "json", "q": requete,
                      "vqd": m.group(1), "f": ",,,,,", "p": "1"}
            data = get_json("https://duckduckgo.com/i.js?" + urllib.parse.urlencode(params),
                            {"User-Agent": UA_NAV, "Referer": "https://duckduckgo.com/"}, essais=1)
            if not data:
                return []
            res = []
            for r in data.get("results", [])[:60]:
                img, th = r.get("image", ""), r.get("thumbnail", "")
                titre, page = r.get("title", ""), r.get("url", "")
                img_ok = img.lower().split("?")[0].endswith((".jpg", ".jpeg", ".png"))
                if hd and img_ok:
                    res.append((img, titre, page))
                elif th:                      # miniature : petite, rapide, jamais bloquée
                    res.append((th, titre, page))
                elif img_ok:
                    res.append((img, titre, page))
            return res
        except Exception:
            return []


def src_bing(requete, hd=False):
    """Recherche d'images Bing : UNE seule requête, ~35 résultats avec titre et page d'origine."""
    with eng_sem:
        page = http_get("https://www.bing.com/images/search?" +
                        urllib.parse.urlencode({"q": requete, "form": "HDRSC2", "setlang": "en-US"}),
                        {"User-Agent": UA_NAV, "Accept-Language": "en-US,en;q=0.9"},
                        timeout=10, essais=1)
    if not page:
        return []
    res = []
    for m in re.finditer(r'(?<![\w-])m="([^"]+)"', page.decode("utf-8", "ignore")):
        try:
            d = json.loads(html.unescape(m.group(1)))
        except Exception:
            continue
        murl, turl, purl = d.get("murl", ""), d.get("turl", ""), d.get("purl", "")
        titre = re.sub(r"[\ue000\ue001]", "", d.get("t", ""))
        url = murl if (hd and murl) else (turl or murl)
        if url:
            res.append((url, titre, purl))
    return res


stats = {}


def _suivi(nom, fn):
    """Compte les requêtes et les réponses vides de chaque source."""
    def g(*a, **k):
        r = fn(*a, **k)
        with verrou:
            stats[nom + "_req"] = stats.get(nom + "_req", 0) + 1
            if not r:
                stats[nom + "_vide"] = stats.get(nom + "_vide", 0) + 1
        return r
    return g


src_wikipedia = _suivi("wikipedia", src_wikipedia)
src_commons = _suivi("commons", src_commons)
src_bing = _suivi("bing", src_bing)
src_ddg = _suivi("ddg", src_ddg)


def requete_sites(court, domaines):
    """Une seule requête pour plusieurs sites : 'RTX 4090 (site:a.com OR site:b.fr ...)'."""
    return court + " (" + " OR ".join("site:" + d for d in domaines) + ")"


def candidats(nom, utiliser_moteurs, souple, hd, rapide, fin):
    """Générateur paresseux de (source, url_image, titre, url_page), déjà filtré par pertinence."""
    court = requete_courte(nom)
    vus = set()

    def filtre(source, liste):
        for url, titre, page in liste:
            if url not in vus and accepte(nom, titre, page, souple):
                vus.add(url)
                yield source, url, titre, page

    # Tour 1 : Wikipédia, Commons et Bing interrogés EN MÊME TEMPS
    with ThreadPoolExecutor(max_workers=3) as ex:
        fw = ex.submit(src_wikipedia, court)
        fc = ex.submit(src_commons, court)
        fb = ex.submit(src_bing, court + " PC component", hd) if utiliser_moteurs else None
        r_w, r_c = fw.result(), fc.result()
        r_b = fb.result() if fb else []
    yield from filtre("wikipedia", r_w)
    yield from filtre("commons", r_c)
    yield from filtre("bing", r_b)
    if not utiliser_moteurs:
        return

    # Tours suivants, seulement si rien de fiable avant : au plus 3 requêtes groupées
    etapes = [("web", court + " PC component", ("ddg",))]
    if not rapide:
        etapes += [("boutiques", requete_sites(court, BOUTIQUES), ("bing", "ddg")),
                   ("occasion", requete_sites(court, OCCASION), ("bing", "ddg"))]
    for nom_etape, q, moteurs in etapes:
        for mot in moteurs:
            if time.time() > fin:
                return
            liste = (src_bing if mot == "bing" else src_ddg)(q, hd)
            etiquette = mot if nom_etape == "web" else f"{mot}:{nom_etape}"
            yield from filtre(etiquette, liste)


def recuperer(nom, utiliser_moteurs, souple, hd, rapide, budget):
    fin = time.time() + budget
    essayees = 0
    for source, url, titre, page in candidats(nom, utiliser_moteurs, souple, hd, rapide, fin):
        contenu = http_get(url, {"User-Agent": UA if source in ("wikipedia", "commons") else UA_NAV},
                           timeout=10, essais=1)
        ext = type_image(contenu)
        if ext:
            d = dimensions(contenu)
            if not d or min(d) >= TAILLE_MIN:      # sinon : trop petite (vignette / icône)
                return contenu, ext, url, source, titre, page
        essayees += 1
        if essayees >= 6 or time.time() > fin:
            break
    return None


# ---------- diagnostic ----------
def diagnostic(nom, hd, souple):
    """Montre, pour UN composant, ce que chaque source renvoie et pourquoi c'est accepté ou refusé."""
    court = requete_courte(nom)
    print(f"Composant : {nom}\nRecherche : {court}\n")
    sources = [
        ("wikipedia", lambda: src_wikipedia(court)),
        ("commons", lambda: src_commons(court)),
        ("bing", lambda: src_bing(court + " PC component", hd)),
        ("ddg", lambda: src_ddg(court + " PC component", hd)),
        ("bing boutiques", lambda: src_bing(requete_sites(court, BOUTIQUES), hd)),
        ("ddg boutiques", lambda: src_ddg(requete_sites(court, BOUTIQUES), hd)),
    ]
    for etiquette, fn in sources:
        res = fn()
        acceptes = sum(accepte(nom, t, p, souple) for _, t, p in res)
        print(f"[{etiquette}] {len(res)} résultats, {acceptes} acceptés")
        if not res and etiquette.startswith(("bing", "ddg")):
            print("    -> 0 résultat : ce moteur nous bloque probablement (captcha / consentement).")
        for url, titre, page in res[:8]:
            print("   ", "OK " if accepte(nom, titre, page, souple) else "NON", (titre or "(sans titre)")[:85])
        print()


# ---------- page de vérification ----------
def generer_verification(out, manifest, echecs):
    cartes = []
    for cle, info in sorted(manifest.items()):
        f = info.get("fichier", "")
        if not f or not os.path.exists(f):
            continue
        rel = urllib.parse.quote(os.path.relpath(f, out).replace(os.sep, "/"))
        page = info.get("page") or info.get("source", "")
        cartes.append(
            f'<figure><img src="{rel}" loading="lazy">'
            f'<figcaption><b>{html.escape(cle.split("/", 1)[-1])}</b><br>'
            f'<small>{html.escape(cle.split("/", 1)[0])} · {html.escape(info.get("via", "?"))}</small><br>'
            f'<small>{html.escape((info.get("titre") or "")[:90])}</small><br>'
            f'<a href="{html.escape(page)}" target="_blank">source</a></figcaption></figure>')
    manquants = "".join(f"<li>{html.escape(n)}</li>" for n in echecs)
    page_html = f"""<!doctype html><meta charset="utf-8"><title>Vérification des images</title>
<style>body{{font:14px system-ui;background:#111;color:#eee;margin:20px}}
.g{{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:12px}}
figure{{margin:0;background:#1c1c1c;padding:8px;border-radius:8px}}
img{{width:100%;height:160px;object-fit:contain;background:#000}}
a{{color:#6cf}}small{{color:#aaa}}</style>
<h1>{len(cartes)} images - vérifie que chaque image correspond au nom</h1>
<div class="g">{''.join(cartes)}</div>
<h2>Sans image ({len(echecs)})</h2><ul>{manquants}</ul>"""
    chemin = os.path.join(out, "verification.html")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(page_html)
    return chemin


# ---------- mise à jour du dico ----------
def fichier_existant(out, cat, nom):
    base = os.path.join(out, nom_fichier(cat), nom_fichier(nom))
    for e in (".jpg", ".png"):
        if os.path.exists(base + e):
            return base + e
    return None


def maj_dico(chemin, out, taches):
    chemins = {}
    for cat, nom in taches:
        f = fichier_existant(out, cat, nom)
        if f:
            chemins[(cat, nom)] = os.path.relpath(f).replace(os.sep, "/")

    shutil.copyfile(chemin, chemin + ".bak")
    with open(chemin, encoding="utf-8") as f:
        lignes = f.read().split("\n")

    cat, nom, modifs = None, None, 0
    for i, ligne in enumerate(lignes):
        m = CAT_RE.match(ligne)
        if m:
            cat = m.group(1)
            continue
        m = ENTREE_RE.match(ligne)
        if m:
            nom = m.group(1)
            continue
        m = IMG_RE.match(ligne)
        if m and cat and nom:
            nouveau = chemins.get((cat, nom))
            if nouveau:
                lignes[i] = f'{m.group(1)}{json.dumps(nouveau, ensure_ascii=False)}{m.group(2)}'
            else:
                lignes[i] = ligne.replace('".assets/', '"assets/')
            if lignes[i] != ligne:
                modifs += 1

    with open(chemin, "w", encoding="utf-8") as f:
        f.write("\n".join(lignes))
    print(f"Dico mis à jour ({modifs} lignes modifiées). Sauvegarde : {chemin}.bak")


# ---------- main ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("fichier", nargs="?", default=DICO_DEFAUT, help=f"défaut : {DICO_DEFAUT}")
    ap.add_argument("--out", default=OUT_DEFAUT, help=f"défaut : {OUT_DEFAUT}")
    ap.add_argument("--categorie", help="common, Uncommon, rare, epic ou legendary")
    ap.add_argument("--workers", type=int, default=24, help="composants en parallèle (défaut 24)")
    ap.add_argument("--rapide", action="store_true",
                    help="Wikipédia + Commons + 1 recherche web seulement (sans boutiques ni occasion)")
    ap.add_argument("--budget", type=int, default=30,
                    help="temps maximum par composant en secondes (défaut 30)")
    ap.add_argument("--sans-ddg", action="store_true", help="Wikipédia / Commons uniquement (aucun moteur de recherche)")
    ap.add_argument("--hd", action="store_true",
                    help="images du moteur en taille réelle (plus lent, plus net) au lieu de miniatures")
    ap.add_argument("--souple", action="store_true",
                    help="vérification moins stricte (numéro de modèle seulement) pour les échecs")
    ap.add_argument("--refaire", action="store_true",
                    help="repart de zéro : déplace le dossier d'images actuel vers <out>_old")
    ap.add_argument("--diagnostic", metavar="NOM",
                    help="analyse UN composant : résultats de chaque source et raisons des refus")
    ap.add_argument("--dry-run", action="store_true", help="liste sans télécharger")
    ap.add_argument("--maj-dico", action="store_true", help="met à jour les chemins d'images du dico")
    args = ap.parse_args()

    if args.diagnostic:
        diagnostic(args.diagnostic, args.hd, args.souple)
        return

    if not os.path.exists(args.fichier):
        sys.exit(f"Fichier introuvable : {args.fichier}\n"
                 "Lance le script depuis la racine du projet Wiming-1.")

    toutes = charger_composants(args.fichier)
    taches = [t for t in toutes if not args.categorie or t[0].lower() == args.categorie.lower()]

    print(f"{len(taches)} composants trouvés.")
    if args.dry_run:
        for cat, nom in taches:
            print(" -", nom, f"({cat})")
        return

    if not test_connexion():
        sys.exit(1)

    if args.refaire and os.path.isdir(args.out):
        dest = args.out.rstrip(os.sep) + "_old"
        if os.path.exists(dest):
            dest += time.strftime("_%Y%m%d_%H%M%S")
        shutil.move(args.out, dest)
        print(f"Anciennes images déplacées vers {dest}")

    manifest_path = os.path.join(args.out, "manifest.json")
    os.makedirs(args.out, exist_ok=True)
    manifest = {}
    if os.path.exists(manifest_path):
        with open(manifest_path, encoding="utf-8") as f:
            manifest = json.load(f)

    a_faire = [(c, n) for c, n in taches if not fichier_existant(args.out, c, n)]
    print(f"{len(taches) - len(a_faire)} déjà présents, {len(a_faire)} à télécharger "
          f"({args.workers} en parallèle{', mode souple' if args.souple else ''}).\n")

    echecs, compteur = [], [0]

    def traiter(cat, nom):
        res = recuperer(nom, not args.sans_ddg, args.souple, args.hd, args.rapide, args.budget)
        with verrou:
            compteur[0] += 1
            prefix = f"[{compteur[0]}/{len(a_faire)}] {nom}"
            if compteur[0] % 25 == 0:
                ecoule = time.time() - debut
                reste = ecoule / compteur[0] * (len(a_faire) - compteur[0])
                print(f"   ... {int(ecoule)} s écoulées, reste environ {int(reste)} s")
            if not res:
                print(prefix, "-> AUCUNE IMAGE FIABLE")
                echecs.append(nom)
                return
            contenu, ext, url, source, titre, page = res
            dossier = os.path.join(args.out, nom_fichier(cat))
            os.makedirs(dossier, exist_ok=True)
            chemin = os.path.join(dossier, nom_fichier(nom) + ext)
            with open(chemin, "wb") as f:
                f.write(contenu)
            manifest[f"{cat}/{nom}"] = {"fichier": chemin, "source": url, "via": source,
                                        "titre": titre, "page": page}
            if compteur[0] % 10 == 0:
                with open(manifest_path, "w", encoding="utf-8") as f:
                    json.dump(manifest, f, ensure_ascii=False, indent=2)
            print(prefix, f"-> OK ({source} : {titre[:45]})")

    debut = time.time()
    try:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = [pool.submit(traiter, c, n) for c, n in a_faire]
            for fut in as_completed(futs):
                fut.result()
    except KeyboardInterrupt:
        print("\nInterrompu. Relance la même commande pour reprendre.")
        pool.shutdown(wait=False, cancel_futures=True)

    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(f"\nTerminé en {int(time.time() - debut)} s. "
          f"{len(a_faire) - len(echecs)} OK, {len(echecs)} sans image fiable.")
    if echecs:
        with open(os.path.join(args.out, "echecs.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(echecs))
        print("Liste des échecs dans", os.path.join(args.out, "echecs.txt"),
              "(relance avec --souple pour une 2e passe moins stricte)")

    for src in ("wikipedia", "commons", "bing", "ddg"):
        n, v0 = stats.get(src + "_req", 0), stats.get(src + "_vide", 0)
        if n:
            print(f"  {src:<10} {n} requêtes, {v0} sans résultat")
            if src in ("bing", "ddg") and n >= 10 and v0 / n > 0.8:
                print(f"  -> {src} renvoie presque toujours du vide : probablement bloqué depuis ta connexion.")

    v = generer_verification(args.out, manifest, echecs)
    print("Page de contrôle :", v, "(ouvre-la dans ton navigateur pour vérifier les images)")

    if args.maj_dico:
        maj_dico(args.fichier, args.out, toutes)


if __name__ == "__main__":
    sys.exit(main())