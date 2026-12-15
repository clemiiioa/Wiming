#!/usr/bin/env python3
"""
Télécharge une image par composant du dico wimingComponents.

À placer à la RACINE du projet Wiming-1 (à côté de index.html) et à lancer
depuis ce dossier :

    python3 telecharger_composants.py --dry-run      (liste sans télécharger)
    python3 telecharger_composants.py                (télécharge les images)
    python3 telecharger_composants.py --maj-dico     (télécharge + met à jour dictionary.js)
    python3 telecharger_composants.py --categorie legendary

Par défaut :
    dico lu      : assets/js/dictionary.js
    images dans  : assets/img/composants/<categorie>/<composant>.jpg

Aucune dépendance : uniquement la bibliothèque standard Python 3.8+.
Source des images : Wikipédia (en puis fr) puis Wikimedia Commons.
manifest.json garde l'URL source de chaque image (crédits / licences).
Le script est relançable : les images déjà téléchargées sont ignorées.
"""
import argparse
import json
import os
import re
import shutil
import sys
import time
import urllib.parse
import urllib.request
import urllib.error

UA = "ComponentImageFetcher/1.0 (usage perso; script Python)"
THUMB_WIDTH = 800

DICO_DEFAUT = os.path.join("assets", "js", "dictionary.js")
OUT_DEFAUT = os.path.join("assets", "img", "composants")

# "common: {"   /   "Nom du composant": [   /   ".assets/img/cpu.png",
CAT_RE = re.compile(r'^\s*([A-Za-z_]\w*)\s*:\s*\{\s*$')
ENTREE_RE = re.compile(r'^\s*"((?:[^"\\]|\\.)+)"\s*:\s*\[')
IMG_RE = re.compile(r'^(\s*)"\.?/?assets/img/[^"]*"(,?)\s*$')


# ---------- lecture du fichier JS ----------
def charger_composants(chemin):
    """Retourne une liste de (categorie, nom). Lecture ligne par ligne :
    plus robuste qu'un JSON car le fichier mélange ' et " dans les textes."""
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
    """'Corsair Vengeance LPX 16 Go DDR4-3200 MHz CL16' -> 'Corsair Vengeance LPX'
    (les articles Wikipédia n'existent pas par capacité / fréquence)."""
    m = re.search(r"\s\d+(\.\d+)?\s*(Go|To)\b|\sDDR\d", nom)
    court = nom[:m.start()].strip() if m else nom
    return court if len(court.split()) >= 2 else nom


# ---------- HTTP ----------
def get_json(url, essais=4):
    for i in range(essais):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                time.sleep(3 * (i + 1))
                continue
            return None
        except Exception:
            time.sleep(1.5 * (i + 1))
    return None


def get_bytes(url, essais=4):
    for i in range(essais):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                time.sleep(3 * (i + 1))
                continue
            return None
        except Exception:
            time.sleep(1.5 * (i + 1))
    return None


# ---------- recherche d'image ----------
def chercher_wikipedia(lang, requete):
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": requete, "gsrlimit": 5, "gsrnamespace": 0,
        "prop": "pageimages", "piprop": "thumbnail",
        "pithumbsize": THUMB_WIDTH,
    }
    data = get_json(f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params))
    if not data or "query" not in data:
        return None
    pages = sorted(data["query"]["pages"].values(), key=lambda p: p.get("index", 99))
    for p in pages:
        th = p.get("thumbnail")
        if not th:
            continue
        src = th["source"].lower().split("?")[0]
        # on évite les logos SVG (miniatures en .svg.png)
        if ".svg" not in src and src.endswith((".jpg", ".jpeg", ".png")):
            return th["source"]
    return None


def chercher_commons(requete):
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": requete, "gsrlimit": 8, "gsrnamespace": 6,
        "prop": "imageinfo", "iiprop": "url|mime", "iiurlwidth": THUMB_WIDTH,
    }
    data = get_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params))
    if not data or "query" not in data:
        return None
    pages = sorted(data["query"]["pages"].values(), key=lambda p: p.get("index", 99))
    for p in pages:
        for ii in p.get("imageinfo", []):
            if ii.get("mime") in ("image/jpeg", "image/png"):
                return ii.get("thumburl") or ii.get("url")
    return None


