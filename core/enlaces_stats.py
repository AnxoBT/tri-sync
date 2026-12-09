"""Enlaces de las estadísticas: al pinchar en un país, género, director, actor, década o título se abre la página de
la web que mejor lo filtra. Cada tipo con su web más fuerte:

- Películas → Letterboxd, filtrando **tu** perfil (tus pelis de ese país, género, director, actor, estudio, idioma,
  década, saga, nota o año del diario). Sin usuario de Letterboxd, la página general de ese filtro.
- Series → la ficha de Dixmax de cada serie (y de la primera serie de cada saga).
- Anime → AniList: la ficha de cada anime y su buscador por género, estudio, actor de doblaje, dirección y país.
- Gente de las series (reparto y dirección): ni Dixmax ni Serializd tienen páginas de personas; su ficha de TMDB.
- Géneros y temas de las series → el explorador de Dixmax filtrado por ese género o tema (series). Las pelis llevan
  además, en "uw", el de Dixmax para la vista de Dixmax.
"""
import re
import unicodedata
from urllib.parse import quote

from .paises import slug_letterboxd

# idioma original (código de TMDB) → página de idioma de Letterboxd
LB_IDIOMAS = {"en": "english", "es": "spanish", "ja": "japanese", "fr": "french", "ko": "korean", "it": "italian",
              "de": "german", "zh": "chinese", "cn": "cantonese", "pt": "portuguese", "ru": "russian", "hi": "hindi",
              "sv": "swedish", "da": "danish", "no": "norwegian", "nl": "dutch", "pl": "polish", "tr": "turkish",
              "fa": "persianfarsi", "th": "thai", "ca": "catalan", "eu": "basque", "gl": "galician", "ar": "arabic",
              "he": "hebrewmodern", "el": "greekmodern", "fi": "finnish", "is": "icelandic", "hu": "hungarian", "cs": "czech",
              "ro": "romanian"}


# nuestro nombre del género → el de Dixmax cuando no coincide
DX_ALIAS = {"Fantasía": "Fantástico", "Aventura": "Aventuras", "Misterio": "Intriga", "Suspense": "Thriller",
            "Bélica": "Bélico", "Guerra": "Bélico", "Música": "Musical", "Sci-Fi & Fantasy": "Ciencia ficción",
            "Action & Adventure": "Acción", "War & Politics": "Bélico", "Kids": "Infantil"}
DX_EXPLORAR = "https://playmax.mx/explorar.php?tipo%5B%5D={tipo}&generos%5B%5D={id}"  # tipo: 1 series, 2 películas


def generos_dixmax():
    """Géneros y temas del explorador de Dixmax: {nombre en minúsculas: id}. Se leen de su página una vez al mes."""
    import html
    import time
    import urllib.request
    from .config import cache_json, save_cache
    c = cache_json("dx_generos.json", {})
    if c.get("g") and time.time() - c.get("t", 0) < 30 * 86400:
        return c["g"]
    try:
        req = urllib.request.Request("https://playmax.mx/explorar.php", headers={"User-Agent": "Mozilla/5.0"})
        pagina = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")
        g = {}
        for i, nom in re.findall(r'<div class="sel(?: gen)?" value="(\d+)">([^<]+)</div>', pagina):
            g.setdefault(html.unescape(nom).strip().lower(), int(i))
        if g:
            save_cache("dx_generos.json", {"t": time.time(), "g": g})
            return g
    except Exception:
        pass
    return c.get("g") or {}


# géneros de AniList (los únicos que filtra su buscador como género) y cómo se llaman en inglés de TMDB
AL_GENEROS = {"Action", "Adventure", "Comedy", "Drama", "Ecchi", "Fantasy", "Horror", "Mahou Shoujo", "Mecha", "Music",
              "Mystery", "Psychological", "Romance", "Sci-Fi", "Slice of Life", "Sports", "Supernatural", "Thriller"}
AL_ALIAS = {"Science Fiction": "Sci-Fi", "Sci-Fi & Fantasy": "Sci-Fi", "Action & Adventure": "Action", "Musical": "Music"}


