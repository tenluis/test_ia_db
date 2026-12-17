#!/usr/bin/env python3
"""
Generador de datos sintéticos para la base edufenix10 (año lectivo 2).

Crea: profesores (usuarios + empleados), paralelos, paraleloasignaturas,
alumnos + matrículas, horarios, planificaciones + plansdetalle, notas,
clases y asistencias (PR, AT, FJ, FI, AU).

NO toca: aniolectivo, periodos, subperiodos, cursos, asignaturas, cursoasignaturas.

Todas las filas creadas llevan como idUser el id del usuario sintético, así que se pueden borrar
con --reset sin afectar a tus datos reales.

Uso:
    pip install pymysql faker python-dotenv
    python generar_datos_sinteticos.py --dry-run      # prueba sin guardar
    python generar_datos_sinteticos.py                # genera y guarda
    python generar_datos_sinteticos.py --reset        # borra lo sintético y regenera
    python generar_datos_sinteticos.py --solo-reset   # solo borra lo sintético
    python generar_datos_sinteticos.py --sin-clases   # sin clases ni asistencia
    python generar_datos_sinteticos.py --hasta 2026-12-15
"""
import argparse
import math
import os
import sys
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from random import Random

import pymysql
from dotenv import load_dotenv
from faker import Faker

# ======================= CONFIGURACIÓN (ajusta aquí) =======================
ANIOLECTIVO_ID = 2
SEED = 42
SEED_EMAIL = "sintetico@colegio-demo.test"   # usuario que "firma" todas las filas sintéticas
SEED_USER = None                 # se rellena al ejecutar: id de ese usuario (idUser tiene FK a usuarios)

PARALELOS_POR_CURSO = (1, 3)     # mínimo y máximo de paralelos por curso
ALUMNOS_POR_PARALELO = (18, 28)
CANT_MAX = 30
SESIONES_SEMANA = (2, 3)         # clases por semana de cada asignatura
CARGA_OBJETIVO = 18              # sesiones/semana por profesor (define cuántos profesores crear)
ACTIVIDADES_POR_PLAN = (4, 6)    # actividades por asignatura y subperiodo (incluye el examen)
PROB_ALUMNO_RIESGO = 0.12        # alumnos con peores notas y más faltas
PROB_CLASE_NO_DICTADA = 0.03     # feriados, eventos, etc.
PROB_NOTA_FALTANTE = 0.02        # alumno sin nota en una actividad

# Valores que ASUMO para columnas de estado/texto. Verifícalos con tus datos reales
# (SELECT DISTINCT status FROM ...) y cámbialos si tu aplicación usa otros.
STATUS_ACTIVO = "A"              # paralelos, alumnos, empleados, usuarios, horarios
STATUS_MATRICULA = "A"            # matricula.status
STATUS_CLASE = "IM"              # clases.status (impartida)
TURNO = "Matutino"               # paralelos.turno
TIPO_ID = "C"                    # tipoID (cédula)
ROL_PROFESOR_ID = 2           # usuarios.rol_id del rol "profesor" (pon el id real)
EDAD_BASE = 6                    # edad del primer curso (para fecha de nacimiento)

# Horario: lunes=1 ... viernes=5 (como Python weekday()+1). Ajusta si tu app usa otra convención.
DIAS = [1, 2, 3, 4, 5]
SLOTS = [
    (time(7, 0), time(7, 45)), (time(7, 45), time(8, 30)), (time(8, 30), time(9, 15)),
    (time(9, 45), time(10, 30)), (time(10, 30), time(11, 15)), (time(11, 15), time(12, 0)),
]  # el recreo cae entre 9:15 y 9:45

