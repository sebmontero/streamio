#!/usr/bin/env python3
"""Une el historial de Bingers y TV Time en CSV propios (fuente de verdad del repo).

Uso:
  python scripts/unir_fuentes.py --bingers datos --tvtime-json datos-tvtime/tvtime-series-2026-07-08.json \
      --tvtime-revisiones datos-tvtime/revisiones.csv --excluir datos-tvtime/excluir.csv --fechas correcciones/fechas.csv --quitar-fecha correcciones/quitar_fecha.csv --salida base

Reglas:
- Bingers es la base: todo lo que tiene entra.
- Antes de CORTE (cuando empezó Bingers), si TV Time tiene el episodio, se usa su fecha
  (Bingers importó esas fechas desde TV Time corridas varias horas).
- Episodios sin fecha en Bingers toman la de TV Time si existe.
- Las revisiones (rewatches) salen del export GDPR de TV Time (revisiones.csv).
- Las series en excluir.csv (por TVDB) no entran.
- Episodios que solo están en TV Time entran si la serie existe en Bingers (para tener TMDB);
  si no, van a pendientes.csv.
- 'precision': exacta | carga_masiva (7-8 abr 2019, marcado en bloque) | sin_fecha.
Solo usa la biblioteca estándar de Python.
"""
import argparse, csv, json, os, collections

CORTE = "2026-07-06"
MASIVA = ("2019-04-07", "2019-04-08")


