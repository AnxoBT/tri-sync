"""Enlaces de las estadísticas: al pinchar en un país, género, director, actor, década o título se abre la página de
la web que mejor lo filtra. Cada tipo con su web más fuerte:

- Películas → Letterboxd, filtrando **tu** perfil (tus pelis de ese país, género, director, actor, estudio, idioma,
  década, saga, nota o año del diario). Sin usuario de Letterboxd, la página general de ese filtro.
- Series → la ficha de Dixmax de cada serie (y de la primera serie de cada saga).
- Anime → AniList: la ficha de cada anime y su buscador por género, estudio, actor de doblaje y país.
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

    def genero_anime(self, es):
        return "https://anilist.co/search/anime?genres=" + quote(self.gen_en.get(es, es))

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
        A = {"rep": lambda k: "https://anilist.co/search/staff?search=" + quote(k),
             "red": lambda k: "https://anilist.co/search/studios?search=" + quote(k), "gen": self.genero_anime}
        for tipo, t in tipos.items():
            reglas = P if tipo == "pelis" else A if tipo == "anime" else {}
            titulos = {"pelis": self.peli, "series": self.serie, "anime": self.anime}[tipo]
            for b in t["bloques"]:
                f = reglas.get(b["id"])
                for i, d in enumerate(b["datos"]):
                    if isinstance(d, dict):
                        if d.get("u"):  # ya trae el suyo (sagas)
                            continue
                        u = f(d["k"]) if f else titulos.get(d["k"])
                        if u:
                            d["u"] = u
                    elif f:  # columnas
                        u = f(d[0])
                        if u:
                            b["datos"][i] = [d[0], d[1], u]