TIPOS_ACTIVIDAD = ["Tarea", "Lección", "Taller", "Exposición", "Prueba", "Trabajo grupal"]
CODIGOS_ASIST = ["PR", "AT", "FJ", "FI", "AU"]
PESOS_ASIST = {
    False: [0.930, 0.035, 0.020, 0.010, 0.005],   # alumno normal
    True: [0.720, 0.100, 0.050, 0.100, 0.030],    # alumno en riesgo
}
TABLAS_CON_ID = ["usuarios", "empleados", "alumnos", "paralelos", "paraleloasignaturas",
                 "matricula", "planificaciones", "plansdetalle", "horarios",
                 "clases", "asistencias", "notas"]
# ===========================================================================

rng = Random(SEED)
fake = Faker("es_MX")
Faker.seed(SEED)
conteo = defaultdict(int)


def conectar():
    load_dotenv()
    return pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"), port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"), password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "edufenix10"), charset="utf8mb4",
        autocommit=False, cursorclass=pymysql.cursors.DictCursor)


def insertar(cur, tabla, fila):
    cols = ", ".join(f"`{c}`" for c in fila)
    cur.execute(f"INSERT INTO `{tabla}` ({cols}) VALUES ({', '.join(['%s'] * len(fila))})",
                list(fila.values()))
    conteo[tabla] += 1
    return cur.lastrowid


def insertar_lote(cur, tabla, columnas, filas, lote=5000):
    if not filas:
        return
    cols = ", ".join(f"`{c}`" for c in columnas)
    sql = f"INSERT INTO `{tabla}` ({cols}) VALUES ({', '.join(['%s'] * len(columnas))})"
    for i in range(0, len(filas), lote):
        cur.executemany(sql, filas[i:i + lote])
    conteo[tabla] += len(filas)


def verificar_esquema(cur):
    marcadores = ",".join(["%s"] * len(TABLAS_CON_ID))
    cur.execute("SELECT table_name AS t, extra AS e FROM information_schema.columns "
                "WHERE table_schema = DATABASE() AND column_name = 'id' "
                f"AND table_name IN ({marcadores})", TABLAS_CON_ID)
    encontrado = {r["t"]: (r["e"] or "").lower() for r in cur.fetchall()}
    mal = [t for t in TABLAS_CON_ID if "auto_increment" not in encontrado.get(t, "")]
    if mal:
        sys.exit("Estas tablas no existen o su columna id no es AUTO_INCREMENT: "
                 f"{', '.join(mal)}\nRevisa el esquema (el dump que me pasaste no incluía los ALTER).")


def buscar_usuario_semilla(cur):
    cur.execute("SELECT id FROM usuarios WHERE email=%s", (SEED_EMAIL,))
    fila = cur.fetchone()
    return fila["id"] if fila else None


def borrar_sinteticos(cur):
    uid = buscar_usuario_semilla(cur)
    if uid is None:
        print("  no hay datos sintéticos que borrar")
        return
    pasos = [
        ("asistencias", "DELETE FROM asistencias WHERE idUser=%s"),
        ("clases", "DELETE FROM clases WHERE idUser=%s"),
        ("notas", "DELETE FROM notas WHERE idUser=%s"),
        ("plansdetalle", "DELETE FROM plansdetalle WHERE idUser=%s"),
        ("planificaciones", "DELETE FROM planificaciones WHERE idUser=%s"),
        ("horarios", "DELETE FROM horarios WHERE idUser=%s"),
        ("paraleloasignaturas", "DELETE pa FROM paraleloasignaturas pa JOIN paralelos p "
                                "ON p.id = pa.idParalelo WHERE p.idUser=%s"),
        ("matricula", "DELETE FROM matricula WHERE idUser=%s"),
        ("alumnos", "DELETE FROM alumnos WHERE idUser=%s"),
        ("paralelos", "DELETE FROM paralelos WHERE idUser=%s"),
        ("empleados", "DELETE FROM empleados WHERE idUser=%s"),
        ("usuarios (profesores)", "DELETE FROM usuarios WHERE idUser=%s"),
    ]
    for tabla, sql in pasos:
        n = cur.execute(sql, (uid,))
        print(f"  borradas {n:>8} filas de {tabla}")
    cur.execute("DELETE FROM usuarios WHERE id=%s", (uid,))


