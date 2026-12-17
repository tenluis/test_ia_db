# Esquema de la base de datos escolar

Base de datos MySQL/MariaDB de un colegio. Contiene datos sintéticos del año lectivo 2. Solo se permiten consultas SELECT.

## Reglas y convenciones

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

## Tablas

### alumnos

Estudiantes de la institución.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `nombres` | varchar(255) |  |
| `p_apellido` | varchar(255) |  |
| `s_apellido` | varchar(255) |  |
| `fecha_nac` | datetime |  |
| `sexo` | varchar(2) | M o F. Valores existentes: `F`, `M`. |
| `status` | varchar(1) |  |

### aniolectivo

Años lectivos.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `code` | varchar(30) |  |
| `fecha_ini` | datetime |  |
| `fecha_fin` | datetime |  |
| `status` | varchar(1) |  |

### aniolectivo_config

Configuración de calificación de cada año lectivo (escala y nota mínima para aprobar).

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `aniolectivo_id` | int(11) | Referencia a `aniolectivo.id`. |
| `nota_min` | float |  |
| `nota_max` | float |  |
| `min_aprueba` | float | Nota mínima para aprobar. |
| `decimales` | int(11) |  |

### aniolectivo_periodos

Periodos en que se divide un año lectivo.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `aniolectivo_id` | int(11) | Referencia a `aniolectivo.id`. |
| `nombre` | varchar(80) |  |
| `tipo` | varchar(20) |  |
| `orden` | int(11) |  |
| `fecha_ini` | datetime |  |
| `fecha_fin` | datetime |  |
| `cerrado` | tinyint(1) |  |

### aniolectivo_subperiodos

Subperiodos (por ejemplo, parciales) dentro de cada periodo.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `periodo_id` | int(11) | Referencia a `aniolectivo_periodos.id`. |
| `nombre` | varchar(80) |  |
| `tipo` | varchar(20) |  |
| `orden` | int(11) |  |
| `peso` | int(11) |  |
| `fecha_ini` | datetime |  |
| `fecha_fin` | datetime |  |
| `cerrado` | tinyint(1) |  |

### asignaturas

Catálogo de asignaturas.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `code` | varchar(10) |  |
| `name` | varchar(255) |  |
| `status` | varchar(1) |  |

### asistencias

Asistencia de un alumno a una clase.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `idClase` | int(11) | Referencia a `clases.id`. |
| `idAlumno` | int(11) | Referencia a `alumnos.id`. |
| `asistio` | varchar(2) | Código de asistencia: PR, AT, FJ, FI, AU. Valores existentes: `AT`, `AU`, `FI`, `FJ`, `PR`. |

### clases

Sesiones de clase dictadas, asociadas a un horario y con fecha.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `idHorario` | int(11) | Referencia a `horarios.id`. |
| `idParalelo` | int(11) | Referencia a `paralelos.id`. |
| `idAsignatura` | int(11) | Referencia a `asignaturas.id`. |
| `fecha` | datetime | Fecha y hora de inicio de la clase. |
| `tema` | varchar(255) |  |
| `status` | varchar(2) | Estado de la clase ('IM' = impartida). Valores existentes: `IM`. |
| `comentarios` | varchar(255) |  |

### cursoasignaturas

Qué asignaturas componen cada curso.

| Columna | Tipo | Descripción |
|---|---|---|
| `idCurso` | int(11) | Clave primaria. Referencia a `cursos.id`. |
| `idAsignatura` | int(11) | Clave primaria. Referencia a `asignaturas.id`. |
| `esPromediable` | varchar(2) |  |
| `tipoCalificacion` | varchar(1) |  |

### cursos

Cursos o grados (por ejemplo, tercero de basica).

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `name` | varchar(100) |  |
| `status` | varchar(1) |  |
| `tipoCalificacion` | varchar(1) |  |

### empleados

