"""Estadísticas y curiosidades de todo tu historial, y las novedades entre una revisión y la anterior.

Al revisar se guarda una «foto» de tus datos (cache/base_stats.json). Las estadísticas se calculan en segundo plano
con esa foto y las fichas de cada título (core/metadatos.py) y se guardan en cache/estadisticas.json.

Qué se cuenta y de dónde (sin sumar dos veces lo mismo):
- Pelis vistas, pendientes, notas y favoritas: Dixmax. Fechas de cuándo viste cada peli: diario de Letterboxd.
- Series y episodios (con fecha y hora): Dixmax. Anime = lo que cruza con AniList, lo que Dixmax etiqueta como
  Anime y la animación de Japón, China, Corea, Taiwán o Hong Kong.
- Las pelis de anime cuentan como pelis y también en «anime».
"""
import re
import urllib.parse
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .config import cache_json, env, rules, save_cache

TZ = ZoneInfo("Europe/Madrid")
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
IDIOMAS = {"en": "inglés", "es": "español", "ja": "japonés", "fr": "francés", "ko": "coreano", "it": "italiano",
           "de": "alemán", "zh": "chino", "cn": "chino", "pt": "portugués", "ru": "ruso", "hi": "hindi", "sv": "sueco",
           "da": "danés", "no": "noruego", "nl": "neerlandés", "pl": "polaco", "tr": "turco", "fa": "persa",
           "th": "tailandés", "ca": "catalán", "eu": "euskera", "gl": "gallego", "ar": "árabe", "he": "hebreo",
           "el": "griego", "fi": "finés", "is": "islandés", "hu": "húngaro", "cs": "checo", "ro": "rumano"}
GENEROS = {"Action": "Acción", "Adventure": "Aventura", "Animation": "Animación", "Comedy": "Comedia", "Crime": "Crimen",
           "Documentary": "Documental", "Drama": "Drama", "Family": "Familia", "Fantasy": "Fantasía", "History": "Historia",
           "Horror": "Terror", "Music": "Música", "Mystery": "Misterio", "Romance": "Romance", "Science Fiction": "Ciencia ficción",
           "TV Movie": "Telefilm", "Thriller": "Suspense", "War": "Bélica", "Western": "Western", "Sci-Fi & Fantasy": "Ciencia ficción y fantasía",
           "Action & Adventure": "Acción y aventura", "War & Politics": "Bélica y política", "Kids": "Infantil", "Reality": "Telerrealidad",
           "Soap": "Telenovela", "Talk": "Entrevistas", "News": "Noticias", "Sci-Fi": "Ciencia ficción", "Supernatural": "Sobrenatural",
           "Slice of Life": "Recuentos de la vida", "Psychological": "Psicológico", "Sports": "Deportes", "Mecha": "Mecha",
           "Ecchi": "Ecchi", "Mahou Shoujo": "Chicas mágicas", "Hentai": "Hentai"}
BASE, SALIDA = "base_stats.json", "estadisticas.json"
NO_TIENE = {"dx": ("est", "idi", "red")}  # bloques con datos que esa web no tiene: no salen en su vista
RT_SERIE, RT_ANIME = 42, 24  # minutos por episodio si no se sabe


def _local(iso):
    try:
        return datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=ZoneInfo("UTC")).astimezone(TZ)
    except (TypeError, ValueError):
        return None


def _fecha(d):
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def _dia(d):
    """Día de visionado: lo de madrugada (antes de las 6) cuenta para el día anterior."""
    return (d - timedelta(hours=6)).date()


def _racha(dias):
    """Días seguidos más largos de un conjunto de fechas: (n, último día)."""
    dias = sorted(dias)
    mejor = actual = 1
    fin = dias[0]
    for a, b in zip(dias, dias[1:]):
        actual = actual + 1 if b - a == timedelta(days=1) else 1
        if actual > mejor:
            mejor, fin = actual, b
    return mejor, fin


def _n(x):
    return f"{x:,}".replace(",", ".")


def _horas(minutos):
    return f"{_n(round(minutos / 60))} h"


# ---------------- foto de los datos (al revisar) ----------------
def _al_fecha(f):
    return f"{f['year']:04d}-{f.get('month') or 1:02d}-{f.get('day') or 1:02d}" if f and f.get("year") else None


def _al_favs():
    try:
        from . import anilist
        return sorted(anilist.favoritos())
    except Exception:
        return []


def _lb_dx(movies, films):
    """{uri de Letterboxd: tmdb de su pareja en Dixmax}: emparejadas como en la revisión (título, año, dirección),
    para que una peli sea la misma en las dos webs aunque Letterboxd no dé su TMDB o dé otro."""
    try:
        from . import movies as mv
        pares, _, _ = mv.match(movies, films)
        return {f.get("uri"): m["tmdb"] for m, f in pares if m.get("tmdb") and f.get("uri")}
    except Exception:
        return {}


def guardar_base(dx, lb=None, sz_stats=None):
    lb_dx = _lb_dx(dx.get("movies") or [], (lb or {}).get("films") or [])
    from .base import tmdb_sin_ficha
    try:
        extra = tmdb_sin_ficha(dx["movies"], (lb or {}).get("films") or [], lambda *a: None)
    except Exception:  # sin red: sin ellas, como antes
        extra = {}
    base = {
        "pelis": [{"id": m["id"], "tmdb": m.get("tmdb") or extra.get(m["id"]), "t": m["title"], "y": m.get("year"), "st": m["status"],
                   "d": m.get("date"), "r": m.get("rating10"), "fav": bool(m.get("favorite"))} for m in dx["movies"]],
        "series": [{"id": s["id"], "tmdb": s["tmdb"], "t": s["title"], "y": s.get("year"), "st": s["status"],
                    "r": s.get("rating10"), "fav": bool(s.get("favorite")),
                    "eps": [[e["season"], e["episode"], e.get("date"), bool(e.get("fecha_aproximada"))]
                            for e in s["episodes"] if e["season"] > 0]} for s in dx["shows"]],
        "lb": [{"t": f["name"], "y": f["year"], "w": f["watched"], "r": f.get("rating"), "like": f["like"], "u": f.get("uri"),
                "tm": lb_dx.get(f.get("uri")),
                "wl": bool(f.get("watchlist")),
                "diario": [[x["date"], bool(x.get("rewatch"))] for x in f["diary"] if x.get("date")]}
               for f in (lb or {}).get("films", [])],
        "al": {str(k): {"st": v["status"], "p": v.get("progress"), "r": v.get("score"),
                        "f": _al_fecha(v.get("completedAt")) or _al_fecha(v.get("startedAt"))}
               for k, v in (dx.get("al_lista") or {}).items()},
        "alfav": _al_favs(),
        "anime": {str(k): v for k, v in (dx.get("anime_al") or {}).items()},  # id de Dixmax -> id de AniList
        "sz": {k: v for k, v in (sz_stats or {}).items() if k.startswith("sz_")},
        "fecha": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "sin_dixmax": bool(dx.get("sin_dixmax")),  # historial montado con Letterboxd, Serializd y AniList
    }
    save_cache(BASE, base)


def _episodios_reales(series, dur=lambda s: RT_SERIE, reales=(), falsas=()):
    """Episodios con fecha fiable para maratones, rachas y horarios.

    Las marcas en tanda (más de 3 en el mismo minuto) son de dos tipos: importar de golpe lo que ya habías visto
    (Friends entera en un minuto) o marcar al final de una sesión lo que acabas de ver. Una tanda cuenta como vista ese
    día si es creíble: todo lo marcado en tanda ese día (de todas las series) cabe en 16 h. rules.json > estadisticas >
    tandas_reales / tandas_falsas lo fuerza por serie (p. ej. One Piece, aunque sean 100 capítulos en un día)."""
    eps, por_min = [], Counter()
    for s in series:
        for se, ep, f, aprox in s["eps"]:
            d = _local(f)
            if d and not aprox:
                eps.append((s, se, ep, d))
                por_min[(s["id"], d.strftime("%Y%m%d%H%M"))] += 1
    tanda = lambda x: por_min[(x[0]["id"], x[3].strftime("%Y%m%d%H%M"))] > 3  # noqa: E731
    carga = Counter()  # minutos marcados en tanda cada día (sin las series forzadas)
    for x in eps:
        if tanda(x) and x[0]["t"] not in reales and x[0]["t"] not in falsas:
            carga[_dia(x[3])] += dur(x[0])

    def vale(x):
        if not tanda(x):
            return True
        if x[0]["t"] in reales:  # forzada, salvo en días de importación masiva (lo demás de ese día ya pasa de 16 h)
            return carga[_dia(x[3])] <= 16 * 60
        return x[0]["t"] not in falsas and carga[_dia(x[3])] <= 16 * 60

    # Una tanda se marca al acabar: se reparte por igual entre la marca anterior de esa serie (como mucho 4 días antes) y
    # ella, encadenada con las siguientes sin solaparse, a un ritmo máximo de un episodio cada duración × 0,6 (sin
    # intro/outro, relleno saltado, 1,5x) y como mucho 16 h por día. Así 110 de One Piece marcados el 16 tras 4 días sin
    # marcar caen ~27 por día del 12 al 16. Esas horas son inventadas: «fiables» son solo las marcas sueltas.
    out, fiables, por_serie = [], [], defaultdict(list)
    for x in eps:
        por_serie[x[0]["id"]].append(x)
    for xs in por_serie.values():
        xs.sort(key=lambda x: (x[3], x[1], x[2]))
        grupos = []
        for x in xs:
            if grupos and grupos[-1][0][3].strftime("%Y%m%d%H%M") == x[3].strftime("%Y%m%d%H%M"):
                grupos[-1].append(x)
            else:
                grupos.append([x])
        cursor, usado = None, Counter()
        for j in range(len(grupos) - 1, -1, -1):
            g = grupos[j]
            fin = g[-1][3]
            buenos = [x for x in g if vale(x)]
            if len(g) <= 3:
                out.extend(buenos)
                fiables.extend(buenos)
                cursor = fin if cursor is None else min(cursor, fin)
                continue
            if not buenos:
                continue
            m = dur(g[0][0]) * 0.6
            t = fin if cursor is None else min(fin, cursor)
            hueco = min(fin - grupos[j - 1][-1][3], timedelta(days=4)) if j else timedelta(0)
            paso = max(timedelta(minutes=m), hueco / len(buenos))
            for x in reversed(buenos):
                if usado[_dia(t)] + m > 16 * 60:  # ese día ya no da más de sí: a la noche anterior
                    t = t - (t - t.replace(hour=6, minute=0, second=0)) % timedelta(days=1) - timedelta(hours=5)
                out.append((x[0], x[1], x[2], t))
                usado[_dia(t)] += m
                t -= paso
            cursor = t
    return out, fiables


def _es(counter):
    out = Counter()
    for k, v in counter.items():
        out[GENEROS.get(k, k)] += v
    return out


def _comun(titulos):
    """Lo que comparten todos los títulos, palabra a palabra («The Walking Dead» y «Fear the Walking Dead: …» → «Walking
    Dead»; «Dexter» y «Dexter: New Blood» → «Dexter»). None si no comparten nada que valga para buscar."""
    pal = [re.findall(r"[\w'’.-]+", t) for t in titulos]
    if not pal or not all(pal):
        return None
    mejor = []
    a = pal[0]
    for i in range(len(a)):
        for j in range(len(a), i, -1):
            trozo = [w.lower() for w in a[i:j]]
            if len(trozo) > len(mejor) and all(
                    any([w.lower() for w in p[k:k + len(trozo)]] == trozo for k in range(len(p))) for p in pal[1:]):
                mejor = a[i:j]
    texto = " ".join(mejor)
    if texto.lower() in ("the", "la", "el", "los", "las", "de", "a") or len(texto) < 4:
        return None
    return texto


def _fotos(tipos, out_sagas, vistas, P, progress, b=None, al_peli=None):
    """Fotos pequeñas solo en lo importante: caras de los directores y actores que más ves, y carteles de tus
    favoritas y de las sagas. Cada dato con foto lleva "img" (URL); sin red o sin foto, nada."""
    from . import imagenes
    persona = {}  # «d»/«a» + nombre → una peli vista suya (la más popular: la que seguro tiene su ficha)
    for m in sorted(vistas, key=lambda m: -(P(m).get("pop") or 0)):
        for k, lista in (("d", P(m).get("dir") or []), ("a", P(m).get("cast") or [])):
            for n in lista:
                persona.setdefault(k + n, m["tmdb"])
    bloques = [b for t in tipos.values() for b in t["bloques"] if b] + ([out_sagas] if out_sagas else [])
    # caras: personas de pelis (TMDB), de series (TVmaze) y de anime (AniList)
    base = b or {}
    caras = [(b, "a" if b["id"] == "cast" else "d") for b in (tipos.get("pelis") or {}).get("bloques") or []
             if b and b["id"] in ("dir", "cast", "favdir", "mejordir", "dirpct")]
    # la foto de cada web: Dixmax (su carátula), Letterboxd (TMDB), Serializd (su cartel de TMDB), AniList (su portada)
    peli_dx = {str(m["tmdb"]): str(m["id"]) for m in base.get("pelis") or [] if m.get("tmdb") and str(m["id"]).isdigit()}
    serie_tm = {str(s["id"]): str(s["tmdb"]) for s in base.get("series") or [] if s.get("tmdb")}
    al_dx = {str(v): str(k) for k, v in (base.get("anime") or {}).items()}

    def alts(k):
        if not k:
            return {}
        if k[0] == "p":
            return {"lb": k, "dx": "s" + peli_dx[k[1:]] if k[1:] in peli_dx else None}
        if k[0] == "s":
            return {"dx": k, "sz": "z" + serie_tm[k[1:]] if k[1:] in serie_tm else None}
        if k[0] == "n":
            d = al_dx.get(k[1:])
            return {"al": k, "dx": "s" + d if d else None, "sz": "z" + serie_tm[d] if d in serie_tm else None}
        if k[0] == "z":
            return {"sz": k}
        return {}
    # el enlace de cada web (en la vista por web, cada dato lleva a la página de esa web)
    lb_u = {str(f["tm"]): f["u"] for f in base.get("lb") or [] if f.get("tm") and f.get("u")}
    al_de_dx = {str(k): str(v) for k, v in (base.get("anime") or {}).items()}
    tm_serie = {v: k for k, v in serie_tm.items()}
    DX, SZ, AL = "https://playmax.mx/x-f", "https://www.serializd.com/show/", "https://anilist.co/anime/"
    peli_al = {str(tm): str(a) for a, tm in (al_peli or {}).items()}
    try:  # y las demás pelis de anime: la lista de equivalencias TMDB → AniList (El viaje de Chihiro, Akira…)
        from .anime import mapa as _mapa_anime
        for tm, als in (_mapa_anime(lambda *a: None).get("mv") or {}).items():
            if als:
                peli_al.setdefault(str(tm), str(als[0]))
    except Exception:
        pass

    def urls(k):
        if not k:
            return {}
        t_, i = k[0], k[1:]
        if t_ == "p":
            u = {"lb": lb_u.get(i) or f"https://letterboxd.com/tmdb/{i}/"}
            if i in peli_dx:
                u["dx"] = DX + peli_dx[i]
            if i in peli_al:  # pelis de anime: su ficha de AniList
                u["al"] = AL + peli_al[i]
            return u
        if t_ in "sn":
            d = i if t_ == "s" else al_dx.get(i)
            a = i if t_ == "n" else al_de_dx.get(i)
            return {w: v for w, v in (("dx", DX + d if d else None), ("al", AL + a if a else None),
                                      ("sz", SZ + serie_tm[d] if d in serie_tm else None)) if v}
        if t_ == "z":
            return {"sz": SZ + i, **({"dx": DX + tm_serie[i]} if i in tm_serie else {})}
        return {}
    for t, k in (("series", "t"), ("anime", "f")):
        caras += [(b, k) for b in (tipos.get(t) or {}).get("bloques") or [] if b and b["id"] in ("rep", "dir")]
    claves = [k for b in bloques for x in b.get("datos") or [] if isinstance(x, dict)
              for y in [x] + (x.get("lista") or []) if y.get("_i")
              for k in (y["_i"] if isinstance(y["_i"], list) else [y["_i"]])]
    claves += [v for b in bloques for x in b.get("datos") or [] if isinstance(x, dict) and isinstance(x.get("_i"), str)
               for v in alts(x["_i"]).values() if v]
    pelis = [k[1:] for k in claves if k[0] == "p"] + [persona.get(c + x["k"]) for b, c in caras if c in "da" for x in b["datos"]]
    gente = lambda pre: [x["k"] for b, c in caras if c == pre for x in b["datos"]]  # noqa: E731
    try:
        c = imagenes.cargar(pelis, [k[1:] for k in claves if k[0] == "s"], [k[1:] for k in claves if k[0] == "n"],
                            gente("t"), gente("f"), [k[1:] for k in claves if k[0] == "v"], progress)
    except Exception:
        c = {}
    c = dict(c, **{"z" + k: v for k, v in _sz_carteles().items()})
    for b in bloques:
        for x in b.get("datos") or []:
            if isinstance(x, dict) and isinstance(x.get("_i"), str):
                im = {w: c[k] for w, k in alts(x["_i"]).items() if k and c.get(k)}
                if im:
                    x["imgs"] = im
    for b in bloques:
        for x in b.get("datos") or []:
            for y in [x] + (x.get("lista") or [] if isinstance(x, dict) else []):
                if isinstance(y, dict) and ("_i" in y or "_u" in y):
                    us = urls(y.pop("_u", None) or (y["_i"] if isinstance(y["_i"], list) else [y["_i"]])[0])
                    if us:
                        y["us"] = us
                if isinstance(y, dict) and "_i" in y:
                    u = next((c[k] for k in (y["_i"] if isinstance(y["_i"], list) else [y["_i"]]) if k and c.get(k)), None)
                    if u:
                        y["img"] = u
                    del y["_i"]
    for b, k in caras:
        for x in b["datos"]:
            if c.get(k + x["k"]):
                x["img"] = c[k + x["k"]]


EST_DX = {"watched": "Vistas", "finished": "Terminadas", "watching": "Viendo", "watchlist": "Pendientes",
          "following": "Siguiendo", "dropped": "Abandonadas", "abandoned": "Abandonadas", "favorite": "Favoritas"}
EST_AL = {"COMPLETED": "Completados", "CURRENT": "Viendo", "PLANNING": "Para ver", "PAUSED": "En pausa",
          "DROPPED": "Abandonados", "REPEATING": "Repitiendo"}
# apartados de «Lo que has visto» que ya están entre los propios de cada web (notas, favoritas, más vistas, lista)
PROPIOS_DX = ("notas", "favs", "lista", "top", "anio", "mas", "menos")


_SZ = {}


def _sz_diario():
    """El diario de Serializd (19 MB): se lee una vez y se reutiliza mientras el archivo no cambie. Solo lectura."""
    from .config import cache_json, CACHE
    p = CACHE / "sz_diary.json"
    k = p.stat().st_mtime if p.exists() else 0
    if _SZ.get("k") != k:
        _SZ.clear()
        _SZ.update(k=k, d=(cache_json("sz_diary.json", {}) or {}).get("entries") or [])
    return _SZ["d"]


