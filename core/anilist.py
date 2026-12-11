"""AniList (API GraphQL oficial). Solo se toca tu lista de ANIME: la de manga (Mihon) nunca.

- Leer tu lista: público, con tu usuario.
- Escribir: permiso OAuth (Configuración → Conectar con AniList), dura 1 año.
Límite de la API: 30 peticiones/min -> se espera solo cuando hace falta.
"""
import json
import time
import urllib.error
import urllib.request

from .config import cache_json, env, save_cache

URL = "https://graphql.anilist.co"
CLIENT_ID = 56451  # cliente «Tri-Sync» (público: el permiso lo das tú en AniList)
AUTH_URL = f"https://anilist.co/api/v2/oauth/authorize?client_id={CLIENT_ID}&response_type=token"
MEDIA_CACHE = "anilist_media.json"
POR_MINUTO = 28
_T = []


def _esperar_turno():
    ahora = time.time()
    _T[:] = [t for t in _T if ahora - t < 60]
    if len(_T) >= POR_MINUTO:
        time.sleep(60 - (ahora - _T[0]) + 0.5)
    _T.append(time.time())


def gql(query, variables=None, token=None, con_token=True):
    h = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "Tri-Sync"}
    tk = token or (env("ANILIST_TOKEN") if con_token else "")
    if tk:
        h["Authorization"] = f"Bearer {tk}"
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    for _ in range(4):
        _esperar_turno()
        try:
            with urllib.request.urlopen(urllib.request.Request(URL, data=body, headers=h), timeout=40) as r:
                d = json.load(r)
        except urllib.error.HTTPError as e:
            txt = e.read().decode(errors="replace")
            if e.code == 429:
                time.sleep(int(e.headers.get("Retry-After") or 60) + 1)
                continue
            if e.code in (400, 401) and "token" in txt.lower():
                raise RuntimeError("El permiso de AniList no vale o ha caducado: Configuración → Conectar con AniList")
            raise RuntimeError(f"AniList respondió {e.code}: {txt[:200]}")
        if d.get("errors"):
            raise RuntimeError("AniList: " + "; ".join(x.get("message", "") for x in d["errors"])[:300])
        return d["data"]
    raise RuntimeError("AniList: demasiadas peticiones seguidas, prueba en un rato")


def viewer(token=None):
    return gql("{ Viewer { id name } }", token=token)["Viewer"]


def check():
    if not env("ANILIST_TOKEN"):
        return None
    return viewer()["name"]


def lista(usuario):
    """Tu lista de anime: {mediaId: {status, progress, score (0-10), startedAt, completedAt}}"""
    q = """query($u:String){ MediaListCollection(userName:$u, type:ANIME){ lists{ entries{
          mediaId status progress score(format:POINT_10_DECIMAL)
          startedAt{year month day} completedAt{year month day} } } } }"""
    d = gql(q, {"u": usuario}, con_token=False)
    out = {}
    for l in d["MediaListCollection"]["lists"]:
        for e in l["entries"]:
            out[e["mediaId"]] = e
    return out


def medios(ids, progress=print):
    """Formato, episodios y fecha de estreno de cada anime (en caché; los que están en emisión se refrescan)."""
    c = cache_json(MEDIA_CACHE, {})
    ahora = time.time()
    faltan = [i for i in set(ids) if str(i) not in c or
              c[str(i)].get("estado") == "RELEASING" and ahora - c[str(i)].get("t", 0) > 86400 or
              c[str(i)].get("estado") == "NOT_YET_RELEASED" and ahora - c[str(i)].get("t", 0) > 86400]
    if faltan:
        progress(f"AniList: leyendo {len(faltan)} animes (solo la primera vez)…")
    q = """query($ids:[Int]){ Page(perPage:50){ media(id_in:$ids, type:ANIME){
          id format episodes status startDate{year month day} title{romaji} nextAiringEpisode{episode} } } }"""
    for i in range(0, len(faltan), 50):
        for m in gql(q, {"ids": faltan[i:i + 50]}, con_token=False)["Page"]["media"]:
            s = m["startDate"] or {}
            c[str(m["id"])] = {"formato": m["format"], "eps": m["episodes"], "estado": m["status"],
                               "inicio": [s.get("year") or 9999, s.get("month") or 12, s.get("day") or 31],
                               "titulo": m["title"]["romaji"], "t": int(ahora),
                               # en emisión: cuántos episodios han salido ya (para «vas al día»)
                               "emitidos": m["nextAiringEpisode"]["episode"] - 1 if m.get("nextAiringEpisode") else None}
        if i and i % 500 == 0:
            progress(f"AniList: {i}/{len(faltan)}")
    if faltan:
        save_cache(MEDIA_CACHE, c)
    return c