Personal de la institución; los docentes tienen cargo 'Docente'.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `nombres` | varchar(255) |  |
| `p_apellido` | varchar(255) |  |
| `s_apellido` | varchar(255) |  |
| `cargo` | varchar(100) |  |
| `status` | varchar(1) |  |

### horarios

Horario semanal: qué asignatura, profesor y aula tiene un paralelo en cada día y hora.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `idParalelo` | int(11) | Referencia a `paralelos.id`. |
| `idAsignatura` | int(11) | Referencia a `asignaturas.id`. |
| `idProfesor` | int(11) |  |
| `diaSemana` | int(11) | Día de la semana: 1 = lunes ... 5 = viernes. Valores existentes: `1`, `2`, `3`, `4`, `5`. |
| `horaInicio` | time |  |
| `horaFin` | time |  |
| `aula` | varchar(50) |  |
| `status` | varchar(1) |  |

### matricula

Inscripción de un alumno en un paralelo para un año lectivo.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `id_alumno` | int(11) | Referencia a `alumnos.id`. |
| `id_paralelo` | int(11) | Referencia a `paralelos.id`. |
| `status` | varchar(20) | Estado de la matrícula ('A' = activa). Valores existentes: `A`. |
| `fecha_ins` | datetime |  |
| `nro_matricula` | varchar(50) |  |
| `comentarios` | varchar(254) |  |

### notas

Calificación de un alumno en una actividad evaluable.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `idAlumno` | int(11) | Referencia a `alumnos.id`. |
| `idActividad` | int(11) | Actividad evaluada. Referencia a `plansdetalle.id`. |
| `valor` | float | Calificación de 1 a 10. |
| `motivo` | varchar(100) |  |

### paraleloasignaturas

Asignatura dictada en un paralelo y su profesor. Su id se usa como idParaleloAsignaturas en otras tablas.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `idParalelo` | int(11) | Referencia a `paralelos.id`. |
| `idAsignatura` | int(11) | Referencia a `asignaturas.id`. |
| `tipoCalificacion` | varchar(1) |  |
| `esPromediable` | varchar(2) |  |
| `idProfesor` | int(11) | Docente que dicta la asignatura en ese paralelo. Referencia a `empleados.id`. |

### paralelos

Grupos de estudiantes de un curso en un año lectivo; tienen un tutor.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `aniolectivo_id` | int(11) | Referencia a `aniolectivo.id`. |
| `idCurso` | int(11) | Referencia a `cursos.id`. |
| `name` | varchar(25) | Letra del paralelo (A, B, C...). Valores existentes: `A`, `B`, `C`, `J`. |
| `turno` | varchar(10) | Valores existentes: `Matutino`, `Vespertino`. |
| `cantMax` | int(11) |  |
| `idTutor` | int(11) | Docente tutor del paralelo. Referencia a `empleados.id`. |
| `tipoCalificacion` | varchar(1) |  |
| `status` | varchar(1) |  |

### planificaciones

Planificación de una asignatura para un paralelo en un subperiodo.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `idSubPeriodo` | int(11) | Referencia a `aniolectivo_subperiodos.id`. |
| `idParalelo` | int(11) | Referencia a `paralelos.id`. |
| `idAsignatura` | int(11) | Referencia a `asignaturas.id`. |

### plansdetalle

Actividades evaluables (tareas, lecciones, exámenes) de una planificación.

| Columna | Tipo | Descripción |
|---|---|---|
| `id` | int(11) | Clave primaria. |
| `idPlan` | int(11) | Referencia a `planificaciones.id`. |
| `actividad` | varchar(50) | Nombre de la actividad (Tarea 1, Examen 1...). |
| `detalle` | varchar(254) |  |
| `ponderacion` | float | Peso porcentual de la actividad dentro de su planificación (suman 100). |
| `fechaAsignacion` | datetime |  |
| `fechaEntrega` | datetime | Fecha de entrega o de aplicación de la actividad. |
| `adjunto` | varchar(2) | Valores existentes: `NO`, `SI`. |
