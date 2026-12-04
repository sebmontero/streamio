#!/usr/bin/env python3
"""Completa base/titulos.csv con géneros, sinopsis y notas de varias fuentes -> base/metadatos.csv

Claves (variables de entorno, nunca en el repo):
  TMDB_API_KEY  obligatoria: sirve la "API Key" corta o el "API Read Access Token" largo
  OMDB_API_KEY  opcional: notas de IMDb, Rotten Tomatoes y Metacritic
  TRAKT_CLIENT_ID  opcional: nota de la comunidad de Trakt

Uso:  python scripts/enriquecer.py base            (se puede interrumpir y repetir: guarda un caché)
      python scripts/enriquecer.py base --solo 20   (prueba con 20 títulos)
      python scripts/enriquecer.py base --rehacer   (vuelve a consultar todo)
      python scripts/enriquecer.py base --notas     (solo agrega notas OMDb/Trakt a lo ya consultado; reanudable)
      python scripts/enriquecer.py base --notas --solo 20   (prueba de notas con 20 títulos)
Solo usa la biblioteca estándar de Python 3.8+.
"""
import csv, json, os, sys, time, urllib.parse, urllib.request, urllib.error
from datetime import date

CAMPOS = ["tipo", "tmdb_id", "imdb_id", "generos", "sinopsis", "paises", "idioma_original", "cadenas",
          "duracion_min", "estreno", "estado_produccion", "temporadas", "episodios_totales", "poster",
          "tmdb_nota", "tmdb_votos", "imdb_nota", "imdb_votos", "rotten_tomatoes", "metacritic",
          "trakt_nota", "trakt_votos", "consultado_en", "notas_en"]


def get(url, headers=None, espera=0.0):
    for intento in range(4):
        try:
            req = urllib.request.Request(url, headers=dict({"User-Agent": "streamio-personal"}, **(headers or {})))
            with urllib.request.urlopen(req, timeout=30) as r:
                time.sleep(espera)
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code == 429:
                time.sleep(2 + intento * 3)
                continue
            if e.code in (401, 403):
                sys.exit(f"Error {e.code} en {url.split('?')[0]}: revisa la clave.")
            time.sleep(1 + intento)
        except (urllib.error.URLError, TimeoutError):
            time.sleep(1 + intento * 2)
    return None


def tmdb(ruta, params=None):
    p = dict(params or {})
    h = {}
    clave = (os.environ.get("TMDB_TOKEN") or os.environ.get("TMDB_API_KEY") or "").strip()
    if clave.startswith("eyJ"):  # "API Read Access Token" (largo): va en la cabecera
        h["Authorization"] = "Bearer " + clave
    else:  # "API Key" (corta, 32 caracteres)
        p["api_key"] = clave
    return get("https://api.themoviedb.org/3" + ruta + "?" + urllib.parse.urlencode(p), h, 0.03)


def num(x):
    try:
        return round(float(str(x).replace(",", "")), 2)
    except (TypeError, ValueError):
        return ""


def de_tmdb(tipo, tid):
    es = tipo == "show"
    base = ("/tv/" if es else "/movie/") + str(tid)
    d = tmdb(base, {"language": "es-ES", "append_to_response": "external_ids"})
    if not d:
        return None
    sinopsis = d.get("overview") or ""
    if not sinopsis:  # sin sinopsis en español: usar la de inglés
        en = tmdb(base, {"language": "en-US"}) or {}
        sinopsis = en.get("overview") or ""
    r = {"tipo": tipo, "tmdb_id": tid,
         "imdb_id": (d.get("external_ids") or {}).get("imdb_id") or d.get("imdb_id") or "",
         "generos": "; ".join(g["name"] for g in d.get("genres", [])),
         "sinopsis": " ".join(sinopsis.split()),
         "paises": "; ".join(d.get("origin_country") or [c["iso_3166_1"] for c in d.get("production_countries", [])]),
         "idioma_original": d.get("original_language", ""),
         "cadenas": "; ".join(n["name"] for n in d.get("networks", [])) if es else "",
         "duracion_min": duracion_serie(d) if es else d.get("runtime", ""),
         "estreno": d.get("first_air_date") if es else d.get("release_date"),
         "estado_produccion": d.get("status", ""),
         "temporadas": d.get("number_of_seasons", "") if es else "",
         "episodios_totales": d.get("number_of_episodes", "") if es else "",
         "poster": ("https://image.tmdb.org/t/p/w342" + d["poster_path"]) if d.get("poster_path") else "",
         "tmdb_nota": num(d.get("vote_average")), "tmdb_votos": d.get("vote_count", "")}
    return r