MANGA_CACHE = "anilist_manga.json"


def manga(usuario, progress=print):
    """Tu lista de manga, SOLO PARA LEER (estadísticas): nunca se escribe en ella. Con la ficha de cada manga (géneros,
    etiquetas, autores, anime que lo adapta…) y tus favoritos. Sin red: lo último que se leyó.
    {"lista": {id: {st, p, vol, r, f}}, "fichas": {id: {...}}, "favs": [ids]}"""
    c = cache_json(MANGA_CACHE, {})
    try:
        q = """query($u:String){ MediaListCollection(userName:$u, type:MANGA){ lists{ entries{
              mediaId status progress progressVolumes score(format:POINT_10_DECIMAL)
              startedAt{year month day} completedAt{year month day} } } } }"""
        d = gql(q, {"u": usuario})  # con tu permiso (si lo hay): así salen también las entradas privadas
        lista = {}
        for l in d["MediaListCollection"]["lists"]:
            for e in l["entries"]:
                f = e.get("completedAt") or {}
                if not f.get("year"):
                    f = e.get("startedAt") or {}
                lista[str(e["mediaId"])] = {"st": e["status"], "p": e.get("progress") or 0, "vol": e.get("progressVolumes") or 0,
                                            "r": e.get("score") or 0, "fin": (e.get("completedAt") or {}).get("year"),
                                            "f": "%04d-%02d-%02d" % (f["year"], f.get("month") or 1, f.get("day") or 1) if f.get("year") else None}
        favs = []
        if env("ANILIST_TOKEN"):
            pag = 1
            while True:
                x = gql("query($p:Int){ Viewer{ favourites{ manga(page:$p, perPage:25){ pageInfo{hasNextPage} nodes{id} } } } }",
                        {"p": pag})["Viewer"]["favourites"]["manga"]
                favs += [str(n["id"]) for n in x["nodes"]]
                if not x["pageInfo"]["hasNextPage"]:
                    break
                pag += 1
        else:
            favs = c.get("favs") or []
    except Exception:
        if not c.get("lista"):
            return None
        return c
    fichas = c.get("fichas") or {}
    ahora = time.time()
    # antes sin formato ni popularidad del anime, o sin la popularidad del manga
    viejas = lambda x: "pop" not in x or any(len(r) < 4 for r in x.get("rel", [[]])) or any(isinstance(a, int) for a in x.get("anime") or [])  # noqa: E731
    faltan = [i for i in lista if i not in fichas or viejas(fichas[i]) or
              fichas[i].get("estado") == "RELEASING" and ahora - fichas[i].get("t", 0) > 7 * 86400]
    if faltan:
        progress(f"AniList: leyendo {len(faltan)} mangas…")
    q = """query($ids:[Int]){ Page(perPage:50){ media(id_in:$ids, type:MANGA){
          id format status countryOfOrigin chapters volumes averageScore popularity genres startDate{year}
          title{romaji english} coverImage{medium}
          tags{name rank isMediaSpoiler}
          staff(perPage:8, sort:RELEVANCE){ edges{ role node{ id name{full} } } }
          relations{ edges{ relationType node{ id type format popularity title{romaji} } } } } } }"""
    try:
        for i in range(0, len(faltan), 50):
            for m in gql(q, {"ids": [int(x) for x in faltan[i:i + 50]]}, con_token=False)["Page"]["media"]:
                fichas[str(m["id"])] = {
                    "t": int(ahora), "titulo": m["title"]["romaji"] or m["title"]["english"], "formato": m["format"],
                    "estado": m["status"], "pais": m["countryOfOrigin"], "caps": m["chapters"], "vols": m["volumes"],
                    "media": m["averageScore"], "pop": m["popularity"] or 0, "anio": (m["startDate"] or {}).get("year"), "img": (m["coverImage"] or {}).get("medium"),
                    "g": m["genres"] or [],
                    "tags": [x["name"] for x in m["tags"] or [] if not x["isMediaSpoiler"] and (x["rank"] or 0) >= 60][:8],
                    "autores": [[e["node"]["id"], e["node"]["name"]["full"], e["role"]] for e in m["staff"]["edges"]
                                if any(k in (e["role"] or "") for k in ("Story", "Art"))],
                    # [id, formato, popularidad]: para no contar como «su anime» un corto o especial que casi nadie ha visto
                    "anime": [[e["node"]["id"], e["node"]["format"], e["node"]["popularity"] or 0] for e in m["relations"]["edges"]
                              if e["node"]["type"] == "ANIME" and e["relationType"] == "ADAPTATION"],
                    # [id, relación, título, formato]: secuelas y precuelas (para las sagas)
                    "rel": [[e["node"]["id"], e["relationType"], (e["node"]["title"] or {}).get("romaji"), e["node"]["format"]] for e in m["relations"]["edges"]
                            if e["node"]["type"] == "MANGA" and e["relationType"] in SAGA_MANGA]}
    except Exception:  # sin red a medias: con las fichas que haya
        pass
    c = {"lista": lista, "fichas": fichas, "favs": favs, "hist": _historial_manga(usuario, c.get("hist") or [], progress)}
    save_cache(MANGA_CACHE, c)
    return c


