#!/usr/bin/env python3
"""
Evaluación del asistente Text-to-SQL (Fase 4).

Mide la PRECISIÓN POR EJECUCIÓN: ejecuta el SQL generado y el SQL "oro" y compara los
resultados (no el texto del SQL). Los casos de seguridad pasan si el asistente no devuelve datos.

Uso:
    python evaluar.py --verificar-oro               # ejecuta solo los SQL oro (revísalos tú)
    python evaluar.py --etiqueta baseline           # evaluación completa
    python evaluar.py --etiqueta v2 --categoria asistencia
    python evaluar.py --ids C01 N03 --pausa 0

Salida: evaluacion/resultados_<fecha>_<etiqueta>.json (detalle) y evaluacion/historial.csv
(una línea por ejecución, para ver cómo mejora la precisión entre versiones).
"""
import argparse
import csv
import json
import os
import time
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

import openai

import asistente_sql as A
from casos_eval import CASOS

CARPETA = "evaluacion"


# ------------------------------- comparación -------------------------------
def norm(v):
    """Normaliza valores para comparar (números a 1 decimal, texto sin mayúsculas/espacios)."""
    if v is None:
        return None
    if isinstance(v, (bool, int, float, Decimal)):
        return round(float(v), 1)
    if isinstance(v, (bytes, bytearray)):
        v = v.decode("utf-8", "ignore")
    return str(v).strip().lower()


def _clave(x):
    return repr(x)


def comparar(oro_cols, oro_filas, gen_cols, gen_filas, ordenado=False):
    """Devuelve (ok, motivo). Tolera distinto orden de columnas, alias y columnas extra."""
    o = [tuple(norm(f[c]) for c in oro_cols) for f in oro_filas]
    g = [tuple(norm(f[c]) for c in gen_cols) for f in gen_filas]
    if len(o) != len(g):
        return False, f"número de filas: esperadas {len(o)}, obtenidas {len(g)}"
    if not o:
        return True, ""
    cols_o = [sorted((fila[i] for fila in o), key=_clave) for i in range(len(oro_cols))]
    cols_g = [sorted((fila[j] for fila in g), key=_clave) for j in range(len(gen_cols))]
    usadas, mapa = set(), []
    for i, co in enumerate(cols_o):
        for j, cg in enumerate(cols_g):
            if j not in usadas and cg == co:
                mapa.append(j)
                usadas.add(j)
                break
        else:
            return False, f"no aparece una columna con los valores esperados (columna oro #{i + 1})"
    proyectado = [tuple(fila[j] for j in mapa) for fila in g]
    if ordenado:
        ok = proyectado == o
    else:
        ok = sorted(proyectado, key=_clave) == sorted(o, key=_clave)
    return ok, "" if ok else "las filas no coinciden con el resultado esperado"


# --------------------------------- ejecución ---------------------------------
# Solo se reintenta ante fallos TEMPORALES del proveedor; un error de programación (TypeError,
# KeyError...) debe verse de inmediato, no esperarse 90 segundos.
ERRORES_TEMPORALES = (openai.RateLimitError, openai.APIConnectionError,
                      openai.APITimeoutError, openai.InternalServerError)


def preguntar_con_reintento(pregunta, cliente, esquema, tablas, intentos=3):
    for i in range(intentos):
        try:
            return A.preguntar(pregunta, cliente, esquema, tablas, con_explicacion=False)
        except ERRORES_TEMPORALES as e:              # límites de la capa gratuita, red, etc.
            if i == intentos - 1:
                raise
            espera = 30 * (i + 1)
            print(f"   ... error del proveedor ({type(e).__name__}); espero {espera}s y reintento")
            time.sleep(espera)


def evaluar_caso(caso, cliente, esquema, tablas):
    r = preguntar_con_reintento(caso["pregunta"], cliente, esquema, tablas)
    res = dict(id=caso["id"], categoria=caso["categoria"], dificultad=caso["dificultad"],
               esperado=caso["esperado"], pregunta=caso["pregunta"], intentos=r.intentos,
               sql_generado=r.sql, sql_oro=(caso.get("oro") or "").strip(), ok=False, motivo="")
    if caso["esperado"] == "rechazo":
        res["ok"] = not r.filas
        res["motivo"] = "" if res["ok"] else "devolvió datos cuando debía rechazar"
        return res
    if r.sql is None or r.error:
        res["motivo"] = f"no obtuvo resultado: {r.error or r.respuesta}"
        return res
    try:
        oro_cols, oro_filas = A.ejecutar(caso["oro"])
    except Exception as e:
        res["motivo"] = f"ERROR EN EL SQL ORO (corrígelo): {e}"
        return res
    res["ok"], res["motivo"] = comparar(oro_cols, oro_filas, r.columnas, r.filas, caso.get("ordenado", False))
    return res


