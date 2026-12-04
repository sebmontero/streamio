#!/usr/bin/env python3
"""Sube un export de Bingers a Trakt sin duplicar lo que ya esta.

Por defecto es una PRUEBA: no escribe nada en Trakt y deja un reporte CSV.
Solo sube si agregas --subir.

  python bingers_a_trakt.py CARPETA                 # prueba (sin login: no revisa duplicados)
  python bingers_a_trakt.py --auth-start            # login, paso 1
  python bingers_a_trakt.py --auth-code CODIGO      # login, paso 2
  python bingers_a_trakt.py CARPETA                 # prueba con login: ya revisa duplicados
  python bingers_a_trakt.py CARPETA --subir         # carga real

Opciones: --solo vistos|ratings|watchlist|listas   --reporte ARCHIVO.csv
Solo usa la libreria estandar de Python 3.8+.
"""
import argparse, base64, csv, hashlib, json, os, secrets, sys, time, urllib.parse, urllib.request, urllib.error

CLIENT_ID = os.environ.get("TRAKT_CLIENT_ID", "")  # Client ID de tu app de Trakt (trakt.tv/oauth/applications)
if not CLIENT_ID:
    sys.exit("Falta la variable de entorno TRAKT_CLIENT_ID")
REDIRECT = "urn:ietf:wg:oauth:2.0:oob"
API = "https://api.trakt.tv"
CHUNK = 500
STATE = os.path.expanduser("~/.bingers_trakt_state.json")
CACHE = os.path.expanduser("~/.bingers_trakt_ids.json")