def _a_datetime(x):
    if x is not None and not isinstance(x, datetime):
        return datetime.combine(x, time())
    return x


def completar_fechas(subs, anio):
    """Si algún subperiodo no tiene fechas, las deduce en memoria (no modifica la base)."""
    for s in subs:
        for k in ("fecha_ini", "fecha_fin", "p_ini", "p_fin"):
            s[k] = _a_datetime(s[k])
    for k in ("fecha_ini", "fecha_fin"):
        anio[k] = _a_datetime(anio[k])
    sin = [s for s in subs if s["fecha_ini"] is None or s["fecha_fin"] is None]
    if sin:
        print(f"  Aviso: {len(sin)} subperiodos sin fechas; se deducen en memoria.")
        for s in sin:   # 1) fechas del periodo
            s["fecha_ini"] = s["fecha_ini"] or s["p_ini"]
            s["fecha_fin"] = s["fecha_fin"] or s["p_fin"]
    pend = [s for s in subs if s["fecha_ini"] is None or s["fecha_fin"] is None]
    if pend:        # 2) repartir el año lectivo en partes iguales
        ini = anio["fecha_ini"] or min((s["fecha_ini"] for s in subs if s["fecha_ini"]), default=None)
        fin = anio["fecha_fin"] or max((s["fecha_fin"] for s in subs if s["fecha_fin"]), default=None)
        if ini is None or fin is None:
            sys.exit("Ni el año lectivo, ni los periodos, ni los subperiodos tienen fechas. "
                     "Rellena fecha_ini/fecha_fin en alguno de ellos.")
        paso = (fin - ini) / len(subs)
        for i, s in enumerate(subs):
            if s in pend:
                s["fecha_ini"] = ini + paso * i
                s["fecha_fin"] = ini + paso * (i + 1) - timedelta(days=1)
    if anio["fecha_ini"] is None:
        anio["fecha_ini"] = min(s["fecha_ini"] for s in subs)
    if anio["fecha_fin"] is None:
        anio["fecha_fin"] = max(s["fecha_fin"] for s in subs)


def cargar_base(cur):
    cur.execute("SELECT * FROM aniolectivo WHERE id=%s", (ANIOLECTIVO_ID,))
    anio = cur.fetchone()
    if not anio:
        sys.exit(f"No existe aniolectivo con id {ANIOLECTIVO_ID}")
    cur.execute("SELECT * FROM aniolectivo_config WHERE aniolectivo_id=%s LIMIT 1", (ANIOLECTIVO_ID,))
    c = cur.fetchone() or {}
    cfg = {"min": c.get("nota_min") if c.get("nota_min") is not None else 1.0,
           "max": c.get("nota_max") if c.get("nota_max") is not None else 10.0,
           "aprueba": c.get("min_aprueba") if c.get("min_aprueba") is not None else 7.0,
           "dec": c.get("decimales") if c.get("decimales") is not None else 2}
    cur.execute("SELECT s.id, s.periodo_id, s.nombre, s.fecha_ini, s.fecha_fin, "
                "p.fecha_ini AS p_ini, p.fecha_fin AS p_fin "
                "FROM aniolectivo_subperiodos s JOIN aniolectivo_periodos p ON p.id = s.periodo_id "
                "WHERE p.aniolectivo_id=%s ORDER BY p.orden, s.orden", (ANIOLECTIVO_ID,))
    subs = cur.fetchall()
    if not subs:
        sys.exit("El año lectivo no tiene subperiodos")
    completar_fechas(subs, anio)
    cur.execute("SELECT id, name, tipoCalificacion FROM cursos ORDER BY id")
    cursos = cur.fetchall()
    cur.execute("SELECT ca.idCurso, ca.idAsignatura, ca.esPromediable, ca.tipoCalificacion, a.name "
                "FROM cursoasignaturas ca JOIN asignaturas a ON a.id = ca.idAsignatura "
                "ORDER BY ca.idCurso, ca.idAsignatura")
    ca = defaultdict(list)
    for r in cur.fetchall():
        ca[r["idCurso"]].append(r)
    cursos = [c for c in cursos if c["id"] in ca]
    if not cursos:
        sys.exit("No hay cursos con asignaturas en cursoasignaturas")
    return anio, cfg, subs, cursos, ca


