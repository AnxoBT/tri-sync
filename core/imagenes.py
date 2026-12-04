"""Fotos pequeñas para algunas estadísticas: carteles de pelis, series y anime, y caras de directores y actores.

Solo de lo que se enseña (unas decenas), con su propia caché (meta_imgs.json: clave → URL, o "" si no hay foto):
- "p<tmdb>": cartel de una peli y "d<nombre>" / "a<nombre>": cara de su dirección o reparto (API pública de
  Radarr, sin clave; las imágenes son de TMDB, en tamaño pequeño).
- "s<id de Dixmax>": cartel de una serie (de su ficha de Dixmax).
- "n<id de AniList>": portada de un anime (AniList).
- "t<nombre>": cara de una persona de series (TVmaze; si no, Wikidata) y "f<nombre>": de un actor de doblaje o
  autor de anime (AniList, que escribe los nombres japoneses a su manera: Shinichirou, no Shin'ichirō).
- "v<título>": cartel de una serie que no está en Dixmax (TVmaze).
"""
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .config import cache_json, save_cache
from .http import call

CACHE = "meta_imgs.json"
TMDB = "https://image.tmdb.org/t/p/{}{}"


def _tmdb(url, tam):
    """URL de TMDB a tamaño pequeño (w92 carteles, w45 caras)."""
    m = re.search(r"/t/p/[^/]+(/.+)$", url or "")
    return TMDB.format(tam, m.group(1)) if m else ""


def _peli(tmdb):
    s, d = call("GET", f"https://api.radarr.video/v1/movie/{tmdb}", delay=0, retries=2, timeout=30)
    if s != 200 or not isinstance(d, dict):
        return tmdb, None
    poster = next((i["Url"] for i in d.get("Images") or [] if i.get("CoverType") == "Poster"), "")
    caras = {}
    cr = d.get("Credits") or {}
    for c in (cr.get("Crew") or []):
        if c.get("Job") == "Director":
            caras["d" + c["Name"]] = _tmdb(next((i["Url"] for i in c.get("Images") or []), ""), "w45")
    for c in sorted(cr.get("Cast") or [], key=lambda c: c.get("Order", 99))[:15]:
        caras["a" + c["Name"]] = _tmdb(next((i["Url"] for i in c.get("Images") or []), ""), "w45")
    return tmdb, {"p": _tmdb(poster, "w92"), **caras}


def _serie(dx_id):
    try:
        req = urllib.request.Request(f"https://playmax.mx/x-f{dx_id}", headers={"User-Agent": "Mozilla/5.0 (Tri-Sync)"})
        with urllib.request.urlopen(req, timeout=25) as r:
            html = r.read().decode("utf-8", "replace")
    except Exception:
        return dx_id, None
    m = re.search(r'src="(https://playmax\.xyz/img/c/)\d+(/[^"]+\.jpg)"[^>]*alt="Caratula', html)
    return dx_id, (m.group(1) + "100" + m.group(2)) if m else ""


def _animes(ids):
    from . import anilist
    q = "query($ids:[Int]){Page(perPage:50){media(id_in:$ids,type:ANIME){id coverImage{medium}}}}"
    try:
        media = anilist.gql(q, {"ids": [int(i) for i in ids]}, con_token=False)["Page"]["media"]
    except Exception:
        return {}
    res = {str(i): "" for i in ids}
    res.update({str(m["id"]): (m.get("coverImage") or {}).get("medium") or "" for m in media})
    return res


def _tvmaze(nombre):
    s, d = call("GET", "https://api.tvmaze.com/search/people?q=" + urllib.request.quote(nombre), delay=0.6, retries=2, timeout=20)
    if s != 200 or not isinstance(d, list):
        return nombre, None
    p = next((x["person"] for x in d if (x.get("person") or {}).get("name", "").lower() == nombre.lower()), None)
    return nombre, ((p or {}).get("image") or {}).get("medium") or ""


def _japo(n):
    """Nombre comparable entre romanizaciones: Shin'ichirō = Shinichiro = Shinichirou."""
    import unicodedata
    n = n.lower().replace("ō", "o").replace("ū", "u").replace("'", "").replace("’", "").replace("-", "")
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode()
    return re.sub(r"(?<=[ou])u", "", re.sub(r"(?<=o)o", "", n)).replace(" ", "")