def _sz_carteles():
    """{tmdb de la serie: cartel pequeño} del diario de Serializd (el de su temporada 1, como lo enseña Serializd)."""
    dia = _sz_diario()
    if "c" in _SZ:
        return _SZ["c"]
    out = _SZ["c"] = {}
    for e in dia:
        ts = sorted(e.get("showSeasons") or [], key=lambda x: (x.get("seasonNumber") != 1, x.get("seasonNumber") or 0))
        pp = next((x.get("posterPath") for x in ts if x.get("posterPath")), None)
        if pp and e.get("showId"):
            out.setdefault(str(e["showId"]), "https://image.tmdb.org/t/p/w92" + pp)
    return out


def _al_titulos(ids):
    """{id: [título en inglés, romaji]} de AniList (en caché)."""
    from . import anilist
    from .config import cache_json, save_cache
    c = cache_json("meta_al_titulos.json", {})
    faltan = [str(i) for i in ids if str(i) not in c]
    q = "query($ids:[Int]){ Page(perPage:50){ media(id_in:$ids, type:ANIME){ id format title{ english romaji } } } }"
    for k in range(0, len(faltan), 50):
        try:
            for m in anilist.gql(q, {"ids": [int(x) for x in faltan[k:k + 50]]}, con_token=False)["Page"]["media"]:
                c[str(m["id"])] = [m["title"].get("english"), m["title"].get("romaji"), m.get("format")]
        except Exception:
            break
    if faltan:
        save_cache("meta_al_titulos.json", c)
    return c


def _cinco(c, notas, escala, favs, anio, anio_nota, cuarto, cuarto_tit, cuarto_nota, lista, unidad):
    """Los cinco apartados propios de cada web, siempre en el mismo orden y con el mismo nombre."""
    pasos = [k / 2 for k in range(1, 11)] if escala == 5 else list(range(1, 11))
    cuenta = (lambda k: sum(1 for x in notas if abs(x - k) < 0.26)) if escala == 5 else (lambda k: sum(1 for x in notas if round(x) == k))
    return [
        _bloque(c + "_notas", "Tus notas", "columnas", [(f"{k:g}", cuenta(k)) for k in pasos],
                f"cuántas {unidad} tienen cada nota" + (" (estrellas)" if escala == 5 else ""), c, 1),
        _bloque(c + "_fav", "Tus favoritas", "lista", favs[:10], "de más a menos nota", c, 1),
        _bloque(c + "_anio", "Por año", "columnas", sorted((k, n) for k, n in anio.items() if k)[-12:], anio_nota, c, 1),
        _bloque(c + "_mas", cuarto_tit, "lista", cuarto[:10], cuarto_nota, c, 1),
        _bloque(c + "_lista", "Tu lista", "barras", [{"k": k, "n": n, "v": _n(n), "e": []} for k, n in lista.items() if n], "", c, 1)]


def _todo_web(c, tp, ts, resumen, nota_lista):
    """«Todo» de una web con pelis y series (Dixmax, AniList): sus cinco apartados juntando los de pelis (tp) y
    series (ts), con «Tu lista» separada por tipo. Igual en las dos webs."""
    favs_t = sorted(tp[1]["datos"] + ts[1]["datos"], key=lambda x: -float(x["v"].split()[0]) if x["v"] != "♥" else 0)
    lt = [{"k": f"Pelis {d['k'].lower()}", "n": d["n"], "v": d["v"], "e": []} for d in tp[4]["datos"]] + \
         [{"k": f"Series {d['k'].lower()}", "n": d["n"], "v": d["v"], "e": []} for d in ts[4]["datos"]]
    return {"resumen": resumen, "propios": [
        _bloque(c + "_notas", "Tus notas", "columnas", [(k, a + b_) for (k, a), (_, b_) in zip(tp[0]["datos"], ts[0]["datos"])],
                "pelis y series con cada nota", c, 1),
        _bloque(c + "_fav", "Tus favoritas", "lista", favs_t[:10], "pelis y series", c, 1),
        _bloque(c + "_anio", "Por año", "columnas", sorted((Counter(dict(tp[2]["datos"])) + Counter(dict(ts[2]["datos"]))).items())[-12:],
                "pelis y episodios cada año" if c == "dx" else "pelis y series que terminaste cada año", c, 1),
        _bloque(c + "_mas", "Las que más has visto", "lista", ts[3]["datos"][:10], "series con más episodios vistos", c, 1),
        _bloque(c + "_lista", "Tu lista", "barras", lt, nota_lista, c, 1)]}


def _gente(c, filas, unidad):
    """«Te gustaron más / menos que a la gente» de una web: filas = [(dato, tu nota sobre 10, la de la gente, de dónde)]."""
    d = sorted([(mia - g, dict(x, v=f"tú {mia:g} · {de} {g:.1f}")) for x, mia, g, de in filas if mia and g], key=lambda t: t[0])
    return [_bloque(c + "_vmas", "Te gustaron más que a la gente", "lista", [x for k, x in d[::-1] if k > 0][:8],
                    f"{unidad} con tu nota (sobre 10) por encima de la media de la gente", c, 1),
            _bloque(c + "_vmenos", "Te gustaron menos que a la gente", "lista", [x for k, x in d if k < 0][:8],
                    f"{unidad} con tu nota por debajo de la media", c, 1)]


def _media_txt(ns, escala):
    return (f"{sum(ns) / len(ns):.1f}" + (" ★" if escala == 5 else "")) if ns else "—"


def _r_pelis(vistas, pend, favs, notas, escala, minutos, paises):
    """Las mismas seis casillas de pelis en todas las webs."""
    return [{"t": "Vistas", "v": _n(vistas)}, {"t": "Pendientes", "v": _n(pend)}, {"t": "Favoritas", "v": _n(favs)},
            {"t": "Nota media", "v": _media_txt(notas, escala)}, {"t": "Horas", "v": _n(round(minutos / 60))},
            {"t": "Países", "v": _n(len(paises))}]


def _r_series(vistas, viendo, pend, favs, eps, notas, escala):
    """Las mismas seis casillas de series y anime en todas las webs."""
    return [{"t": "Vistas", "v": _n(vistas)}, {"t": "Viendo", "v": _n(viendo)}, {"t": "Pendientes", "v": _n(pend)},
            {"t": "Favoritas", "v": _n(favs)}, {"t": "Episodios", "v": _n(eps)}, {"t": "Nota media", "v": _media_txt(notas, escala)}]


def _webs(b, ra, resumen_todo, es_an, ok_p=lambda t: True, ok_s=lambda x: True, rt=lambda t: 0, paises=lambda t: (),
          al_meta=lambda i: {}, variante=False, gente_p=lambda t: None, gente_s=lambda t: None):
    """Vista «por web»: lo de cada web con sus propios datos. Para el mismo tipo, las mismas casillas y apartados en todas:
    pelis (Dixmax, Letterboxd, AniList): vistas, pendientes, favoritas, nota media, horas y países;
    series y anime (Dixmax, Serializd, AniList): vistas, viendo, pendientes, favoritas, episodios y nota media.
    ok_p(tmdb) / ok_s(serie de Dixmax o None): si entra en la categoría que se calcula (imagen real, animación, anime).
    gente_p(tmdb) → nota de la gente de una peli (IMDb); gente_s(tmdb) → (nota, de dónde) de una serie o anime."""
    from collections import Counter
    from .config import cache_json
    al_de = {str(k): str(v) for k, v in (b.get("anime") or {}).items()}
    tit = lambda m: f"{m['t']} ({m['y']})" if m.get("y") else m["t"]  # noqa: E731
    w = {}

    # ---------- Dixmax ----------
    pel = [m for m in b.get("pelis") or [] if ok_p(m.get("tmdb"))]
    vis = [m for m in pel if m.get("st") == "watched"]
    todas = [x for x in b.get("series") or [] if ok_s(x)]
    ser = {"series": [x for x in todas if not es_an(x)], "anime": [x for x in todas if es_an(x)]}
    ip = lambda m: {"_i": "p" + str(m["tmdb"])} if m.get("tmdb") else {}  # noqa: E731
    i_s = lambda x: {"_i": "n" + al_de[str(x["id"])]} if str(x["id"]) in al_de else {"_i": "s" + str(x["id"])}  # noqa: E731

    def dx_pelis(ms, vs):
        notas = [m["r"] for m in vs if m.get("r")]
        favs = [m for m in vs if m.get("fav")]
        return {"resumen": _r_pelis(len(vs), sum(1 for m in ms if m.get("st") == "watchlist"), len(favs), notas, 10,
                                    sum(rt(m.get("tmdb")) for m in vs), {p for m in vs for p in paises(m.get("tmdb"))}),
                "propios": _cinco("dx", notas, 10,
                                  [{"k": tit(m), "v": f"{m['r']:g}" if m.get("r") else "♥", **ip(m)} for m in sorted(favs, key=lambda m: -(m.get("r") or 0))],
                                  Counter((m.get("d") or "")[:4] for m in vs), "pelis que marcaste como vistas cada año",
                                  [{"k": tit(m), "v": f"{m['r']:g}", **ip(m)} for m in sorted([m for m in vs if m.get("r")], key=lambda m: -m["r"])],
                                  "Tus mejor puntuadas", "tus notas más altas",
                                  {"Vistas": len(vs), "Pendientes": sum(1 for m in ms if m.get("st") == "watchlist"), "Favoritas": len(favs)},
                                  "pelis") +
                _gente("dx", [({"k": tit(m), **ip(m)}, m["r"], gente_p(m.get("tmdb")), "IMDb") for m in vs if m.get("r")], "pelis")}

    def dx_series(xs, unidad):
        con = [x for x in xs if x["eps"]]
        st = Counter(x.get("st") for x in xs)
        favs = [x for x in xs if x.get("fav")]
        notas = [x["r"] for x in con if x.get("r")]
        return {"resumen": _r_series(st["finished"] + st["dropped"], st["watching"], st["watchlist"], len(favs),
                                     sum(len(x["eps"]) for x in con), notas, 10),
                "propios": _cinco("dx", notas, 10,
                                  [{"k": x["t"], "v": f"{x['r']:g}" if x.get("r") else "♥", **i_s(x)} for x in sorted(favs, key=lambda x: -(x.get("r") or 0))],
                                  Counter((e[2] or "")[:4] for x in con for e in x["eps"] if e[2] and not e[3]), "episodios vistos cada año",
                                  [{"k": x["t"], "v": f"{len(x['eps'])} eps", **i_s(x)} for x in sorted(con, key=lambda x: -len(x["eps"]))],
                                  "Las que más has visto", "más episodios vistos",
                                  {"Vistas": st["finished"], "Viendo": st["watching"], "Pendientes": st["watchlist"],
                                   "Abandonadas": st["dropped"]}, unidad) +
                _gente("dx", [({"k": x["t"], **i_s(x)}, x["r"], *(gente_s(x.get("tmdb")) or (None, ""))) for x in con if x.get("r")], unidad)}

    w["dx"] = {"pelis": dx_pelis(pel, vis), "series": dx_series(ser["series"], "series")}
    if ser["anime"]:
        w["dx"]["anime"] = dx_series(ser["anime"], "animes")
    if not variante:  # Todo: pelis, series y anime juntos
        w["dx"]["todo"] = _todo_web("dx", w["dx"]["pelis"]["propios"], dx_series(todas, "series")["propios"], resumen_todo,
                                    "las series incluyen el anime")

    # ---------- Letterboxd ----------
    lb = b.get("lb") or []
    if lb:
        ids = cache_json("lb_tmdb.json", {})
        tm = lambda f: f.get("tm") or (ids.get(f.get("u")) if isinstance(ids.get(f.get("u")), int) else None)  # noqa: E731
        lb = [f for f in lb if ok_p(tm(f))]
        it = lambda f, v: {"k": f"{f['t']} ({f['y']})" if f.get("y") else f["t"], "v": v, **({"_i": "p" + str(tm(f))} if tm(f) else {})}  # noqa: E731
        vistas = [f for f in lb if f["w"]]
        notas = [f["r"] for f in vistas if f.get("r")]
        favs = [f for f in vistas if f.get("like")]
        pend = sum(1 for f in lb if f.get("wl"))
        diario = [d for f in vistas for d in f.get("diario") or []]
        w["lb"] = {"pelis": {
            "resumen": _r_pelis(len(vistas), pend, len(favs), notas, 5, sum(rt(tm(f)) for f in vistas),
                                {p for f in vistas for p in paises(tm(f))}),
            "propios": _cinco("lb", notas, 5,
                              [it(f, f"{f['r']:g} ★" if f.get("r") else "♥") for f in sorted(favs, key=lambda f: -(f.get("r") or 0))],
                              Counter((d[0] or "")[:4] for d in diario if d and d[0]), "pelis de tu diario cada año",
                              [it(f, f"{f['r']:g} ★") for f in sorted([f for f in vistas if f.get("r")], key=lambda f: -f["r"])],
                              "Tus mejor puntuadas", "tus notas más altas",
                              {"Vistas": len(vistas), "Pendientes": pend, "Favoritas": len(favs)}, "pelis") +
            _gente("lb", [(it(f, ""), f["r"] * 2, gente_p(tm(f)), "IMDb") for f in vistas if f.get("r")], "pelis")}}

    # ---------- Serializd: su diario y sus listas; series y anime separados como en Dixmax ----------
    dia = _sz_diario()
    if dia:
        sz = b.get("sz") or {}
        listas = sz.get("sz_listas") or {}
        dx_tm = {str(x["tmdb"]): x for x in b.get("series") or [] if x.get("tmdb")}
        tipo_tm = lambda t_: None if not ok_s(dx_tm.get(t_)) else ("anime" if dx_tm.get(t_) and es_an(dx_tm[t_]) else "series")  # noqa: E731
        nom = {str(e.get("showId")): e.get("showName") for e in dia}
        si = lambda v: v in (True, "True", "true")  # noqa: E731

        def sz_tipo(t):
            d_ = [e for e in dia if tipo_tm(str(e.get("showId"))) == t]
            # como en Dixmax: en «watched» de Serializd también están las que sigues viendo (con alguna temporada vista)
            # y alguna abandonada; vistas = terminadas + abandonadas
            L = {k: {str(i) for i in listas.get(k) or [] if tipo_tm(str(i)) == t} for k in ("watched", "watching", "watchlist", "dropped")}
            cuenta = {"terminadas": len(L["watched"] - L["watching"] - L["dropped"]), "watching": len(L["watching"]),
                      "watchlist": len(L["watchlist"]), "dropped": len(L["dropped"])}
            cuenta["watched"] = cuenta["terminadas"] + cuenta["dropped"]
            notas = [int(e["rating"]) / 2 for e in d_ if int(e.get("rating") or 0)]
            por_serie = Counter(str(e.get("showId")) for e in d_)
            likes = {str(e.get("showId")) for e in d_ if si(e.get("like"))}
            nota_s = {}
            for e in d_:
                if int(e.get("rating") or 0):
                    nota_s.setdefault(str(e["showId"]), []).append(int(e["rating"]) / 2)
            media = lambda t_: sum(nota_s[t_]) / len(nota_s[t_]) if nota_s.get(t_) else 0  # noqa: E731
            it = lambda t_, v: {"k": nom.get(t_) or "?", "v": v, "_i": "z" + t_}  # noqa: E731
            return {"resumen": _r_series(cuenta["watched"], cuenta["watching"], cuenta["watchlist"], len(likes), len(d_), notas, 5),
                    "propios": _cinco("sz", notas, 5,
                                      [it(t_, f"{media(t_):.1f} ★" if media(t_) else "♥") for t_ in sorted(likes, key=lambda t_: -media(t_))],
                                      Counter((e.get("backdate") or e.get("dateAdded") or "")[:4] for e in d_), "episodios de tu diario cada año",
                                      [it(t_, f"{n} eps") for t_, n in por_serie.most_common()], "Las que más has visto",
                                      "más episodios en tu diario",
                                      {"Vistas": cuenta["terminadas"], "Viendo": cuenta["watching"], "Pendientes": cuenta["watchlist"],
                                       "Abandonadas": cuenta["dropped"]}, "series" if t == "series" else "animes") +
                    _gente("sz", [(it(t_, ""), round(media(t_) * 2, 1), *(gente_s(t_) or (None, ""))) for t_ in nota_s],
                           "series" if t == "series" else "animes")}
        w["sz"] = {"series": sz_tipo("series")}
        if any(tipo_tm(str(e.get("showId"))) == "anime" for e in dia):
            w["sz"]["anime"] = sz_tipo("anime")

    # ---------- AniList: anime y pelis de anime ----------
    al = b.get("al") or {}
    if al and not variante:
        tt = _al_titulos(list(al))
        dx_t = {al_de[str(x["id"])]: x["t"] for x in b.get("series") or [] if str(x["id"]) in al_de}
        nom = lambda i: dx_t.get(i) or (tt.get(i) or [None])[0] or (tt.get(i) or [None, None])[1] or ((ra.get(i) or {}).get("t") or ["?"])[0]  # noqa: E731
        fmt = lambda i: (tt.get(i) or [None, None, None])[2] or (ra.get(i) or {}).get("f")  # noqa: E731
        fav = {str(x) for x in b.get("alfav") or []}

        def al_tipo(ids, pelis):
            es = {i: al[i] for i in ids}
            st = Counter(v["st"] for v in es.values())
            vistos = {i: v for i, v in es.items() if v["st"] in ("COMPLETED", "REPEATING") or (v.get("p") or 0) > 0}
            notas = [v["r"] for v in vistos.values() if v.get("r")]
            favs = sorted([i for i in vistos if i in fav], key=lambda i: -(al[i].get("r") or 0))
            hechos = [i for i, v in es.items() if v["st"] in ("COMPLETED", "REPEATING")]
            if pelis:
                res = _r_pelis(len(hechos), st["PLANNING"], len(favs), notas, 10, sum(al_meta(i).get("rt") or 0 for i in hechos),
                               {al_meta(i).get("pais") for i in hechos if al_meta(i).get("pais")})
                lista = {"Vistas": len(hechos), "Pendientes": st["PLANNING"], "Favoritas": len(favs)}
            else:
                res = _r_series(st["COMPLETED"], st["CURRENT"] + st["REPEATING"], st["PLANNING"], len(favs),
                                sum(v.get("p") or 0 for v in es.values()), notas, 10)
                lista = {"Vistas": st["COMPLETED"], "Viendo": st["CURRENT"] + st["REPEATING"], "Pendientes": st["PLANNING"],
                         "En pausa": st["PAUSED"], "Abandonadas": st["DROPPED"]}
            return {"resumen": res, "propios": _cinco(
                "al", notas, 10, [{"k": nom(i), "v": f"{al[i]['r']:g}" if al[i].get("r") else "♥", "_i": "n" + i} for i in favs],
                Counter((al[i].get("f") or "")[:4] for i in hechos), "pelis que terminaste cada año" if pelis else "animes que terminaste cada año",
                [{"k": nom(i), "v": f"{al[i]['r']:g}", "_i": "n" + i} for i in sorted([i for i in vistos if al[i].get("r")], key=lambda i: -al[i]["r"])]
                if pelis else
                [{"k": nom(i), "v": f"{al[i].get('p') or 0} eps", "_i": "n" + i} for i in sorted(vistos, key=lambda i: -(al[i].get("p") or 0))],
                "Tus mejor puntuadas" if pelis else "Las que más has visto", "tus notas más altas" if pelis else "más episodios vistos",
                lista, "pelis" if pelis else "animes") +
                _gente("al", [({"k": nom(i), "_i": "n" + i}, vistos[i]["r"], (al_meta(i).get("media") or 0) / 10 or None, "AniList")
                              for i in vistos if vistos[i].get("r")], "pelis" if pelis else "animes")}
        p_ids = [i for i in al if fmt(i) == "MOVIE"]
        a_ids = [i for i in al if fmt(i) != "MOVIE"]
        w["al"] = {"anime": al_tipo(a_ids, False)}
        if p_ids:
            w["al"]["pelis"] = al_tipo(p_ids, True)
        # «Todo» como el de Dixmax: pelis y series juntas, con las mismas casillas
        todas_al = al_tipo(list(al), False)["resumen"]
        r_ = lambda x, t: next((y["v"] for y in x["resumen"] if y["t"] == t), "0")  # noqa: E731
        pa, sa_ = w["al"].get("pelis") or {"resumen": [], "propios": None}, w["al"]["anime"]
        res_t = [{"t": "Películas", "v": r_(pa, "Vistas")}, {"t": "Series", "v": r_(sa_, "Vistas")},
                 {"t": "Episodios", "v": r_(sa_, "Episodios")}] + [y for y in todas_al if y["t"] in ("Pendientes", "Favoritas", "Nota media")]
        w["al"]["todo"] = _todo_web("al", pa["propios"] or al_tipo([], True)["propios"], sa_["propios"], res_t, "series: anime en serie, ONA, OVA y especiales")

    for v in w.values():
        for x in v.values():
            x["propios"] = [y for y in x["propios"] if y and y["datos"] and any((d[1] if isinstance(d, (list, tuple)) else 1) for d in y["datos"])]
    return w