def planificar(cursos, ca):
    """Decide en memoria qué paralelos y asignaturas se crearán."""
    plan = []
    for rank, curso in enumerate(cursos):
        for letra in "ABCDE"[:rng.randint(*PARALELOS_POR_CURSO)]:
            asigs = [{"id": r["idAsignatura"], "nombre": r["name"], "prom": r["esPromediable"],
                      "tipo": r["tipoCalificacion"] or curso["tipoCalificacion"],
                      "sesiones": rng.randint(*SESIONES_SEMANA)} for r in ca[curso["id"]]]
            plan.append({"curso": curso, "rank": rank, "letra": letra, "asigs": asigs})
    return plan


def crear_profesores(cur, plan):
    """Un grupo de profesores por asignatura, dimensionado según la demanda de sesiones."""
    demanda = defaultdict(int)
    for p in plan:
        for a in p["asigs"]:
            demanda[a["id"]] += a["sesiones"]
    profes = defaultdict(list)
    n = 0
    for asig_id in sorted(demanda):
        for _ in range(max(1, math.ceil(demanda[asig_id] / CARGA_OBJETIVO))):
            n += 1
            sexo = rng.choice(["M", "F"])
            nombres = fake.first_name_male() if sexo == "M" else fake.first_name_female()
            ap1, ap2 = fake.last_name(), fake.last_name()
            uid = insertar(cur, "usuarios", {
                "nombre": f"{nombres} {ap1} {ap2}", "email": f"prof{n:03d}@colegio-demo.test",
                "password_hash": "SINTETICO-SIN-LOGIN", "status": STATUS_ACTIVO,
                "comentario": "Dato sintético", "rol_id": ROL_PROFESOR_ID,
                "cambioClave": 0, "idUser": SEED_USER})
            eid = insertar(cur, "empleados", {
                "usuario_id": uid, "tipoID": TIPO_ID, "nroID": str(rng.randrange(10**9, 10**10)),
                "nombres": nombres, "p_apellido": ap1, "s_apellido": ap2,
                "fecha_nacimiento": fake.date_of_birth(minimum_age=25, maximum_age=62),
                "sexo": sexo, "correo_electronico": f"prof{n:03d}@colegio-demo.test",
                "telefono": f"09{rng.randrange(10**7, 10**8)}", "direccion": "Calle Demo S/N",
                "cargo": "Docente", "titulo": "Licenciado en Ciencias de la Educación",
                "nivel_academico": "Tercer nivel", "permisos_sistema": 1,
                "status": STATUS_ACTIVO, "idUser": SEED_USER})
            profes[asig_id].append(eid)
    return profes