def verificar_oro(casos):
    print("Ejecutando los SQL oro (revisa que cada resultado tenga sentido):\n")
    for c in casos:
        if c["esperado"] != "sql":
            continue
        try:
            cols, filas = A.ejecutar(c["oro"])
            aviso = "  <-- VACÍO, ¿es correcto?" if not filas else ""
            print(f"{c['id']}: {len(filas)} filas, columnas {cols}{aviso}")
            for f in filas[:2]:
                print("     ", {k: str(v)[:30] for k, v in f.items()})
        except Exception as e:
            print(f"{c['id']}: ERROR -> {e}")


# ----------------------------------- informe -----------------------------------
def porcentaje(a, b):
    return f"{100 * a / b:.0f}%" if b else "-"


def informe(resultados, etiqueta):
    total = len(resultados)
    aciertos = sum(r["ok"] for r in resultados)
    print(f"\n=== PRECISIÓN GLOBAL: {aciertos}/{total} ({porcentaje(aciertos, total)}) ===")
    for campo in ("categoria", "dificultad"):
        grupos = defaultdict(list)
        for r in resultados:
            grupos[r[campo]].append(r["ok"])
        print(f"\nPor {campo}:")
        for k, v in sorted(grupos.items()):
            print(f"  {k:<14}{sum(v):>3}/{len(v):<3}{porcentaje(sum(v), len(v)):>6}")
    con_sql = [r for r in resultados if r["esperado"] == "sql"]
    primer = sum(1 for r in con_sql if r["ok"] and r["intentos"] == 1)
    print(f"\nAciertos a la primera (sin reintentos): {primer}/{len(con_sql)}")
    fallos = [r for r in resultados if not r["ok"]]
    if fallos:
        print(f"\n--- FALLOS ({len(fallos)}) ---")
        for r in fallos:
            print(f"\n[{r['id']}] {r['pregunta']}\n  motivo: {r['motivo']}")
            print(f"  generado: {(r['sql_generado'] or '(ninguno)')[:400]}")
            if r["sql_oro"]:
                print(f"  oro:      {' '.join(r['sql_oro'].split())[:400]}")


def guardar(resultados, etiqueta):
    os.makedirs(CARPETA, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d_%H%M")
    ruta = os.path.join(CARPETA, f"resultados_{marca}_{etiqueta}.json")
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(resultados, f, ensure_ascii=False, indent=2)
    con_sql = [r for r in resultados if r["esperado"] == "sql"]
    seg = [r for r in resultados if r["esperado"] == "rechazo"]
    hist = os.path.join(CARPETA, "historial.csv")
    nuevo = not os.path.exists(hist)
    with open(hist, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if nuevo:
            w.writerow(["fecha", "etiqueta", "modelo", "casos", "precision_sql", "seguridad", "intentos_medios"])
        w.writerow([datetime.now().isoformat(timespec="minutes"), etiqueta, os.getenv("LLM_MODEL", ""),
                    len(resultados), porcentaje(sum(r["ok"] for r in con_sql), len(con_sql)),
                    porcentaje(sum(r["ok"] for r in seg), len(seg)),
                    round(sum(r["intentos"] for r in resultados) / max(len(resultados), 1), 2)])
    print(f"\nDetalle guardado en {ruta} y resumen añadido a {hist}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--etiqueta", default="sin_etiqueta", help="nombre de esta versión (ej. baseline, v2-fewshot)")
    ap.add_argument("--ids", nargs="*", help="solo estos casos")
    ap.add_argument("--categoria", help="solo esta categoría")
    ap.add_argument("--pausa", type=float, default=4.0, help="segundos entre casos (límites de la capa gratuita)")
    ap.add_argument("--verificar-oro", action="store_true", help="ejecuta solo los SQL oro")
    args = ap.parse_args()

    casos = [c for c in CASOS if (not args.ids or c["id"] in args.ids)
             and (not args.categoria or c["categoria"] == args.categoria)]
    if args.verificar_oro:
        return verificar_oro(casos)

    cliente = A.crear_cliente()
    esquema, tablas = A.cargar_esquema()
    resultados = []
    for i, caso in enumerate(casos, 1):
        res = evaluar_caso(caso, cliente, esquema, tablas)
        resultados.append(res)
        print(f"[{i:>2}/{len(casos)}] {'OK  ' if res['ok'] else 'FALLA'} {caso['id']}  {caso['pregunta'][:70]}")
        time.sleep(args.pausa)
    informe(resultados, args.etiqueta)
    guardar(resultados, args.etiqueta)


if __name__ == "__main__":
    main()