def _romaji(nombre):
    """Otras formas de escribir un nombre japonés como lo hace AniList: «Tetsuro Araki» → «Tetsurou Araki»,
    «Shin'ichirō Watanabe» → «Shinichirou Watanabe», «Yosuke» → «Yousuke», «Ryunosuke» → «Ryuunosuke»."""
    base = nombre.replace("ō", "ou").replace("ū", "uu").replace("'", "").replace("’", "")
    fin = " ".join(re.sub(r"o$", "ou", w) for w in base.split())  # Tetsuro, Goro, Shinichiro
    out = [base, fin]
    for v in (base, fin):  # una vocal larga cada vez: Yosuke → Yousuke, Koichi → Kouichi, Ryunosuke → Ryuunosuke
        for m in re.finditer(r"(?i)(?<=[kgsztdnhbpmyrj])o(?=[^aeou ]|$)|(?<=[yY])u(?=[^aeou ])", v):
            out.append(v[:m.start()] + ("ou" if m.group() in "oO" else "uu") + v[m.end():])
    # y todas a la vez (Yuichiro → Yuuichirou)
    out.append(re.sub(r"(?i)(?<=[kgsztdnhbpmyrj])o(?=[^aeou ]|$)", "ou", re.sub(r"(?<=[yY])u(?=[^aeou ])", "uu", fin)))
    return [v for v in dict.fromkeys(out) if v != nombre][:8]


def anilist_ids(estudios=(), personas=()):
    """Ids de AniList de estudios y personas (actores de doblaje, dirección) por su nombre, para enlazar a su página
    (anilist.co/studio/ID, /staff/ID) y no a una búsqueda. Guardados para siempre; 0 = no está en AniList."""
    from . import anilist
    from .config import cache_json, save_cache
    c = cache_json("al_ids.json", {"st": {}, "sf": {}})
    falta = [("st", n) for n in dict.fromkeys(estudios) if n and n not in c["st"]] + \
            [("sf", n) for n in dict.fromkeys(personas) if n and n not in c["sf"]]
    def uno(t, n):
        """Id de un estudio o persona; 0 si AniList no lo tiene. Sin red: excepción (y no se guarda nada)."""
        try:
            x = anilist.gql(f"query($q:String){{x:{'Studio' if t == 'st' else 'Staff'}(search:$q){{id}}}}", {"q": n}, con_token=False)
            return (x.get("x") or {}).get("id") or 0
        except Exception as e:
            if "Not Found" in str(e):
                return 0
            raise
    try:
        for k in range(0, len(falta), 15):  # de 15 en 15 en una sola consulta
            trozo = falta[k:k + 15]
            q = "query(" + ",".join(f"$q{i}:String" for i in range(len(trozo))) + "){" + "".join(
                f"x{i}:{'Studio' if t == 'st' else 'Staff'}(search:$q{i}){{id}}" for i, (t, _) in enumerate(trozo)) + "}"
            try:
                r = anilist.gql(q, {f"q{i}": n for i, (_, n) in enumerate(trozo)}, con_token=False) or {}
                for i, (t, n) in enumerate(trozo):
                    c[t][n] = (r.get(f"x{i}") or {}).get("id") or 0
            except Exception as e:  # alguno que AniList no encuentra hace fallar la consulta entera: uno a uno
                if "Not Found" not in str(e):
                    raise
                for t, n in trozo:
                    c[t][n] = uno(t, n)
        # las personas que no salen: con otra romanización (una vez; -1 = tampoco así)
        for n in [n for t, n in falta if t == "sf" and c["sf"].get(n) == 0]:
            c["sf"][n] = next((i for v in _romaji(n) if (i := uno("sf", v))), -1)
        # estudios: sin «Films», «Studio»… («CoMix Wave Films» en AniList es «CoMix Wave»)
        for n in [n for t, n in falta if t == "st" and c["st"].get(n) == 0]:
            v = re.sub(r"(?i)\s+(films?|studios?|animation|pictures|inc\.?|co\.?,? ltd\.?)$", "", n)
            c["st"][n] = (uno("st", v) if v != n else 0) or -1
    except Exception:  # sin red: lo que se haya encontrado; lo demás se busca la próxima vez
        c = {t: {n: v for n, v in d.items() if v} if t in ("st", "sf") else d for t, d in c.items()}
        c["st"] = {n: v for n, v in c["st"].items() if v}
    if falta:
        save_cache("al_ids.json", c)
    return c