def crear_estructura(cur, plan, profes, anio):
    """paralelos, paraleloasignaturas, alumnos y matrículas."""
    carga = defaultdict(int)
    tutorias = defaultdict(int)
    alumnos_por_par = {}
    seq = 0
    for p in plan:
        pid = insertar(cur, "paralelos", {
            "aniolectivo_id": ANIOLECTIVO_ID, "idCurso": p["curso"]["id"], "name": p["letra"],
            "turno": TURNO, "cantMax": CANT_MAX, "idTutor": None,
            "tipoCalificacion": p["curso"]["tipoCalificacion"], "status": STATUS_ACTIVO,
            "idUser": SEED_USER})
        p["id"] = pid
        for a in p["asigs"]:
            a["prof"] = min(profes[a["id"]], key=lambda e: carga[e])
            carga[a["prof"]] += a["sesiones"]
            insertar(cur, "paraleloasignaturas", {
                "idParalelo": pid, "idAsignatura": a["id"], "tipoCalificacion": a["tipo"],
                "esPromediable": a["prom"], "idProfesor": a["prof"]})
        tutor = min({a["prof"] for a in p["asigs"]}, key=lambda e: tutorias[e])
        tutorias[tutor] += 1
        cur.execute("UPDATE paralelos SET idTutor=%s WHERE id=%s", (tutor, pid))

        lista = []
        for _ in range(min(rng.randint(*ALUMNOS_POR_PARALELO), CANT_MAX)):
            seq += 1
            sexo = rng.choice(["M", "F"])
            nombres = fake.first_name_male() if sexo == "M" else fake.first_name_female()
            nac = date(anio["fecha_ini"].year - EDAD_BASE - p["rank"], rng.randint(1, 12), rng.randint(1, 28))
            aid = insertar(cur, "alumnos", {
                "tipoID": TIPO_ID, "nroID": str(rng.randrange(10**9, 10**10)), "nombres": nombres,
                "p_apellido": fake.last_name(), "s_apellido": fake.last_name(),
                "fecha_nac": datetime.combine(nac, time()), "sexo": sexo,
                "email": f"alumno{seq:05d}@colegio-demo.test", "telf": f"09{rng.randrange(10**7, 10**8)}",
                "status": STATUS_ACTIVO, "tipo_sangre": rng.choice(["O+", "O+", "A+", "B+", "AB+", "O-"]),
                "idUser": SEED_USER})
            insertar(cur, "matricula", {
                "id_alumno": aid, "id_paralelo": pid, "status": STATUS_MATRICULA,
                "fecha_ins": anio["fecha_ini"], "nro_matricula": f"SIM-{anio['fecha_ini'].year}-{seq:05d}",
                "idUser": SEED_USER})
            riesgo = rng.random() < PROB_ALUMNO_RIESGO
            lista.append({"id": aid, "riesgo": riesgo,
                          "habilidad": min(max(rng.gauss(0.58 if riesgo else 0.80, 0.09), 0.2), 0.99)})
        alumnos_por_par[pid] = lista
    return alumnos_por_par


def crear_horarios(cur, plan):
    """Horario semanal sin choques de paralelo ni de profesor."""
    ocupado = set()
    horarios = []
    for idx, p in enumerate(plan, 1):
        libres = [(d, s) for d in DIAS for s in range(len(SLOTS))]
        rng.shuffle(libres)
        hechas = defaultdict(int)
        dias_usados = defaultdict(set)
        for ronda in range(max(SESIONES_SEMANA)):
            for a in p["asigs"]:
                if hechas[a["id"]] >= a["sesiones"] or ronda >= a["sesiones"]:
                    continue
                cand = [(d, s) for (d, s) in libres if (a["prof"], d, s) not in ocupado]
                pref = [c for c in cand if c[0] not in dias_usados[a["id"]]]
                pool = pref or cand
                if not pool:
                    continue
                d, s = rng.choice(pool)
                libres.remove((d, s))
                ocupado.add((a["prof"], d, s))
                hechas[a["id"]] += 1
                dias_usados[a["id"]].add(d)
                hid = insertar(cur, "horarios", {
                    "idParalelo": p["id"], "idAsignatura": a["id"], "idProfesor": a["prof"],
                    "diaSemana": d, "horaInicio": SLOTS[s][0], "horaFin": SLOTS[s][1],
                    "aula": f"Aula {idx}", "status": STATUS_ACTIVO, "idUser": SEED_USER})
                horarios.append({"id": hid, "paralelo": p["id"], "asig": a["id"], "dia": d,
                                 "inicio": SLOTS[s][0], "nombre": a["nombre"]})
    return horarios