FORMATO_MANGA = {"MANGA": "Manga", "NOVEL": "Novela ligera", "ONE_SHOT": "One-shot"}
ANIME_DE_VERDAD = {"TV", "TV_SHORT", "ONA", "OVA", "MOVIE"}
PAIS_MANGA = {"KR": "Manhwa (Corea)", "CN": "Manhua (China)", "TW": "Manhua (Taiwán)"}


def _manga(m, al):
    """Vista «Manga» de AniList (solo leer tu lista: Tri-Sync nunca escribe en ella). m: anilist.manga(); al: tu anime
    ({id: {st…}}) para cruzar cada manga con su anime."""
    L, F = m.get("lista") or {}, m.get("fichas") or {}
    if not L:
        return None
    fav = set(m.get("favs") or [])
    f = lambda i: F.get(i) or {}  # noqa: E731
    # autores de verdad (guion y dibujo); fuera rotulado, retoque y adaptación de otras ediciones
    aus = lambda i: [x for x in f(i).get("autores") or [] if re.match(r"(Original )?(Story|Art)\b", x[2] or "")]  # noqa: E731
    U = lambda i: f"https://anilist.co/manga/{i}"  # noqa: E731
    it = lambda i, v: {"k": f(i).get("titulo") or "?", "v": v, "u": U(i), **({"img": f(i)["img"]} if f(i).get("img") else {})}  # noqa: E731
    st = Counter(v["st"] for v in L.values())
    leidos = {i: v for i, v in L.items() if v["st"] in ("COMPLETED", "REPEATING") or v["p"]}
    hechos = [i for i, v in L.items() if v["st"] in ("COMPLETED", "REPEATING")]
    notas = [v["r"] for v in leidos.values() if v["r"]]
    favs = sorted([i for i in L if i in fav], key=lambda i: -L[i]["r"])
    res = [{"t": "Leídos", "v": _n(st["COMPLETED"] + st["REPEATING"])}, {"t": "Leyendo", "v": _n(st["CURRENT"])},
           {"t": "Pendientes", "v": _n(st["PLANNING"])}, {"t": "Favoritos", "v": _n(len(favs))},
           {"t": "Capítulos", "v": _n(sum(v["p"] for v in L.values()))}, {"t": "Nota media", "v": _media_txt(notas, 10)}]
    propios = _cinco("al", notas, 10, [it(i, f"{L[i]['r']:g}" if L[i]["r"] else "♥") for i in favs],
                     Counter(str(L[i]["fin"]) for i in hechos if L[i].get("fin")), "mangas que terminaste cada año",
                     [it(i, f"{v['p']} caps") for i, v in sorted(leidos.items(), key=lambda x: -x[1]["p"])],
                     "Los que más has leído", "más capítulos leídos",
                     {"Leídos": st["COMPLETED"] + st["REPEATING"], "Leyendo": st["CURRENT"], "Pendientes": st["PLANNING"],
                      "En pausa": st["PAUSED"], "Abandonados": st["DROPPED"]}, "mangas")
    propios += _gente("al", [({"k": f(i).get("titulo") or "?", "u": U(i)}, v["r"], (f(i).get("media") or 0) / 10 or None, "AniList")
                             for i, v in leidos.items() if v["r"]], "mangas")
    ej = lambda pred: [f(i).get("titulo") for i in leidos if pred(i)][:5]  # noqa: E731
    gen = Counter(g for i in leidos for g in f(i).get("g") or [])
    tags = Counter(t for i in leidos for t in f(i).get("tags") or [])
    aut, nom_aut = Counter(), {}
    for i in leidos:
        for a, n, _ in {a[0]: a for a in aus(i)}.values():
            aut[a] += 1
            nom_aut[a] = n
    tipo = Counter(PAIS_MANGA.get(f(i).get("pais")) or FORMATO_MANGA.get(f(i).get("formato")) or "Otros" for i in L)
    search = lambda g: "https://anilist.co/search/manga?genres=" + urllib.parse.quote(g)  # noqa: E731
    visto = {str(k) for k, v in al.items() if v.get("st") in ("COMPLETED", "REPEATING", "CURRENT") or (v.get("p") or 0) > 0}
    def con_anime(i, de_verdad=False):
        """Ids de sus adaptaciones al anime. de_verdad: solo series, ONAs, OVAs o pelis que conoce bastante gente
        (fuera cortos, especiales y vídeos musicales casi desconocidos)."""
        xs = [a if isinstance(a, list) else [a, None, 0] for a in f(i).get("anime") or []]
        return [str(a) for a, fmt, pop in xs if not de_verdad or fmt in ANIME_DE_VERDAD and pop >= 5000]
    ambos = [i for i in leidos if any(a in visto for a in con_anime(i))]
    solo_anime = [i for i in L if L[i]["st"] == "PLANNING" and any(a in visto for a in con_anime(i))]
    sin_anime = [i for i in leidos if con_anime(i, True) and not any(a in visto for a in con_anime(i))]
    bloques = [
        _bloque("mg_gen", "Géneros", "barras", [dict(x, u=search(x["k"])) for x in _barras(gen, 12, {g: ej(lambda i, g=g: g in (f(i).get("g") or [])) for g in gen})],
                "géneros de AniList de lo que has leído o estás leyendo", "al"),
        _bloque("mg_tags", "Etiquetas", "barras", [dict(x, u=search(x["k"])) for x in _barras(tags, 12)], "etiquetas de AniList (sin spoilers)", "al"),
        _bloque("mg_aut", "Autores", "barras", [{"k": nom_aut[a], "n": n, "v": None, "e": ej(lambda i, a=a: a in [x[0] for x in aus(i)]),
                                                 "u": f"https://anilist.co/staff/{a}"} for a, n in aut.most_common(10)],
                "guion y dibujo: de quién has leído más", "al"),
        _bloque("mg_tipo", "Formato y origen", "barras", _barras(tipo, 6), "manga, manhwa, manhua, novelas ligeras… (toda tu lista)", "al"),
        _bloque("mg_ambos", "Leído y visto", "lista", [it(i, "manga y anime") for i in ambos][:12], "mangas de los que también has visto el anime", "al"),
        _bloque("mg_pend", "Ya visto en anime", "lista", [it(i, "pendiente") for i in solo_anime][:12],
                "mangas pendientes cuyo anime ya has visto: para seguir la historia", "al"),
        _bloque("mg_sin", "Tiene anime y no lo has visto", "lista", [it(i, "") for i in sin_anime][:12],
                "mangas que has leído y tienen anime que no está en tu lista", "al")]
    # ---- tu historial de lectura (la actividad de AniList: cuándo marcaste cada capítulo) ----
    lect, ult = [], {}  # (fecha, manga, capítulos)
    for _, t, est, prog, mid in sorted(m.get("hist") or [], key=lambda a: a[0]):
        mid = str(mid)
        if est in ("read chapter", "reread chapter") and prog:
            a_, _, b_ = str(prog).partition(" - ")
            try:
                a_, b_ = int(a_), int(b_ or a_)
            except ValueError:
                continue
            n = b_ - ult[mid] if mid in ult else b_ - a_ + 1
            if n <= 0:  # relectura: vuelve a empezar
                n = b_ - a_ + 1
            ult[mid] = b_
        elif est == "completed" and f(mid).get("caps") and mid in ult:
            n, ult[mid] = f(mid)["caps"] - ult[mid], f(mid)["caps"]
        else:
            continue
        if 0 < n <= 150:  # más de golpe es pasar a la lista lo que ya habías leído, no leerlo ese día
            lect.append((datetime.fromtimestamp(t), mid, n))
    # ---- más bloques, como en los otros apartados ----
    pop = sorted([i for i in leidos if f(i).get("pop")], key=lambda i: f(i)["pop"])
    fmt_pop = lambda i: f"{_n(f(i)['pop'])} en AniList"  # noqa: E731
    dec = Counter(f"{f(i)['anio'] // 10 * 10}s" for i in leidos if f(i).get("anio"))
    ESTADO = {"FINISHED": "Terminados", "RELEASING": "En publicación", "HIATUS": "En pausa", "CANCELLED": "Cancelados"}
    estado = Counter(ESTADO.get(f(i).get("estado"), "Otros") for i in leidos if f(i).get("estado"))
    gen_fav = Counter(g for i in favs for g in f(i).get("g") or [])
    nota_aut = defaultdict(list)
    for i in leidos:
        if L[i]["r"]:
            for a in {x[0] for x in aus(i)}:
                nota_aut[a].append(L[i]["r"])
    aut_nota = sorted(((a, sum(v) / len(v), len(v)) for a, v in nota_aut.items()), key=lambda x: (-x[1], -x[2]))
    bloques += [
        _bloque("mg_estado", "¿Siguen publicándose?", "barras", _barras(estado, 5), "de lo que has leído o estás leyendo", "al"),
        _bloque("mg_dec", "Por década de publicación", "columnas", sorted(dec.items()), "cuándo empezó a publicarse", "al"),
        _bloque("mg_favgen", "Qué tienen tus favoritos", "barras", _barras(gen_fav, 8), "géneros de tus mangas con ♥", "al") if len(favs) >= 3 else None,
        _bloque("mg_autnota", "Autores con mejor nota", "barras",
                [{"k": nom_aut[a], "n": round(m * 10), "v": f"{m:.1f} · {n} obra{'' if n == 1 else 's'}", "e": [], "u": f"https://anilist.co/staff/{a}"}
                 for a, m, n in aut_nota[:10]], "tu nota media a sus obras (a igual nota, primero quien tiene más)", "al"),
        _bloque("mg_nicho", "Joyas ocultas", "lista", [it(i, fmt_pop(i)) for i in pop[:8]],
                "los menos populares en AniList de los que has leído", "al"),
        _bloque("mg_masivas", "Los más populares", "lista", [it(i, fmt_pop(i)) for i in pop[::-1][:8]], "en AniList", "al")]
    # ---- curiosidades (tarjetas como en los otros apartados) ----
    cur = []

    def cu(t, v, d=""):
        cur.append({"t": t, "v": v, "d": d, "c": "al"})
    tit = lambda i: f(i).get("titulo") or "?"  # noqa: E731
    if leidos:
        i = max(leidos, key=lambda i: L[i]["p"])
        cu("Tu manga más largo", tit(i), f"{_n(L[i]['p'])} capítulos leídos")
        caps = sum(v["p"] for v in L.values())
        if caps:
            cu("Horas leyendo", f"≈ {_n(round(caps * 5 / 60))} h", f"{_n(caps)} capítulos, a unos 5 minutos cada uno")
        vols = sum(v.get("vol") or 0 for v in L.values())
        if vols:
            cu("Tomos", _n(vols), "volúmenes leídos según tu lista")
    con_anio = [i for i in leidos if f(i).get("anio")]
    if con_anio:
        v = min(con_anio, key=lambda i: f(i)["anio"])
        cu("El más antiguo", f"{tit(v)} ({f(v)['anio']})", f"empezó a publicarse hace {datetime.now().year - f(v)['anio']} años")
        n = max(con_anio, key=lambda i: f(i)["anio"])
        cu("El más reciente", f"{tit(n)} ({f(n)['anio']})", "el de publicación más nueva que lees")
    if pop:
        cu("Tu manga más de nicho", tit(pop[0]), f"solo {_n(f(pop[0])['pop'])} personas lo tienen en AniList")
        cu("El más leído por el mundo", tit(pop[-1]), f"{_n(f(pop[-1])['pop'])} personas lo tienen en AniList")
    yo = [(L[i]["r"] - f(i)["media"] / 10, i) for i in leidos if L[i]["r"] and f(i).get("media")]
    if yo:
        x, i = max(yo)
        if x > 0:
            cu("Tu defensa más firme", tit(i), f"tú {L[i]['r']:g} · AniList {f(i)['media'] / 10:.1f}")
        x, i = min(yo)
        if x < 0:
            cu("Tu crítica más dura", tit(i), f"tú {L[i]['r']:g} · AniList {f(i)['media'] / 10:.1f}")
    if aut:
        a, n = aut.most_common(1)[0]
        cu("Tu mangaka", nom_aut[a], f"{n} obras leídas")
    if [x for x in aut_nota if x[2] >= 2]:  # con una sola obra no dice tanto
        a, m, n = [x for x in aut_nota if x[2] >= 2][0]
        cu("El mangaka que mejor te cae", nom_aut[a], f"nota media {m:.1f} en {n} obras")
    PAIS = {"KR": "Corea", "CN": "China", "TW": "Taiwán"}
    paises = Counter(f(i).get("pais") for i in leidos if f(i).get("pais"))
    fuera = sum(n for p, n in paises.items() if p != "JP")
    if fuera:
        p = next(p for p, _ in paises.most_common() if p != "JP")
        cu("Fuera de Japón", f"{round(100 * fuera / sum(paises.values()))} %", f"de lo que lees; sobre todo de {PAIS.get(p, p)}")
    esperando = [i for i, v in L.items() if v["st"] == "CURRENT" and f(i).get("estado") == "RELEASING"]
    if esperando:
        cu("Esperando capítulos", _n(len(esperando)), "de los que lees siguen publicándose")
    empezados = [i for i, v in L.items() if v["st"] == "CURRENT" and v.get("f")]
    if empezados:
        i = min(empezados, key=lambda i: L[i]["f"])
        cu("El que más tiempo llevas leyendo", tit(i), f"desde el {_fecha(datetime.strptime(L[i]['f'], '%Y-%m-%d'))}")
    por_anio = Counter(str(L[i]["fin"]) for i in hechos if L[i].get("fin"))
    if por_anio:
        y, n = por_anio.most_common(1)[0]
        cu("Tu año más lector", y, f"{n} mangas terminados")
    if st["DROPPED"]:
        cu("Abandonados", _n(st["DROPPED"]), "mangas que dejaste a medias")
    # ---- te falta poco, qué leer ahora y sagas ----
    falta = sorted((f(i)["caps"] - v["p"], i) for i, v in L.items()
                   if v["st"] in ("CURRENT", "PAUSED") and f(i).get("caps") and f(i)["caps"] > v["p"])
    top_g = {g for g, _ in gen.most_common(5)}
    aut_fav = {a for a, _ in aut.most_common(8)} | {a for a, mm, _ in aut_nota[:5] if mm >= 8}
    cand = []
    for i, v in L.items():
        if v["st"] != "PLANNING":
            continue
        x = f(i)
        gs = [g for g in x.get("g") or [] if g in top_g]
        au = [n for a, n, _ in x.get("autores") or [] if a in aut_fav]
        cand.append(((x.get("media") or 60) / 10 + 0.3 * len(gs) + (1.5 if au else 0), i,
                     f"{(x.get('media') or 0) / 10:.1f} · " + (f"de {au[0]}" if au else ", ".join(gs[:2]) or "AniList")))
    cand.sort(key=lambda c: -c[0])
    # solo la historia principal: secuelas y precuelas (no spin-offs, historias cortas de eventos ni one-shots)
    rel = {i: {str(r[0]) for r in f(i).get("rel") or [] if r[1] in ("SEQUEL", "PREQUEL") and (len(r) < 4 or r[3] != "ONE_SHOT")} for i in L}
    padre = {i: i for i in L}

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i
    for i, rs in rel.items():
        for j in rs:
            if j in padre:
                padre[raiz(i)] = raiz(j)
    grupos = defaultdict(list)
    for i in L:
        grupos[raiz(i)].append(i)
    sagas = []
    for g in grupos.values():
        todos = set(g) | {j for i in g for j in rel[i]}
        n = sum(1 for i in g if i in leidos)
        if len(todos) >= 2 and n:
            nombre = tit(min(g, key=lambda i: (f(i).get("anio") or 9999, int(i))))
            sagas.append({"k": nombre, "n": n, "v": f"{n} de {len(todos)}", "e": [tit(i) for i in g if i in leidos][:5]})
    sagas.sort(key=lambda s: (-s["n"], -int(s["v"].split()[-1])))
    bloques += [
        _bloque("mg_falta", "Te falta poco", "lista", [it(i, f"quedan {n}") for n, i in falta[:10]],
                "de lo que estás leyendo y ya ha terminado: capítulos que te quedan", "al"),
        _bloque("mg_sig", "Qué leer ahora", "lista", [it(i, r) for _, i, r in cand[:10]],
                "tus pendientes: nota en AniList, y antes los de tus géneros y autores favoritos", "al"),
        _bloque("mg_sagas", "Sagas", "barras", sagas[:10], "secuelas y precuelas de lo que lees (sin spin-offs ni historias sueltas): leídas de las que hay", "al")]
    if lect:
        bloques.append(_bloque("mg_anio_h", "Capítulos por año", "columnas",
                               sorted(sum((Counter({str(d.year): n}) for d, _, n in lect), Counter()).items()),
                               "según cuándo los marcaste en AniList", "al"))
        por_dia = defaultdict(Counter)
        for d, i, n in lect:
            por_dia[d.date()][i] += n
        dmax = max(por_dia, key=lambda k: sum(por_dia[k].values()))
        cu("Tu mayor maratón leyendo", f"{_n(sum(por_dia[dmax].values()))} capítulos",
           f"{_fecha(dmax)} · sobre todo {tit(por_dia[dmax].most_common(1)[0][0])}")
        n, fin = _racha(por_dia)
        if n > 1:
            cu("Racha leyendo", f"{n} días seguidos", f"leyendo algo cada día, hasta el {_fecha(fin)}")
        mes = Counter()
        for d, _, n in lect:
            mes[(d.year, d.month)] += n
        (y, mm), n = mes.most_common(1)[0]
        cu("Tu mes más lector", f"{_n(n)} capítulos", f"en {MESES[mm - 1]} de {y}")
        hora = Counter()
        for d, _, n in lect:
            hora[d.hour] += n
        h = hora.most_common(1)[0][0]
        cu("Tu hora de leer", f"{h:02d}:00", "la hora a la que más capítulos marcas")
    todo = [b for b in propios + bloques if b and b["datos"] and any((d[1] if isinstance(d, (list, tuple)) else 1) for d in b["datos"])]
    for b in todo:  # lo destacado: sale en «Todo» (columna Manga)
        b["dest"] = b["id"] in ("al_mas", "mg_gen", "mg_aut")
    # cada año: los que terminaste y, con el historial, lo que leíste (para el resumen del año)
    anios = {}
    for i in sorted(hechos, key=lambda i: -L[i]["r"]):
        if L[i].get("fin"):
            a = anios.setdefault(str(L[i]["fin"]), {"terminados": 0, "caps": 0, "top": []})
            a["terminados"] += 1
            a["caps"] += L[i]["p"]
            if len(a["top"]) < 5:
                a["top"].append({"k": f(i).get("titulo") or "?", "v": f"{L[i]['r']:g}" if L[i]["r"] else ""})
    for y in sorted({str(d.year) for d, _, _ in lect}):
        ly = [x for x in lect if str(x[0].year) == y]
        a = anios.setdefault(y, {"terminados": 0, "caps": 0, "top": []})
        cap = Counter()
        for _, i, n in ly:
            cap[i] += n
        meses = [0] * 12
        for d, _, n in ly:
            meses[d.month - 1] += n
        ca = Counter()
        for i, n in cap.items():
            for au in {x[0] for x in aus(i)}:
                ca[au] += n
        nicho = min((i for i in cap if f(i).get("pop")), key=lambda i: f(i)["pop"], default=None)
        a.update(caps_h=sum(cap.values()), horas=round(sum(cap.values()) * 5 / 60), dias=len({d.date() for d, _, _ in ly}),
                 racha=_racha({d.date() for d, _, _ in ly})[0], meses=meses,
                 lectura=[dict(it(i, ""), n=n) for i, n in cap.most_common(5)],
                 autor={"k": nom_aut.get(ca.most_common(1)[0][0]) or "?", "n": ca.most_common(1)[0][1]} if ca else None,
                 nicho=dict(it(nicho, ""), pop=f(nicho)["pop"]) if nicho else None)
    return {"resumen": res, "propios": [b for b in todo if not b["id"].startswith("mg_")],
            "bloques": [b for b in todo if b["id"].startswith("mg_")], "manga": True, "anios": anios, "curiosidades": cur}