def _staff(nombre):
    """Cara de AniList de un actor de doblaje o autor ("" si no está o no tiene foto; None si falló la consulta).
    Busca por el apellido y elige el que coincide con el nombre completo en cualquier romanización."""
    from . import anilist
    q = "query($s: String) { Page(perPage: 25) { staff(search: $s) { name { full native } image { medium } } } }"
    partes = nombre.split()
    gente = []
    for busca in dict.fromkeys([nombre, partes[-1] if partes else nombre]):
        try:
            gente = anilist.gql(q, {"s": busca}, con_token=False)["Page"]["staff"]
        except Exception as e:
            if "404" not in str(e):
                return nombre, None
            gente = []
        x = next((g for g in gente if _japo(g["name"]["full"] or "") == _japo(nombre)
                  or _japo(" ".join(reversed((g["name"]["full"] or "").split()))) == _japo(nombre)), None)
        if x:
            u = (x.get("image") or {}).get("medium") or ""
            return nombre, "" if "default.jpg" in u else u
    return nombre, ""


def _wikidata(nombre):
    """Foto de Wikidata (P18, de Wikimedia Commons) de una persona por su nombre."""
    import json
    q = urllib.request.quote(nombre)
    try:
        req = urllib.request.Request(
            f"https://www.wikidata.org/w/api.php?action=wbsearchentities&search={q}&language=en&format=json&limit=3",
            headers={"User-Agent": "Tri-Sync/1.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            ids = [x["id"] for x in json.load(r).get("search") or []]
        if not ids:
            return ""
        req = urllib.request.Request(
            f"https://www.wikidata.org/w/api.php?action=wbgetentities&ids={'|'.join(ids)}&props=claims&format=json",
            headers={"User-Agent": "Tri-Sync/1.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            ents = json.load(r).get("entities") or {}
    except Exception:
        return None
    for i in ids:
        cl = (ents.get(i) or {}).get("claims") or {}
        humano = any(((c.get("mainsnak") or {}).get("datavalue") or {}).get("value", {}).get("id") == "Q5"
                     for c in cl.get("P31") or [])
        foto = next((((c.get("mainsnak") or {}).get("datavalue") or {}).get("value") for c in cl.get("P18") or []), None)
        if humano and foto:
            return "https://commons.wikimedia.org/wiki/Special:FilePath/" + urllib.request.quote(foto.replace(" ", "_")) + "?width=60"
    return ""


def _tvmaze_serie(titulo):
    s, d = call("GET", "https://api.tvmaze.com/singlesearch/shows?q=" + urllib.request.quote(titulo), delay=0.6, retries=2, timeout=20)
    if s == 404:
        return titulo, ""
    if s != 200 or not isinstance(d, dict):
        return titulo, None
    return titulo, (d.get("image") or {}).get("medium") or ""


def cargar(pelis=(), series=(), animes=(), personas_tv=(), personas_al=(), series_tv=(), progress=print):
    """Busca lo que falte y devuelve la caché entera ({clave: URL}). pelis = tmdb de las pelis cuyo cartel o
    cuyas caras (dirección, reparto) se quieren; series = ids de Dixmax; animes = ids de AniList."""
    c = cache_json(CACHE, {})
    pe = [t for t in dict.fromkeys(str(x) for x in pelis if x) if "p" + t not in c]
    se = [s for s in dict.fromkeys(str(x) for x in series if x) if "s" + s not in c]
    an = [a for a in dict.fromkeys(str(x) for x in animes if x) if "n" + a not in c]
    tv = [n for n in dict.fromkeys(personas_tv) if n and "t" + n not in c]
    al = [n for n in dict.fromkeys(personas_al) if n and "f" + n not in c]
    st = [n for n in dict.fromkeys(series_tv) if n and "v" + n not in c]
    if not (pe or se or an or tv or al or st):
        return c
    progress("Estadísticas: fotos de carteles y caras (solo la primera vez)…")
    with ThreadPoolExecutor(6) as ex:
        for t, d in ex.map(_peli, pe):
            if d is not None:
                c["p" + t] = d.pop("p")
                for k, v in d.items():  # una cara sin foto no pisa otra que sí la tenía
                    if v or k not in c:
                        c[k] = v
        for s, u in ex.map(_serie, se):
            if u is not None:
                c["s" + s] = u
    for i in range(0, len(an), 50):
        for a, u in _animes(an[i:i + 50]).items():
            c["n" + a] = u
    for n in tv:  # TVmaze: 20 consultas cada 10 s, de una en una
        _, u = _tvmaze(n)
        if u == "":
            u = _wikidata(n)
        if u is not None:
            c["t" + n] = u
    for n in st:
        _, u = _tvmaze_serie(n)
        if u is not None:
            c["v" + n] = u
    for n in al:  # AniList: de uno en uno (si uno no existe, la consulta entera falla)
        _, u = _staff(n)
        if u is not None:
            c["f" + n] = u
    save_cache(CACHE, c)
    return c