# géneros de series de TMDB (los de Serializd): su página es /genre/<Nombre>-<id>
SZ_GENEROS = {"Action & Adventure": 10759, "Animation": 16, "Comedy": 35, "Crime": 80, "Documentary": 99, "Drama": 18,
              "Family": 10751, "Kids": 10762, "Mystery": 9648, "News": 10763, "Reality": 10764, "Sci-Fi & Fantasy": 10765,
              "Soap": 10766, "Talk": 10767, "War & Politics": 10768, "Western": 37}


def _llano(nombre):
    return unicodedata.normalize("NFKD", nombre or "").encode("ascii", "ignore").decode().lower().replace(".", "").strip()


def serializd_personas(pedidos):
    """{nombre: [tmdb de series donde sale]} → {nombre: id de TMDB}, mirando el reparto de esas series en Serializd
    (su página de la persona es serializd.com/credits/<id>). Los repartos se guardan para siempre."""
    from .config import cache_json, save_cache
    c = cache_json("sz_reparto.json", {})
    faltan = [str(t) for t in dict.fromkeys(t for ts in pedidos.values() for t in ts) if str(t) not in c]
    if faltan:
        from .serializd import Serializd
        z = Serializd()
        for t in faltan[:200]:
            try:
                st, d = z._call("GET", f"/show/{t}/cast")
            except Exception:
                break  # sin red: la próxima vez
            if st == 200 and isinstance(d, dict):
                c[t] = {_llano(x["name"]): x["id"] for x in d.get("castList") or [] if x.get("name") and x.get("id")}
            elif st == 404:
                c[t] = {}
        save_cache("sz_reparto.json", c)
    out = {}
    for n, ts in pedidos.items():
        i = next((c[str(t)][_llano(n)] for t in ts if _llano(n) in (c.get(str(t)) or {})), None)
        if i:
            out[n] = i
    return out


def serializd_buscar(nombres):
    """Id de TMDB de cada persona por su nombre con el buscador de Serializd (sin cuenta); 0 = no está. Guardado."""
    from .config import cache_json, save_cache
    from .serializd import Serializd
    c = cache_json("sz_personas.json", {})
    faltan = [n for n in dict.fromkeys(nombres) if n and n not in c]
    if faltan:
        z = Serializd()
        for n in faltan[:150]:
            try:
                st, d = z._call("GET", "/search/people?page=1&search_query=" + quote(n))
            except Exception:
                break  # sin red: la próxima vez
            if st != 200 or not isinstance(d, dict):
                continue
            c[n] = next((x["id"] for x in d.get("results") or [] if _llano(x.get("name")) == _llano(n)), 0)
        save_cache("sz_personas.json", c)
    return {n: c[n] for n in nombres if c.get(n)}


def dixmax_personas(pedidos):
    """{nombre: [ids de fichas de Dixmax donde sale]} → {nombre: url de su página en Dixmax} (playmax.mx/<nombre>-p<id>),
    mirando el reparto y la dirección de esas fichas. Guardado para siempre (0 = no sale)."""
    from .config import cache_json, dixmax_api, save_cache
    c = cache_json("dx_personas.json", {})
    faltan = {n: ids for n, ids in pedidos.items() if n not in c and ids}
    if faltan and dixmax_api():
        from .dixmax_api import Dixmax
        api, vistas = Dixmax(), {}
        for n, ids in list(faltan.items())[:120]:
            for fid in ids[:2]:
                if fid not in vistas:
                    try:
                        crew = api.ficha(fid)["info"].get("crew") or []
                    except Exception:
                        crew = None
                    vistas[fid] = {_llano(p["name"]): p["id"] for g in crew or [] for p in g.get("persons") or []
                                   if p.get("name") and p.get("id")} if crew is not None else None
                if vistas[fid] is None:
                    break  # sin red: la próxima vez
                if _llano(n) in vistas[fid]:
                    c[n] = vistas[fid][_llano(n)]
                    break
            else:
                c.setdefault(n, 0)
        save_cache("dx_personas.json", c)
    return {n: f"https://playmax.mx/{slug(n)}-p{c[n]}" for n in pedidos if c.get(n)}


def slug(nombre):
    """Como hace Letterboxd: sin tildes, minúsculas, lo que no es letra o número → guion ("Bong Joon-ho" → bong-joon-ho)."""
    s = unicodedata.normalize("NFKD", nombre or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " ").replace("'", "").replace("’", "").replace(".", "")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