def _saga(col):
    """Nombre de una colección de TMDB sin «Collection» ni «Saga»: «The Lord of the Rings»."""
    import re
    return re.sub(r"\s+(Collection|Saga|Trilogy|Series|Franchise)$", "", col).strip()


def _norm(s):
    import unicodedata
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip()


def _paises_es():
    import json
    from .config import ROOT
    m = json.loads((ROOT / "web" / "mundo.json").read_text(encoding="utf-8"))
    d = {_norm(p["n"]): p["c"] for p in m["paises"]}
    # nombres que Dixmax escribe distinto
    d.update({_norm(k): v for k, v in {"Estados Unidos": "US", "Reino Unido": "GB", "Corea del Sur": "KR", "Rusia": "RU",
                                        "Irán": "IR", "Unión Soviética": "RU", "URSS": "RU", "Alemania del Oeste (RFA)": "DE",
                                        "Alemania del Este (RDA)": "DE", "Checoslovaquia": "CZ", "Yugoslavia": "RS",
                                        "Hong Kong": "HK", "Taiwán": "TW", "República Checa": "CZ", "Chequia": "CZ",
                                        "Unión Soviética (URSS)": "RU", "Paquistán": "PK", "Emiratos Árabes": "AE"}.items()})
    return d


def _top(counter, n=15, ejemplos=None):
    return [{"k": k, "n": v, "e": (ejemplos or {}).get(k, [])[:5]} for k, v in counter.most_common(n)]


# ---------------- cálculo ----------------
# Tipos: "pelis" (todas las películas, también las de anime), "series" (sin anime) y "anime" (series de anime).
# Cada tipo tiene su resumen y sus bloques; «todo» junta lo general (resumen, mapa, tu año, cuándo ves, curiosidades).

def _bloque(id_, titulo, forma, datos, nota="", c="dx", ancho=1, dest=False):
    """forma: barras (k, n, v, e) · columnas ([etiqueta, n]) · lista (k, v, d)"""
    return {"id": id_, "titulo": titulo, "forma": forma, "datos": datos, "nota": nota, "c": c, "ancho": ancho, "dest": dest}


def _generos(contadores, total, n=10):
    """Géneros de cada web ({"dx": Counter, "lb": …}) como datos de barras. Fuera los que tienen todas (≥95 %, con 5 o
    más): en el anime, «Anime» y «Animación» de Dixmax no dicen nada."""
    out = {}
    for w, c in contadores.items():
        c = Counter({k: v for k, v in c.items() if not (total >= 5 and v >= 0.95 * total)})
        if c:
            out[w] = _barras(c, n)
    return out


def _por_web(bloque, datos_web, general):
    """El bloque con los datos generales (de la web «general», la primera que los tenga) y, en "pw", los de cada web
    para su vista por web (cada web con sus géneros)."""
    w = next((x for x in general if datos_web.get(x)), None)
    bloque["datos"] = datos_web[w] if w else []
    bloque["src"] = w
    bloque["pw"] = {x: {"datos": d} for x, d in datos_web.items() if d}
    return bloque


def _temas(b):
    """Cada web con su nombre para sus etiquetas; los nanogéneros llegan como «nombre\tid» (el id va en "sz")."""
    for w, (t, nota) in {"sz": ("Nanogéneros", "nanogéneros de Serializd"), "al": ("Etiquetas", "etiquetas de AniList")}.items():
        if w in b["pw"]:
            b["pw"][w].update(titulo=t, nota=nota)
    for d in (b["pw"].get("sz") or {}).get("datos") or []:
        d["k"], d["sz"] = d["k"].split("\t")
        d["k"] = d["k"].strip()
    if b.get("src") == "al":
        b["titulo"], b["nota"] = "Etiquetas", "etiquetas de AniList"
    return b


def _barras(counter, n=12, ejemplos=None, fmt=None):
    return [{"k": k, "n": v, "v": fmt(v) if fmt else None, "e": (ejemplos or {}).get(k, [])[:5]} for k, v in counter.most_common(n)]


def _dinero(x):
    if x >= 1e9:
        return f"{x / 1e9:.2f} mil M$".replace(".", ",")
    if x >= 1e7:
        return f"{round(x / 1e6)} M$"
    if x >= 1e6:
        return f"{x / 1e6:.1f} M$".replace(".", ",")
    return f"{round(x / 1e3)} mil $"


def _votos(n):
    return f"{_n(n)} voto{'' if n == 1 else 's'}"