SAGA_MANGA = ("SEQUEL", "PREQUEL")  # la historia principal: fuera spin-offs e historias sueltas


def _historial_manga(usuario, antes, progress=print):
    """Cada vez que marcaste capítulos en AniList (su actividad pública de listas de manga), para saber cuándo lees.
    Solo pide lo nuevo: para en cuanto llega a lo que ya tenía. [[id, unix, estado, progreso, manga]], de más nuevo a más viejo.
    Sin red (o con la actividad oculta): lo que hubiera."""
    hasta = max((a[0] for a in antes), default=0)
    nuevas = []
    try:
        uid = gql("query($n:String){ User(name:$n){ id } }", {"n": usuario}, con_token=False)["User"]["id"]
        q = """query($u:Int,$p:Int){ Page(page:$p, perPage:50){ pageInfo{ hasNextPage } activities(userId:$u, type:MANGA_LIST, sort:ID_DESC){
              ... on ListActivity { id createdAt status progress media{ id } } } } }"""
        for pag in range(1, 201):
            d = gql(q, {"u": uid, "p": pag}, con_token=False)["Page"]
            xs = [a for a in d["activities"] if a and a.get("media")]
            nuevas += [[a["id"], a["createdAt"], a["status"], a["progress"], a["media"]["id"]] for a in xs if a["id"] > hasta]
            if not d["pageInfo"]["hasNextPage"] or any(a["id"] <= hasta for a in xs):
                break
            if pag % 10 == 0:
                progress(f"AniList: historial de manga ({len(nuevas)} marcas)…")
    except Exception:
        pass
    return sorted(nuevas + antes, key=lambda a: -a[0])


def _fecha(f):
    return "{" + ", ".join(f"{k}: {v}" for k, v in zip(("year", "month", "day"), f)) + "}" if f else None


def guardar(entradas):
    """Varias entradas en una sola petición. entradas: [{mediaId, status, progress, scoreRaw, startedAt, completedAt}]"""
    partes = []
    for i, e in enumerate(entradas):
        args = [f"mediaId: {int(e['mediaId'])}", f"status: {e['status']}", f"progress: {int(e.get('progress') or 0)}"]
        if e.get("scoreRaw"):
            args.append(f"scoreRaw: {int(e['scoreRaw'])}")
        for k in ("startedAt", "completedAt"):
            if e.get(k):
                args.append(f"{k}: {_fecha(e[k])}")
        partes.append(f"e{i}: SaveMediaListEntry({', '.join(args)}) {{ id }}")
    return gql("mutation { " + " ".join(partes) + " }")


# ---------------- favoritos y actividad ----------------
def favoritos():
    """ids de tus animes favoritos en AniList."""
    ids, pag = set(), 1
    while True:
        d = gql("query($p:Int){ Viewer{ favourites{ anime(page:$p, perPage:50){ pageInfo{hasNextPage} nodes{id} } } } }",
                {"p": pag})["Viewer"]["favourites"]["anime"]
        ids |= {n["id"] for n in d["nodes"]}
        if not d["pageInfo"]["hasNextPage"]:
            return ids
        pag += 1


def marcar_favorito(media_id):
    """ToggleFavourite quita si ya está: solo se llama tras comprobar que NO es favorito."""
    gql(f"mutation {{ ToggleFavourite(animeId: {int(media_id)}) {{ anime {{ pageInfo {{ total }} }} }} }}")


