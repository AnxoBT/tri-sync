"""Fichas de cada peli, serie y anime para las estadísticas (sin claves nuevas):

- Pelis: Radarr (duración, géneros, estudio, saga, director, reparto, idioma) + Wikidata (países).
- Series: Serializd (país, géneros, cadena, duración del episodio).
- Anime: AniList (estudio, géneros, país, duración del episodio).
Todo en caché: solo se descarga lo que falta (la primera vez tarda unos minutos).
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .config import cache_json, save_cache
from .http import call

PELIS, PAISES, SERIES, ANIME = "meta_pelis.json", "meta_paises.json", "meta_series.json", "meta_anime.json"
SAGAS, DIRECTORES = "meta_sagas.json", "meta_directores.json"
REL_ANIME, REL_SERIES, INFO_SERIES = "meta_rel_anime.json", "meta_rel_series.json", "meta_info_series.json"
# relaciones de AniList que son la misma historia o una derivada (spin-offs incluidos). Fuera «OTHER» (solo comparten
# universo: Bleach y Burn the Witch), «CHARACTER» (sale un personaje), la obra original (manga, novela), las versiones
# alternativas (Hunter x Hunter de 1999 y de 2011: no se suman) y los resúmenes.
JUNTAR_ANIME = {"SEQUEL", "PREQUEL", "PARENT", "SIDE_STORY", "SPIN_OFF"}
CORTO, MEDIO = 40, 60  # minutos: hasta 40 es un corto, de 41 a 60 un mediometraje (como la Academia y los festivales)
DINERO, DIXMAX, TVMAZE = "meta_dinero4.json", "meta_dixmax.json", "meta_tvmaze.json"
V_DIXMAX = 2
V_TVMAZE = 3
V_PELI, V_ANIME = 3, 5  # al añadir campos se vuelven a pedir las fichas de esa versión


def _peli(tmdb):
    s, d = call("GET", f"https://api.radarr.video/v1/movie/{tmdb}", delay=0, retries=2, timeout=30)
    if s != 200 or not isinstance(d, dict):
        return tmdb, None if s == 404 else "error"
    cr = d.get("Credits") or {}
    rt_ = d.get("MovieRatings") or {}
    imdb, tm = rt_.get("Imdb") or {}, rt_.get("Tmdb") or {}
    return tmdb, {"v": V_PELI, "imdb_n": imdb.get("Count") or 0, "imdb_r": imdb.get("Value") or None,
                  "tmdb_n": tm.get("Count") or 0, "pop": d.get("Popularity"), "rt": d.get("Runtime") or None, "g": d.get("Genres") or [], "st": d.get("Studio") or None,
                  "col": (d.get("Collection") or {}).get("Name"), "col_id": (d.get("Collection") or {}).get("TmdbId"),
                  "lang": d.get("OriginalLanguage"),
                  "dir": [c["Name"] for c in cr.get("Crew") or [] if c.get("Job") == "Director"][:3],
                  "dir_id": [c.get("TmdbId") for c in cr.get("Crew") or [] if c.get("Job") == "Director"][:3],
                  "cast": [c["Name"] for c in sorted(cr.get("Cast") or [], key=lambda c: c.get("Order", 99))[:6]]}


def pelis(tmdbs, progress=print):
    c = cache_json(PELIS, {})
    faltan = [t for t in set(tmdbs) if t and (not isinstance(c.get(str(t)), dict) and c.get(str(t), "x") is not None
                                              or isinstance(c.get(str(t)), dict) and c[str(t)].get("v") != V_PELI)]
    if faltan:
        progress(f"Estadísticas: fichas de {len(faltan)} películas (solo la primera vez)…")
        with ThreadPoolExecutor(8) as ex:
            for i, (t, d) in enumerate(ex.map(_peli, faltan), 1):
                c[str(t)] = d
                if i % 200 == 0:
                    progress(f"Estadísticas: películas {i}/{len(faltan)}")
                    save_cache(PELIS, c)
        save_cache(PELIS, c)
    return c


def _estrenada(x, hoy):
    f = [x.get(k) for k in ("InCinema", "DigitalRelease", "PhysicalRelease", "Premier") if x.get(k)]
    return bool(f) and min(f)[:10] <= hoy


def _saga(cid):
    import datetime
    try:
        s, d = call("GET", f"https://api.radarr.video/v1/movie/collection/{cid}", delay=0, retries=2, timeout=30)
    except Exception:
        return cid, "error"
    if s != 200 or not isinstance(d, dict):
        return cid, None if s == 404 else "error"
    hoy = datetime.date.today().isoformat()
    partes = [x for x in d.get("Parts") or [] if x.get("TmdbId") and _estrenada(x, hoy)]

    def ficha(x):  # [título en español (de España) o el suyo, año, cartel pequeño]
        es = next((t["Title"] for t in x.get("Translations") or [] if t.get("Language") == "es-ES" and t.get("Title")), None)
        cartel = next((i["Url"] for i in x.get("Images") or [] if i.get("CoverType") == "Poster"), "")
        return [es or x.get("Title"), x.get("Year"), cartel.replace("/t/p/original/", "/t/p/w92/")]
    return cid, {"t": datetime.date.today().isoformat(), "p": [x["TmdbId"] for x in partes],
                 "n": {str(x["TmdbId"]): ficha(x) for x in partes}}


def sagas(ids, progress=print):
    """{id de colección de TMDB: {"p": [tmdb de cada peli ya estrenada]}} (Radarr). Se renuevan cada 30 días: salen
    pelis nuevas de las sagas."""
    import datetime
    c = cache_json(SAGAS, {})
    viejo = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    faltan = [str(i) for i in set(ids) if i and (not isinstance(c.get(str(i)), dict) or c[str(i)]["t"] < viejo
                                                 or "n" not in c[str(i)]) and c.get(str(i), "x") is not None]
    if faltan:
        progress(f"Estadísticas: {len(faltan)} sagas…")
        with ThreadPoolExecutor(8) as ex:
            for i, d in ex.map(_saga, faltan):
                if d != "error" or not isinstance(c.get(i), dict):
                    c[i] = d
        save_cache(SAGAS, c)
    return c


def directores(ids, progress=print):
    """{id de persona de TMDB: [tmdb de sus largometrajes ya estrenados]} según Wikidata (dirección, P57). Sin cortos
    ni mediometrajes (≤ 60 min), series ni telefilms. Se renuevan cada 30 días."""
    import datetime
    c = cache_json(DIRECTORES, {})
    hoy = datetime.date.today().isoformat()
    viejo = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    faltan = [str(i) for i in set(ids) if i and (str(i) not in c or c[str(i)]["t"] < viejo)]
    if not faltan:
        return c
    progress(f"Estadísticas: filmografía de {len(faltan)} directores (Wikidata)…")
    PELI = {"Q11424", "Q24869", "Q202866", "Q93204"}  # película, largometraje, de animación, documental
    NO = {"Q24862", "Q24856", "Q506240", "Q5398426", "Q21191270"}  # corto, serie de pelis, telefilm, serie, episodio

    def lote(ids):
        q = ("SELECT ?pid ?tmdb (GROUP_CONCAT(DISTINCT ?tipo) AS ?tipos) (MAX(?dur) AS ?d) (MIN(?fecha) AS ?f) WHERE { "
             "VALUES ?pid {" + " ".join(f'"{t}"' for t in ids) + "} ?p wdt:P4985 ?pid. ?x wdt:P57 ?p; wdt:P4947 ?tmdb; "
             "wdt:P31 ?tipo. OPTIONAL { ?x wdt:P2047 ?dur } OPTIONAL { ?x wdt:P577 ?fecha } } GROUP BY ?pid ?tmdb")
        try:
            req = urllib.request.Request("https://query.wikidata.org/sparql",
                                         data=urllib.parse.urlencode({"format": "json", "query": q}).encode(),
                                         headers={"User-Agent": "Tri-Sync (uso personal)",
                                                  "Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=90) as r:
                filas = json.load(r)["results"]["bindings"]
        except Exception:
            return {}  # se reintenta en la próxima
        res = {i: {"t": hoy, "p": []} for i in ids}
        for b in filas:
            g = lambda k: b.get(k, {}).get("value", "")  # noqa: E731
            tipos = {t.rsplit("/", 1)[-1] for t in g("tipos").split()}
            dur = float(g("d") or 0)
            if tipos & PELI and not tipos & NO and (not dur or dur > MEDIO) and g("f") and g("f")[:10] <= hoy:
                res[g("pid")]["p"].append(int(g("tmdb")) if g("tmdb").isdigit() else g("tmdb"))
        return res
    lotes = [faltan[i:i + 40] for i in range(0, len(faltan), 40)]
    with ThreadPoolExecutor(3) as ex:
        for res in ex.map(lote, lotes):
            c.update(res)
    save_cache(DIRECTORES, c)
    return c


def relaciones_anime(ids, progress=print):
    """Sagas de anime según AniList: {id: {"f": formato, "s": estado, "t": [títulos], "r": [ids relacionados]}}. Se recorre
    cada saga entera (secuelas de secuelas…) para saber cuántas partes tiene. Las que siguen en emisión se renuevan."""
    import datetime
    from . import anilist
    c = cache_json(REL_ANIME, {})
    hoy = datetime.date.today().isoformat()
    viejo = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    q = """query($ids:[Int]){ Page(perPage:50){ media(id_in:$ids, type:ANIME){ id format status
          episodes title{ romaji english } startDate{ year month day }
          relations{ edges{ relationType node{ id type } } } } } }"""
    pend = [str(i) for i in set(ids) if i and (str(i) not in c or "e" not in c[str(i)]
                                               or c[str(i)]["s"] != "FINISHED" and c[str(i)]["d"] < viejo)]
    pend += [k for k, v in c.items() if "e" not in v]  # caché de antes
    vistos, leidos = set(), 0
    while pend and leidos < 3000:
        lote = [i for i in dict.fromkeys(pend) if i not in vistos][:50]
        pend = [i for i in pend if i not in lote]
        if not lote:
            break
        vistos |= set(lote)
        if leidos == 0:
            progress("Estadísticas: sagas de anime (AniList)…")
        try:
            media = anilist.gql(q, {"ids": [int(i) for i in lote]}, con_token=False)["Page"]["media"]
        except Exception:
            break  # sin red o AniList saturado: se sigue en la próxima
        leidos += len(lote)
        for m in media:
            r = [str(e["node"]["id"]) for e in m["relations"]["edges"]
                 if e["relationType"] in JUNTAR_ANIME and e["node"]["type"] == "ANIME"]
            f = m.get("startDate") or {}
            c[str(m["id"])] = {"f": m["format"], "s": m["status"], "d": hoy, "r": r, "e": m.get("episodes") or 0,
                               "a": f.get("year") or 9999,
                               "t": [x for x in (m["title"].get("english"), m["title"].get("romaji")) if x]}
            pend += [x for x in r if (x not in c or "e" not in c[x]) and x not in vistos]
    if leidos:
        save_cache(REL_ANIME, c)
    return c


def relaciones_series(tmdbs, progress=print):
    """Series de la misma saga según Wikidata (por id de TMDB): «le sigue / le precede» (P155/P156), «basada en» (P144)
    y misma franquicia (P8345). {tmdb: {"l": nombre, "a": año, "r": [[relación, tmdb, nombre, año]]}}"""
    import datetime
    c = cache_json(REL_SERIES, {})
    hoy = datetime.date.today().isoformat()
    viejo = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
    faltan = [str(t) for t in set(tmdbs) if t and (str(t) not in c or c[str(t)]["d"] < viejo)]
    if not faltan:
        return c
    progress(f"Estadísticas: sagas de {len(faltan)} series (Wikidata)…")

    def lote(ids):
        q = ("SELECT ?t ?l ?a ?p ?t2 ?l2 ?a2 WHERE { VALUES ?t {" + " ".join(f'"{t}"' for t in ids) + "} "
             "?x wdt:P4983 ?t. OPTIONAL { ?x rdfs:label ?l FILTER(LANG(?l) = 'en') } "
             "OPTIONAL { ?x wdt:P580 ?a } "
             "OPTIONAL { VALUES ?p { wdt:P155 wdt:P156 wdt:P144 wdt:P8345 } "
             "  { ?x ?p ?y. ?y wdt:P4983 ?t2 } UNION { ?y ?p ?x. ?y wdt:P4983 ?t2 } UNION "
             "  { ?x wdt:P8345 ?fr. ?y wdt:P8345 ?fr. ?y wdt:P4983 ?t2. BIND(wdt:P8345 AS ?p) } "
             "  OPTIONAL { ?y rdfs:label ?l2 FILTER(LANG(?l2) = 'en') } OPTIONAL { ?y wdt:P580 ?a2 } } }")
        try:
            req = urllib.request.Request("https://query.wikidata.org/sparql",
                                         data=urllib.parse.urlencode({"format": "json", "query": q}).encode(),
                                         headers={"User-Agent": "Tri-Sync (uso personal)",
                                                  "Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=90) as r:
                filas = json.load(r)["results"]["bindings"]
        except Exception:
            return {}
        res = {t: {"d": hoy, "l": None, "a": None, "r": []} for t in ids}
        for b in filas:
            g = lambda k: b.get(k, {}).get("value")  # noqa: E731
            x = res[g("t")]
            x["l"] = x["l"] or g("l")
            x["a"] = x["a"] or (g("a") or "")[:10] or None
            if g("t2") and g("t2") != g("t"):
                rel = [g("p").rsplit("/", 1)[-1], g("t2"), g("l2"), (g("a2") or "")[:10] or None]
                if rel not in x["r"]:
                    x["r"].append(rel)
        return res
    lotes = [faltan[i:i + 40] for i in range(0, len(faltan), 40)]
    with ThreadPoolExecutor(3) as ex:
        for res in ex.map(lote, lotes):
            c.update(res)
    save_cache(REL_SERIES, c)
    return c


def info_series(tmdbs, progress=print):
    """Qué es cada serie según Wikidata (por id de TMDB): {tmdb: {"tipos": […], "idi": […], "gen": […]}} con los
    nombres en inglés («animated television series», «web series»…), idioma original (es, en…) y géneros. Para que
    una saga no cuente tertulias, webisodios, documentales ni versiones en otro idioma."""
    import datetime
    c = cache_json(INFO_SERIES, {})
    hoy = datetime.date.today().isoformat()
    viejo = (datetime.date.today() - datetime.timedelta(days=90)).isoformat()
    faltan = [str(t) for t in set(tmdbs) if t and (str(t) not in c or c[str(t)]["d"] < viejo or "pais" not in c[str(t)])]
    if not faltan:
        return c

    def lote(ids):
        q = ("SELECT ?t (GROUP_CONCAT(DISTINCT ?tl; separator='|') AS ?tipos) (GROUP_CONCAT(DISTINCT ?il; separator='|') AS ?idi) "
             "(GROUP_CONCAT(DISTINCT ?gl; separator='|') AS ?gen) (GROUP_CONCAT(DISTINCT ?cl; separator='|') AS ?pais) WHERE { VALUES ?t {" + " ".join(f'"{t}"' for t in ids) + "} "
             "?x wdt:P4983 ?t. OPTIONAL { ?x wdt:P31 ?ti. ?ti rdfs:label ?tl FILTER(LANG(?tl) = 'en') } "
             "OPTIONAL { ?x wdt:P364 ?i. ?i wdt:P218 ?il } OPTIONAL { ?x wdt:P495 ?c. ?c wdt:P297 ?cl } "
             "OPTIONAL { ?x wdt:P136 ?g. ?g rdfs:label ?gl FILTER(LANG(?gl) = 'en') } } GROUP BY ?t")
        try:
            req = urllib.request.Request("https://query.wikidata.org/sparql",
                                         data=urllib.parse.urlencode({"format": "json", "query": q}).encode(),
                                         headers={"User-Agent": "Tri-Sync (uso personal)",
                                                  "Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=90) as r:
                filas = json.load(r)["results"]["bindings"]
        except Exception:
            return {}
        res = {t: {"d": hoy, "tipos": [], "idi": [], "gen": [], "pais": []} for t in ids}
        for b in filas:
            g = lambda k: [x for x in b.get(k, {}).get("value", "").split("|") if x]  # noqa: E731
            res[b["t"]["value"]] = {"d": hoy, "tipos": g("tipos"), "idi": g("idi"), "gen": g("gen"), "pais": g("pais")}
        return res
    lotes = [faltan[i:i + 60] for i in range(0, len(faltan), 60)]
    with ThreadPoolExecutor(3) as ex:
        for res in ex.map(lote, lotes):
            c.update(res)
    save_cache(INFO_SERIES, c)
    return c


def paises_pelis(tmdbs, progress=print):
    """País(es) de producción de cada peli (Wikidata, por id de TMDB). {tmdb: ["US", …]}"""
    c = cache_json(PAISES, {})
    faltan = [str(t) for t in set(tmdbs) if t and str(t) not in c]
    if faltan:
        progress(f"Estadísticas: países de {len(faltan)} películas (Wikidata, solo la primera vez)…")

    def lote(ids):
        q = ("SELECT ?t ?pais WHERE { VALUES ?t {" + " ".join(f'"{t}"' for t in ids) + "} "
             "?f wdt:P4947 ?t; wdt:P495 ?p. ?p wdt:P297 ?pais }")
        try:  # por POST: con muchos ids la URL sería enorme
            req = urllib.request.Request("https://query.wikidata.org/sparql",
                                         data=urllib.parse.urlencode({"format": "json", "query": q}).encode(),
                                         headers={"User-Agent": "Tri-Sync (uso personal)",
                                                  "Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=90) as r:
                filas = json.load(r)["results"]["bindings"]
        except Exception:
            return {}  # se reintenta en la próxima
        res = {t: [] for t in ids}
        for b in filas:
            res[b["t"]["value"]].append(b["pais"]["value"])
        return res
    lotes = [faltan[i:i + 100] for i in range(0, len(faltan), 100)]
    with ThreadPoolExecutor(3) as ex:
        for n, res in enumerate(ex.map(lote, lotes), 1):
            c.update(res)
            save_cache(PAISES, c)
            progress(f"Estadísticas: países {min(n * 100, len(faltan))}/{len(faltan)}")
    return c


LB_PAISES = "meta_paises_lb.json"


def _paises_lb(tmdb):
    """Ficha de Letterboxd de una peli (letterboxd.com/tmdb/<id> lleva a ella): sus países (todos los que la
    produjeron, como slugs de Letterboxd: "uk", "usa", "malawi"…), su dirección y las rutas de Letterboxd de su
    dirección, reparto principal y estudios ({"d<nombre>": "director/x", "a…": "actor/x", "s…": "studio/x"}: no
    siempre se pueden adivinar, p. ej. Paramount → studio/paramount-1, Anthony Russo → director/contributor:61656)."""
    import re
    try:
        req = urllib.request.Request(f"https://letterboxd.com/tmdb/{tmdb}/", headers={"User-Agent": "Mozilla/5.0 (Tri-Sync)"})
        with urllib.request.urlopen(req, timeout=25) as r:
            html, url = r.read().decode("utf-8", "replace"), r.geturl()
    except urllib.error.HTTPError as e:
        return tmdb, None if e.code == 404 else "error"
    except Exception:
        return tmdb, "error"
    import html as h
    paises = list(dict.fromkeys(re.findall(r'href="/films/country/([a-z0-9-]+)/"', html)))
    rutas, actores = {}, 0
    for tipo, ruta, nombre in re.findall(r'href="/((director|actor|studio)/[^"/]+)/"[^>]*>([^<]+)<', html):
        clave = {"director": "d", "actor": "a", "studio": "s"}[ruta.split("/")[0]] + h.unescape(nombre).strip()
        if clave in rutas or (clave[0] == "a" and actores >= 10):
            continue
        actores += clave[0] == "a"
        rutas[clave] = tipo
    saga = re.search(r'href="/films/in/([a-z0-9-]+)/', html)
    return tmdb, {"p": paises, "u": url if "/film/" in url else None, "n": rutas, "c": saga.group(1) if saga else None}


def paises_letterboxd(tmdbs, progress=print):
    """{tmdb: {"p": [slugs de país de Letterboxd], "u": url de la ficha}} (None si Letterboxd no la tiene). Todos los
    países que la produjeron (Wikidata y Dixmax suelen dar solo uno). En caché; los fallos se reintentan."""
    c = cache_json(LB_PAISES, {})
    faltan = [str(t) for t in set(tmdbs) if t and (str(t) not in c or c[str(t)] == "error"
                                                   or (isinstance(c[str(t)], dict) and "c" not in c[str(t)]))]
    if faltan:
        progress(f"Estadísticas: países de {len(faltan)} películas en Letterboxd (solo la primera vez)…")
        with ThreadPoolExecutor(6) as ex:
            for i, (t, d) in enumerate(ex.map(_paises_lb, faltan), 1):
                c[t] = d
                if i % 100 == 0:
                    progress(f"Estadísticas: países (Letterboxd) {i}/{len(faltan)}")
                    save_cache(LB_PAISES, c)
        save_cache(LB_PAISES, c)
    return c


def _serie(sz, tmdb):
    try:
        s, d = sz._call("GET", f"/show/{tmdb}")
    except Exception:  # sin red: se vuelve a mirar la próxima vez
        return tmdb, "error"
    if s != 200 or not isinstance(d, dict):
        return tmdb, None if s == 404 else "error"
    rt = [x for x in d.get("episodeRunTime") or [] if x]
    if not rt:  # muchas series no lo traen: se mira la duración de los episodios de la 1.ª temporada
        s2, t = sz._call("GET", f"/show/{tmdb}/season/1")
        if s2 == 200 and isinstance(t, dict):
            rt = [e["runtime"] for e in t.get("episodes") or [] if e.get("runtime")]
    return tmdb, {"pais": d.get("originCountry") or [], "g": [g["name"] for g in d.get("genres") or []],
                  "red": [n["name"] for n in d.get("networks") or []][:2],
                  "rt": round(sum(rt) / len(rt)) if rt else None, "eps": d.get("numEpisodes")}


def series(tmdbs, progress=print):
    from .serializd import Serializd
    c = cache_json(SERIES, {})
    faltan = [t for t in set(tmdbs) if t and (str(t) not in c or c[str(t)] == "error")]
    if faltan:
        progress(f"Estadísticas: fichas de {len(faltan)} series (solo la primera vez)…")
        sz = Serializd()
        with ThreadPoolExecutor(6) as ex:
            for i, (t, d) in enumerate(ex.map(lambda t: _serie(sz, t), faltan), 1):
                c[str(t)] = d
                if i % 100 == 0:
                    progress(f"Estadísticas: series {i}/{len(faltan)}")
                    save_cache(SERIES, c)
        save_cache(SERIES, c)
    return c


def nanogeneros(tmdbs, progress=print):
    """Nanogéneros de Serializd de cada serie (los 6 más votados): [[nombre, id], …]. Sin cuenta; guardados para siempre."""
    from .serializd import Serializd
    c = cache_json("sz_nano.json", {})
    faltan = [t for t in dict.fromkeys(tmdbs) if t and str(t) not in c]
    if faltan:
        progress(f"Estadísticas: nanogéneros de {len(faltan)} series (solo la primera vez)…")
        sz = Serializd()

        def uno(t):
            try:
                st, d = sz._call("GET", f"/show/{t}/nanogenres")
            except Exception:
                return t, None
            if st == 200 and isinstance(d, dict):
                ng = sorted(d.get("nanogenres") or [], key=lambda x: -(x.get("count") or 0))
                return t, [[x["name"], x["id"]] for x in ng[:6] if x.get("name") and x.get("id")]
            return t, [] if st == 404 else None
        with ThreadPoolExecutor(6) as ex:
            for t, v in ex.map(uno, faltan):
                if v is not None:
                    c[str(t)] = v
        save_cache("sz_nano.json", c)
    return c


def anime(ids, progress=print):
    from . import anilist
    c = cache_json(ANIME, {})
    faltan = [i for i in set(ids) if (c.get(str(i)) or {}).get("v") != V_ANIME]
    if faltan:
        progress(f"Estadísticas: fichas de {len(faltan)} animes…")
    q = """query($ids:[Int]){ Page(perPage:10){ media(id_in:$ids, type:ANIME){ id genres countryOfOrigin duration
          popularity meanScore studios(isMain:true){ nodes{ name } } tags{ name rank isMediaSpoiler category }
          characters(sort:[ROLE, RELEVANCE], perPage:25){ edges{ role node{ id } voiceActors(language:JAPANESE){ name{ full } } } } } } }"""
    for i in range(0, len(faltan), 10):
        try:
            for m in anilist.gql(q, {"ids": faltan[i:i + 10]}, con_token=False)["Page"]["media"]:
                voces = []
                for e in (m.get("characters") or {}).get("edges") or []:
                    if e.get("role") == "BACKGROUND":  # personajes de fondo: fuera
                        continue
                    va = (e.get("voiceActors") or [None])[0]  # la voz principal del personaje
                    if va and va["name"]["full"] not in voces:
                        voces.append(va["name"]["full"])
                c[str(m["id"])] = {"v": V_ANIME, "g": m.get("genres") or [], "pais": m.get("countryOfOrigin"),
                                   "rt": m.get("duration"), "pop": m.get("popularity") or 0, "media": m.get("meanScore"),
                                   "st": [n["name"] for n in (m.get("studios") or {}).get("nodes") or []][:2],
                                   "voces": voces,
                                   # etiquetas: la demografía siempre (shōnen, seinen…); el resto, las claras y sin spoiler
                                   "tg": [t["name"] for t in m.get("tags") or [] if t["category"] == "Demographic"
                                          or (t.get("rank") or 0) >= 70 and not t.get("isMediaSpoiler")]}
        except Exception:
            break
    if faltan:
        save_cache(ANIME, c)
    return c


def dinero(tmdbs, progress=print):
    """Presupuesto y taquilla mundial en dólares (Wikidata). {tmdb: [coste|None, taquilla|None]}"""
    c = cache_json(DINERO, {})
    faltan = [str(t) for t in set(tmdbs) if t and str(t) not in c]
    if faltan:
        progress(f"Estadísticas: presupuesto y taquilla de {len(faltan)} películas (Wikidata)…")
    usd = "http://www.wikidata.org/entity/Q4917"

    def lote(ids):
        q = ("SELECT ?t ?coste ?uc ?taq ?ut WHERE { VALUES ?t {" + " ".join(f'"{t}"' for t in ids) + "} ?f wdt:P4947 ?t. "
             "OPTIONAL { ?f p:P2130/psv:P2130 [wikibase:quantityAmount ?coste; wikibase:quantityUnit ?uc] } "
             "OPTIONAL { ?f p:P2142 ?st. ?st psv:P2142 [wikibase:quantityAmount ?taq; wikibase:quantityUnit ?ut]. "
             "OPTIONAL { ?st pq:P3005 ?zona } } }")
        try:
            req = urllib.request.Request("https://query.wikidata.org/sparql",
                                         data=urllib.parse.urlencode({"format": "json", "query": q}).encode(),
                                         headers={"User-Agent": "Tri-Sync (uso personal)",
                                                  "Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=90) as r:
                filas = json.load(r)["results"]["bindings"]
        except Exception:
            return {}
        res = {t: [None, None, False] for t in ids}  # coste, taquilla, ¿taquilla marcada como mundial?
        mundial = "http://www.wikidata.org/entity/Q13780930"
        taq = {t: {"mundo": 0, "usd": 0, "otra": False} for t in ids}
        for b in filas:
            t = b["t"]["value"]
            if "coste" in b and b.get("uc", {}).get("value") == usd:
                res[t][0] = max(res[t][0] or 0, float(b["coste"]["value"]))
            if "taq" in b:
                if b.get("ut", {}).get("value") != usd:
                    taq[t]["otra"] = True
                elif b.get("zona", {}).get("value") == mundial:
                    taq[t]["mundo"] = max(taq[t]["mundo"], float(b["taq"]["value"]))
                else:
                    taq[t]["usd"] = max(taq[t]["usd"], float(b["taq"]["value"]))
        for t, x in taq.items():
            # taquilla mundial; si solo hay cifras sueltas en dólares y además otras monedas, la de dólares suele ser
            # solo la de EE. UU. de una peli extranjera (Battle Royale…): mejor no dar nada que dar un dato engañoso
            res[t][1] = x["mundo"] or x["usd"] or None  # si no es mundial, estadisticas.py decide según el idioma
            res[t][2] = bool(x["mundo"])
        return res
    lotes = [faltan[i:i + 100] for i in range(0, len(faltan), 100)]
    with ThreadPoolExecutor(3) as ex:
        for res in ex.map(lote, lotes):
            c.update(res)
            save_cache(DINERO, c)
    return c


def fichas_dixmax(ids, progress=print):
    """Ficha de Dixmax de series y anime: reparto, dirección, géneros (en español), temas, nota y votos de la comunidad."""
    from .dixmax_api import Dixmax
    c = cache_json(DIXMAX, {})
    faltan = [i for i in dict.fromkeys(ids) if (c.get(str(i)) or {}).get("v") != V_DIXMAX]
    if not faltan:
        return c
    progress(f"Estadísticas: fichas de Dixmax de {len(faltan)} títulos (solo la primera vez, ~{max(1, round(len(faltan) / 110))} min)…")
    api = Dixmax()
    for n, fid in enumerate(faltan, 1):
        try:
            info = api.ficha(fid)["info"]
        except Exception:
            continue
        grupos = {g["groupName"]: [p["name"] for p in g.get("persons") or []] for g in info.get("crew") or []}
        c[str(fid)] = {"v": V_DIXMAX, "pais": info.get("country"), "reparto": grupos.get("Reparto", [])[:8], "dir": grupos.get("Dirección", [])[:3],
                       "g": [g["name"] for g in info.get("genres") or []], "temas": [x["name"] for x in info.get("topics") or []],
                       "r": info.get("rating"), "votos": info.get("votes") or 0, "dur": info.get("duration")}
        if n % 25 == 0:
            progress(f"Estadísticas: fichas de Dixmax {n}/{len(faltan)} (solo la primera vez)")
            save_cache(DIXMAX, c)
    save_cache(DIXMAX, c)
    return c


def tvmaze(tmdbs, progress=print):
    """Popularidad (weight 0-100), nota media de la gente y reparto principal en TVmaze, por IMDb (que da Wikidata).
    {tmdb: {v, w, r, cast}}"""
    c = cache_json(TVMAZE, {})
    faltan = [str(t) for t in set(tmdbs) if t and (c.get(str(t)) or {}).get("v") != V_TVMAZE]
    if not faltan:
        return c
    progress(f"Estadísticas: popularidad y reparto completo de {len(faltan)} series (TVmaze, solo la primera vez, ~10 min)…")
    imdb = {}
    for i in range(0, len(faltan), 100):
        q = ("SELECT ?t ?imdb WHERE { VALUES ?t {" + " ".join(f'"{t}"' for t in faltan[i:i + 100]) + "} "
             "?f wdt:P4983 ?t; wdt:P345 ?imdb }")
        try:
            req = urllib.request.Request("https://query.wikidata.org/sparql",
                                         data=urllib.parse.urlencode({"format": "json", "query": q}).encode(),
                                         headers={"User-Agent": "Tri-Sync (uso personal)",
                                                  "Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=90) as r:
                for b in json.load(r)["results"]["bindings"]:
                    imdb.setdefault(b["t"]["value"], b["imdb"]["value"])
        except Exception:
            return c

    def get(url):
        time.sleep(1.0)  # TVmaze: 20 peticiones cada 10 s (2 hilos a 1 por segundo)
        return call("GET", url, delay=0, retries=3, timeout=30)

    def uno(t):
        if t not in imdb:
            return t, {"v": V_TVMAZE}
        s, d = get(f"https://api.tvmaze.com/lookup/shows?imdb={imdb[t]}")
        if s != 200 or not isinstance(d, dict):
            return t, ({"v": V_TVMAZE} if s == 404 else None)
        out = {"v": V_TVMAZE, "w": d.get("weight"), "r": (d.get("rating") or {}).get("average"), "cast": [], "inv": {}}
        # reparto principal (el oficial de la serie), en orden y sin repetir actores con varios personajes
        s2, cast = get(f"https://api.tvmaze.com/shows/{d['id']}/cast")
        if s2 != 200 or not isinstance(cast, list):
            return t, None
        for x in cast:
            n = (x.get("person") or {}).get("name")
            if n and n not in out["cast"]:
                out["cast"].append(n)
        # invitados acreditados de cada episodio (cameos incluidos; los extras de fondo no van acreditados)
        s3, temps = get(f"https://api.tvmaze.com/shows/{d['id']}/seasons")
        if s3 != 200 or not isinstance(temps, list):
            return t, None
        for tp in temps:
            s4, eps = get(f"https://api.tvmaze.com/seasons/{tp['id']}/episodes?embed=guestcast")
            if s4 != 200 or not isinstance(eps, list):
                return t, None
            for e in eps:
                g = []
                for x in (e.get("_embedded") or {}).get("guestcast") or []:
                    n = (x.get("person") or {}).get("name")
                    if n and n not in g and n not in out["cast"]:
                        g.append(n)
                if g and e.get("season") is not None and e.get("number") is not None:
                    out["inv"][f"{e['season']}-{e['number']}"] = g
        return t, out
    with ThreadPoolExecutor(2) as ex:
        for t, d in ex.map(uno, faltan):
            if d is not None:
                c[t] = d
    save_cache(TVMAZE, c)
    return c


UNIVERSOS = "meta_universos.json"
# universos compartidos (etiqueta de Dixmax → elemento de Wikidata): sus pelis y series, para contarlos como una saga
UNIVERSOS_WD = {"MCU": "Q642878", "DCEU": "Q18281265"}


def universos(progress=print):
    """{nombre: {"p": {tmdb: [título, año]}, "s": {tmdb: [título, año]}}}: pelis y series ya estrenadas de cada universo
    según Wikidata (sin cortos ni webisodios). Se renueva cada 30 días; sin red, lo último que hubiera."""
    import datetime
    c = cache_json(UNIVERSOS, {})
    hoy = datetime.date.today()
    if c.get("d", "") >= (hoy - datetime.timedelta(days=30)).isoformat() and set(UNIVERSOS_WD) <= set(c.get("u", {})):
        return c["u"]
    progress("Estadísticas: universos (Wikidata)…")
    out = {}
    for nom, q_ in UNIVERSOS_WD.items():
        q = ("SELECT ?tm ?tv (SAMPLE(?l) AS ?t) (MIN(?f) AS ?d) WHERE { { ?x wdt:P1434 wd:" + q_ + " } UNION { ?x wdt:P179 wd:" + q_ + " } "
             "OPTIONAL { ?x wdt:P4947 ?tm } OPTIONAL { ?x wdt:P4983 ?tv } FILTER(BOUND(?tm) || BOUND(?tv)) "
             "FILTER NOT EXISTS { ?x wdt:P31 wd:Q526877 } FILTER NOT EXISTS { ?x wdt:P31 wd:Q24862 } "
             "OPTIONAL { ?x wdt:P577|wdt:P580 ?f } "
             "OPTIONAL { ?x rdfs:label ?l FILTER(LANG(?l) = 'es') } } GROUP BY ?tm ?tv")
        try:
            req = urllib.request.Request("https://query.wikidata.org/sparql",
                                         data=urllib.parse.urlencode({"format": "json", "query": q}).encode(),
                                         headers={"User-Agent": "Tri-Sync (uso personal)",
                                                  "Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=90) as r:
                filas = json.load(r)["results"]["bindings"]
        except Exception:
            return c.get("u", {})
        u = {"p": {}, "s": {}}
        for b in filas:
            f = b.get("d", {}).get("value", "")[:10]
            if not f or f > hoy.isoformat():
                continue  # aún no estrenada (o sin fecha)
            fic = [b.get("t", {}).get("value"), int(f[:4])]
            if "tm" in b:
                u["p"][b["tm"]["value"]] = fic
            elif "tv" in b:
                u["s"][b["tv"]["value"]] = fic
        out[nom] = u
    c = {"d": hoy.isoformat(), "u": out}
    save_cache(UNIVERSOS, c)
    return out