def _media(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


IDIOMA_PAIS = {"US": "en", "GB": "en", "CA": "en", "AU": "en", "IE": "en", "NZ": "en", "ES": "es", "MX": "es", "AR": "es",
               "CO": "es", "FR": "fr", "DE": "de", "IT": "it", "JP": "ja", "KR": "ko", "BR": "pt", "PT": "pt"}
UNIVERSOS = {"MCU", "DC Comics", "Marvel Comics"}  # universos compartidos: van como saga propia (MCU, DCEU), no unidos a otras
# sagas que Wikidata no une (precuelas de otra época con otro nombre); se añaden más en rules.json > estadisticas > sagas
SAGAS_EXTRA = [["Game of Thrones", "Juego de tronos", "House of the Dragon", "La casa del dragón",
                "A Knight of the Seven Kingdoms", "El caballero de los Siete Reinos"]]


def plural_(n, uno, varios):
    return f"{n} {uno if n == 1 else varios}"


def calcular(progress=print, _cat=None):
    """_cat: solo esa categoría («real»: imagen real, «animacion»: animación que no es anime, «anime»), o «todas» para
    contar el anime dentro de las series: las variantes de Películas y Series (por tipo y por web)."""
    from . import metadatos
    b = cache_json(BASE, None)
    if not b:
        return None
    pelis, series, lbf = b["pelis"], b["series"], b["lb"]
    sin = b.get("sin_dixmax")
    FP, FS = ("Letterboxd", "tus apps") if sin else ("Dixmax", "Dixmax")  # de dónde salen notas y favoritas
    vistas = [m for m in pelis if m["st"] == "watched"]
    # fichas de Dixmax de todo (país principal, géneros, reparto…): la primera vez tarda, luego va de caché
    from .config import dixmax_api
    md = metadatos.fichas_dixmax([m["id"] for m in pelis] + [s["id"] for s in series], progress) if dixmax_api() else {}
    D = lambda s: md.get(str(s["id"])) or {}  # noqa: E731
    anime_ids = set(b["anime"])
    ASIA = {"Japón", "China", "Corea del Sur", "Taiwán", "Hong Kong"}

    def es_anime(s):
        """Anime = lo que cruza con AniList, lo que Dixmax etiqueta como Anime, o animación de Japón/China/Corea/Taiwán."""
        g = D(s).get("g") or []
        return str(s["id"]) in anime_ids or "Anime" in g or ("Animación" in g and D(s).get("pais") in ASIA)
    con_eps = [s for s in series if s["eps"]]
    ser = [s for s in con_eps if not es_anime(s)]
    ani = [s for s in con_eps if es_anime(s)]
    al_de = lambda s: b["anime"].get(str(s["id"]))  # noqa: E731

    lb_tm = cache_json("lb_tmdb.json", {})
    lb_tmdbs = [f.get("tm") or lb_tm.get(f.get("u")) for f in b.get("lb") or [] if f.get("tm") or isinstance(lb_tm.get(f.get("u")), int)]
    try:  # todas (también pendientes y las de Letterboxd): para saber si es imagen real, animación o anime
        mp = metadatos.pelis([m["tmdb"] for m in pelis] + lb_tmdbs, progress)
    except Exception:  # sin red: con las fichas que ya hay
        mp = metadatos.pelis([m["tmdb"] for m in vistas], progress)
    pp = metadatos.paises_pelis([m["tmdb"] for m in pelis], progress)
    plb = metadatos.paises_letterboxd([m["tmdb"] for m in pelis], progress)
    pd = metadatos.dinero([m["tmdb"] for m in vistas], progress)
    ms = metadatos.series([s["tmdb"] for s in series], progress)  # también el anime: sus géneros en Serializd
    nano = metadatos.nanogeneros([s["tmdb"] for s in series if s.get("tmdb") and s["eps"]], progress) if env("SERIALIZD_TOKEN") else {}
    # fichas de todo lo de tu AniList (para filtrar por géneros también lo que no está en Dixmax)
    ma = metadatos.anime([al_de(s) for s in ani if al_de(s)] + [int(k) for k in b.get("al") or {}], progress)
    mt = metadatos.tvmaze([s["tmdb"] for s in ser], progress)
    progress("Estadísticas: calculando…")
    P = lambda m: mp.get(str(m["tmdb"])) if isinstance(mp.get(str(m["tmdb"])), dict) else {}  # noqa: E731
    S = lambda s: ms.get(str(s["tmdb"])) if isinstance(ms.get(str(s["tmdb"])), dict) else {}  # noqa: E731
    A = lambda s: (ma.get(str(al_de(s))) or {}) if al_de(s) else {}  # noqa: E731

    def duracion(m):  # sin duración conocida cuenta como largo
        rt = P(m).get("rt")
        return "cortos" if rt and rt <= metadatos.CORTO else "medios" if rt and rt <= metadatos.MEDIO else "largos"

    # ---------- categorías: imagen real, animación (que no es anime) y anime ----------
    def cat_tmdb(t):
        p = mp.get(str(t)) if isinstance(mp.get(str(t)), dict) else {}
        if "Animation" not in (p.get("g") or []):
            return "real"
        return "anime" if p.get("lang") == "ja" else "animacion"
    es_anime0 = es_anime

    def cat_serie(s_):
        if s_ is None:
            return "real"
        if es_anime0(s_):
            return "anime"
        g = set(D(s_).get("g") or []) | {GENEROS.get(x, x) for x in S(s_).get("g") or []}
        return "animacion" if "Animación" in g else "real"
    ok_p = lambda t: _cat in (None, "todas") or cat_tmdb(t) == _cat  # noqa: E731
    ok_s = lambda s_: _cat in (None, "todas") or cat_serie(s_) == _cat  # noqa: E731
    if _cat:
        pelis = [m for m in pelis if ok_p(m.get("tmdb"))]
        vistas = [m for m in vistas if ok_p(m.get("tmdb"))]
        series = [s_ for s_ in series if ok_s(s_)]
        if _cat == "todas":  # el anime cuenta como serie
            es_anime = lambda s_: False  # noqa: E731
        con_eps = [s_ for s_ in series if s_["eps"]]
        ser = [s_ for s_ in con_eps if not es_anime(s_)]
        ani = [s_ for s_ in con_eps if es_anime(s_)]
    TV = lambda s: mt.get(str(s["tmdb"])) or {}  # noqa: E731
    neps = lambda s: len(s["eps"])  # noqa: E731
    tit = lambda m: f"{m['t']} ({m['y']})" if m.get("y") else m["t"]  # noqa: E731

    # ---------- horas ----------
    min_p = sum(P(m).get("rt") or 0 for m in vistas)
    min_s = sum((S(s).get("rt") or D(s).get("dur") or RT_SERIE) * neps(s) for s in ser)
    min_a = sum((A(s).get("rt") or D(s).get("dur") or RT_ANIME) * neps(s) for s in ani)
    eps_s, eps_a = sum(map(neps, ser)), sum(map(neps, ani))

    # ---------- mapa: países de producción (una coproducción cuenta en cada país, como en Letterboxd) ----------
    # pelis: todos los países de su ficha de Letterboxd (los de TMDB: El niño que domó el viento → Malawi, Reino Unido y
    #   EE. UU.); si Letterboxd no la tiene, el de Dixmax (criterio FilmAffinity) o Wikidata cuando da uno solo.
    # anime: AniList (countryOfOrigin; Dixmax pone Japón a donghuas como To Be Hero X).
    # series: países de origen de TMDB (Dixmax a veces pone el de rodaje: See, El simpatizante → Canadá).
    # Países que ya no existen → el actual (core/paises.py: URSS → Rusia…).
    from .paises import iso_letterboxd
    nombres = _paises_es()

    def paises(x, peli):
        dx = nombres.get(_norm(D(x).get("pais") or ""))
        if peli:
            lb = plb.get(str(x["tmdb"]))
            isos = list(dict.fromkeys(i for i in (iso_letterboxd(s) for s in (lb or {}).get("p", []) if isinstance(lb, dict)) if i))                 if isinstance(lb, dict) else []
            if isos:
                return isos
            if dx:
                return [dx]
            w = pp.get(str(x["tmdb"])) or []
            return [w[0]] if len(set(w)) == 1 else []
        if es_anime(x):
            a = A(x).get("pais") or dx
            return [a] if a else []
        w = list(dict.fromkeys(S(x).get("pais") or []))
        return w or ([dx] if dx else [])
    ESTADOS = ("vistas", "terminadas", "siguiendo", "pendientes", "favoritas", "todas")
    mapa = {k: {e: defaultdict(lambda: {"n": 0, "top": Counter()}) for e in ESTADOS} for k in ("todo", "pelis", "series", "anime")}

    def poner(tipo, estados, iso, titulo, peso):
        for k in (tipo, "todo"):
            for e in estados:
                mapa[k][e][iso]["n"] += 1
                mapa[k][e][iso]["top"][titulo] += peso
    for m in pelis:
        for iso in paises(m, True):
            est = {"watched": ["vistas", "terminadas"], "watchlist": ["pendientes"]}.get(m["st"], []) + ["todas"] + (["favoritas"] if m.get("fav") else [])
            poner("pelis", est, iso, m["t"], (m["r"] or 5) + (5 if m.get("fav") else 0))
    for s in series:
        for iso in paises(s, False):
            est = (["vistas"] if s["eps"] else []) + {"finished": ["terminadas"], "watching": ["siguiendo"], "watchlist": ["pendientes"]}.get(s["st"], []) \
                + ["todas"] + (["favoritas"] if s.get("fav") else [])
            poner("anime" if es_anime(s) else "series", est, iso, s["t"], neps(s) + 1)
    mapa_out = {k: {e: {p: {"n": v["n"], "top": [t for t, _ in v["top"].most_common(5)]} for p, v in d.items()} for e, d in ee.items()}
                for k, ee in mapa.items()}

    # ---------- resumen general (una línea, sin subtítulos) ----------
    resumen = [
        {"t": "Películas", "v": _n(len(vistas)), "c": "lb"},
        {"t": "Series", "v": _n(len(ser)), "c": "sz"},
        {"t": "Animes", "v": _n(len(ani)), "c": "al"},
        {"t": "Episodios", "v": _n(eps_s + eps_a), "c": "sz"},
        {"t": "Horas", "v": _n(round((min_p + min_s + min_a) / 60)), "c": "dx"},
        {"t": "Países", "v": str(len(mapa_out["todo"]["vistas"])), "c": "dx"},
    ]

    # ================= PELÍCULAS =================
    ej = defaultdict(list)
    dirs, cast, est, sagas, notas_dir = Counter(), Counter(), Counter(), defaultdict(list), defaultdict(list)
    saga_id, dir_id, dir_largas = {}, {}, defaultdict(set)  # nombre → id de TMDB; director → tmdb de sus largos vistos
    for m in vistas:
        d = P(m)
        for x, i in zip(d.get("dir", []), d.get("dir_id") or [None] * 3):
            dirs[x] += 1
            ej["d" + x].append(m["t"])
            if duracion(m) == "largos":  # la nota media y el % de su filmografía, sin sus cortos
                dir_largas[x].add(m["tmdb"])
                if i:
                    dir_id[x] = i
                if m.get("r"):
                    notas_dir[x].append(m["r"])
        for x in d.get("cast", [])[:5]:
            cast[x] += 1
            ej["a" + x].append(m["t"])
        if d.get("st"):
            est[d["st"]] += 1
            ej["e" + d["st"]].append(m["t"])
        if d.get("col"):
            sagas[_saga(d["col"])].append(m["t"])
            if d.get("col_id"):
                saga_id[_saga(d["col"])] = d["col_id"]
    sub = lambda p: {k[1:]: v for k, v in ej.items() if k[0] == p}  # noqa: E731

    # ---------- sagas: pelis (colecciones de TMDB) + series (Wikidata) + anime (AniList), spin-offs incluidos ----------
    # Misma saga = misma historia o derivada: secuelas, precuelas, spin-offs, historias paralelas. No las que solo
    # comparten universo (Bleach y Burn the Witch: AniList las marca «OTHER»; Daredevil y Jessica Jones).
    temas = lambda x: D(x).get("temas") or []  # noqa: E731
    sg = metadatos.sagas(saga_id.values(), progress)
    con_al = [s for s in con_eps if es_anime(s) and al_de(s)]
    ra = metadatos.relaciones_anime([al_de(s) for s in con_al], progress)
    rs = metadatos.relaciones_series([s["tmdb"] for s in con_eps if not es_anime(s)], progress)
    hoy = datetime.now(TZ).date().isoformat()
    padre = {}

    def raiz(x):
        padre.setdefault(x, x)
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    def unir(a, b_):
        padre[raiz(a)] = raiz(b_)
    for k, v in ra.items():
        for r in v["r"]:
            if r in ra:
                unir("a" + k, "a" + r)
    # primera palabra del nombre, sin signos («Dexter: New Blood» → dexter; «The Walking Dead» → walking)
    palabra = lambda t: (re.sub(r"[^\w\s]", " ", _norm(t or "")).replace("the ", "", 1).split() or [""])[0]  # noqa: E731
    # qué es cada serie relacionada: fuera tertulias (Talking Dead), concursos, webisodios, documentales, reboots,
    # versiones en otro idioma (La casa de papel: Corea, Metástasis) y spin-offs animados de una serie de imagen real
    # (The Boys Presents: Diabolical). Series del MCU: sus spin-offs van al «pack» del MCU (Franquicias), no a la saga.
    info = metadatos.info_series({t for v in rs.values() for _, t, _, _ in v["r"]} | set(rs), progress)
    universo = {str(x["tmdb"]) for x in con_eps if not es_anime(x) and set(temas(x)) & UNIVERSOS}

    primera_de = {}  # nombre → (año, tmdb) de la más antigua con ese nombre
    for t, v in rs.items():
        for t_, l_, a_ in [(t, v["l"], v.get("a"))] + [(x[1], x[2], x[3]) for x in v["r"]]:
            if l_:
                k_ = (a_ or "9999", t_)
                primera_de[_norm(l_)] = min(primera_de.get(_norm(l_), k_), k_)
    reboots = {t_ for t, v in rs.items() for t_, l_ in [(t, v["l"])] + [(x[1], x[2]) for x in v["r"]]
               if l_ and primera_de[_norm(l_)][1] != t_}

    def misma_historia(t, t2, l, l2):
        a, b_ = info.get(t) or {}, info.get(t2) or {}
        tb = " ".join(b_.get("tipos", [])).lower()
        if any(x in tb for x in ("web series", "television program", "reboot")) or not tb and b_:
            return False
        if any(x in " ".join(b_.get("gen", [])).lower() for x in ("talk show", "documentary", "reality", "game show", "aftershow")):
            return False
        # versión de otro país o idioma (Metástasis, La casa de papel: Corea). Sin idioma en Wikidata: el de su país
        idi = lambda x: set(x.get("idi") or [IDIOMA_PAIS[c] for c in x.get("pais", []) if c in IDIOMA_PAIS])  # noqa: E731
        if idi(a) and idi(b_) and not idi(a) & idi(b_) or a.get("pais") and b_.get("pais") and not set(a["pais"]) & set(b_["pais"]):
            return False
        animada = lambda x: "anim" in " ".join(x.get("tipos", [])).lower()  # noqa: E731
        if a and b_ and animada(a) != animada(b_):
            return False
        return t2 not in reboots  # mismo nombre que otra anterior = otra versión (Ben 10 de 2016, Avatar de 2024)
    for t, v in rs.items():
        for rel, t2, l2, _ in v["r"]:
            if not misma_historia(t, t2, v["l"], l2) or (t in universo or t2 in universo) and rel != "P155" and rel != "P156":
                continue
            # «basada en»: spin-offs (Better Call Saul). «Le sigue» y «misma franquicia»: solo si se llaman igual (Dexter →
            # Dexter: New Blood; The Walking Dead → Dead City). Daredevil → Jessica Jones o WandaVision → Ms. Marvel no:
            # solo comparten universo
            if rel == "P144" or palabra(v["l"]) and palabra(v["l"]) == palabra(l2):
                unir("w" + t, "w" + t2)
    nombres = defaultdict(set)  # nombre normalizado → nodos (para unir a mano y por nombre de saga)
    for s_ in con_eps:
        k = "s" + str(s_["id"])
        raiz(k)
        nombres[_norm(s_["t"])].add(k)
        if es_anime(s_) and al_de(s_):
            unir(k, "a" + str(al_de(s_)))
            for t in (ra.get(str(al_de(s_))) or {}).get("t", []):
                nombres[_norm(t)].add(k)
        elif not es_anime(s_):
            unir(k, "w" + str(s_["tmdb"]))
            if (rs.get(str(s_["tmdb"])) or {}).get("l"):
                nombres[_norm(rs[str(s_["tmdb"])]["l"])].add(k)
    # pelis: su colección; las de anime sin colección, por su título en AniList (Letterboxd: /film/one-piece-film-red/)
    from .enlaces_stats import slug as _slug
    pelis_al, al_peli = {}, {}
    # «One Piece 3D: Mugiwara Chase» = «One Piece Mugiwara Chase»: sin las palabras de relleno
    suelto = lambda sl: "-".join(w for w in sl.split("-") if w not in ("3d", "film", "the", "movie", "special"))  # noqa: E731
    for k, v in ra.items():
        if v["f"] in ("MOVIE", "SPECIAL", "OVA", "ONA"):
            for t in v["t"]:
                pelis_al.setdefault(_slug(t), k)
                pelis_al.setdefault(suelto(_slug(t)), k)
    for m in vistas:
        k = "p" + str(m["tmdb"])
        raiz(k)
        col = P(m).get("col")
        if col:
            unir(k, "c" + _saga(col))
            nombres[_norm(_saga(col))].add(k)
        lb = plb.get(str(m["tmdb"]))
        u = (lb.get("u") if isinstance(lb, dict) else None) or ""
        sl = u.rstrip("/").rsplit("/", 1)[-1]
        sl2 = re.sub(r"-\d{4}$", "", sl)
        al = pelis_al.get(sl) or pelis_al.get(sl2) or pelis_al.get(suelto(sl2))
        if not al and sl == "":  # sin ficha de Letterboxd: por su título (One Piece Fan Letter)
            al = pelis_al.get(_slug(m["t"])) or pelis_al.get(suelto(_slug(m["t"])))
        if al:
            unir(k, "a" + al)
            al_peli[al] = m["tmdb"]
    # series con la etiqueta de Dixmax de una saga de pelis («Star Wars»). Por el nombre no: las pelis de Avatar no
    # tienen nada que ver con «Avatar: La leyenda de Aang»
    for s_ in con_eps:
        for t in temas(s_):
            for k in nombres.get(_norm(t), ()):
                if k[0] == "p":
                    unir("s" + str(s_["id"]), k)
    # a mano: rules.json > estadisticas > sagas = [["Juego de tronos", "La casa del dragón"], …]
    for grupo in SAGAS_EXTRA + list((rules().get("estadisticas") or {}).get("sagas") or []):
        nodos = [k for t in grupo for k in nombres.get(_norm(t), ())]
        for a_, b_ in zip(nodos, nodos[1:]):
            unir(a_, b_)

    grupos = defaultdict(list)
    for k in list(padre):
        grupos[raiz(k)].append(k)
    peli_de = {str(m["tmdb"]): m for m in vistas}
    peli_dx = {m["tmdb"]: m for m in pelis if m.get("tmdb")}  # también las pendientes (para su enlace)

    def url_peli(m, tmdb):
        """Dixmax si la tienes ahí; si no, su ficha de Letterboxd."""
        if m and not sin:
            return f"https://playmax.mx/x-f{m['id']}"
        lb = plb.get(str(tmdb))
        return (lb.get("u") if isinstance(lb, dict) else None) or f"https://letterboxd.com/tmdb/{tmdb}/"
    serie_de = {str(s_["id"]): s_ for s_ in con_eps}
    sagas_todas = []
    # cuánto llevas de una serie: terminada = entera; si no, episodios vistos de los que tiene (Andor con la 2.ª
    # temporada a medias no está completa)
    hecho = lambda x: 1 if x.get("st") == "finished" else min(1, neps(x) / S(x)["eps"]) if S(x).get("eps") else 1  # noqa: E731

    def progreso(x):
        """Lo que te falta de una serie a medias, para la ventana de la saga: «15 de 24 eps» (y si la dejaste)."""
        if hecho(x) >= 1:
            return {}
        return {"pr": f"{neps(x)} de {S(x)['eps']} eps" + (" · abandonada" if x.get("st") == "dropped" else ""),
                "pf": round(hecho(x), 3)}
    for nodos in grupos.values():
        pv = [peli_de[k[1:]] for k in nodos if k[0] == "p"]
        sv = [serie_de[k[1:]] for k in nodos if k[0] == "s"]
        # OVAs, especiales y pelis de anime vistos en AniList que no están en Dixmax ni como peli (las OVAs de AoT)
        tmdb_pv = {m["tmdb"] for m in pv}
        als_sv = {str(al_de(x)) for x in sv if es_anime(x) and al_de(x)}
        extras = [k[1:] for k in nodos if k[0] == "a" and k[1:] in ra and k[1:] not in als_sv
                  and ra[k[1:]]["f"] in ("OVA", "SPECIAL", "ONA", "MOVIE") and al_peli.get(k[1:]) not in tmdb_pv
                  and ((b.get("al") or {}).get(k[1:]) or {}).get("st") in ("COMPLETED", "REPEATING")]
        if len(pv) + len(sv) + len(extras) < 2 or not (pv or sv):
            continue
        cols = sorted({k[1:] for k in nodos if k[0] == "c"})
        nodos_al = [ra[k[1:]] for k in nodos if k[0] == "a" and k[1:] in ra]
        partes = {}  # pelis / series / anime → texto de esa parte
        fr = {}  # pelis / series / anime → parte vista (0–1); sin total conocido (en emisión), al día = 1
        if pv:
            en_col = {t for c in cols for t in (sg.get(str(saga_id.get(c))) or {}).get("p") or []}
            # las de la colección de TMDB y, si la saga es de anime, también sus pelis en AniList (Dragon Ball: las de la
            # colección de Dragon Ball Super son 2, pero la saga tiene más de 20)
            tot = max(len(en_col | {m["tmdb"] for m in pv}) if cols else 0,
                      sum(1 for x in nodos_al if x["f"] == "MOVIE" and x["s"] == "FINISHED"))
            partes["pelis"] = f"{len(pv)} de {max(tot, len(pv))} pelis" if tot else f"{len(pv)} pelis"
            fr["pelis"] = len(pv) / max(tot, len(pv)) if tot else 1
        sn = [x for x in sv if not es_anime(x)]
        if sn:
            wn = {k[1:] for k in nodos if k[0] == "w"}
            estrenadas = {t for t in wn if (rs.get(t) or {}).get("a") and rs[t]["a"] <= hoy}
            for t in wn:  # las de la saga que no tienes: con su fecha en la relación
                for _, t2, _, a2 in (rs.get(t) or {}).get("r", []):
                    if t2 in wn and a2 and a2 <= hoy:
                        estrenadas.add(t2)
            tot = len(estrenadas | {str(x["tmdb"]) for x in sn})
            partes["series"] = f"{len(sn)} de {tot} series" if tot > len(sn) or tot > 1 else f"{len(sn)} serie"
            # por episodios: cada serie cuenta lo que llevas de ella (Andor con la 2.ª temporada a medias no está
            # completa); las terminadas, enteras; las de la saga que no has empezado, 0
            fr["series"] = sum(map(hecho, sn)) / max(tot, len(sn))
            medias = sum(1 for x in sn if hecho(x) < 1)
            if medias:
                partes["series"] += f" ({medias} a medias)"
        sa = [x for x in sv if es_anime(x)]
        if sa:
            # episodios de sus series (sin los cortos chibi); si alguna sigue en emisión sin total, no hay total
            tv = [(k[1:], ra[k[1:]]) for k in nodos if k[0] == "a" and k[1:] in ra
                  and ra[k[1:]]["f"] in ("TV", "ONA") and ra[k[1:]]["s"] in ("FINISHED", "RELEASING")]
            eps_v = sum(neps(x) for x in sa)
            # las que siguen en emisión sin total cuentan lo que llevas (al día); las que no has visto, todos sus episodios
            mios = {str(al_de(x)): neps(x) for x in sa if al_de(x)}
            eps_tot = sum(x.get("e") or mios.get(i, 0) for i, x in tv) or None
            partes["anime"] = plural_(len(sa), "anime", "animes") + (f" · {eps_v} de {max(eps_tot, eps_v)} eps" if eps_tot
                                                                     else f" · {eps_v} eps")
            fr["anime"] = eps_v / max(eps_tot, eps_v) if eps_tot else 1
        if extras:
            partes["anime"] = (partes.get("anime", "") + " · " if partes.get("anime") else "") +                 plural_(len(extras), "extra", "extras")  # OVAs y especiales
        ordenados = sorted(pv, key=lambda m: str(m.get("y") or "")) + sorted(sv, key=lambda x: str(x.get("y") or ""))
        # nombre: el de la saga de pelis si empezó con una peli (Star Wars); si empezó con una serie, el de la serie
        # (Dragon Ball, no «Dragon Ball Super»)
        prim = min(pv + sv, key=lambda x: (str(x.get("y") or "9999"), x in sv))
        nombre = cols[0] if cols and prim in pv else prim["t"]
        # sin la traducción entre paréntesis de Dixmax («Dragon Ball (Bola de Dragón)» → «Dragon Ball»)
        nombre = re.sub(r"\s*\([^)]*\)$", "", nombre) or nombre
        primera = lambda xs: min(xs, key=lambda x: str(x.get("y") or "9999")) if xs else None  # noqa: E731
        lbc = next((plb[str(m["tmdb"])]["c"] for m in pv if isinstance(plb.get(str(m["tmdb"])), dict) and plb[str(m["tmdb"])].get("c")), None)
        # la saga entera para su ventana: cada parte con año, si la has visto y su enlace (Dixmax si la tienes ahí)
        lp, vistas_t = [], {m["tmdb"] for m in pv}
        for c_ in cols:
            fichas = (sg.get(str(saga_id.get(c_))) or {}).get("n") or {}
            for t_, (tt, yy, img) in fichas.items():
                mio = peli_de.get(t_) or peli_dx.get(int(t_))
                lp.append({"t": mio["t"] if mio else tt, "y": yy, "v": int(t_) in vistas_t, "img": img, "_u": "p" + t_,
                           "u": url_peli(mio, t_)})
        for m in pv:  # las vistas que no están en la colección (pelis de anime sin colección)
            if not any(x["v"] and x["t"] == m["t"] for x in lp) and str(m["tmdb"]) not in {
                    t_ for c_ in cols for t_ in ((sg.get(str(saga_id.get(c_))) or {}).get("n") or {})}:
                al_ = next((a for a, t in al_peli.items() if t == m["tmdb"]), None)
                lp.append({"t": m["t"], "y": m.get("y"), "v": True, "_i": ["p" + str(m["tmdb"])] + (["n" + al_] if al_ else []),
                           "u": url_peli(m, m["tmdb"])})
        ls = []
        wn_ = {k[1:] for k in nodos if k[0] == "w"}
        mias = {str(x["tmdb"]): x for x in sn}
        nombres_w = {}
        for t_ in wn_:
            v_ = rs.get(t_) or {}
            if v_.get("l"):
                nombres_w.setdefault(t_, (v_["l"], v_.get("a")))
            for _, t2, l2, a2 in v_.get("r", []):
                if t2 in wn_ and l2:
                    nombres_w.setdefault(t2, (l2, a2))
        for t_ in wn_ | set(mias):
            x = mias.get(t_)
            l_, a_ = nombres_w.get(t_, (None, None))
            if not x and not (a_ and a_ <= hoy):
                continue  # aún no estrenada
            ls.append({"t": x["t"] if x else l_, "y": (x or {}).get("y") or (a_ or "")[:4] or None, "v": bool(x), "_u": "z" + t_,
                       "_i": "s" + str(x["id"]) if x else "v" + l_ if l_ else None,
                       "u": f"https://playmax.mx/x-f{x['id']}" if x else f"https://www.serializd.com/show/{t_}",
                       **(progreso(x) if x else {})})
        la = []
        ids_vistos = {str(al_de(x)) for x in sa if al_de(x)}
        eps_mios = {str(al_de(x)): x for x in sa if al_de(x)}
        for k_ in nodos:
            if k_[0] != "a" or k_[1:] not in ra:
                continue
            n_ = ra[k_[1:]]
            if n_["f"] not in ("TV", "MOVIE", "ONA", "OVA", "SPECIAL") or n_["s"] == "NOT_YET_RELEASED":
                continue
            dup = al_peli.get(k_[1:]) in tmdb_pv  # ya está en la lista de pelis (solo sale sola, en AniList)
            mia = (b.get("al") or {}).get(k_[1:]) or {}
            visto = k_[1:] in ids_vistos or mia.get("st") in ("COMPLETED", "REPEATING") or \
                mia.get("st") in ("CURRENT", "PAUSED") and (mia.get("p") or 0) > 0
            fmt = {"TV": "serie", "MOVIE": "peli", "ONA": "web", "OVA": "OVA", "SPECIAL": "especial"}[n_["f"]]
            y_ = {"t": (n_["t"] or ["?"])[0], "y": n_.get("a"), "v": bool(visto or dup), "f": fmt, "_i": "n" + k_[1:],
                  "u": f"https://anilist.co/anime/{k_[1:]}"}
            if dup:
                y_["dup"] = 1
            # a medias: episodios que llevas (Dixmax o AniList) de los que tiene
            x_ = eps_mios.get(k_[1:])
            llevo = neps(x_) if x_ else mia.get("p") or 0
            if visto and n_.get("e") and n_["f"] in ("TV", "ONA") and llevo < n_["e"] and                     not (x_ and x_.get("st") == "finished") and mia.get("st") not in ("COMPLETED", "REPEATING"):
                y_.update(pr=f"{llevo} de {n_['e']} eps", pf=round(llevo / n_["e"], 3))
            la.append(y_)
        orden = lambda xs: sorted(xs, key=lambda x: (str(x.get("y") or "9999"), x["t"] or ""))  # noqa: E731
        sagas_todas.append({
            "lista": {"pelis": orden(lp), "series": orden(ls), "anime": orden(la)}, "ex": extras,
            "k": nombre, "partes": partes, "fr": fr, "pv": pv, "sn": sn, "sa": sa, "sv": sv, "ordenados": ordenados,
            "tp": [m["t"] for m in ordenados if m in pv],
            "ts": [x["t"] + (f" ({x['y']})" if sum(1 for z in sv if z["t"] == x["t"]) > 1 and x.get("y") else "")
                   for x in ordenados if x in sv],
            # enlace a la saga entera (en Letterboxd, con tu sesión, salen marcadas las que has visto)
            "u_pelis": f"https://letterboxd.com/films/in/{lbc}/" if lbc else None,
            # ni Dixmax ni Serializd tienen la saga entera en una página: sin enlace (se mira en la ventana)
            "u_series": None,
            # AniList (sus relacionados) solo si todo es anime: One Piece tiene pelis que no están ahí como tal
            "u_anime": f"https://anilist.co/anime/{al_de(primera(sa))}" if sa and not pv and not sn else None})

    # universos compartidos (MCU, DCEU) como una saga más: sus pelis y series según Wikidata, con lo que te falta
    for nom_u, u_ in metadatos.universos(progress).items():
        pv = [m for m in vistas if str(m["tmdb"]) in u_["p"]]
        sn = [x for x in con_eps if not es_anime(x) and str(x["tmdb"]) in u_["s"]]
        if len(pv) + len(sn) < 2:
            continue
        partes, fr = {}, {}
        if pv:
            partes["pelis"] = f"{len(pv)} de {max(len(u_['p']), len(pv))} pelis"
            fr["pelis"] = len(pv) / max(len(u_["p"]), len(pv))
        if sn:
            medias = sum(1 for x in sn if hecho(x) < 1)
            partes["series"] = f"{len(sn)} de {max(len(u_['s']), len(sn))} series" + (f" ({medias} a medias)" if medias else "")
            fr["series"] = sum(map(hecho, sn)) / max(len(u_["s"]), len(sn))
        orden = lambda xs: sorted(xs, key=lambda x: (str(x.get("y") or "9999"), x["t"] or ""))  # noqa: E731
        vp, vs = {str(m["tmdb"]): m for m in pv}, {str(x["tmdb"]): x for x in sn}
        lp = [{"t": vp[t_]["t"] if t_ in vp else (peli_dx.get(int(t_)) or {}).get("t") or tt, "y": yy, "v": t_ in vp, "_u": "p" + t_,
               "u": url_peli(vp.get(t_) or peli_dx.get(int(t_)), t_)} for t_, (tt, yy) in u_["p"].items()]
        ls = [{"t": vs[t_]["t"] if t_ in vs else tt, "y": yy, "v": t_ in vs, "_u": "z" + t_,
               "_i": "s" + str(vs[t_]["id"]) if t_ in vs else None,
               "u": f"https://playmax.mx/x-f{vs[t_]['id']}" if t_ in vs else f"https://www.serializd.com/show/{t_}",
               **(progreso(vs[t_]) if t_ in vs else {})}
              for t_, (tt, yy) in u_["s"].items()]
        ordenados = sorted(pv, key=lambda m: str(m.get("y") or "")) + sorted(sn, key=lambda x: str(x.get("y") or ""))
        sagas_todas.append({"lista": {"pelis": orden(lp), "series": orden(ls), "anime": []}, "ex": [], "k": nom_u,
                            "partes": partes, "fr": fr, "pv": pv, "sn": sn, "sa": [], "sv": sn, "ordenados": ordenados,
                            "tp": [m["t"] for m in ordenados if m in pv], "ts": [x["t"] for x in ordenados if x in sn],
                            "u_pelis": None, "u_series": None, "u_anime": None})

    def sagas_de(tipo):
        """Películas: solo sus pelis (2 o más). Series: solo sus series (2 o más). Anime y «Todo»: todo lo de la saga."""
        out_ = []
        for x in sagas_todas:
            if tipo == "pelis" and len(x["pv"]) >= 2:
                d_ = {"k": x["k"], "n": len(x["pv"]), "v": x["partes"]["pelis"], "e": x["tp"][:6]}
            elif tipo == "series" and len(x["sn"]) >= 2:
                d_ = {"k": x["k"], "n": len(x["sn"]), "v": x["partes"]["series"],
                      "e": [t for t, y in zip(x["ts"], [z for z in x["ordenados"] if z in x["sv"]]) if y in x["sn"]][:6]}
            elif tipo == "anime" and x["sa"] or tipo == "todo":
                d_ = {"k": x["k"], "n": len(x["pv"]) + len(x["sn"]) + len(x["sa"]) + len(x["ex"]), "v": " · ".join(x["partes"].values()),
                      "e": x["tp"][:5] + [f"{t} (serie)" for t in x["ts"]][:4]}
            else:
                continue
            # cuánto llevas: en pelis y series, su parte; en anime y «Todo», la media de las partes que tiene
            # (cada parte pesa igual: una saga de 18 pelis y un anime de 1.100 eps no se mide en unidades)
            f_ = [x["fr"][g] for g in ({"pelis": ["pelis"], "series": ["series"]}.get(tipo) or ["pelis", "series", "anime"])
                  if g in x["fr"]]
            d_["p"] = round(100 * sum(f_) / len(f_)) if f_ else 100
            d_["det"], d_["v"] = d_["v"], f"{d_['p']} %"
            pv_, sv_ = sorted(x["pv"], key=lambda m: str(m.get("y") or "")), sorted(x["sn"] + x["sa"], key=lambda s: str(s.get("y") or ""))
            if pv_ and tipo != "series":
                d_["_i"] = "p" + str(pv_[0]["tmdb"])
            elif sv_:
                d_["_i"] = "n" + str(al_de(sv_[0])) if es_anime(sv_[0]) and al_de(sv_[0]) else "s" + str(sv_[0]["id"])
            if tipo in ("pelis", "series"):
                u = x["u_" + tipo]
            else:  # anime y «Todo»: solo si es todo de un sitio
                u = x["u_anime"] or (x["u_pelis"] if not x["sn"] and not x["sa"] else None)
            if u:
                d_["u"] = u
            # ventana de la saga: lo de esta pestaña (pelis, series) o todo (anime y «Todo»); el anime de pelis que
            # ya salen en la lista de pelis no se repite
            li = x["lista"]
            partes_ = {"pelis": ["pelis"], "series": ["series"]}.get(tipo, ["pelis", "series", "anime"])
            d_["lista"] = [dict(y, g=g) for g in partes_ for y in li[g]
                           if not (g == "anime" and y.get("f") == "peli" and li["pelis"])]
            out_.append(d_)
        return sorted(out_, key=lambda d: -d["n"])[:12]
    datos_sagas = sagas_de("pelis")

    def sagas_web(grupos, fmt=None):
        """Sagas de una web: solo las partes que hay en ella (Letterboxd, pelis; Serializd, series y anime; AniList, su
        anime, pelis incluidas). fmt: formatos de anime que cuentan (Serializd, solo series)."""
        out_ = []
        for x in sagas_todas:
            li = x["lista"]
            lista = [dict(y, g=g) for g in grupos for y in li[g]
                     if g != "anime" or (fmt is None or y.get("f") in fmt) and not (y.get("dup") and "pelis" in grupos)]
            vistos = [y for y in lista if y["v"]]
            if len(vistos) < 2:
                continue
            cuanto = lambda ys: sum(y.get("pf", 1) if y["v"] else 0 for y in ys) / len(ys)  # noqa: E731
            f_, det = [], []
            for g in grupos:
                ys = [y for y in lista if y["g"] == g]
                if not ys:
                    continue
                if g == "anime":
                    # como en la vista por tipo: series por episodios y pelis por cuántas; OVAs y especiales salen
                    # en la ventana pero no cuentan (One Piece tiene decenas)
                    nv = lambda zs: sum(1 for z in zs if z["v"])  # noqa: E731
                    tv = [y for y in ys if y.get("f") in ("serie", "web")]
                    pe = [y for y in ys if y.get("f") == "peli"]
                    otros = [y for y in ys if y not in tv and y not in pe]
                    if pe:
                        f_.append(cuanto(pe))
                        det.append(f"{nv(pe)} de {len(pe)} pelis")
                    if tv:
                        f_.append(x["fr"]["anime"] if "anime" in x["fr"] else cuanto(tv))
                        eps = re.search(r"\d+ (de \d+ )?eps", x["partes"].get("anime", ""))
                        det.append(plural_(nv(tv), "anime", "animes") + (" · " + eps.group(0) if eps else ""))
                    if otros and nv(otros):
                        det.append(plural_(nv(otros), "extra", "extras"))
                    if not f_:
                        f_.append(cuanto(otros))
                else:
                    f_.append(x["fr"].get(g, cuanto(ys)))
                    det.append(x["partes"].get(g) or f"{sum(1 for y in ys if y['v'])} de {len(ys)}")
            p_ = round(100 * sum(f_) / len(f_)) if f_ else 100
            d_ = {"k": x["k"], "n": len(vistos), "p": p_, "v": f"{p_} %", "det": " · ".join(det),
                  "e": [y["t"] for y in vistos][:6], "lista": lista}
            y0 = vistos[0]
            i0 = y0.get("_i")[0] if isinstance(y0.get("_i"), list) else y0.get("_i")
            d_["_i"] = (y0.get("_u") if y0["g"] == "pelis" else None) or i0
            u = x["u_pelis"] if grupos == ["pelis"] else next((y["u"] for y in vistos if y["g"] == "anime"), None) if grupos == ["anime"] else None
            if u:
                d_["u"] = u
            out_.append(d_)
        return sorted(out_, key=lambda d: -d["n"])[:12]
    TV_ = {"serie", "web"}
    # por web y tipo: qué partes de la saga salen (Dixmax, como en la vista por tipo)
    SAGAS_WEB = {"lb": {"pelis": (["pelis"],), "todo": (["pelis"],)},
                 "sz": {"series": (["series"],), "anime": (["anime"], TV_), "todo": (["series", "anime"], TV_)},
                 "al": {"anime": (["anime"],), "pelis": (["anime"], {"peli"}), "todo": (["anime"],)}}
    nota_w = {"lb": "las pelis de cada saga", "sz": "las series de cada saga y su anime",
              "al": "el anime de cada saga: series, pelis, OVAs y especiales"}
    sagas_por_web = {w: {t: _bloque("sagas", "Sagas", "barras", d, nota_w[w], w, 2) if (d := sagas_web(*a)) else None
                         for t, a in v.items()} for w, v in SAGAS_WEB.items()}

    # cuánto has visto de cada director: sus largometrajes ya estrenados según Wikidata (sin cortos ni series)
    fil = metadatos.directores([dir_id[k] for k, v in dir_largas.items() if len(v) >= 3 and k in dir_id], progress)
    dir_pct = []
    for k, v in dir_largas.items():
        f = set((fil.get(str(dir_id.get(k))) or {}).get("p") or [])
        n = len(v & f)
        if len(v) >= 3 and f and n >= 3:
            dir_pct.append({"k": k, "n": round(100 * n / len(f)), "v": f"{n} de {len(f)} · {round(100 * n / len(f))} %",
                            "e": sub("d").get(k, [])[:5]})
    dir_pct = sorted(dir_pct, key=lambda x: (-x["n"], -int(x["v"].split()[0])))[:12]
    # géneros: los de Dixmax en general; en la vista de cada web, los suyos (Letterboxd = TMDB; AniList, los del anime)
    peli_al = {str(t): a for a, t in al_peli.items()}
    try:
        from .anime import mapa as _mapa_anime
        for tm, als in (_mapa_anime(lambda *a: None).get("mv") or {}).items():
            if als:
                peli_al.setdefault(str(tm), str(als[0]))
    except Exception:
        pass
    G_AL = lambda m: (ma.get(str(peli_al.get(str(m.get("tmdb"))))) or {}).get("g") or []  # noqa: E731

    def gen_web(lista):
        return {"dx": Counter(g for m in lista for g in D(m).get("g", [])),
                "lb": _es(Counter(g for m in lista for g in P(m).get("g", []))),
                "al": _es(Counter(g for m in lista for g in G_AL(m)))}
    gw_p = gen_web(vistas)
    # temas de cada web: los de Dixmax; en AniList, sus etiquetas (pelis de anime)
    tw_p, ej_t = {"dx": Counter(), "al": Counter()}, defaultdict(list)
    for m in vistas:
        for w, ts in (("dx", D(m).get("temas") or []),
                      ("al", (ma.get(str(peli_al.get(str(m.get("tmdb"))))) or {}).get("tg") or [])):
            for t in ts:
                tw_p[w][t] += 1
                ej_t[t].append(m["t"])
    idi = Counter(IDIOMAS.get(P(m)["lang"], P(m)["lang"]) for m in vistas if P(m).get("lang"))
    con_votos = sorted([m for m in vistas if P(m).get("imdb_n")], key=lambda m: P(m)["imdb_n"])
    vs_gente = [(m["r"] - P(m)["imdb_r"], m) for m in vistas if m.get("r") and P(m).get("imdb_r") and P(m).get("imdb_n", 0) >= 5000]
    def _din(m):
        c_, t_, mundo = (pd.get(str(m["tmdb"])) or [None, None, False]) + [False] * 0
        if t_ and not mundo and P(m).get("lang") not in (None, "en"):
            t_ = None  # sin marca de «mundial» y no es en inglés: suele ser solo la taquilla de EE. UU.
        return m, c_, t_
    din = [_din(m) for m in vistas]
    caras = sorted([x for x in din if x[1]], key=lambda x: -x[1])
    taq = sorted([x for x in din if x[2]], key=lambda x: -x[2])
    # recaudó al menos un 5 % de lo que costó: si no, casi seguro fue un estreno de plataforma (El irlandés…)
    ratio = sorted([x for x in din if x[1] and x[2] and x[1] >= 1e6 and x[2] >= 0.05 * x[1]], key=lambda x: -x[2] / x[1])
    mejor_dir = sorted(((k, _media(v), len(v)) for k, v in notas_dir.items() if len(v) >= 3), key=lambda x: -x[1])[:10]
    diario_todo = [(f, d, rw) for f in lbf for d, rw in f["diario"]]
    importados = {d for d, n in Counter(d for _, d, _ in diario_todo).items() if n > 8}  # importaciones en bloque
    diario = [x for x in diario_todo if x[1] not in importados]
    durs = [P(m)["rt"] for m in vistas if P(m).get("rt")]
    tramos = [("<80", 0, 80), ("80-99", 80, 100), ("100-119", 100, 120), ("120-139", 120, 140), ("140-159", 140, 160),
              ("160-179", 160, 180), ("180+", 180, 10 ** 4)]
    nota_p = _media([m["r"] for m in vistas])
    favs_p = sorted([m for m in pelis if m.get("fav")], key=lambda m: -(m.get("r") or 0))
    gw_fav = gen_web(favs_p)
    dir_fav = Counter(x for m in favs_p for x in P(m).get("dir", []))
    pel = {
        # mismas casillas y en el mismo orden que en la vista por web
        "resumen": [{"t": "Vistas", "v": _n(len(vistas))}, {"t": "Pendientes", "v": _n(sum(1 for m in pelis if m["st"] == "watchlist"))},
                    {"t": "Favoritas", "v": _n(len(favs_p))}, {"t": "Nota media", "v": f"{nota_p:.1f}" if nota_p else "—"},
                    {"t": "Horas", "v": _n(round(min_p / 60))}, {"t": "Países", "v": str(len(mapa_out["pelis"]["vistas"]))}],
        "bloques": [
            _bloque("top", "Tus mejor puntuadas", "lista", [{"k": tit(m), "v": f"{m['r']:g}", "_i": "p" + str(m["tmdb"])}
                                                            for m in sorted([m for m in vistas if m.get("r")], key=lambda m: -m["r"])[:10]],
                    "tus notas más altas", "lb"),
            _bloque("lista", "Tu lista", "barras", [{"k": k, "n": n, "v": _n(n), "e": []} for k, n in (
                ("Vistas", len(vistas)), ("Pendientes", sum(1 for m in pelis if m["st"] == "watchlist")), ("Favoritas", len(favs_p))) if n],
                    "", "lb"),
            _bloque("dir", "Directores que más ves", "barras", _barras(dirs, 12, sub("d")), "películas", "lb", dest=True),
            _bloque("cast", "Actores que más te encuentras", "barras", _barras(cast, 12, sub("a")), "5 primeros del reparto", "lb"),
            _por_web(_bloque("gen", "Géneros", "barras", [], "", "lb", dest=True), _generos(gw_p, len(vistas)), ("dx", "lb", "al")),
            _bloque("favs", "Tus favoritas", "lista", [{"k": tit(m), "v": f"{m['r']:g}" if m.get("r") else "♥", "_i": "p" + str(m["tmdb"])} for m in favs_p[:10]],
                    f"{len(favs_p)} películas con ♥ en {FP} · las de mejor nota", "lb"),
            _por_web(_bloque("favgen", "Qué tienen tus favoritas", "barras", [], "géneros de tus películas favoritas", "lb"),
                     _generos(gw_fav, len(favs_p), 8), ("dx", "lb", "al")),
            _bloque("favdir", "Directores de tus favoritas", "barras", _barras(dir_fav, 8), "", "lb"),
            _bloque("anio", "Por año", "columnas", sorted(Counter(d[:4] for _, d, _ in diario).items()),
                    "diario de Letterboxd" + (" (sin las importadas de golpe)" if importados else ""), "lb", 2),
            _bloque("nicho", "Joyas ocultas", "lista", [{"k": tit(m), "_i": "p" + str(m["tmdb"]), "v": _votos(P(m)["imdb_n"])} for m in con_votos[:8]],
                    "las menos votadas en IMDb de las que has visto", "lb", dest=True),
            _bloque("masivas", "Las más populares", "lista", [{"k": tit(m), "_i": "p" + str(m["tmdb"]), "v": _votos(P(m)["imdb_n"])} for m in con_votos[::-1][:8]],
                    "las más votadas en IMDb", "lb"),
            _bloque("mas", "Te gustaron más que a la gente", "lista",
                    [{"k": tit(m), "_i": "p" + str(m["tmdb"]), "v": f"tú {m['r']:g} · IMDb {P(m)['imdb_r']:g}"} for x, m in sorted(vs_gente, key=lambda x: -x[0])[:8] if x > 0],
                    "tu nota frente a la de IMDb", "lb"),
            _bloque("menos", "Te gustaron menos que a la gente", "lista",
                    [{"k": tit(m), "_i": "p" + str(m["tmdb"]), "v": f"tú {m['r']:g} · IMDb {P(m)['imdb_r']:g}"} for x, m in sorted(vs_gente, key=lambda x: x[0])[:8] if x < 0],
                    "", "lb"),
            _bloque("sagas", "Sagas", "barras", datos_sagas,
                    "pelis vistas de las ya estrenadas de cada saga", "lb"),
            _bloque("dirpct", "Cuánto has visto de cada director", "barras", dir_pct,
                    "sus largometrajes ya estrenados (Wikidata), con 3 o más vistos", "lb"),
            _bloque("caras", "Las más caras", "lista", [{"k": tit(m), "_i": "p" + str(m["tmdb"]), "v": _dinero(c)} for m, c, _ in caras[:8]], "presupuesto", "lb"),
            _bloque("taquilla", "Las más taquilleras", "lista", [{"k": tit(m), "_i": "p" + str(m["tmdb"]), "v": _dinero(t)} for m, _, t in taq[:8]], "taquilla mundial", "lb"),
            _bloque("negocio", "Mejor negocio", "lista",
                    [{"k": tit(m), "_i": "p" + str(m["tmdb"]), "v": f"×{t / c:.0f}", "d": f"costó {_dinero(c)}, recaudó {_dinero(t)}"} for m, c, t in ratio[:8]],
                    "veces que recaudó lo que costó", "lb"),
            _bloque("fracasos", "Fracasos en taquilla", "lista",
                    [{"k": tit(m), "_i": "p" + str(m["tmdb"]), "v": f"×{t / c:.2f}".replace(".", ","), "d": f"costó {_dinero(c)}, recaudó {_dinero(t)}"}
                     for m, c, t in ratio[::-1][:8] if t < c], "recaudaron menos de lo que costaron", "lb"),
            _bloque("mejordir", "Directores con mejor nota", "barras",
                    [{"k": k, "n": round(v, 1), "v": f"{v:.1f} ({n} pelis)", "e": sub("d").get(k, [])[:5]} for k, v, n in mejor_dir],
                    "tu nota media, con 3 pelis o más", "lb"),
            _bloque("est", "Estudios", "barras", _barras(est, 10, sub("e")), "", "lb"),
            _bloque("idi", "Idiomas", "barras", _barras(idi, 8), "idioma original", "lb"),
            _temas(_por_web(_bloque("temas", "Temas y franquicias", "barras", [], "etiquetas de Dixmax", "lb"),
                            {w: _barras(x, 10, ej_t) for w, x in tw_p.items() if x}, ("dx",))),
            _bloque("dec", "Por década de estreno", "columnas",
                    sorted(Counter(f"{int(m['y']) // 10 * 10}s" for m in vistas if str(m.get("y") or "").isdigit()).items()), "", "lb", 2),
            _bloque("dur", "Duración", "columnas", [(k, sum(1 for x in durs if a <= x < z)) for k, a, z in tramos], "minutos", "lb"),
            _bloque("notas", "Tus notas", "columnas", [(str(k), sum(1 for m in vistas if m.get("r") and round(m["r"]) == k)) for k in range(1, 11)],
                    FP, "lb"),
        ],
    }

    # ================= SERIES y ANIME =================
    def tipo_series(lista, es_an):
        c = "al" if es_an else "sz"
        todas = [s for s in series if es_anime(s) == es_an]
        favs = sorted([s for s in todas if s.get("fav")], key=lambda s: -(s.get("r") or 0))
        rep, rep_eps, dire, red, ejs = Counter(), Counter(), Counter(), Counter(), defaultdict(list)
        gw = {"dx": Counter(), "sz": Counter(), "al": Counter()}  # géneros de cada web
        tw = {"dx": Counter(), "sz": Counter(), "al": Counter()}  # y sus etiquetas: temas, nanogéneros, etiquetas de AniList
        for s in lista:
            d, x = D(s), (A(s) if es_an else S(s))
            # anime: voces japonesas de los personajes principales y secundarios (AniList, sin los de fondo).
            # series: reparto oficial de TVmaze + invitados acreditados (cameos incluidos) de los episodios que has visto.
            # Si no hay datos, el reparto de la ficha de Dixmax.
            vistos = {f"{se}-{ep}" for se, ep, _, _ in s["eps"]}
            if es_an:
                personas = {p: neps(s) for p in (x.get("voces") or d.get("reparto", []))}
            elif TV(s).get("cast"):
                personas = {p: neps(s) for p in TV(s)["cast"]}
                for k, gs in (TV(s).get("inv") or {}).items():
                    if k in vistos:
                        for p in gs:
                            personas[p] = personas.get(p, 0) + 1
            else:
                personas = {p: neps(s) for p in d.get("reparto", [])}
            for p, n_ep in personas.items():
                rep[p] += 1
                rep_eps[p] += n_ep
                ejs["r" + p].append(s["t"])
            for p in d.get("dir", [])[:2]:
                dire[p] += 1
                ejs["d" + p].append(s["t"])
            for g in d.get("g") or []:
                gw["dx"][g] += 1
            for g in S(s).get("g") or []:
                gw["sz"][GENEROS.get(g, g)] += 1
            for g in (A(s).get("g") if es_an else None) or []:
                gw["al"][GENEROS.get(g, g)] += 1
            for t in d.get("temas", []):
                tw["dx"][t] += 1
                ejs["t" + t].append(s["t"])
            for n, i in nano.get(str(s.get("tmdb"))) or []:
                tw["sz"][f"{n}\t{i}"] += 1
                ejs["t" + f"{n}\t{i}"].append(s["t"])
            for t in (A(s).get("tg") if es_an else None) or []:
                tw["al"][t] += 1
                ejs["t" + t].append(s["t"])
            for r in (x.get("st") if es_an else x.get("red", [])[:1]) or []:
                red[r] += 1
                ejs["c" + r].append(s["t"])
        sb = lambda p: {k[1:]: v for k, v in ejs.items() if k[0] == p}  # noqa: E731
        if es_an:
            pop = sorted([s for s in lista if A(s).get("pop")], key=lambda s: A(s)["pop"])
            fmt_pop = lambda s: f"{_n(A(s)['pop'])} en AniList"  # noqa: E731
            yo = [(s["r"] - A(s)["media"] / 10, s, A(s)["media"] / 10) for s in lista if s.get("r") and A(s).get("media")]
            gente = "AniList"
        else:
            # TVmaze: popularidad de 0 a 100 (a igualdad, desempatan los votos de Dixmax) y nota media de la gente
            pop = sorted([s for s in lista if TV(s).get("w") is not None], key=lambda s: (TV(s)["w"], D(s).get("votos") or 0))
            fmt_pop = lambda s: f"{TV(s)['w']}/100 en TVmaze"  # noqa: E731
            yo = [(s["r"] - TV(s)["r"], s, TV(s)["r"]) for s in lista if s.get("r") and TV(s).get("r")]
            gente = "TVmaze"
        nota = _media([s["r"] for s in lista])
        nombre = "animes" if es_an else "series"
        img_de = lambda s: "n" + str(al_de(s)) if es_an and al_de(s) else "s" + str(s["id"])  # noqa: E731
        return {
            # mismas casillas y en el mismo orden que en la vista por web (vistas = terminadas + abandonadas)
            "resumen": [{"t": "Vistas", "v": _n(sum(1 for s in todas if s["st"] in ("finished", "dropped")))},
                        {"t": "Viendo", "v": _n(sum(1 for s in todas if s["st"] == "watching"))},
                        {"t": "Pendientes", "v": _n(sum(1 for s in todas if s["st"] == "watchlist"))},
                        {"t": "Favoritas", "v": _n(len(favs))}, {"t": "Episodios", "v": _n(sum(map(neps, lista)))},
                        {"t": "Nota media", "v": f"{nota:.1f}" if nota else "—"}],
            "bloques": [
                _bloque("rep", "Actores de doblaje que más oyes" if es_an else "Reparto que más ves", "barras",
                        [{"k": p, "n": rep[p], "v": f"{rep[p]} {nombre if rep[p] > 1 else nombre[:-1]} · {_n(rep_eps[p])} eps", "e": sb("r").get(p, [])[:5]}
                         for p in sorted(rep, key=lambda p: (-rep[p], -rep_eps[p]))[:12]],
                        (f"{nombre} y episodios: voz japonesa de personajes principales y secundarios (AniList)" if es_an
                         else f"{nombre} y episodios en los que sale: reparto oficial e invitados de lo que has visto (TVmaze)"), c, dest=True),
                _bloque("red", "Estudios" if es_an else "Cadenas y plataformas", "barras", _barras(red, 10, sb("c")), "", c, dest=True),
                _por_web(_bloque("gen", "Géneros", "barras", [], "", c), _generos(gw, len(lista)),
                         ("dx", "al", "sz") if es_an else ("dx", "sz")),
                _bloque("top", "Las que más has visto", "lista",
                        [{"k": s["t"], "v": f"{neps(s)} eps", "_i": img_de(s)} for s in sorted(lista, key=lambda s: -neps(s))[:10]],
                        "más episodios vistos", c),
                _bloque("anio", "Por año", "columnas",
                        sorted(Counter((e[2] or "")[:4] for s in lista for e in s["eps"] if e[2] and not e[3]).items())[-12:],
                        "episodios vistos cada año", c, 2),
                _bloque("nicho", "Joyas ocultas", "lista", [{"k": s["t"], "_i": img_de(s), "v": fmt_pop(s)} for s in pop[:8]],
                        f"las menos populares en {gente} de las que has visto", c, dest=True),
                _bloque("masivas", "Las más populares", "lista", [{"k": s["t"], "_i": img_de(s), "v": fmt_pop(s)} for s in pop[::-1][:8]],
                        "en AniList" if es_an else "en TVmaze (0-100)" if sin else "en TVmaze (0-100); a igualdad, las más votadas en Dixmax", c),
                _bloque("mas", "Te gustaron más que a la gente", "lista",
                        [{"k": s["t"], "_i": img_de(s), "v": f"tú {s['r']:g} · {gente} {g:.1f}"} for x, s, g in sorted(yo, key=lambda x: -x[0])[:8] if x > 0],
                        f"tu nota frente a la media de {gente}", c),
                _bloque("menos", "Te gustaron menos que a la gente", "lista",
                        [{"k": s["t"], "_i": img_de(s), "v": f"tú {s['r']:g} · {gente} {g:.1f}"} for x, s, g in sorted(yo, key=lambda x: x[0])[:8] if x < 0], "", c),
                _bloque("favs", "Tus favoritas", "lista", [{"k": s["t"], "v": f"{s['r']:g}" if s.get("r") else "♥",
                          "_i": img_de(s)} for s in favs[:10]],
                        f"{len(favs)} con ♥ (favorita en {FS})", c),
                _bloque("lista", "Tu lista", "barras",
                        [{"k": k, "n": n, "v": _n(n), "e": []} for k, n in (("Vistas", sum(1 for s in todas if s["st"] == "finished")),
                                                       ("Viendo", sum(1 for s in todas if s["st"] == "watching")),
                                                       ("Pendientes", sum(1 for s in todas if s["st"] == "watchlist")),
                                                       ("Abandonadas", sum(1 for s in todas if s["st"] == "dropped"))) if n],
                        f"según tu marca en {FS}", c),
                _bloque("sagas", "Sagas", "barras", sagas_de("anime" if es_an else "series"),
                        "secuelas, precuelas, spin-offs y pelis de lo que has visto (AniList: episodios vistos de los de la saga)"
                        if es_an else "series vistas de cada saga: secuelas, precuelas y spin-offs (Wikidata)", c),
                _temas(_por_web(_bloque("temas", "Temas y franquicias", "barras", [], "etiquetas de Dixmax", c),
                                {w: _barras(x, 10, sb("t")) for w, x in tw.items() if x}, ("dx", "al") if es_an else ("dx",))),
                _bloque("dir", "Dirección", "barras", _barras(dire, 10, sb("d")), "Dixmax", c),
                _bloque("dec", "Por década de estreno", "columnas",
                        sorted(Counter(f"{int(s['y']) // 10 * 10}s" for s in lista if str(s.get("y") or "").isdigit()).items()), "", c, 1),
                _bloque("notas", "Tus notas", "columnas", [(str(k), sum(1 for s in lista if s.get("r") and round(s["r"]) == k)) for k in range(1, 11)],
                        FS, c),
            ],
        }
    tipos = {"pelis": pel, "series": tipo_series(ser, False), "anime": tipo_series(ani, True)}
    for t in tipos.values():  # fuera los bloques vacíos
        t["bloques"] = [x for x in t["bloques"] if x["datos"] and any((d[1] if isinstance(d, (list, tuple)) else 1) for d in x["datos"])]

    # ---------- actividad (todo) ----------
    reglas = (rules().get("estadisticas") or {})
    dur_s = lambda s: (A(s).get("rt") if es_anime(s) else S(s).get("rt")) or D(s).get("dur") or (RT_ANIME if es_anime(s) else RT_SERIE)  # noqa: E731
    reales, fiables = _episodios_reales(series, dur_s, set(reglas.get("tandas_reales") or []), set(reglas.get("tandas_falsas") or []))
    semana = [[0] * 24 for _ in range(7)]
    for _, _, _, d in fiables:  # las horas de las tandas repartidas son inventadas
        semana[d.weekday()][d.hour] += 1
    anio_mes = defaultdict(lambda: [0] * 12)
    mes_p, mes_e = defaultdict(lambda: [0] * 12), defaultdict(lambda: [0] * 12)  # por separado: pelis y episodios
    for _, d, _ in diario:
        anio_mes[d[:4]][int(d[5:7]) - 1] += 1
        mes_p[d[:4]][int(d[5:7]) - 1] += 1
    for _, _, _, d in reales:
        anio_mes[str(d.year)][d.month - 1] += 1
        mes_e[str(d.year)][d.month - 1] += 1
    pelis_anio = defaultdict(list)
    for f, d, rw in diario:
        pelis_anio[d[:4]].append((d, f["t"], f["y"], f.get("r"), rw, f.get("tm")))
    eps_anio, ser_anio, min_anio, dias_anio = defaultdict(Counter), defaultdict(dict), Counter(), defaultdict(set)
    for s, _, _, d in reales:
        eps_anio[str(d.year)][s["t"]] += 1
        ser_anio[str(d.year)][s["t"]] = s
        min_anio[str(d.year)] += dur_s(s)
        dias_anio[str(d.year)].add(d.date())
    hora_anio, wd_anio, dia_n, dia_p = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    for _, _, _, d in fiables:  # la hora, solo de lo marcado al momento (las tandas repartidas tienen horas inventadas)
        hora_anio[str(d.year)][d.hour] += 1
    for _, _, _, d in reales:
        wd_anio[str(d.year)][d.weekday()] += 1
        dia_n[str(d.year)][d.date().isoformat()] += 1
    for f, d, rw in diario:
        dias_anio[d[:4]].add(datetime.strptime(d, "%Y-%m-%d").date())
        wd_anio[d[:4]][datetime.strptime(d, "%Y-%m-%d").weekday()] += 1
        dia_n[d[:4]][d] += 1
        dia_p[d[:4]][d] += 1
    anios, vistos_antes = {}, set()
    for y in sorted(set(pelis_anio) | set(eps_anio)):
        pa, ea = sorted(pelis_anio.get(y, []), key=lambda p: p[:3]), eps_anio.get(y, Counter())
        mejor = max((p for p in pa if p[3]), key=lambda p: p[3], default=None)
        nuevas = [t for t in ea if t not in vistos_antes]
        vistos_antes |= set(ea)
        # resumen del año: horas, géneros, lo mejor puntuado, anime frente a series y días con algo visto
        Pt = lambda t: P({"tmdb": t}) if t else {}  # noqa: E731
        minutos = min_anio[y] + sum(Pt(p[5]).get("rt") or 0 for p in pa)
        gen = Counter(GENEROS.get(g, g) for p in {p[1]: p for p in pa}.values() for g in Pt(p[5]).get("g") or [])
        gen.update(g for x in ser_anio[y].values() for g in D(x).get("g") or [] if g not in ("Anime",))
        mejores, vistas_y = [], set()
        for p in sorted((p for p in pa if p[3]), key=lambda p: -p[3]):
            if p[1] not in vistas_y:
                vistas_y.add(p[1])
                mejores.append({"k": f"{p[1]} ({p[2]})" if p[2] else p[1], "v": f"{p[3]:g}★", **({"_i": "p" + str(p[5])} if p[5] else {})})
        ep_anime = sum(n for t, n in ea.items() if es_anime(ser_anio[y][t]))
        dias = dias_anio.get(y) or set()
        racha = _racha(dias)[0] if dias else 0
        unicas = list({p[1]: p for p in pa}.values())
        dirs = Counter(x for p in unicas for x in Pt(p[5]).get("dir") or [])
        cast = Counter(x for p in unicas for x in (Pt(p[5]).get("cast") or [])[:5])
        dec = Counter(f"{int(p[2]) // 10 * 10}" for p in unicas if str(p[2] or "").isdigit() and int(p[2]) > 1900)
        larga = max(unicas, key=lambda p: Pt(p[5]).get("rt") or 0, default=None)
        top_dia = dia_n[y].most_common(1)
        al_id = lambda x: (b.get("anime") or {}).get(str(x["id"]))  # noqa: E731
        anios[y] = {"pelis": len(pa), "episodios": sum(ea.values()), "series": len(ea), "series_nuevas": len(nuevas),
                    "pelis_nuevas": sum(1 for p in pa if not p[4]), "revisionadas": sum(1 for p in pa if p[4]),
                    "directores": [{"k": k, "n": v} for k, v in dirs.most_common(3) if v > 1],
                    "actores": [{"k": k, "n": v} for k, v in cast.most_common(3) if v > 1],
                    "decada": dec.most_common(1)[0] if dec else None,
                    "larga": {"k": larga[1], "v": Pt(larga[5])["rt"], **({"_i": "p" + str(larga[5])} if larga[5] else {})}
                    if larga and Pt(larga[5]).get("rt") else None,
                    "hora": hora_anio[y].most_common(1)[0][0] if hora_anio[y] else None,
                    "dia_semana": wd_anio[y].most_common(1)[0][0] if wd_anio[y] else None,
                    "top_dia": {"d": top_dia[0][0], "n": top_dia[0][1], "p": dia_p[y][top_dia[0][0]],
                                "e": top_dia[0][1] - dia_p[y][top_dia[0][0]]} if top_dia and top_dia[0][1] > 1 else None,
                    "horas": round(minutos / 60), "dias": len(dias), "racha": racha,
                    "ep_anime": ep_anime, "ep_series": sum(ea.values()) - ep_anime,
                    "generos": [{"k": k, "n": v} for k, v in gen.most_common(6)], "mejores": mejores[:5],
                    "top_series": [{"k": k, "n": v, "_i": "n" + str(al_id(ser_anio[y][k])) if al_id(ser_anio[y][k]) else "s" + str(ser_anio[y][k]["id"])}
                                   for k, v in ea.most_common(5)],
                    "mejor_peli": f"{mejor[1]} ({mejor[2]}) · {mejor[3]:g}★" if mejor else None,
                    "primera": f"{pa[0][1]} ({pa[0][0][8:10]}/{pa[0][0][5:7]})" if pa else None,
                    "ultima": f"{pa[-1][1]} ({pa[-1][0][8:10]}/{pa[-1][0][5:7]})" if pa else None,
                    "meses": anio_mes.get(y, [0] * 12), "meses_p": mes_p.get(y, [0] * 12), "meses_e": mes_e.get(y, [0] * 12)}

    if not _cat:  # carteles y caras para el resumen del año a pantalla completa (todas las fotos de una vez)
        fot = {"pelis": {"bloques": [{"id": "dir", "datos": [x for a in anios.values() for x in a["directores"]]},
                                     {"id": "cast", "datos": [x for a in anios.values() for x in a["actores"]]}]},
               "x": {"bloques": [{"id": "x", "datos": [x for a in anios.values() for x in a["mejores"] + a["top_series"] + [a["larga"]] if x]}]}}
        try:
            _fotos(fot, out_sagas=None, vistas=vistas, P=P, progress=lambda *x: None, b=b, al_peli=al_peli)
        except Exception:
            pass
    for a in anios.values():  # sin foto: fuera la clave interna
        for x in a["mejores"] + a["top_series"] + [a["larga"]]:
            if x:
                x.pop("_i", None)

    # ---------- curiosidades (tarjetas: t = qué, v = dato, d = detalle, c = tipo) ----------
    cur = []

    def cu(t, v, d="", c="dx"):
        cur.append({"t": t, "v": v, "d": d, "c": c})
    if diario:
        dd, nn = Counter(d for _, d, _ in diario).most_common(1)[0]
        if nn > 1:
            cu("Tu día más peliculero", f"{nn} películas", _fecha(datetime.strptime(dd, "%Y-%m-%d")), "lb")
        dias_p = {datetime.strptime(d, "%Y-%m-%d").date() for _, d, _ in diario}
        n, fin = _racha(dias_p)
        if n > 1:
            cu("Racha más larga", f"{n} días seguidos", f"viendo alguna película cada día, hasta el {_fecha(fin)}", "lb")
    if durs:
        lg = max(vistas, key=lambda m: P(m).get("rt") or 0)
        cu("La peli más larga", tit(lg), f"{P(lg)['rt']} minutos", "lb")
    if caras:
        cu("La más cara que has visto", tit(caras[0][0]), f"presupuesto de {_dinero(caras[0][1])}", "lb")
        baratas = [x for x in caras if x[1] >= 1e5]
        if baratas:
            cu("La más barata", tit(baratas[-1][0]), f"costó {_dinero(baratas[-1][1])}", "lb")
    if ratio:
        m, c_, t_ = ratio[0]
        cu("El mejor negocio", tit(m), f"recaudó {t_ / c_:.0f} veces lo que costó", "lb")
    if con_votos:
        cu("Tu peli más de nicho", tit(con_votos[0]), f"solo {_n(P(con_votos[0])['imdb_n'])} votos en IMDb", "lb")
        cu("La más vista por el mundo", tit(con_votos[-1]), f"{_n(P(con_votos[-1])['imdb_n'])} votos en IMDb", "lb")
    if vs_gente:
        x, m = max(vs_gente, key=lambda x: x[0])
        if x > 0:
            cu("Tu defensa más firme", tit(m), f"le das un {m['r']:g}; IMDb, un {P(m)['imdb_r']:g}", "lb")
        x, m = min(vs_gente, key=lambda x: x[0])
        if x < 0:
            cu("Tu crítica más dura", tit(m), f"le das un {m['r']:g}; IMDb, un {P(m)['imdb_r']:g}", "lb")
    if dirs:
        k, n = dirs.most_common(1)[0]
        cu("Tu director", k, f"{n} películas vistas", "lb")
    if cast:
        k, n = cast.most_common(1)[0]
        cu("El actor que más te encuentras", k, f"en {n} películas", "lb")
    if mejor_dir:
        cu("El director que mejor te cae", mejor_dir[0][0], f"nota media {mejor_dir[0][1]:.1f} en {mejor_dir[0][2]} pelis", "lb")
    vieja = min((m for m in vistas if str(m.get("y") or "").isdigit()), key=lambda m: int(m["y"]), default=None)
    if vieja:
        cu("La más antigua", tit(vieja), f"hace {datetime.now().year - int(vieja['y'])} años", "lb")
    nueva = max((m for m in vistas if str(m.get("y") or "").isdigit()), key=lambda m: (int(m["y"]), m.get("r") or 0), default=None)
    if nueva:
        cu("La más reciente", tit(nueva), "la de estreno más nuevo que has visto", "lb")
    if idi:
        no_en = sum(v for k, v in idi.items() if k != "inglés")
        cu("Fuera del inglés", f"{round(100 * no_en / sum(idi.values()))} %", "de tus pelis; sobre todo en " + next((k for k, _ in idi.most_common() if k != "inglés"), "—"), "lb")
    def tarjetas_series(lista, es_an):
        """Las mismas 16 tarjetas para series y para anime, cada una con lo suyo (sin mezclar)."""
        c, nom, art = ("al", "anime", "un mismo anime") if es_an else ("sz", "serie", "una misma serie")
        if not lista:
            return
        ids = {s["id"] for s in lista}
        rr = [x for x in reales if x[0]["id"] in ids]
        if rr:
            por_dia = defaultdict(list)
            for s, _, _, d in rr:
                por_dia[_dia(d)].append(s["t"])
            dmax = max(por_dia, key=lambda k: len(por_dia[k]))
            cu("Tu mayor maratón", f"{len(por_dia[dmax])} episodios",
               f"{_fecha(dmax)} · sobre todo {Counter(por_dia[dmax]).most_common(1)[0][0]}", c)
            n, fin = _racha(por_dia)
            cu("Racha más larga", f"{n} días seguidos", f"viendo {'algún anime' if es_an else 'alguna serie'} cada día, hasta el {_fecha(fin)}", c)
            por_serie = defaultdict(set)
            for s, _, _, d in rr:
                por_serie[s["t"]].add(_dia(d))
            t, (n, fin) = max(((t, _racha(v)) for t, v in por_serie.items()), key=lambda x: x[1][0])
            cu(f"Racha con {art}", f"{n} días seguidos", f"con {t}, hasta el {_fecha(fin)}", c)
            ff = [x for x in fiables if x[0]["id"] in ids]
            noche = sum(1 for _, _, _, d in ff if d.hour < 6)
            if ff:
                cu("Noctámbulo", f"{round(100 * noche / len(ff))} %", f"de los episodios de {nom} los marcas entre las 0 y las 6", c)
        # mes más intenso: aquí sí cuentan las marcas en tanda (no dicen el día exacto, pero sí el mes)
        # (pero el mes tiene que tener marcas en 5 días distintos como mínimo: importar una serie entera de golpe no es un mes)
        mes, dias_mes = Counter(), defaultdict(set)
        for s in lista:
            for _, _, f, aprox in s["eps"]:
                d = _local(f)
                if d and not aprox:
                    mes[(s["t"], d.year, d.month)] += 1
                    dias_mes[(s["t"], d.year, d.month)].add(d.day)
        mes = [(k, n) for k, n in mes.most_common() if len(dias_mes[k]) >= 5]
        if mes:
            (t, y, m), n = mes[0]
            cu("Tu mes más intenso", f"{_n(n)} episodios", f"de {t} en {MESES[m - 1]} de {y}", c)
        s = max(lista, key=neps)
        cu(f"Tu {nom} más larg{'o' if es_an else 'a'}", s["t"], f"{_n(neps(s))} episodios vistos", c)
        bq = {x["id"]: x["datos"] for x in tipos["anime" if es_an else "series"]["bloques"]}
        if bq.get("nicho"):
            cu(f"Tu {nom} más de nicho", bq["nicho"][0]["k"], bq["nicho"][0]["v"], c)
        if bq.get("masivas"):
            cu(f"{'El anime' if es_an else 'La serie'} más popular que has visto", bq["masivas"][0]["k"], bq["masivas"][0]["v"], c)
        if bq.get("red"):
            cu("Tu estudio" if es_an else "Tu cadena", bq["red"][0]["k"], f"{bq['red'][0]['n']} {nom}s vist{'o' if es_an else 'a'}s", c)
        if bq.get("rep"):
            cu("La voz que más oyes" if es_an else "El actor que más ves", bq["rep"][0]["k"], f"en {bq['rep'][0]['n']} {nom}s", c)
        if bq.get("gen"):
            cu("Tu género", bq["gen"][0]["k"], f"en {bq['gen'][0]['n']} {nom}s", c)
        if bq.get("mas"):
            cu("Tu defensa más firme", bq["mas"][0]["k"], bq["mas"][0]["v"], c)
        if bq.get("menos"):
            cu("Tu crítica más dura", bq["menos"][0]["k"], bq["menos"][0]["v"], c)
        con_y = [s for s in lista if str(s.get("y") or "").isdigit()]
        if con_y:
            v = min(con_y, key=lambda s: int(s["y"]))
            cu(f"{'El' if es_an else 'La'} más antigu{'o' if es_an else 'a'}", f"{v['t']} ({v['y']})", f"se estrenó hace {datetime.now().year - int(v['y'])} años", c)
            v = max(con_y, key=lambda s: (int(s["y"]), neps(s)))
            cu(f"{'El' if es_an else 'La'} más recient{'e'}", f"{v['t']} ({v['y']})", "la de estreno más nuevo que has visto", c)
        h = round((min_a if es_an else min_s) / 60)
        cu(f"Horas de {nom}", f"{_n(h)} h", f"unos {_n(round(h / 24))} días seguidos", c)
    tarjetas_series(ser, False)
    tarjetas_series(ani, True)
    total_min = min_p + min_s + min_a
    cu("Frente a la pantalla", f"{_n(round(total_min / 60 / 24))} días", f"{_n(round(total_min / 60))} horas (aprox.)", "dx")
    if b["sz"].get("sz_diario"):
        cu("Diario de Serializd", _n(b["sz"]["sz_diario"]), "registros de episodios y series", "dx")

    notas_al = [v["r"] for v in b["al"].values() if v.get("r")]
    nota_al = (f"Notas de AniList: media {_media(notas_al):.1f} en {len(notas_al)} animes.") if notas_al else ""
    avisos = []
    if importados:
        fs = [_fecha(datetime.strptime(d, "%Y-%m-%d")) for d in sorted(importados)]
        avisos.append(f"El {' y el '.join(fs)} importaste {sum(1 for _, d, _ in diario_todo if d in importados)} pelis "
                      "de golpe a Letterboxd: no cuentan para fechas.")
    avisos.append(f"Las horas son aproximadas: si no se sabe la duración de un episodio, cuenta {RT_SERIE} min ({RT_ANIME} en anime).")
    if nota_al:
        avisos.append(nota_al)

    # ---------- enlaces (core/enlaces_stats.py): cada dato a la web que mejor lo filtra ----------
    from .enlaces_stats import Enlaces
    en = Enlaces(env("LETTERBOXD_USER"), GENEROS, IDIOMAS)
    en.anime_pelis = _cat == "anime"  # la vista de AniList (pelis de anime): sus enlaces también
    for m in pelis:
        lb = plb.get(str(m["tmdb"]))
        if isinstance(lb, dict):
            en.ficha(lb, m["st"] == "watched")
            if lb.get("c") and P(m).get("col"):
                en.sagas.setdefault(_saga(P(m)["col"]), lb["c"])
        u = (lb.get("u") if isinstance(lb, dict) else None) or (f"https://letterboxd.com/tmdb/{m['tmdb']}/" if m.get("tmdb") else None)
        if u:
            en.peli.setdefault(tit(m), u)
            en.peli.setdefault(m["t"], u)
    for s in series:
        if es_anime(s) and al_de(s):
            en.anime.setdefault(s["t"], f"https://anilist.co/anime/{al_de(s)}")
        else:  # series: su ficha de Dixmax (antes que Serializd, que no tiene más que la ficha)
            en.serie.setdefault(s["t"], f"https://playmax.mx/x-f{s['id']}")
    en.serie_tmdb = {s["t"]: s["tmdb"] for s in series if s.get("tmdb")}
    en.dx_ficha = {**{x: m["id"] for m in pelis for x in (tit(m), m["t"])}, **{s["t"]: s["id"] for s in series}} if md else {}
    en.con_dx = bool(md)
    en.enlazar(tipos)
    _fotos(tipos, out_sagas=None, vistas=vistas, P=P, progress=progress, b=b, al_peli=al_peli)
    isos = lambda k: {i for e in mapa_out[k].values() for i in e}  # noqa: E731
    paises_url = {"pelis": {i: u for i in isos("pelis") if (u := en.pais_peli(i))},
                  "anime": {i: u for i in isos("anime") if (u := en.pais_anime(i))}}

    # nota de la gente para «te gustaron más / menos» de cada web: pelis en IMDb; series en TVmaze; anime en AniList
    def gente_p(t):
        x = P({"tmdb": t}) if t else {}
        return x.get("imdb_r") if x.get("imdb_n", 0) >= 5000 else None
    ser_tm = {str(x["tmdb"]): x for x in b.get("series") or [] if x.get("tmdb")}

    def gente_s(t):
        x = ser_tm.get(str(t))
        if x and es_anime(x) and A(x).get("media"):
            return A(x)["media"] / 10, "AniList"
        r_ = (mt.get(str(t)) or {}).get("r")
        return (r_, "TVmaze") if r_ else None

    out = {"resumen": resumen, "mapa": mapa_out, "semana": semana, "anios": anios, "tipos": tipos, "paises_url": paises_url,
           "sagas": _bloque("sagas", "Sagas", "barras", sagas_de("todo"),
                            "pelis, series y anime de cada saga: secuelas, precuelas y spin-offs", "dx", 2) if sagas_todas else None, "curiosidades": cur, "avisos": avisos, "calculado": b["fecha"],
           "webs": _webs(b, ra, resumen, es_anime, ok_p, ok_s, rt=lambda t: (P({"tmdb": t}).get("rt") or 0) if t else 0,
                         paises=lambda t: pp.get(str(t)) or [] if t else [], al_meta=lambda i: ma.get(str(i)) or {},
                         variante=bool(_cat), gente_p=gente_p, gente_s=gente_s),
           "sagas_web": sagas_por_web}
    for sb in [out["sagas"]] + [x for v in sagas_por_web.values() for x in v.values()]:
        if sb:
            _fotos({"pelis": {"bloques": []}}, out_sagas=sb, vistas=vistas, P=P, progress=progress, b=b, al_peli=al_peli)
    _fotos({w + t: {"bloques": x["propios"]} for w, v in out["webs"].items() for t, x in v.items()},
           out_sagas=None, vistas=vistas, P=P, progress=progress, b=b, al_peli=al_peli)
    if _cat:
        return out
    # Por web: cada web con sus categorías (imagen real, animación, anime), ya calculadas para que salgan al momento
    cats = {k: calcular(lambda *a: None, _cat=k) for k in ("real", "animacion", "anime", "todas")}
    W, final = out["webs"], {}

    def pon(web, clave, x, de):
        if not x:
            return
        if de:
            src = (cats[de[0]] if de[0] else out)["tipos"].get(de[1]) or {"bloques": []}
            # fuera lo que esa web no tiene (Dixmax no dice estudios, idiomas ni cadenas)
            ids = [y["id"] for y in src["bloques"] if y and y["id"] not in PROPIOS_DX and y["id"] not in NO_TIENE.get(web, ())]
            x["comunes"] = ids  # lo propio (notas, favoritas, lista, más vistas, por año, frente a la gente) lo pone cada web
        else:
            x["comunes"] = ["_todo"]
        x["de"] = de
        if web != "dx":  # sus sagas: solo lo que hay en esa web (null: ninguna)
            x["sagas"] = (cats[de[0]] if de and de[0] else out)["sagas_web"][web].get(de[1] if de else "todo")
        final.setdefault(web, {})[clave] = x
    pon("dx", "todo", W["dx"].get("todo"), None)
    for web in ("dx", "lb"):
        pon(web, "pelis", W.get(web, {}).get("pelis"), ["", "pelis"])
        for k in ("real", "animacion", "anime"):
            pon(web, "pelis." + k, cats[k]["webs"].get(web, {}).get("pelis"), [k, "pelis"])
    for web in ("dx", "sz"):
        pon(web, "series", cats["todas"]["webs"].get(web, {}).get("series"), ["todas", "series"])
        for k in ("real", "animacion"):
            pon(web, "series." + k, cats[k]["webs"].get(web, {}).get("series"), [k, "series"])
        pon(web, "series.anime", W.get(web, {}).get("anime"), ["", "anime"])
    for k, de in (("todo", None), ("anime", ["", "anime"]), ("pelis", ["anime", "pelis"])):
        pon("al", k, W.get("al", {}).get(k), de)
    if "al" in final and env("ANILIST_USER"):  # tu manga: solo se lee (la lista la lleva tu app de manga)
        try:
            from . import anilist
            mg = _manga(anilist.manga(env("ANILIST_USER"), progress) or {}, b.get("al") or {})
        except Exception:
            mg = None
        if mg:
            mg.update(comunes=[], de=None)
            final["al"]["manga"] = mg
    out["webs"] = final
    out.pop("sagas_web", None)  # ya va en cada vista de su web
    out["cats"] = {k: {"tipos": {t: cats[k]["tipos"][t] for t in ts if t in cats[k]["tipos"]},
                       "mapa": {t: cats[k]["mapa"].get(t) for t in ts}, "paises_url": {t: cats[k]["paises_url"].get(t) for t in ts}}
                   for k, ts in (("real", ("pelis", "series")), ("animacion", ("pelis", "series")), ("anime", ("pelis",)), ("todas", ("series",)))}
    save_cache(SALIDA, out)
    return out


# ---------------- novedades entre revisiones ----------------
SNAP = "instantanea.json"


def _instantanea(dx):
    return {
        "pelis": {str(m["id"]): [m["title"], m["status"], m.get("rating10"), bool(m.get("favorite"))] for m in dx["movies"]},
        "series": {str(s["id"]): [s["title"], s["status"], s.get("rating10"), bool(s.get("favorite")),
                                  sorted(e["season"] * 10000 + e["episode"] for e in s["episodes"])] for s in dx["shows"]},
    }


def _rango(nums):
    t = [f"T{n // 10000}E{n % 10000}" for n in sorted(nums)]
    return t[0] if len(t) == 1 else f"{t[0]}–{t[-1]}" if len(t) <= 30 else f"{t[0]}–{t[-1]} ({len(t)})"


def novedades(dx):
    """Lo que ha cambiado en tus webs desde la revisión anterior (para el historial)."""
    nueva = _instantanea(dx)
    vieja = cache_json(SNAP, None)
    save_cache(SNAP, nueva)
    if not vieja:
        return []
    out = []
    est = {"watched": "vista", "watchlist": "pendiente", "finished": "terminada", "watching": "siguiendo",
           "dropped": "abandonada"}
    for k, (t, st, nota, fav) in nueva["pelis"].items():
        a = vieja["pelis"].get(k)
        if not a:
            out.append(f"🎬 {t}: añadida como {est.get(st, st)}" + (f", nota {nota:g}" if nota else ""))
            continue
        if a[1] != st:
            out.append(f"🎬 {t}: {est.get(a[1], a[1])} → {est.get(st, st)}")
        if a[2] != nota and nota:
            out.append(f"🎬 {t}: nota {a[2] or '—'} → {nota:g}")
        if fav and not a[3]:
            out.append(f"🎬 {t}: ♥ favorita")
    for k, (t, st, nota, fav, eps) in nueva["series"].items():
        a = vieja["series"].get(k)
        if not a:
            out.append(f"📺 {t}: añadida como {est.get(st, st)}" + (f" ({len(eps)} episodios)" if eps else ""))
            continue
        mas = set(eps) - set(a[4])
        if mas:
            out.append(f"📺 {t}: +{len(mas)} episodio{'s' if len(mas) > 1 else ''} ({_rango(mas)})")
        if a[1] != st:
            out.append(f"📺 {t}: {est.get(a[1], a[1])} → {est.get(st, st)}")
        if a[2] != nota and nota:
            out.append(f"📺 {t}: nota {a[2] or '—'} → {nota:g}")
        if fav and not a[3]:
            out.append(f"📺 {t}: ♥ favorita")
    return out[:300]