class Enlaces:
    def __init__(self, lb_user, generos_es, idiomas_es):
        self.lb = f"https://letterboxd.com/{quote(lb_user)}/films/" if lb_user else None
        self.gen_en, self.idi = {}, {}
        for en, es in generos_es.items():
            self.gen_en.setdefault(es, en)  # "Ciencia ficción" → "Science Fiction" (el primero: los de pelis van antes)
        for code, es in idiomas_es.items():
            self.idi.setdefault(es, code)  # "japonés" → "ja"
        self.peli, self.serie, self.anime = {}, {}, {}  # título mostrado → url
        self.rutas = {}  # "d<nombre>" / "a…" / "s…" → ruta real de Letterboxd ("studio/paramount-1"), de las fichas
        self.sagas = {}  # nombre de la saga → su página de Letterboxd ("the-lord-of-the-rings-collection")
        self.slugs = {}  # ISO → {slug de país de Letterboxd: nº de pelis} (Rusia: russia y ussr)
        self._dx = None  # géneros y temas de Dixmax (se leen al primer uso)
        self.anime_pelis = False  # estadísticas de solo anime: las pelis enlazan también a AniList
        self.serie_tmdb = {}  # título de la serie → tmdb (para las personas de Serializd)
        self.dx_ficha = {}  # título (peli o serie) → id de su ficha de Dixmax (para las personas de Dixmax)
        self.con_dx = True  # hay fichas de Dixmax: lo general (géneros) enlaza a su explorador

    def ficha(self, lb, vista=True):
        """Apunta lo que trae la ficha de Letterboxd de una peli (metadatos.paises_letterboxd). Para elegir el nombre
        del país al enlazar cuentan sobre todo las vistas: tu página de un país solo enseña pelis vistas."""
        from .paises import iso_letterboxd
        for k, v in (lb.get("n") or {}).items():
            self.rutas.setdefault(k, v)
        for sl in lb.get("p") or []:
            iso = iso_letterboxd(sl)
            if iso:
                d = self.slugs.setdefault(iso, {})
                d[sl] = d.get(sl, 0) + (1000 if vista else 1)

    def dixmax(self, nombre, tipo):
        """El explorador de Dixmax con ese género o tema (tipo 1 = series, 2 = películas); None si Dixmax no lo tiene."""
        if self._dx is None:
            self._dx = generos_dixmax()
        i = self._dx.get(DX_ALIAS.get(nombre, nombre).lower())
        return DX_EXPLORAR.format(tipo=tipo, id=i) if i else None

    def _persona(self, tipo, nombre):
        """Tus pelis con ese director/actor/estudio: la ruta real de la ficha o, si no está, la adivinada."""
        ruta = self.rutas.get({"director": "d", "actor": "a", "studio": "s"}[tipo] + nombre) or f"{tipo}/{slug(nombre)}"
        return self._lb(f"with/{ruta}/")

    def _lb(self, filtro):
        """Tus pelis con ese filtro ("country/uk/", "with/director/x/"…) o, sin usuario, la página general."""
        if self.lb:
            return self.lb + filtro
        general = re.sub(r"^with/", "", filtro)
        return "https://letterboxd.com/" + (general if general.split("/")[0] in ("director", "actor", "studio") else "films/" + general)

    # ---------- películas ----------
    def pais_peli(self, iso):
        """El nombre que más usan tus pelis vistas de ese país (Rusia → ussr si solo has visto pelis soviéticas); a
        igualdad, el actual."""
        vistos, actual = self.slugs.get(iso) or {}, slug_letterboxd(iso)
        s = max(vistos, key=lambda x: (vistos[x], x == actual)) if vistos else actual
        return self._lb(f"country/{s}/") if s else None

    def genero_peli(self, es):
        en = self.gen_en.get(es, es)
        return self._lb(f"genre/{slug(en)}/")

    def idioma_peli(self, es):
        code = self.idi.get(es)
        return self._lb(f"language/{LB_IDIOMAS[code]}/") if code in LB_IDIOMAS else None

    # ---------- anime ----------
    @staticmethod
    def pais_anime(iso):
        return f"https://anilist.co/search/anime?country={iso}" if iso in ("JP", "CN", "KR", "TW") else None

    def genero_anime(self, es, pelis=False):
        """El buscador de AniList con ese género (solo si es un género de AniList); pelis: solo las películas."""
        en = self.gen_en.get(es, es)
        en = AL_ALIAS.get(en, en)
        if en not in AL_GENEROS:
            return None
        return "https://anilist.co/search/anime?genres=" + quote(en) + ("&format=MOVIE" if pelis else "")

    def genero_serializd(self, es):
        en = self.gen_en.get(es, es)
        en = {"Science Fiction": "Sci-Fi & Fantasy", "Fantasy": "Sci-Fi & Fantasy", "Action": "Action & Adventure",
              "Adventure": "Action & Adventure", "War": "War & Politics"}.get(en, en)
        return f"https://www.serializd.com/genre/{quote(en.replace(' ', '-'), safe='')}-{SZ_GENEROS[en]}" if en in SZ_GENEROS else None

    @staticmethod
    def nanogenero(nombre, i):
        limpio = re.sub(r"^[^\w]+", "", nombre).strip()
        return f"https://www.serializd.com/nanogenre/{quote(limpio.replace(' ', '-'), safe='')}-{i}"

    def tema_web(self, web, d, pelis=False):
        """La etiqueta en la web de la vista: Dixmax, su explorador; Serializd, el nanogénero; AniList, la etiqueta."""
        if web == "dx":
            return self.dixmax(d["k"], 2 if pelis else 1)
        if web == "sz":
            return self.nanogenero(d["k"], d["sz"]) if d.get("sz") else None
        if web == "al":
            return "https://anilist.co/search/anime?genres=" + quote(d["k"]) + ("&format=MOVIE" if pelis else "")

    def genero_web(self, web, k, pelis):
        """El género en la web de la vista (cada una con sus géneros)."""
        if web == "dx":
            return self.dixmax(k, 2 if pelis else 1)
        if web == "lb":
            return self.genero_peli(k) if pelis else None
        if web == "al":
            return self.genero_anime(k, pelis)
        if web == "sz":
            return None if pelis else self.genero_serializd(k)

    def enlazar(self, tipos):
        """Añade "u" (url) a cada dato de los bloques que se puedan enlazar. Columnas: [etiqueta, n, url]."""
        P = {  # películas: id del bloque → url de cada dato
            "dir": lambda k: self._persona("director", k), "favdir": lambda k: self._persona("director", k),
            "mejordir": lambda k: self._persona("director", k), "dirpct": lambda k: self._persona("director", k),
            "cast": lambda k: self._persona("actor", k), "est": lambda k: self._persona("studio", k),
            "gen": self.genero_peli, "favgen": self.genero_peli, "idi": self.idioma_peli,
            "anio": lambda k: self._lb(f"diary/for/{k}/") if self.lb else None,
            "dec": lambda k: self._lb(f"decade/{k}/"),
            "notas": lambda k: self._lb(f"rated/{int(k) / 2:g}/") if self.lb else None,
        }
        # AniList: la página del estudio o de la persona (sus ids, buscados una vez)
        nombres = {"st": [], "sf": []}
        for tipo, t in tipos.items():
            for b in t["bloques"]:
                if tipo == "anime" and b["id"] in ("rep", "dir", "red") or self.anime_pelis and tipo == "pelis" and \
                        b["id"] in ("dir", "cast", "favdir", "mejordir", "dirpct", "est"):
                    nombres["st" if b["id"] in ("red", "est") else "sf"] += [d["k"] for d in b["datos"] if isinstance(d, dict)]
        ids = anilist_ids(nombres["st"], nombres["sf"]) if nombres["st"] or nombres["sf"] else {"st": {}, "sf": {}}
        staff = lambda k: f"https://anilist.co/staff/{ids['sf'][k]}" if (ids["sf"].get(k) or 0) > 0 else None  # noqa: E731
        estudio = lambda k: f"https://anilist.co/studio/{ids['st'][k]}" if (ids["st"].get(k) or 0) > 0 else None  # noqa: E731
        tmdb = lambda k: "https://www.themoviedb.org/search/person?query=" + quote(k)  # noqa: E731
        # Serializd: la página de la persona (su id de TMDB, del reparto de las series donde sale)
        pedidos = {}
        for tipo, t in tipos.items():
            if tipo in ("series", "anime"):
                for b in t["bloques"]:
                    if b["id"] == "rep":
                        for d in b["datos"]:
                            if isinstance(d, dict):
                                ts = [self.serie_tmdb[e] for e in d.get("e") or [] if e in self.serie_tmdb]
                                if ts:
                                    pedidos[d["k"]] = ts
        try:
            sz_id = serializd_personas(pedidos) if pedidos else {}
            # directores (y el reparto que no sale en el de sus series): con el buscador de Serializd
            otros = [d["k"] for tipo, t in tipos.items() if tipo in ("series", "anime") for b in t["bloques"]
                     if b["id"] in ("rep", "dir") for d in b["datos"] if isinstance(d, dict) and d["k"] not in sz_id]
            sz_id.update(serializd_buscar(otros) if otros else {})
        except Exception:
            sz_id = {}
        # Dixmax: la página de la persona (su id, de la ficha de una peli o serie donde sale)
        PERS = ("dir", "cast", "favdir", "mejordir", "dirpct", "rep")
        ped_dx = {}
        for tipo, t in tipos.items():
            for b in t["bloques"]:
                if b["id"] in PERS:
                    for d in b["datos"]:
                        if isinstance(d, dict):
                            fs = [self.dx_ficha[e] for e in d.get("e") or [] if e in self.dx_ficha]
                            ped_dx.setdefault(d["k"], [])
                            ped_dx[d["k"]] += [i for i in fs if i not in ped_dx[d["k"]]]
        try:
            dx_per = dixmax_personas({k: v for k, v in ped_dx.items() if v}) if self.con_dx else {}
        except Exception:
            dx_per = {}
        S = {"rep": tmdb, "dir": tmdb}
        A = {"rep": staff, "dir": staff,
             "red": estudio, "gen": self.genero_anime}
        for tipo, t in tipos.items():
            reglas = P if tipo == "pelis" else A if tipo == "anime" else S
            titulos = {"pelis": self.peli, "series": self.serie, "anime": self.anime}[tipo]
            for b in t["bloques"]:
                f = reglas.get(b["id"])
                if b.get("pw"):  # cada web con sus datos (géneros, etiquetas): sus enlaces
                    pelis = tipo == "pelis"
                    tema = b["id"] == "temas"
                    for w, x in b["pw"].items():
                        for d in x["datos"]:
                            u = self.tema_web(w, d, pelis) if tema else self.genero_web(w, d["k"], pelis)
                            if u:
                                d["u"] = u
                    general = b.get("src")
                    if tema:
                        f = lambda k, w=general, pelis=pelis: self.tema_web(w, {"k": k}, pelis) if w != "dx" or self.con_dx else None  # noqa: E731
                    else:
                        f = lambda k, w=general, pelis=pelis: self.genero_web(w, k, pelis) if w != "dx" or self.con_dx else None  # noqa: E731
                for i, d in enumerate(b["datos"]):
                    if isinstance(d, dict):
                        if d.get("u"):  # ya trae el suyo (sagas)
                            continue
                        u = f(d["k"]) if f else titulos.get(d["k"]) if b.get("forma") != "barras" else None
                        if u:
                            d["u"] = u
                        # "uw": la página de otra web para su vista por web (si la tiene): Dixmax, su explorador;
                        # AniList (pelis de anime), su género, estudio o persona
                        uw = {}
                        if tipo == "pelis" and self.anime_pelis:
                            uw["al"] = (estudio(d["k"]) if b["id"] == "est" else
                                        staff(d["k"]) if b["id"] in ("dir", "cast", "favdir", "mejordir", "dirpct") else None)
                        if b["id"] in PERS and dx_per.get(d["k"]):
                            uw["dx"] = dx_per[d["k"]]
                        if tipo in ("series", "anime") and b["id"] in ("rep", "dir") and sz_id.get(d["k"]):
                            uw["sz"] = f"https://www.serializd.com/credits/{sz_id[d['k']]}"
                        uw = {w: v for w, v in uw.items() if v}
                        if uw:
                            d["uw"] = uw
                    elif f:  # columnas
                        u = f(d[0])
                        if u:
                            b["datos"][i] = [d[0], d[1], u]
