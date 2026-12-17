#!/usr/bin/env python3
"""
Genera esquema_ia.md: la descripción del esquema que irá en el prompt del asistente.

Se conecta con el usuario de SOLO LECTURA (ia_lector). Como MySQL/MariaDB solo muestra en
information_schema lo que ese usuario puede ver, el documento incluye únicamente las
tablas y columnas permitidas: lo que el documento no menciona, el modelo no lo conoce.

.env (además de lo que ya tienes):
    DB_RO_USER=ia_lector
    DB_RO_PASSWORD=la_clave_del_usuario_de_solo_lectura

Uso:  pip install pymysql python-dotenv  &&  python generar_doc_esquema.py
Después REVISA y completa esquema_ia.md a mano: tu criterio vale más que el mío.
"""
import os
from collections import defaultdict

import pymysql
from dotenv import load_dotenv

SALIDA = "esquema_ia.md"
COLUMNAS_AUDITORIA = {"idUser", "created", "updated"}   # ruido para el modelo

INTRO = (
    "Base de datos MySQL/MariaDB de un colegio. Contiene datos sintéticos del año lectivo 2. "
    "Solo se permiten consultas SELECT."
)

# Reglas del negocio y convenciones. EDÍTALAS: son lo que el modelo no puede adivinar.
REGLAS = """\
- Las notas van de 1 a 10 y se aprueba con 7 o más (ver `aniolectivo_config`: `nota_min`, `nota_max`, `min_aprueba`).
- Asistencia (`asistencias.asistio`): PR = presente, AT = atraso, FJ = falta justificada, FI = falta injustificada, AU = ausente.
- Convención: las inasistencias son FJ, FI y AU; el atraso (AT) cuenta como asistencia. Porcentaje de asistencia = (PR + AT) / total de registros.
- `matricula.status = 'A'` es matrícula activa. 
- Clases (`clases.status`): IM = clase impartida, PE = Clase Pendiente, CA = Clase Cancelada
- Considerar solo clases impartidas (IM) en preguntas de asistencia
- Nombre completo de un alumno: `nombres`, `p_apellido` (primer apellido) y `s_apellido` (segundo apellido).
- Un paralelo es un grupo de un curso en un año lectivo (por ejemplo, curso 3 paralelo A). Para filtrar por año lectivo usar `paralelos.aniolectivo_id`.
- Camino de las notas: `notas.idActividad` -> `plansdetalle` -> `planificaciones` (paralelo, asignatura, subperiodo).
- Camino de la asistencia: `asistencias.idClase` -> `clases` (paralelo, asignatura, fecha).
- Camino de los alumnos: `alumnos` -> `matricula` -> `paralelos`.
- Promedio ponderado de una asignatura en un subperiodo: SUM(nota * ponderacion) / SUM(ponderacion) sobre las actividades de su planificación.
- Los nombres de columnas distinguen mayúsculas (`idAlumno`, `idClase`): usarlos tal cual.
- Los datos están organizados por año lectivo; salvo que se indique otro, usar el año 2 (`paralelos.aniolectivo_id = 2`), excepto datos generales como alumnos, cursos. empleados.
"""

TABLAS_DESC = {
    "alumnos": "Estudiantes de la institución.",
    "empleados": "Personal de la institución; los docentes tienen cargo 'Docente'.",
    "cursos": "Cursos o grados (por ejemplo, tercero de basica).",
    "asignaturas": "Catálogo de asignaturas.",
    "cursoasignaturas": "Qué asignaturas componen cada curso.",
    "aniolectivo": "Años lectivos.",
    "aniolectivo_config": "Configuración de calificación de cada año lectivo (escala y nota mínima para aprobar).",
    "aniolectivo_periodos": "Periodos en que se divide un año lectivo.",
    "aniolectivo_subperiodos": "Subperiodos (por ejemplo, parciales) dentro de cada periodo.",
    "paralelos": "Grupos de estudiantes de un curso en un año lectivo; tienen un tutor.",
    "paraleloasignaturas": "Asignatura dictada en un paralelo y su profesor. Su id se usa como idParaleloAsignaturas en otras tablas.",
    "matricula": "Inscripción de un alumno en un paralelo para un año lectivo.",
    "horarios": "Horario semanal: qué asignatura, profesor y aula tiene un paralelo en cada día y hora.",
    "planificaciones": "Planificación de una asignatura para un paralelo en un subperiodo.",
    "plansdetalle": "Actividades evaluables (tareas, lecciones, exámenes) de una planificación.",
    "notas": "Calificación de un alumno en una actividad evaluable.",
    "clases": "Sesiones de clase dictadas, asociadas a un horario y con fecha.",
    "asistencias": "Asistencia de un alumno a una clase.",
}