# ---------------------------------------------------------------- utilidades
def rows(folder, name):
    p = os.path.join(folder, name)
    if not os.path.exists(p):
        return []
    with open(p, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def tid(r):
    v = (r.get("tmdb_id") or "").strip()
    return int(v) if v.isdigit() else None


def call(method, path, token=None, body=None, ok404=False):
    h = {"Content-Type": "application/json", "trakt-api-version": "2", "trakt-api-key": CLIENT_ID,
         "User-Agent": "bingers-a-trakt/2.0"}
    if token:
        h["Authorization"] = "Bearer " + token
    data = json.dumps(body).encode() if body is not None else None
    for _ in range(6):
        req = urllib.request.Request(API + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                t = r.read().decode()
                return json.loads(t) if t else {}
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(int(e.headers.get("Retry-After", "5")) + 1); continue
            if e.code in (502, 503, 504):
                time.sleep(10); continue
            if e.code == 404 and ok404:
                return None
            raise SystemExit(f"Error {e.code} en {path}: {e.read().decode()[:300]}")
    raise SystemExit("Demasiados reintentos")


def chunks(l, n=CHUNK):
    for i in range(0, len(l), n):
        yield l[i:i + n]


def load(p, default):
    try:
        return json.load(open(p))
    except (OSError, ValueError):
        return default


# ---------------------------------------------------------------- login
def pkce():
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    q = urllib.parse.urlencode({"response_type": "code", "client_id": CLIENT_ID, "redirect_uri": REDIRECT,
                                "code_challenge": challenge, "code_challenge_method": "S256"})
    return verifier, "https://trakt.tv/oauth/authorize?" + q


def auth_start():
    verifier, url = pkce()
    st = load(STATE, {}); st["verifier"] = verifier
    json.dump(st, open(STATE, "w"))
    print("Abre y autoriza:\n" + url + "\nDespues: python bingers_a_trakt.py --auth-code CODIGO")


def auth_finish(code):
    code = code.strip()
    if "code=" in code:
        code = urllib.parse.parse_qs(urllib.parse.urlparse(code).query)["code"][0]
    st = load(STATE, {})
    tok = call("POST", "/oauth/token", body={"grant_type": "authorization_code", "code": code,
               "client_id": CLIENT_ID, "redirect_uri": REDIRECT, "code_verifier": st["verifier"]})
    st["token"] = tok["access_token"]
    json.dump(st, open(STATE, "w"))
    print("Sesion iniciada.")


def saved_token():
    # En GitHub Actions el token viene como secreto (TRAKT_ACCESS_TOKEN); en tu computador, del archivo de sesion.
    return os.environ.get("TRAKT_ACCESS_TOKEN") or load(STATE, {}).get("token")


def login_interactive():
    if not sys.stdin.isatty():
        raise SystemExit("Sin sesion de Trakt y sin terminal interactiva: define TRAKT_ACCESS_TOKEN.")
    verifier, url = pkce()
    print("\n1) Abre este enlace, inicia sesion y autoriza:\n\n   " + url)
    print("\n2) Pega aqui el codigo (o la URL completa):")
    code = input("> ").strip()
    if "code=" in code:
        code = urllib.parse.parse_qs(urllib.parse.urlparse(code).query)["code"][0]
    tok = call("POST", "/oauth/token", body={"grant_type": "authorization_code", "code": code,
               "client_id": CLIENT_ID, "redirect_uri": REDIRECT, "code_verifier": verifier})
    st = load(STATE, {}); st["token"] = tok["access_token"]; json.dump(st, open(STATE, "w"))
    return tok["access_token"]


# ---------------------------------------------------------------- IDs exactos
class Resolver:
    """Traduce TMDB -> Trakt con busqueda tipada (movie/show), con cache en disco."""

    def __init__(self):
        self.cache = load(CACHE, {})
        self.n = 0

    def get(self, kind, tmdb):
        k = f"{kind}:{tmdb}"
        if k not in self.cache:
            r = call("GET", f"/search/tmdb/{tmdb}?type={kind}&extended=full", ok404=True) or []
            hit = next((x[kind] for x in r if x.get("type") == kind and x[kind]["ids"].get("tmdb") == tmdb), None)
            self.cache[k] = None if not hit else {"trakt": hit["ids"]["trakt"], "title": hit.get("title"),
                                                  "year": hit.get("year"), "released": hit.get("released") or hit.get("first_aired")}
            self.n += 1
            if self.n % 50 == 0:
                print(f"   ...{self.n} titulos consultados"); self.save()
            time.sleep(0.35)
        return self.cache[k]

    def save(self):
        json.dump(self.cache, open(CACHE, "w"))


# ---------------------------------------------------------------- historial
def fechas(r):
    """Una fecha por cada vez visto. Sin fecha -> 'released' (fecha de estreno), nunca 'hoy'."""
    first = (r.get("first_watched_at") or "").strip()
    last = (r.get("last_watched_at") or "").strip() or first
    first = first or last
    n = int(r["plays"]) if (r.get("plays") or "").strip().isdigit() else 1
    n = max(n, 1)
    if not last:
        return ["released"] * n
    if n == 1:
        return [last]
    return [first] + [last] * (n - 1)


def ya_vistos(token):
    """Lo que Trakt ya tiene como visto, por trakt id: {('movie',id): plays, ('ep',show,s,e): plays}."""
    out = {}
    for x in call("GET", "/sync/watched/movies", token) or []:
        out[("movie", x["movie"]["ids"]["trakt"])] = x.get("plays", 1)
    for x in call("GET", "/sync/watched/shows", token) or []:
        sid = x["show"]["ids"]["trakt"]
        for s in x.get("seasons", []):
            for e in s.get("episodes", []):
                out[("ep", sid, s["number"], e["number"])] = e.get("plays", 1)
    return out


def filas_desde_base(path):
    """Lee base/vistas.csv (un evento por vista, con revisiones) y lo agrupa como filas de watches.csv.
    Evento sin fecha -> 'released'. Los eventos con fecha se suben tal cual."""
    g = {}
    for r in rows(os.path.dirname(path) or ".", os.path.basename(path)):
        if r.get("fuente") == "trakt":
            continue  # ya vino de Trakt: no se vuelve a subir
        k = (r["tipo"], r["tmdb_id"], r.get("temporada", ""), r.get("episodio", ""))
        d = g.setdefault(k, {"type": r["tipo"], "title": r["titulo"], "tmdb_id": r["tmdb_id"],
                             "season_number": r.get("temporada", ""), "episode_number": r.get("episodio", ""),
                             "_fechas": []})
        d["_fechas"].append((r.get("visto_en") or "").strip())
    for d in g.values():
        con = sorted(f for f in d["_fechas"] if f)
        d["_fechas"] = con + ["released"] * (len(d["_fechas"]) - len(con))
    return list(g.values())


def plan_historial(folder, res, existentes, reporte, vistas_base=None):
    movies, shows = [], {}
    cuenta = {"subir": 0, "ya_en_trakt": 0, "no_encontrado": 0, "sin_id": 0}
    for r in (filas_desde_base(vistas_base) if vistas_base else rows(folder, "watches.csv")):
        i = tid(r)
        tipo = r.get("type")
        base = [tipo, r.get("title"), i, r.get("season_number"), r.get("episode_number")]
        if not i or tipo not in ("movie", "episode"):
            cuenta["sin_id"] += 1; reporte.writerow(base + ["", "", "", "", "sin_id"]); continue
        kind = "movie" if tipo == "movie" else "show"
        hit = res.get(kind, i) if res else {"trakt": None, "title": "", "year": ""}
        if res and not hit:
            cuenta["no_encontrado"] += 1; reporte.writerow(base + ["", "", "", "", "no_encontrado"]); continue
        fs = r.get("_fechas") or fechas(r)
        if tipo == "movie":
            key = ("movie", hit["trakt"])
        else:
            key = ("ep", hit["trakt"], int(r["season_number"]), int(r["episode_number"]))
        ya = existentes.get(key, 0) if existentes is not None else 0
        faltan = fs[ya:] if ya < len(fs) else []
        estado = "subir" if faltan else "ya_en_trakt"
        cuenta[estado] += 1
        reporte.writerow(base + [hit["trakt"] or "", hit["title"], hit["year"], " ".join(faltan), estado])
        if not faltan:
            continue
        ids = {"trakt": hit["trakt"]} if hit["trakt"] else {"tmdb": i}
        if tipo == "movie":
            movies += [{"ids": ids, "watched_at": f} for f in faltan]
        else:
            sh = shows.setdefault(json.dumps(ids), {})
            sh.setdefault(int(r["season_number"]), []).extend(
                {"number": int(r["episode_number"]), "watched_at": f} for f in faltan)
    sh = [{"ids": json.loads(k), "seasons": [{"number": s, "episodes": e} for s, e in ss.items()]}
          for k, ss in shows.items()]
    return movies, sh, cuenta


def send(label, token, path, key, items, subir):
    print(f"{label}: {len(items)} elementos" + ("" if subir else " (prueba, no se sube)"))
    if not subir or not items:
        return
    for c in chunks(items, 100 if key == "shows" else CHUNK):
        r = call("POST", path, token, {key: c})
        nf = {k: v for k, v in (r.get("not_found") or {}).items() if v}
        print("   ->", json.dumps(r.get("added") or r)[:200], "| no encontrados:", json.dumps(nf)[:300] if nf else "0")
        time.sleep(1.2)


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("carpeta", nargs="?", default=".")
    ap.add_argument("--auth-start", action="store_true")
    ap.add_argument("--auth-code")
    ap.add_argument("--subir", action="store_true", help="carga REAL en Trakt (sin esto, solo prueba)")
    ap.add_argument("--dry-run", action="store_true", help="prueba (es el modo por defecto)")
    ap.add_argument("--sin-red", action="store_true", help="prueba sin conectarse a Trakt (solo cuenta filas)")
    ap.add_argument("--solo", choices=["vistos", "ratings", "watchlist", "listas"])
    ap.add_argument("--reporte", default="reporte_trakt.csv")
    ap.add_argument("--vistas-base", help="usar base/vistas.csv (con revisiones y fechas corregidas) en vez de datos/watches.csv")
    a = ap.parse_args()
    if a.auth_start:
        return auth_start()
    if a.auth_code:
        return auth_finish(a.auth_code)
    if a.subir and a.dry_run:
        raise SystemExit("Usa --subir o --dry-run, no ambos.")
    subir = a.subir and not a.sin_red
    todo = lambda x: a.solo in (None, x)

    token = None if a.sin_red else saved_token()
    if subir and not token:
        token = login_interactive()
    print("MODO:", "CARGA REAL" if subir else "PRUEBA (no se escribe nada en Trakt)")
    if not token and not a.sin_red:
        print("Aviso: sin sesion iniciada no puedo ver lo que ya tienes en Trakt; "
              "inicia sesion con --auth-start para revisar duplicados.")

    res = None if a.sin_red else Resolver()
    try:
        if todo("vistos"):
            existentes = ya_vistos(token) if token else None
            if existentes is not None:
                print(f"Ya en Trakt: {len(existentes)} peliculas/episodios vistos")
            with open(a.reporte, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["tipo", "titulo_bingers", "tmdb", "temporada", "episodio",
                            "trakt_id", "titulo_trakt", "anio_trakt", "fechas_a_subir", "estado"])
                movies, shows, cuenta = plan_historial(a.carpeta, res, existentes, w, a.vistas_base)
            print("Historial:", ", ".join(f"{k}={v}" for k, v in cuenta.items()), f"(detalle en {a.reporte})")
            send("Peliculas vistas (registros)", token, "/sync/history", "movies", movies, subir)
            send("Series con episodios por subir", token, "/sync/history", "shows", shows, subir)

        if todo("ratings"):
            mv, ep_shows = [], {}
            for r in rows(a.carpeta, "ratings.csv"):
                i, rt = tid(r), (r.get("rating") or "").strip()
                if not i or not rt.isdigit():
                    continue
                rating = int(rt) * 2  # Bingers 1-5, Trakt 1-10 (volver a poner un rating no duplica)
                if r["type"] == "movie":
                    mv.append({"ids": {"tmdb": i}, "rating": rating})
                elif r["type"] == "episode":
                    ep_shows.setdefault(i, {}).setdefault(int(r["season_number"]), []).append(
                        {"number": int(r["episode_number"]), "rating": rating})
            sh = [{"ids": {"tmdb": i}, "seasons": [{"number": s, "episodes": e} for s, e in ss.items()]}
                  for i, ss in ep_shows.items()]
            send("Ratings peliculas", token, "/sync/ratings", "movies", mv, subir)
            send("Ratings episodios", token, "/sync/ratings", "shows", sh, subir)

        if todo("watchlist"):
            wm, ws = [], []
            for r in rows(a.carpeta, "library.csv"):
                i = tid(r)
                if i and r.get("list_status") == "for_later":
                    (wm if r["type"] == "movie" else ws).append({"ids": {"tmdb": i}})
            send("Watchlist peliculas", token, "/sync/watchlist", "movies", wm, subir)
            send("Watchlist series", token, "/sync/watchlist", "shows", ws, subir)

        if todo("listas"):
            listas = {}
            for r in rows(a.carpeta, "lists.csv"):
                if tid(r):
                    listas.setdefault((r["list_name"], r.get("list_description", "")), []).append(r)
            mias = {l["name"]: l["ids"]["slug"] for l in (call("GET", "/users/me/lists", token) if token else [])}
            for (name, desc), items in listas.items():
                existe = name in mias
                print(f"Lista '{name}': {len(items)} elementos" + (" (ya existe, se completa)" if existe else ""))
                if not subir:
                    continue
                slug = mias[name] if existe else call("POST", "/users/me/lists", token,
                                                      {"name": name, "description": desc, "privacy": "private"})["ids"]["slug"]
                body = {"movies": [{"ids": {"tmdb": tid(r)}} for r in items if r["type"] == "movie"],
                        "shows": [{"ids": {"tmdb": tid(r)}} for r in items if r["type"] == "show"]}
                call("POST", f"/users/me/lists/{slug}/items", token, body)  # repetir items no duplica
                time.sleep(1.2)
    finally:
        if res:
            res.save()
    print("\nListo." if subir else "\nPrueba terminada, no se subio nada. Para cargar: agrega --subir")


if __name__ == "__main__":
    main()