def duracion_serie(d):
    """TMDB ya casi no llena episode_run_time: usar la duración del último episodio emitido."""
    if d.get("episode_run_time"):
        return d["episode_run_time"][0]
    for k in ("last_episode_to_air", "next_episode_to_air"):
        if (d.get(k) or {}).get("runtime"):
            return d[k]["runtime"]
    return ""


def buscar_por_tvdb(tvdb_id):
    """Si el ID de TMDB ya no existe, buscar la serie por su ID de TVDB."""
    if not tvdb_id:
        return None
    d = tmdb(f"/find/{tvdb_id}", {"external_source": "tvdb_id"}) or {}
    res = d.get("tv_results") or []
    return res[0]["id"] if res else None


class OmdbAgotado(Exception):
    pass


def de_omdb(imdb):
    k = (os.environ.get("OMDB_API_KEY") or "").strip()
    if not (k and imdb):
        return {}
    url = "https://www.omdbapi.com/?" + urllib.parse.urlencode({"i": imdb, "apikey": k})
    try:  # OMDb responde 401 tanto por clave inválida como por límite diario: hay que leer el mensaje
        req = urllib.request.Request(url, headers={"User-Agent": "streamio-personal"})
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read().decode("utf-8"))
        time.sleep(0.05)
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read().decode("utf-8"))
        except ValueError:
            d = {}
    except (urllib.error.URLError, TimeoutError):
        return {}
    error = (d or {}).get("Error", "")
    if "limit" in error.lower():
        raise OmdbAgotado("OMDb: se acabaron las consultas del día (1.000 en el plan gratis). Repite mañana: sigue donde quedó.")
    if "api key" in error.lower():
        sys.exit("OMDb rechaza la clave (" + error + "). Si es nueva, actívala con el enlace del correo de OMDb.")
    if not d or d.get("Response") == "False":
        return {}
    out = {"imdb_nota": num(d.get("imdbRating")) if d.get("imdbRating") != "N/A" else "",
           "imdb_votos": (d.get("imdbVotes") or "").replace(",", "").replace("N/A", "")}
    for r in d.get("Ratings", []):
        if r["Source"] == "Rotten Tomatoes":
            out["rotten_tomatoes"] = r["Value"].rstrip("%")
        elif r["Source"] == "Metacritic":
            out["metacritic"] = r["Value"].split("/")[0]
    return out