COLUMNAS_DESC = {
    ("notas", "valor"): "Calificación de 1 a 10.",
    ("notas", "idActividad"): "Actividad evaluada.",
    ("asistencias", "asistio"): "Código de asistencia: PR, AT, FJ, FI, AU.",
    ("plansdetalle", "actividad"): "Nombre de la actividad (Tarea 1, Examen 1...).",
    ("plansdetalle", "ponderacion"): "Peso porcentual de la actividad dentro de su planificación (suman 100).",
    ("plansdetalle", "fechaEntrega"): "Fecha de entrega o de aplicación de la actividad.",
    ("horarios", "diaSemana"): "Día de la semana: 1 = lunes ... 5 = viernes.",
    ("paralelos", "name"): "Letra del paralelo (A, B, C...).",
    ("paralelos", "idTutor"): "Docente tutor del paralelo.",
    ("paraleloasignaturas", "idProfesor"): "Docente que dicta la asignatura en ese paralelo.",
    ("matricula", "status"): "Estado de la matrícula ('A' = activa).",
    ("clases", "status"): "Estado de la clase ('IM' = impartida).",
    ("clases", "fecha"): "Fecha y hora de inicio de la clase.",
    ("alumnos", "sexo"): "M o F.",
    ("aniolectivo_config", "min_aprueba"): "Nota mínima para aprobar.",
}

# Columnas de pocos valores distintos: se consultan para documentar los valores reales.
VALORES_OBSERVADOS = [
    ("matricula", "status"), ("clases", "status"), ("asistencias", "asistio"),
    ("paralelos", "name"), ("paralelos", "turno"), ("paralelos", "aniolectivo_id"),
    ("alumnos", "sexo"), ("horarios", "diaSemana"), ("plansdetalle", "adjunto"),
    ("asignaturas", "name"), ("cursos", "name"),
]


def render(tablas, columnas, fks, valores):
    out = ["# Esquema de la base de datos escolar", "", INTRO, "", "## Reglas y convenciones", "", REGLAS,
           "## Tablas", ""]
    for t in tablas:
        out += [f"### {t}", ""]
        if t in TABLAS_DESC:
            out += [TABLAS_DESC[t], ""]
        out += ["| Columna | Tipo | Descripción |", "|---|---|---|"]
        for c in columnas[t]:
            if c["c"] in COLUMNAS_AUDITORIA:
                continue
            partes = []
            if c["k"] == "PRI":
                partes.append("Clave primaria.")
            d = COLUMNAS_DESC.get((t, c["c"]))
            if d:
                partes.append(d)
            ref = fks.get((t, c["c"]))
            if ref:
                partes.append(f"Referencia a `{ref[0]}.{ref[1]}`.")
            v = valores.get((t, c["c"]))
            if v:
                partes.append("Valores existentes: " + ", ".join(f"`{x}`" for x in v) + ".")
            out.append(f"| `{c['c']}` | {c['ty']} | {' '.join(partes)} |")
        out.append("")
    return "\n".join(out)


def main():
    load_dotenv()
    conn = pymysql.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"), port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_RO_USER", "ia_lector"), password=os.getenv("DB_RO_PASSWORD", ""),
        database=os.getenv("DB_NAME", "edufenix10"), charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor)
    cur = conn.cursor()

    cur.execute("SELECT table_name AS t, column_name AS c, column_type AS ty, column_key AS k "
                "FROM information_schema.columns WHERE table_schema = DATABASE() "
                "ORDER BY table_name, ordinal_position")
    columnas = defaultdict(list)
    for r in cur.fetchall():
        columnas[r["t"]].append(r)
    tablas = sorted(columnas)

    cur.execute("SELECT table_name AS t, column_name AS c, referenced_table_name AS rt, "
                "referenced_column_name AS rc FROM information_schema.key_column_usage "
                "WHERE table_schema = DATABASE() AND referenced_table_name IS NOT NULL")
    fks = {(r["t"], r["c"]): (r["rt"], r["rc"]) for r in cur.fetchall() if r["rt"] in columnas}

    valores = {}
    for t, c in VALORES_OBSERVADOS:
        if t in columnas and any(x["c"] == c for x in columnas[t]):
            cur.execute(f"SELECT DISTINCT `{c}` AS v FROM `{t}` WHERE `{c}` IS NOT NULL ORDER BY 1 LIMIT 20")
            valores[(t, c)] = [r["v"] for r in cur.fetchall()]
    conn.close()

    texto = render(tablas, columnas, fks, valores)
    with open(SALIDA, "w", encoding="utf-8") as f:
        f.write(texto)
    sin_desc = [t for t in tablas if t not in TABLAS_DESC]
    print(f"{SALIDA} generado: {len(tablas)} tablas, {len(texto)} caracteres.")
    if sin_desc:
        print("Tablas sin descripción (añádelas en TABLAS_DESC):", ", ".join(sin_desc))


if __name__ == "__main__":
    main()