def actividad_listas():
    return gql("{ Viewer { options { disabledListActivity { type disabled } } } }")["Viewer"]["options"]["disabledListActivity"]


def poner_actividad_listas(estados):
    """estados: [{type, disabled}] (lo que devuelve actividad_listas)."""
    lst = ", ".join(f"{{type: {x['type']}, disabled: {'true' if x['disabled'] else 'false'}}}" for x in estados)
    gql(f"mutation {{ UpdateUser(disabledListActivity: [{lst}]) {{ id }} }}")


def borrar_actividad(media_ids, desde_unix):
    """Borra TUS actividades de lista de esos animes creadas desde esa fecha. Devuelve cuántas."""
    yo = viewer()["id"]
    n = 0
    for mid in media_ids:
        d = gql("""query($u:Int,$m:Int,$t:Int){ Page(perPage:50){ activities(userId:$u, mediaId:$m, type:ANIME_LIST,
                   createdAt_greater:$t){ ... on ListActivity { id } } } }""", {"u": yo, "m": int(mid), "t": int(desde_unix)})
        for a in d["Page"]["activities"]:
            if a.get("id"):
                gql(f"mutation {{ DeleteActivity(id: {a['id']}) {{ deleted }} }}")
                n += 1
    return n


def relacionados(media_id):
    """ids de animes relacionados (secuela, precuela, OVA, especial…) en caché."""
    c = cache_json("anilist_relaciones.json", {})
    k = str(media_id)
    if k not in c:
        d = gql("query($i:Int){ Media(id:$i){ relations{ nodes{ id type } } } }", {"i": int(media_id)}, con_token=False)
        c[k] = [n["id"] for n in d["Media"]["relations"]["nodes"] if n["type"] == "ANIME"]
        save_cache("anilist_relaciones.json", c)
    return c[k]


def secuela(media_id):
    """Siguiente parte (relación SEQUEL) de un anime, en caché. None si no hay."""
    c = cache_json("anilist_secuelas.json", {})
    k = str(media_id)
    if k not in c:
        d = gql("query($i:Int){ Media(id:$i){ relations{ edges{ relationType node{ id type } } } } }", {"i": int(media_id)},
                con_token=False)
        sig = [e["node"]["id"] for e in d["Media"]["relations"]["edges"]
               if e["relationType"] == "SEQUEL" and e["node"]["type"] == "ANIME"]
        c[k] = sig[0] if sig else None
        save_cache("anilist_secuelas.json", c)
    return c[k]


def ordenar_favoritos(out=print, tipo="ANIME"):
    """Ordena tus favoritos (ANIME o MANGA) por tu nota (mayor primero; a igual nota, el terminado más recientemente)."""
    k = tipo.lower()
    favs, pag = [], 1
    while True:  # AniList da como mucho 25 favoritos por página
        d = gql(f"query($p:Int){{ Viewer{{ favourites{{ {k}(page:$p, perPage:25){{ pageInfo{{hasNextPage}} nodes{{id}} }} }} }} }}",
                {"p": pag})["Viewer"]["favourites"][k]
        favs += [n["id"] for n in d["nodes"]]
        if not d["pageInfo"]["hasNextPage"]:
            break
        pag += 1
    if len(favs) < 2:
        return []
    q = """query($u:String,$t:MediaType){ MediaListCollection(userName:$u, type:$t){ lists{ entries{
          mediaId score(format:POINT_10_DECIMAL) completedAt{year month day} } } } }"""
    l = {e["mediaId"]: e for x in gql(q, {"u": viewer()["name"], "t": tipo}, con_token=False)["MediaListCollection"]["lists"]
         for e in x["entries"]}
    fin = lambda i: int("%04d%02d%02d" % tuple((l.get(i, {}).get("completedAt") or {}).get(c) or 0  # noqa: E731
                                                for c in ("year", "month", "day")))
    orden = sorted(favs, key=lambda i: (-(l.get(i, {}).get("score") or 0), -fin(i)))
    ids, pos = ", ".join(map(str, orden)), ", ".join(str(n + 1) for n in range(len(orden)))
    gql(f"mutation {{ UpdateFavouriteOrder({k}Ids: [{ids}], {k}Order: [{pos}]) {{ {k} {{ pageInfo {{ total }} }} }} }}")
    return [(i, l.get(i, {}).get("score")) for i in orden]