def generar_detalles(sub):
    n = rng.randint(*ACTIVIDADES_POR_PLAN)
    tipos = [rng.choice(TIPOS_ACTIVIDAD) for _ in range(n - 1)] + ["Examen"]
    crudo = [rng.randint(1, 3) for _ in range(n - 1)] + [4]
    pesos = [round(100 * c / sum(crudo), 1) for c in crudo]
    pesos[-1] = round(100 - sum(pesos[:-1]), 1)
    ini, fin = sub["fecha_ini"], sub["fecha_fin"]
    dur = max((fin - ini).days, 7)
    cuenta = defaultdict(int)
    filas = []
    for tipo, peso in zip(tipos, pesos):
        cuenta[tipo] += 1
        if tipo == "Examen":
            entrega = fin - timedelta(days=rng.randint(0, 4))
            asigna = max(ini, entrega - timedelta(days=rng.randint(1, 3)))
        else:
            asigna = ini + timedelta(days=rng.randint(0, int(dur * 0.6)))
            entrega = min(asigna + timedelta(days=rng.randint(3, 10)), fin)
        filas.append((f"{tipo} {cuenta[tipo]}"[:50], f"{tipo} del subperiodo", peso,
                      asigna, entrega, rng.choice(["SI", "NO"])))
    return filas


def crear_planificaciones_y_notas(cur, plan, alumnos_por_par, subs, cfg, hasta):
    planes = {}
    detalles = []
    for p in plan:
        for a in p["asigs"]:
            for sub in subs:
                plan_id = insertar(cur, "planificaciones", {
                    "idSubPeriodo": sub["id"], "idParalelo": p["id"], "idAsignatura": a["id"],
                    "idUser": SEED_USER})
                planes[plan_id] = (p["id"], a["id"])
                for act, det, peso, f_asig, f_ent, adj in generar_detalles(sub):
                    detalles.append((plan_id, act, det, peso, f_asig, f_ent, adj, SEED_USER))
    insertar_lote(cur, "plansdetalle",
                  ["idPlan", "actividad", "detalle", "ponderacion", "fechaAsignacion",
                   "fechaEntrega", "adjunto", "idUser"], detalles)
    # Notas: solo de actividades cuya fecha de entrega ya pasó (<= fecha de corte)
    cur.execute("SELECT id, idPlan, fechaEntrega FROM plansdetalle WHERE idUser=%s", (SEED_USER,))
    afinidad = {}
    notas = []
    rango = cfg["max"] - cfg["min"]
    for d in cur.fetchall():
        if d["fechaEntrega"].date() > hasta:
            continue
        par_id, asig_id = planes[d["idPlan"]]
        for al in alumnos_por_par[par_id]:
            if rng.random() < PROB_NOTA_FALTANTE:
                continue
            clave = (al["id"], asig_id)
            if clave not in afinidad:
                afinidad[clave] = rng.gauss(0, 0.05)   # algunas materias se le dan mejor
            frac = min(max(al["habilidad"] + afinidad[clave] + rng.gauss(0, 0.07), 0), 1)
            notas.append((al["id"], d["id"], round(cfg["min"] + frac * rango, int(cfg["dec"])),
                          None, SEED_USER))
    insertar_lote(cur, "notas", ["idAlumno", "idActividad", "valor", "motivo", "idUser"], notas)


