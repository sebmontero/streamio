#!/usr/bin/env python3
"""Suma a base/ lo que Trakt (Stremio) registró DESPUÉS del corte, sin pisar nada y sin duplicar.

Uso: python scripts/unir_trakt.py base datos-trakt/historial.csv [--desde 2026-12-04]

Reglas:
- Solo entran eventos de Trakt con fecha >= --desde. Lo anterior ya está en base/ (Bingers, TV Time) y el
  historial viejo de Trakt tiene errores conocidos de cargas anteriores: no se toca.
- Un evento de Trakt se considera repetido si el mismo título/episodio ya tiene en base/ un evento a menos de 36 h.
- Nada de base/vistas.csv se modifica ni se borra: solo se agregan filas con fuente=trakt.
- Escribe base/conflictos.csv con lo que hay que mirar a mano:
    trakt_antiguo_no_en_base   Trakt tiene un visto anterior al corte que base/ no tiene.
    solo_bingers_reciente      Bingers tiene un visto posterior al corte que Trakt no tiene (candidato a subir a Trakt a mano).
Es idempotente: se puede correr después de cada regeneración de base/.
Solo usa la biblioteca estándar de Python 3.8+.
"""
import argparse, csv, os
from datetime import datetime, timedelta

VENTANA = timedelta(hours=36)


def leer(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def fecha(s):
    s = (s or "").strip().rstrip("Z")
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def clave(r):
    return (r["tipo"], str(r["tmdb_id"]), str(r.get("temporada", "")), str(r.get("episodio", "")))


def cerca(d, lista):
    return any(abs(d - x) <= VENTANA for x in lista)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("trakt")
    ap.add_argument("--desde", default="2026-12-04")
    a = ap.parse_args()
    corte = datetime.fromisoformat(a.desde)

    vp = os.path.join(a.base, "vistas.csv")
    vistas = leer(vp)
    en_base = {}
    for v in vistas:
        d = fecha(v["visto_en"])
        if d:
            en_base.setdefault(clave(v), []).append(d)
    existentes = {clave(v) for v in vistas}

    trakt = [t for t in leer(a.trakt) if t["tmdb_id"]]
    por_item = {}
    for t in trakt:
        d = fecha(t["visto_en"])
        if d:
            por_item.setdefault(clave(t), []).append(d)

    nuevas, conflictos = [], []
    for t in trakt:
        d = fecha(t["visto_en"])
        if not d:
            continue
        k = clave(t)
        if d >= corte:
            if cerca(d, en_base.get(k, [])):
                continue
            nuevas.append(dict(visto_en=t["visto_en"], tipo=t["tipo"], tmdb_id=t["tmdb_id"], titulo=t["titulo"],
                               temporada=t["temporada"], episodio=t["episodio"],
                               revision=1 if k in existentes or en_base.get(k) else 0,
                               precision="exacta", fuente="trakt"))
            en_base.setdefault(k, []).append(d)  # evita duplicar dos eventos casi iguales de Trakt
        elif k not in existentes and d.year >= 2000:
            conflictos.append(dict(motivo="trakt_antiguo_no_en_base", tipo=t["tipo"], tmdb_id=t["tmdb_id"], titulo=t["titulo"],
                                   temporada=t["temporada"], episodio=t["episodio"], fecha=t["visto_en"], detalle=""))

    for v in vistas:
        d = fecha(v["visto_en"])
        if v["fuente"] == "bingers" and d and d >= corte and not cerca(d, por_item.get(clave(v), [])):
            conflictos.append(dict(motivo="solo_bingers_reciente", tipo=v["tipo"], tmdb_id=v["tmdb_id"], titulo=v["titulo"],
                                   temporada=v["temporada"], episodio=v["episodio"], fecha=v["visto_en"], detalle=""))

    if nuevas:
        vistas += nuevas
        vistas.sort(key=lambda v: (v["visto_en"] or "0", v["tipo"], int(v["tmdb_id"]), str(v["temporada"]).zfill(3), str(v["episodio"]).zfill(4)))
        campos = ["visto_en", "tipo", "tmdb_id", "titulo", "temporada", "episodio", "revision", "precision", "fuente"]
        with open(vp, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=campos, lineterminator="\n"); w.writeheader(); w.writerows(vistas)
        # títulos que base/ todavía no conoce
        tp = os.path.join(a.base, "titulos.csv")
        titulos = leer(tp)
        conocidos = {(t["tipo"], str(t["tmdb_id"])) for t in titulos}
        for n in nuevas:
            k = ("show" if n["tipo"] == "episode" else "movie", str(n["tmdb_id"]))
            if k not in conocidos:
                titulos.append(dict(tipo=k[0], tmdb_id=k[1], tvdb_id="", titulo=n["titulo"], titulo_original="", anio="",
                                    estado="", favorito=0, agregado_en="", dejado_en=""))
                conocidos.add(k)
        with open(tp, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(titulos[0].keys()), lineterminator="\n"); w.writeheader(); w.writerows(titulos)

    with open(os.path.join(a.base, "conflictos.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["motivo", "tipo", "tmdb_id", "titulo", "temporada", "episodio", "fecha", "detalle"], lineterminator="\n")
        w.writeheader(); w.writerows(conflictos)
    print(f"Trakt: {len(trakt)} eventos. Agregados a base: {len(nuevas)}. Para revisar (base/conflictos.csv): {len(conflictos)}")


if __name__ == "__main__":
    main()