def leer(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def iso(s):
    s = (s or "").strip()
    if not s:
        return ""
    s = s.replace(" ", "T")
    if "." in s:
        s = s.split(".")[0]
    s = s.rstrip("Z")
    return s + "Z"


def precision(fecha):
    if not fecha:
        return "sin_fecha"
    if fecha[:10] in MASIVA:
        return "carga_masiva"
    return "exacta"


def escribir(path, campos, filas):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos, lineterminator="\n")
        w.writeheader()
        for r in filas:
            w.writerow(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bingers", required=True)
    ap.add_argument("--tvtime-json", required=True)
    ap.add_argument("--tvtime-revisiones", required=True)
    ap.add_argument("--excluir", default="")
    ap.add_argument("--fechas", default="", help="CSV con fechas recuperadas a mano")
    ap.add_argument("--quitar-fecha", default="", help="CSV con vistas cuya fecha es falsa (marcadas en bloque): quedan sin fecha")
    ap.add_argument("--salida", required=True)
    a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)

    watches = leer(os.path.join(a.bingers, "watches.csv"))
    library = leer(os.path.join(a.bingers, "library.csv"))
    ratings = leer(os.path.join(a.bingers, "ratings.csv"))
    lists = leer(os.path.join(a.bingers, "lists.csv"))

    # TVDB de serie -> TMDB, usando Bingers
    tvdb2tmdb = {}
    for r in watches + library:
        if r.get("tvdb_id") and r.get("tmdb_id") and r.get("type") in ("episode", "show"):
            tvdb2tmdb.setdefault(int(r["tvdb_id"]), int(r["tmdb_id"]))

    # TV Time: fecha de primera vista por episodio (JSON) y revisiones (GDPR)
    tt = {}
    tt_nombre = {}
    for s in json.load(open(a.tvtime_json, encoding="utf-8")):
        tv = s["id"]["tvdb"]
        tt_nombre[tv] = s.get("title", "")
        for se in s.get("seasons", []):
            for e in se.get("episodes", []):
                if e.get("is_watched"):
                    tt[(tv, se["number"], e["number"])] = iso(e.get("watched_at"))
    excluir = {int(r["tvdb_id"]) for r in leer(a.excluir)} if a.excluir else set()
    tt = {k: v for k, v in tt.items() if k[0] not in excluir}
    rewatch = []
    for r in leer(a.tvtime_revisiones):
        if int(r["tvdb_id"]) in excluir:
            continue
        rewatch.append((int(r["tvdb_id"]), int(r["temporada"] or 0), int(r["episodio"] or 0), iso(r["visto_en"]), r["serie"]))

    vistas, pendientes = [], []
    stats = collections.Counter()
    vistos_tmdb = set()

    for r in watches:
        es_ep = r["type"] == "episode"
        tmdb = int(r["tmdb_id"])
        t = int(r["season_number"]) if es_ep else ""
        e = int(r["episode_number"]) if es_ep else ""
        fecha, fuente = iso(r["first_watched_at"]), "bingers"
        if es_ep and r.get("tvdb_id"):
            k = (int(r["tvdb_id"]), t, e)
            if k in tt and tt[k] and (not fecha or fecha < CORTE):
                if fecha and fecha[:10] != tt[k][:10]:
                    stats["fecha_corregida_tvtime"] += 1
                if not fecha:
                    stats["fecha_rellenada_tvtime"] += 1
                fecha, fuente = tt[k], "tvtime"
        if es_ep:
            vistos_tmdb.add((tmdb, t, e))
        base = dict(tipo=r["type"], tmdb_id=tmdb, titulo=r["title"], temporada=t, episodio=e)
        vistas.append(dict(base, visto_en=fecha, precision=precision(fecha), fuente=fuente, revision=0))
        plays = int(r["plays"] or 1)
        if plays > 1 and r["last_watched_at"] and r["last_watched_at"] != r["first_watched_at"]:
            f2 = iso(r["last_watched_at"])
            vistas.append(dict(base, visto_en=f2, precision=precision(f2), fuente="bingers", revision=1))
            stats["revision_bingers"] += 1

    nombre_serie = {int(r["tmdb_id"]): r["title"] for r in watches if r["type"] == "episode"}

    # Episodios solo en TV Time
    for (tv, t, e), f in sorted(tt.items()):
        tmdb = tvdb2tmdb.get(tv)
        if tmdb and (tmdb, t, e) in vistos_tmdb:
            continue
        if tmdb:
            vistas.append(dict(tipo="episode", tmdb_id=tmdb, titulo=nombre_serie.get(tmdb, tt_nombre.get(tv, "")),
                               temporada=t, episodio=e, visto_en=f, precision=precision(f), fuente="tvtime", revision=0))
            vistos_tmdb.add((tmdb, t, e))
            stats["solo_tvtime_agregado"] += 1
        else:
            pendientes.append(dict(motivo="serie sin TMDB (no está en Bingers)", tvdb_id=tv, titulo=tt_nombre.get(tv, ""),
                                   temporada=t, episodio=e, visto_en=f))

    # Revisiones de TV Time
    for tv, t, e, f, nombre in rewatch:
        tmdb = tvdb2tmdb.get(tv)
        if not tmdb:
            pendientes.append(dict(motivo="revisión de serie sin TMDB", tvdb_id=tv, titulo=nombre, temporada=t, episodio=e, visto_en=f))
            continue
        vistas.append(dict(tipo="episode", tmdb_id=tmdb, titulo=nombre_serie.get(tmdb, nombre), temporada=t, episodio=e,
                           visto_en=f, precision=precision(f), fuente="tvtime", revision=1))
        stats["revision_tvtime"] += 1

    if a.fechas:
        fijas = {(r["tipo"], r["tmdb_id"], r["temporada"], r["episodio"]): iso(r["visto_en"]) for r in leer(a.fechas)}
        for v in vistas:
            k = (v["tipo"], str(v["tmdb_id"]), str(v["temporada"]), str(v["episodio"]))
            if v["revision"] == 0 and not v["visto_en"] and fijas.get(k):
                v["visto_en"], v["precision"], v["fuente"] = fijas[k], precision(fijas[k]), "correccion"
                stats["fecha_recuperada_manual"] += 1

    if a.quitar_fecha:
        reglas = [(r["tipo"], r["tmdb_id"], r["fecha"]) for r in leer(a.quitar_fecha)]
        for v in vistas:
            if any(v["tipo"] == t and str(v["tmdb_id"]) == i and (v["visto_en"] or "").startswith(f) and v["visto_en"]
                   for t, i, f in reglas):
                v["visto_en"], v["precision"], v["fuente"] = "", "sin_fecha", "correccion"
                stats["fecha_quitada_manual"] += 1

    vistas.sort(key=lambda v: (v["visto_en"] or "0", v["tipo"], v["tmdb_id"], str(v["temporada"]).zfill(3), str(v["episodio"]).zfill(4)))

    titulos = []
    for r in library:
        titulos.append(dict(tipo=r["type"], tmdb_id=r["tmdb_id"], tvdb_id=r["tvdb_id"], titulo=r["title"],
                            titulo_original=r["original_title"], anio=r["year"], estado=r["list_status"],
                            favorito=1 if r["favorite"] == "yes" else 0, agregado_en=iso(r["added_at"]),
                            dejado_en=iso(r["stopped_watching_at"])))
    conocidos = {(t["tipo"], str(t["tmdb_id"])) for t in titulos}
    for v in vistas:
        k = ("show" if v["tipo"] == "episode" else "movie", str(v["tmdb_id"]))
        if k not in conocidos:
            titulos.append(dict(tipo=k[0], tmdb_id=k[1], tvdb_id="", titulo=v["titulo"], titulo_original="", anio="",
                                estado="", favorito=0, agregado_en="", dejado_en=""))
            conocidos.add(k)
    titulos.sort(key=lambda t: (t["tipo"], t["titulo"].lower()))

    cal = [dict(tipo=r["type"], tmdb_id=r["tmdb_id"], temporada=r["season_number"], episodio=r["episode_number"],
                titulo=r["title"], nota_1a5=r["rating"]) for r in ratings]
    lis = [dict(lista=r["list_name"], descripcion=r["list_description"], tipo=r["type"], tmdb_id=r["tmdb_id"],
                titulo=r["title"]) for r in lists]

    escribir(os.path.join(a.salida, "vistas.csv"),
             ["visto_en", "tipo", "tmdb_id", "titulo", "temporada", "episodio", "revision", "precision", "fuente"], vistas)
    escribir(os.path.join(a.salida, "titulos.csv"),
             ["tipo", "tmdb_id", "tvdb_id", "titulo", "titulo_original", "anio", "estado", "favorito", "agregado_en", "dejado_en"], titulos)
    escribir(os.path.join(a.salida, "calificaciones.csv"), ["tipo", "tmdb_id", "temporada", "episodio", "titulo", "nota_1a5"], cal)
    escribir(os.path.join(a.salida, "listas.csv"), ["lista", "descripcion", "tipo", "tmdb_id", "titulo"], lis)
    escribir(os.path.join(a.salida, "pendientes.csv"), ["motivo", "tvdb_id", "titulo", "temporada", "episodio", "visto_en"], pendientes)

    stats["vistas_total"] = len(vistas)
    stats["titulos"] = len(titulos)
    stats["pendientes"] = len(pendientes)
    for k, v in sorted(stats.items()):
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
