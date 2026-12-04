#!/usr/bin/env python3
"""Descarga TODO tu historial de Trakt y lo guarda como datos-trakt/historial.csv (una foto completa).
Solo lee de Trakt, nunca escribe. Necesita TRAKT_CLIENT_ID y TRAKT_ACCESS_TOKEN (variables de entorno).

Uso: python scripts/traer_de_trakt.py [datos-trakt/historial.csv]
Solo usa la biblioteca estándar de Python 3.8+.
"""
import csv, json, os, sys, time, urllib.request, urllib.error

API = "https://api.trakt.tv"
CAMPOS = ["visto_en", "tipo", "tmdb_id", "titulo", "temporada", "episodio", "trakt_evento"]


def pagina(n, cid, token):
    req = urllib.request.Request(f"{API}/sync/history?page={n}&limit=1000", headers={
        "Content-Type": "application/json", "trakt-api-version": "2", "trakt-api-key": cid,
        "Authorization": "Bearer " + token, "User-Agent": "streamio-trakt-lectura/1.0"})
    for _ in range(6):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read().decode() or "[]"), int(r.headers.get("X-Pagination-Page-Count", "1"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(int(e.headers.get("Retry-After", "5")) + 1); continue
            if e.code in (502, 503, 504):
                time.sleep(10); continue
            if e.code == 401:
                sys.exit("Trakt rechazó el token (401): venció o es incorrecto. Haz el login otra vez y actualiza el secreto TRAKT_ACCESS_TOKEN.")
            sys.exit(f"Error {e.code} de Trakt: {e.read().decode()[:200]}")
    sys.exit("Demasiados reintentos con Trakt")


def fila(x):
    f = {"visto_en": (x.get("watched_at") or "").split(".")[0].rstrip("Z") + "Z", "trakt_evento": x.get("id", "")}
    if x.get("type") == "movie":
        m = x["movie"]
        f.update(tipo="movie", tmdb_id=m["ids"].get("tmdb") or "", titulo=m.get("title", ""), temporada="", episodio="")
    elif x.get("type") == "episode":
        f.update(tipo="episode", tmdb_id=x["show"]["ids"].get("tmdb") or "", titulo=x["show"].get("title", ""),
                 temporada=x["episode"]["season"], episodio=x["episode"]["number"])
    else:
        return None
    return f


def main():
    salida = sys.argv[1] if len(sys.argv) > 1 else "datos-trakt/historial.csv"
    cid, token = os.environ.get("TRAKT_CLIENT_ID", ""), os.environ.get("TRAKT_ACCESS_TOKEN", "")
    if not cid or not token:
        sys.exit("Faltan TRAKT_CLIENT_ID y/o TRAKT_ACCESS_TOKEN")
    filas, n, total = [], 1, 1
    while n <= total:
        datos, total = pagina(n, cid, token)
        filas += [f for f in map(fila, datos) if f]
        print(f"página {n}/{total}: {len(filas)} eventos")
        n += 1
        time.sleep(0.5)
    if not filas:
        sys.exit("Trakt devolvió 0 eventos: no se sobrescribe el archivo.")
    filas.sort(key=lambda f: (f["visto_en"], str(f["trakt_evento"])))
    os.makedirs(os.path.dirname(salida) or ".", exist_ok=True)
    with open(salida, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CAMPOS, lineterminator="\n")
        w.writeheader(); w.writerows(filas)
    print(f"Guardado {salida}: {len(filas)} eventos")


if __name__ == "__main__":
    main()
