"""Países de Letterboxd (slugs de /films/country/<slug>/) ↔ código ISO del mapa.

Los países que ya no existen cuentan como el país actual que heredó su sitio (URSS → Rusia, Yugoslavia y Serbia y
Montenegro → Serbia, Checoslovaquia → Chequia, RDA y RFA → Alemania, Antillas Neerlandesas → Curazao). Es una
simplificación: una peli soviética rodada por un estudio georgiano también sale en Rusia.
"""

HISTORICOS = {"ussr": "RU", "soviet-union": "RU", "yugoslavia": "RS", "serbia-and-montenegro": "RS",
              "czechoslovakia": "CZ", "east-germany": "DE", "west-germany": "DE", "netherlands-antilles": "CW",
              "zaire": "CD", "burma": "MM"}

LETTERBOXD = {
    "afghanistan": "AF", "albania": "AL", "algeria": "DZ", "andorra": "AD", "angola": "AO", "argentina": "AR",
    "armenia": "AM", "aruba": "AW", "australia": "AU", "austria": "AT", "azerbaijan": "AZ", "bahamas": "BS",
    "bahrain": "BH", "bangladesh": "BD", "barbados": "BB", "belarus": "BY", "belgium": "BE", "belize": "BZ", "benin": "BJ",
    "bhutan": "BT", "bolivia": "BO", "bosnia-and-herzegovina": "BA", "botswana": "BW", "brazil": "BR", "bulgaria": "BG",
    "burkina-faso": "BF", "burundi": "BI", "cambodia": "KH", "cameroon": "CM", "canada": "CA", "cape-verde": "CV",
    "central-african-republic": "CF", "chad": "TD", "chile": "CL", "china": "CN", "colombia": "CO", "congo": "CG",
    "costa-rica": "CR", "cote-divoire": "CI", "ivory-coast": "CI", "croatia": "HR", "cuba": "CU", "cyprus": "CY",
    "czechia": "CZ", "czech-republic": "CZ", "democratic-republic-of-the-congo": "CD", "denmark": "DK", "djibouti": "DJ",
    "dominican-republic": "DO", "ecuador": "EC", "egypt": "EG", "el-salvador": "SV", "estonia": "EE", "ethiopia": "ET",
    "fiji": "FJ", "finland": "FI", "france": "FR", "gabon": "GA", "georgia": "GE", "germany": "DE", "ghana": "GH",
    "greece": "GR", "greenland": "GL", "guatemala": "GT", "guinea": "GN", "haiti": "HT", "honduras": "HN",
    "hong-kong": "HK", "hungary": "HU", "iceland": "IS", "india": "IN", "indonesia": "ID", "iran": "IR", "iraq": "IQ",
    "ireland": "IE", "israel": "IL", "italy": "IT", "jamaica": "JM", "japan": "JP", "jordan": "JO", "kazakhstan": "KZ",
    "kenya": "KE", "kosovo": "XK", "kuwait": "KW", "kyrgyzstan": "KG", "laos": "LA", "latvia": "LV", "lebanon": "LB",
    "liberia": "LR", "libya": "LY", "liechtenstein": "LI", "lithuania": "LT", "luxembourg": "LU", "macao": "MO",
    "macau": "MO", "madagascar": "MG", "malawi": "MW", "malaysia": "MY", "mali": "ML", "malta": "MT", "mauritania": "MR",
    "mauritius": "MU", "mexico": "MX", "moldova": "MD", "monaco": "MC", "mongolia": "MN", "montenegro": "ME",
    "morocco": "MA", "mozambique": "MZ", "myanmar": "MM", "namibia": "NA", "nepal": "NP", "netherlands": "NL",
    "new-zealand": "NZ", "nicaragua": "NI", "niger": "NE", "nigeria": "NG", "north-korea": "KP",
    "north-macedonia": "MK", "macedonia": "MK", "norway": "NO", "oman": "OM", "pakistan": "PK", "state-of-palestine": "PS",
    "palestine": "PS", "panama": "PA", "papua-new-guinea": "PG", "paraguay": "PY", "peru": "PE",
    "philippines": "PH", "poland": "PL", "portugal": "PT", "puerto-rico": "PR", "qatar": "QA", "romania": "RO",
    "russia": "RU", "russian-federation": "RU", "rwanda": "RW", "saudi-arabia": "SA", "senegal": "SN", "serbia": "RS",
    "sierra-leone": "SL", "singapore": "SG", "slovakia": "SK", "slovenia": "SI", "somalia": "SO", "south-africa": "ZA",
    "south-korea": "KR", "south-sudan": "SS", "spain": "ES", "sri-lanka": "LK", "sudan": "SD", "suriname": "SR",
    "sweden": "SE", "switzerland": "CH", "syria": "SY", "taiwan": "TW", "tajikistan": "TJ", "tanzania": "TZ",
    "thailand": "TH", "togo": "TG", "trinidad-and-tobago": "TT", "tunisia": "TN", "turkey": "TR", "turkiye": "TR",
    "turkmenistan": "TM", "uganda": "UG", "uk": "GB", "ukraine": "UA", "united-arab-emirates": "AE", "uruguay": "UY",
    "usa": "US", "uzbekistan": "UZ", "venezuela": "VE", "vietnam": "VN", "yemen": "YE", "zambia": "ZM", "zimbabwe": "ZW",
    "curacao": "CW", "bermuda": "BM", "faroe-islands": "FO",
}
_INVERSO = {}
for _s, _c in LETTERBOXD.items():
    _INVERSO.setdefault(_c, _s)  # el primero de la tabla (el nombre actual: russia, czechia…)


def iso_letterboxd(s):
    """Slug de país de Letterboxd → ISO del país actual (None si no se conoce)."""
    return HISTORICOS.get(s) or LETTERBOXD.get(s)


def slug_letterboxd(iso):
    """ISO → slug de Letterboxd para enlazar (Rusia → russia: las pelis de la URSS tienen su propia página)."""
    return _INVERSO.get(iso)