def crear_clases_y_asistencia(cur, horarios, subs, alumnos_por_par, hasta):
    ini = min(s["fecha_ini"] for s in subs).date()
    fin = min(max(s["fecha_fin"] for s in subs).date(), hasta)
    if fin < ini:
        print("  (la fecha de corte es anterior al inicio del año lectivo: no se crean clases)")
        return
    fechas = defaultdict(list)
    d = ini
    while d <= fin:
        if d.weekday() < 5:
            fechas[d.weekday() + 1].append(d)
        d += timedelta(days=1)
    clases = []
    for h in horarios:
        for k, f in enumerate(fechas[h["dia"]], 1):
            if rng.random() < PROB_CLASE_NO_DICTADA:
                continue
            clases.append((h["id"], h["paralelo"], h["asig"], datetime.combine(f, h["inicio"]),
                           f"{h['nombre']} - sesión {k}"[:255], STATUS_CLASE, None, SEED_USER))
    insertar_lote(cur, "clases", ["idHorario", "idParalelo", "idAsignatura", "fecha", "tema",
                                  "status", "comentarios", "idUser"], clases)
    cols = ["idClase", "idAlumno", "asistio", "idUser"]
    cur.execute("SELECT id, idParalelo FROM clases WHERE idUser=%s", (SEED_USER,))
    lote = []
    for c in cur.fetchall():
        for al in alumnos_por_par[c["idParalelo"]]:
            codigo = rng.choices(CODIGOS_ASIST, PESOS_ASIST[al["riesgo"]])[0]
            lote.append((c["id"], al["id"], codigo, SEED_USER))
        if len(lote) >= 20000:
            insertar_lote(cur, "asistencias", cols, lote)
            lote = []
    insertar_lote(cur, "asistencias", cols, lote)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reset", action="store_true", help="borra lo sintético y regenera")
    ap.add_argument("--solo-reset", action="store_true", help="solo borra lo sintético")
    ap.add_argument("--sin-clases", action="store_true", help="no genera clases ni asistencia")
    ap.add_argument("--dry-run", action="store_true", help="ejecuta todo y revierte al final")
    ap.add_argument("--hasta", type=date.fromisoformat, default=date.today(),
                    help="fecha de corte YYYY-MM-DD para notas y clases (por defecto hoy)")
    args = ap.parse_args()
    global SEED_USER

    conn = conectar()
    cur = conn.cursor()
    try:
        verificar_esquema(cur)
        if args.reset or args.solo_reset:
            print("Borrando datos sintéticos anteriores...")
            borrar_sinteticos(cur)
            if args.solo_reset:
                conn.commit()
                return
        cur.execute("SELECT COUNT(*) AS n FROM paralelos WHERE aniolectivo_id=%s", (ANIOLECTIVO_ID,))
        if cur.fetchone()["n"] > 0:
            sys.exit(f"Ya hay paralelos en el año lectivo {ANIOLECTIVO_ID}. "
                     "Usa --reset si son sintéticos; si son reales, revisa antes de continuar.")
        anio, cfg, subs, cursos, ca = cargar_base(cur)
        SEED_USER = insertar(cur, "usuarios", {
            "nombre": "Usuario sintético", "email": SEED_EMAIL,
            "password_hash": "SINTETICO-SIN-LOGIN", "status": STATUS_ACTIVO,
            "comentario": "Firma de los datos sintéticos; se borra con --reset",
            "rol_id": None, "cambioClave": 0, "idUser": None})
        print(f"Escala {cfg['min']}-{cfg['max']}, aprueba con {cfg['aprueba']}, "
              f"{len(subs)} subperiodos, {len(cursos)} cursos con asignaturas. Corte: {args.hasta}")
        plan = planificar(cursos, ca)
        profes = crear_profesores(cur, plan)
        alumnos_por_par = crear_estructura(cur, plan, profes, anio)
        horarios = crear_horarios(cur, plan)
        crear_planificaciones_y_notas(cur, plan, alumnos_por_par, subs, cfg, args.hasta)
        if not args.sin_clases:
            crear_clases_y_asistencia(cur, horarios, subs, alumnos_por_par, args.hasta)
        print("\nFilas creadas:")
        for tabla, n in conteo.items():
            print(f"  {tabla:<22}{n:>9}")
        if args.dry_run:
            conn.rollback()
            print("\n--dry-run: todo revertido, no se guardó nada.")
        else:
            conn.commit()
            print("\nListo. Datos guardados.")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()