def trouver_image(nom):
    # 1) nom complet, 2) nom raccourci (sans capacité / fréquence)
    requetes = [nom]
    court = requete_courte(nom)
    if court != nom:
        requetes.append(court)
    for q in requetes:
        for lang in ("en", "fr"):
            url = chercher_wikipedia(lang, q)
            if url:
                return url
        url = chercher_commons(q)
        if url:
            return url
    return None


# ---------- mise à jour du dico ----------
def fichier_existant(out, cat, nom):
    base = os.path.join(out, nom_fichier(cat), nom_fichier(nom))
    for e in (".jpg", ".png"):
        if os.path.exists(base + e):
            return base + e
    return None


def maj_dico(chemin, out, taches):
    """Remplace dans dictionary.js le chemin d'image de chaque composant par
    la vraie image téléchargée. Sans image trouvée, corrige juste '.assets' -> 'assets'.
    Une copie de sauvegarde (.bak) est créée avant."""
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
    ap.add_argument("fichier", nargs="?", default=DICO_DEFAUT,
                    help=f"fichier JS du dico (défaut : {DICO_DEFAUT})")
    ap.add_argument("--out", default=OUT_DEFAUT, help=f"dossier de sortie (défaut : {OUT_DEFAUT})")
    ap.add_argument("--categorie", help="ne traiter qu'une catégorie (common, Uncommon, rare, epic, legendary)")
    ap.add_argument("--pause", type=float, default=0.3, help="pause entre requêtes (s)")
    ap.add_argument("--dry-run", action="store_true", help="liste sans télécharger")
    ap.add_argument("--maj-dico", action="store_true",
                    help="met à jour les chemins d'images dans le fichier du dico")
    args = ap.parse_args()

    if not os.path.exists(args.fichier):
        sys.exit(f"Fichier introuvable : {args.fichier}\n"
                 "Lance le script depuis la racine du projet Wiming-1.")

    toutes = charger_composants(args.fichier)
    taches = toutes
    if args.categorie:
        taches = [t for t in toutes if t[0].lower() == args.categorie.lower()]

    print(f"{len(taches)} composants trouvés.")
    if args.dry_run:
        for cat, nom in taches:
            print(" -", nom, f"({cat})")
        return

    manifest_path = os.path.join(args.out, "manifest.json")
    os.makedirs(args.out, exist_ok=True)
    manifest = {}
    if os.path.exists(manifest_path):
        with open(manifest_path, encoding="utf-8") as f:
            manifest = json.load(f)

    echecs = []
    for i, (cat, nom) in enumerate(taches, 1):
        dossier = os.path.join(args.out, nom_fichier(cat))
        base = os.path.join(dossier, nom_fichier(nom))
        prefix = f"[{i}/{len(taches)}] {nom}"
        if fichier_existant(args.out, cat, nom):
            print(prefix, "-> déjà présent")
            continue

        url = trouver_image(nom)
        if not url:
            print(prefix, "-> AUCUNE IMAGE")
            echecs.append(nom)
            continue
        contenu = get_bytes(url)
        if not contenu:
            print(prefix, "-> échec téléchargement")
            echecs.append(nom)
            continue

        ext = ".png" if url.lower().split("?")[0].endswith(".png") else ".jpg"
        os.makedirs(dossier, exist_ok=True)
        with open(base + ext, "wb") as f:
            f.write(contenu)
        manifest[f"{cat}/{nom}"] = {"fichier": base + ext, "source": url}
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
        print(prefix, "-> OK")
        time.sleep(args.pause)

    print(f"\nTerminé. {len(taches) - len(echecs)} OK, {len(echecs)} sans image.")
    if echecs:
        with open(os.path.join(args.out, "echecs.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(echecs))
        print("Liste des échecs dans", os.path.join(args.out, "echecs.txt"))

    if args.maj_dico:
        maj_dico(args.fichier, args.out, toutes)


if __name__ == "__main__":
    sys.exit(main())