def de_trakt(tipo, imdb):
    k = os.environ.get("TRAKT_CLIENT_ID")
    if not (k and imdb):
        return {}
    d = get(f"https://api.trakt.tv/{'shows' if tipo == 'show' else 'movies'}/{imdb}/ratings",
            {"trakt-api-version": "2", "trakt-api-key": k}, 0.3)
    return {"trakt_nota": num(d.get("rating")), "trakt_votos": d.get("votes", "")} if d else {}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    carpeta = args[0] if args else "base"
    solo = int(sys.argv[sys.argv.index("--solo") + 1]) if "--solo" in sys.argv else None
    if not (os.environ.get("TMDB_API_KEY") or os.environ.get("TMDB_TOKEN")):
        sys.exit("Falta TMDB_API_KEY (o TMDB_TOKEN) en las variables de entorno.")
    with open(os.path.join(carpeta, "titulos.csv"), encoding="utf-8", newline="") as f:
        titulos = list(csv.DictReader(f))
    ruta = os.path.join(carpeta, "metadatos.csv")
    if "--notas" in sys.argv:
        return solo_notas(ruta, solo)
    hechos = {}
    if os.path.exists(ruta) and "--rehacer" not in sys.argv:
        with open(ruta, encoding="utf-8", newline="") as f:
            hechos = {(r["tipo"], r["tmdb_id"]): r for r in csv.DictReader(f)}
    pendientes = [t for t in titulos if (t["tipo"], t["tmdb_id"]) not in hechos]
    if solo:
        pendientes = pendientes[:solo]
    print(f"{len(hechos)} ya consultados, {len(pendientes)} por consultar")
    for i, t in enumerate(pendientes, 1):
        r = de_tmdb(t["tipo"], t["tmdb_id"])
        if r is None and t["tipo"] == "show":
            nuevo = buscar_por_tvdb(t.get("tvdb_id"))
            if nuevo:
                r = de_tmdb("show", nuevo)
                if r:
                    r["tmdb_id"] = t["tmdb_id"]  # se mantiene el ID de la base para poder unir
        if r is None:
            print("  no encontrado en TMDB:", t["titulo"])
            r = {"tipo": t["tipo"], "tmdb_id": t["tmdb_id"]}
        else:
            r.update(de_omdb(r["imdb_id"]))
            r.update(de_trakt(t["tipo"], r["imdb_id"]))
        r["consultado_en"] = date.today().isoformat()
        hechos[(t["tipo"], str(t["tmdb_id"]))] = {c: r.get(c, "") for c in CAMPOS}
        if i % 25 == 0 or i == len(pendientes):
            print(f"  {i}/{len(pendientes)}")
            guardar(ruta, hechos)
    guardar(ruta, hechos)
    print("Listo:", ruta)


def solo_notas(ruta, solo):
    """Agrega notas de OMDb y Trakt a metadatos.csv sin volver a consultar TMDB.
    Marca cada fila consultada en 'notas_en' para poder reanudar si se corta o se agota OMDb."""
    usa_omdb, usa_trakt = bool(os.environ.get("OMDB_API_KEY")), bool(os.environ.get("TRAKT_CLIENT_ID"))
    if not (usa_omdb or usa_trakt):
        sys.exit("Falta OMDB_API_KEY y/o TRAKT_CLIENT_ID en las variables de entorno.")
    print("Fuentes:", ", ".join(n for n, u in (("OMDb", usa_omdb), ("Trakt", usa_trakt)) if u))
    with open(ruta, encoding="utf-8", newline="") as f:
        filas = list(csv.DictReader(f))
    hechos = {(r["tipo"], r["tmdb_id"]): {c: r.get(c, "") for c in CAMPOS} for r in filas}
    falta = lambda r, c: r["imdb_id"] and not any(r[x] for x in c)
    pendientes = [r for r in hechos.values()
                  if (usa_omdb and falta(r, ("imdb_nota", "imdb_votos", "rotten_tomatoes", "metacritic"))
                      and "omdb" not in r["notas_en"])
                  or (usa_trakt and falta(r, ("trakt_nota", "trakt_votos")) and "trakt" not in r["notas_en"])]
    if solo:
        pendientes = pendientes[:solo]
    print(f"{len(pendientes)} títulos por completar")
    try:
        for i, r in enumerate(pendientes, 1):
            marcas = set(filter(None, r["notas_en"].split(";")))
            if usa_omdb and "omdb" not in marcas:
                r.update(de_omdb(r["imdb_id"]))
                marcas.add("omdb")
            if usa_trakt and "trakt" not in marcas:
                r.update(de_trakt(r["tipo"], r["imdb_id"]))
                marcas.add("trakt")
            r["notas_en"] = ";".join(sorted(marcas))
            if i % 25 == 0 or i == len(pendientes):
                print(f"  {i}/{len(pendientes)}")
                guardar(ruta, hechos)
    except OmdbAgotado as e:
        print(e)
    guardar(ruta, hechos)
    print("Listo:", ruta)


def guardar(ruta, hechos):
    filas = sorted(hechos.values(), key=lambda r: (r["tipo"], int(r["tmdb_id"])))
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS, lineterminator="\n")
        w.writeheader()
        w.writerows(filas)


if __name__ == "__main__":
    main()
