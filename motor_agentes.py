import json
import re
import subprocess
import time
from datetime import date, datetime, time as dt_time, timedelta
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional, Tuple
from uuid import UUID

import mysql.connector
import psycopg2
import sqlglot
from google import genai
from google.genai import types
from neo4j import GraphDatabase
from pymongo import MongoClient
from sqlglot import exp
from sqlglot.errors import ParseError

from config import (
    CASSANDRA_CONTAINER,
    CASSANDRA_KEYSPACE,
    Dialecto,
    GEMINI_API_KEY,
    MODELO_GEMINI,
    MONGO_DB,
    MONGO_URI,
    NEO4J_AUTH,
    NEO4J_URI,
    PATRONES_MYSQL,
    PATRONES_POSTGRES,
    SQL_CONFIG,
)

LogFn = Callable[[str, Optional[int]], None]


def obtener_cliente_gemini() -> genai.Client:
    if not GEMINI_API_KEY:
        raise RuntimeError("Falta GEMINI_API_KEY en el archivo .env.")
    return genai.Client(api_key=GEMINI_API_KEY)


def llamar_gemini_seguro(
    client: genai.Client,
    contents: Any,
    log: Optional[LogFn] = None,
    config: Optional[types.GenerateContentConfig] = None,
    max_reintentos: int = 4,
) -> str:
    """Llama a Gemini con reintentos ante 503 / saturación temporal."""
    ultimo_err: Optional[Exception] = None
    for intento in range(1, max_reintentos + 1):
        try:
            resp = client.models.generate_content(
                model=MODELO_GEMINI,
                contents=contents,
                config=config,
            )
            texto = (resp.text or "").strip()
            if not texto:
                raise RuntimeError("Gemini devolvió una respuesta vacía.")
            return texto
        except Exception as e:
            ultimo_err = e
            msg = str(e)
            es_transitorio = any(
                k in msg for k in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "500", "INTERNAL", "overloaded")
            )
            if es_transitorio and intento < max_reintentos:
                espera = intento * 2
                if log:
                    log(f"  [Gemini ocupado/503] Reintentando en {espera}s ({intento}/{max_reintentos})...", None)
                time.sleep(espera)
                continue
            raise
    raise RuntimeError(f"Fallo tras reintentos con Gemini: {ultimo_err}")


def serializar_json_seguro(datos: Any) -> str:
    """Serializa tipos SQL/Python (Decimal, date, datetime, UUID, bytes, etc.) a JSON."""
    def _default(obj: Any):
        if isinstance(obj, Decimal):
            return float(obj)
        if isinstance(obj, (datetime, date, dt_time)):
            return obj.isoformat()
        if isinstance(obj, UUID):
            return str(obj)
        if isinstance(obj, timedelta):
            return obj.total_seconds()
        if isinstance(obj, (bytes, bytearray, memoryview)):
            return bytes(obj).decode("utf-8", errors="replace")
        if isinstance(obj, (set, frozenset)):
            return list(obj)
        return str(obj)

    return json.dumps(datos, default=_default, ensure_ascii=False, indent=2)


def conectar_sql(dialecto: Dialecto, database_override: Optional[str] = None):
    cfg = dict(SQL_CONFIG[dialecto])
    if database_override:
        key = "dbname" if dialecto == "postgres" else "database"
        cfg[key] = database_override
    if dialecto == "postgres":
        return psycopg2.connect(**cfg)
    return mysql.connector.connect(**cfg)


def extraer_bd_objetivo(sql: str, dialecto: Dialecto) -> Optional[str]:
    """Detecta si el script especifica una base de datos con USE o CREATE DATABASE en MySQL."""
    limpio = limpiar_comentarios_y_literales(sql, conservar_etiquetas_dolar=True)
    if dialecto == "mysql":
        m_use = re.search(r"\bUSE\s+`?([a-zA-Z0-9_]+)`?\s*(?:;|$)", limpio, re.I | re.M)
        if m_use:
            return m_use.group(1)
        m_db = re.search(
            r"\bCREATE\s+(?:DATABASE|SCHEMA)\s+(?:IF\s+NOT\s+EXISTS\s+)?`?([a-zA-Z0-9_]+)`?\s*(?:;|$)",
            limpio,
            re.I | re.M,
        )
        if m_db:
            return m_db.group(1)
    return None


def limpiar_bloques_codigo(texto: str) -> str:
    match = re.search(r"```(?:\w+)?\s*(.*?)```", texto, re.I | re.S)
    return match.group(1).strip() if match else texto.strip()


def limpiar_comentarios_y_literales(sql: str, conservar_etiquetas_dolar: bool = True) -> str:
    """Limpia comentarios (--, #, /* */) y literales de texto."""
    resultado = list(sql)
    i, n = 0, len(sql)

    def ocultar(inicio: int, fin: int):
        for pos in range(inicio, fin):
            if resultado[pos] not in ("\n", "\r"):
                resultado[pos] = " "

    while i < n:
        if sql.startswith("/*", i):
            fin = sql.find("*/", i + 2)
            fin = n if fin == -1 else fin + 2
            ocultar(i, fin)
            i = fin
            continue

        if sql.startswith("--", i):
            fin = sql.find("\n", i)
            fin = n if fin == -1 else fin
            ocultar(i, fin)
            i = fin
            continue

        if sql[i] == "#":
            fin = sql.find("\n", i)
            fin = n if fin == -1 else fin
            ocultar(i, fin)
            i = fin
            continue

        if sql[i] in ("'", '"'):
            comilla = sql[i]
            inicio = i
            i += 1
            while i < n:
                if sql[i] == "\\":
                    i += 2
                    continue
                if sql[i] == comilla:
                    if i + 1 < n and sql[i + 1] == comilla:
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            ocultar(inicio, i)
            continue

        if sql[i] == "`":
            i += 1
            while i < n:
                if sql[i] == "`":
                    if i + 1 < n and sql[i + 1] == "`":
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            continue

        if conservar_etiquetas_dolar and sql[i] == "$":
            m = re.match(r"\$[a-zA-Z_0-9]*\$", sql[i:])
            if m:
                etiqueta = m.group(0)
                cierre = sql.find(etiqueta, i + len(etiqueta))
                if cierre != -1:
                    ocultar(i + len(etiqueta), cierre)
                    i = cierre + len(etiqueta)
                    continue

        i += 1

    return "".join(resultado)


def dividir_sentencias_sql(sql: str, dialecto: Dialecto) -> List[str]:
    if dialecto == "mysql":
        sentencias: List[str] = []
        delimitador = ";"
        buffer: List[str] = []
        for linea in sql.splitlines():
            m = re.match(r"^\s*DELIMITER\s+(\S+)\s*$", linea, re.IGNORECASE)
            if m:
                delimitador = m.group(1)
                continue
            buffer.append(linea)
            acumulado = "\n".join(buffer).strip()
            if acumulado.endswith(delimitador):
                stmt = acumulado[: -len(delimitador)].strip()
                if stmt:
                    sentencias.append(stmt)
                buffer = []
        resto = "\n".join(buffer).strip()
        if resto:
            sentencias.append(resto)
        return sentencias

    sentencias = []
    actual: List[str] = []
    i, n = 0, len(sql)
    en_comilla = False
    tag_dolar: Optional[str] = None

    while i < n:
        ch = sql[i]
        if not en_comilla and not tag_dolar and sql[i : i + 2] == "--":
            fin = sql.find("\n", i)
            i = n if fin == -1 else fin + 1
            continue
        if not en_comilla and not tag_dolar and sql[i : i + 2] == "/*":
            fin = sql.find("*/", i + 2)
            i = n if fin == -1 else fin + 2
            continue
        if not tag_dolar and ch == "'":
            en_comilla = not en_comilla
            actual.append(ch)
            i += 1
            continue
        if not en_comilla and ch == "$":
            m = re.match(r"\$[a-zA-Z_0-9]*\$", sql[i:])
            if m:
                etiqueta = m.group(0)
                if tag_dolar is None:
                    tag_dolar = etiqueta
                elif tag_dolar == etiqueta:
                    tag_dolar = None
                actual.append(etiqueta)
                i += len(etiqueta)
                continue
        if not en_comilla and not tag_dolar and ch == ";":
            stmt = "".join(actual).strip()
            if stmt:
                sentencias.append(stmt)
            actual = []
            i += 1
            continue
        actual.append(ch)
        i += 1

    resto = "".join(actual).strip()
    if resto:
        sentencias.append(resto)
    return sentencias


def es_rutina(stmt: str) -> bool:
    return bool(re.match(r"^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:PROCEDURE|FUNCTION|TRIGGER)\b", stmt, re.I))


def es_consulta_o_llamada(stmt: str) -> bool:
    return bool(re.match(r"^\s*(?:SELECT|WITH|CALL|SHOW)\b", stmt, re.I))


def es_dml_datos(stmt: str) -> bool:
    return bool(re.match(r"^\s*(?:INSERT|UPDATE|DELETE)\b", stmt, re.I))


def es_sentencia_bd_mysql(stmt: str) -> bool:
    return bool(re.match(r"^\s*(?:CREATE\s+(?:DATABASE|SCHEMA)|DROP\s+(?:DATABASE|SCHEMA)|USE)\b", stmt, re.I))


def analizar_dependencias_tablas(sql: str, dialecto: Dialecto) -> Dict[str, Any]:
    """Identifica tablas independientes vs dependientes y su orden topológico por FK."""
    tablas: set[str] = set()
    deps: Dict[str, set[str]] = {}
    try:
        sentencias = sqlglot.parse(sql, read=dialecto)
    except Exception:
        return {"independientes": [], "dependientes": [], "orden_insercion": [], "dependencias": {}}

    for s in sentencias:
        if isinstance(s, exp.Create) and str(s.args.get("kind", "")).upper() == "TABLE":
            objetivo = s.this.this if isinstance(s.this, exp.Schema) else s.this
            if isinstance(objetivo, exp.Table) and objetivo.name:
                t = objetivo.name.lower()
                tablas.add(t)
                deps.setdefault(t, set())

    for s in sentencias:
        if isinstance(s, exp.Create) and str(s.args.get("kind", "")).upper() == "TABLE":
            objetivo = s.this.this if isinstance(s.this, exp.Schema) else s.this
            if isinstance(objetivo, exp.Table) and objetivo.name:
                hija = objetivo.name.lower()
                if hija not in deps:
                    continue
                for ref in s.find_all(exp.Reference):
                    t_ref = ref.this.this if isinstance(ref.this, exp.Schema) else ref.this
                    if isinstance(t_ref, exp.Table) and t_ref.name:
                        padre = t_ref.name.lower()
                        if padre in tablas and padre != hija:
                            deps[hija].add(padre)

    independientes = sorted([t for t, padres in deps.items() if not padres])
    dependientes = sorted([t for t, padres in deps.items() if padres])

    pendientes = {t: set(p) for t, p in deps.items()}
    orden: List[str] = []
    while pendientes:
        libres = sorted([t for t, p in pendientes.items() if not p])
        if not libres:
            orden.extend(sorted(pendientes.keys()))
            break
        for t in libres:
            orden.append(t)
            pendientes.pop(t)
            for p in pendientes.values():
                p.discard(t)

    return {
        "independientes": independientes,
        "dependientes": dependientes,
        "orden_insercion": orden,
        "dependencias": {k: sorted(list(v)) for k, v in deps.items()},
    }


def construir_diccionario_neo4j(esquema: Dict[str, Any]) -> Dict[str, Any]:
    """Construye el diccionario explícito de nodos y relaciones para Neo4j."""
    dicc: Dict[str, Any] = {"nodos": {}, "relaciones": []}
    for tabla, info in esquema.get("tablas", {}).items():
        cols = [c["nombre"] for c in info.get("columnas", [])]
        dicc["nodos"][tabla] = {
            "etiqueta": tabla.capitalize(),
            "pk": info.get("pk", []),
            "propiedades": cols,
        }
    for rel in esquema.get("relaciones", []):
        dicc["relaciones"].append({
            "origen": rel["desde_tabla"],
            "destino": rel["hacia_tabla"],
            "tipo": f"REFERENCIA_{rel['hacia_tabla'].upper()}",
            "columna_origen": rel["desde_columna"],
            "columna_destino": rel["hacia_columna"],
        })
    return dicc


# ==============================================================================
# FASE 1: DETECCIÓN ESTRICTA, VALIDACIÓN CON ROLLBACK Y AUTOCORRECCIÓN
# ==============================================================================
def validar_sintaxis_estatica(sql: str, dialecto: Dialecto) -> Tuple[bool, Optional[str]]:
    sentencias = dividir_sentencias_sql(sql, dialecto)
    if not sentencias:
        return False, "El script SQL está vacío."
    for stmt in sentencias:
        if es_rutina(stmt):
            continue
        try:
            sqlglot.parse(stmt, read=dialecto)
        except ParseError as e:
            return False, f"[Sintaxis sqlglot] {e}"
    return True, None


def detectar_dialecto(sql: str) -> Tuple[Dialecto, Dict[str, Any]]:
    limpio = limpiar_comentarios_y_literales(sql, conservar_etiquetas_dolar=True)
    puntos_mysql, puntos_postgres = 0, 0
    hallazgos_mysql, hallazgos_postgres = [], []

    for patron, peso, etq in PATRONES_MYSQL:
        if re.search(patron, limpio, re.I | re.S):
            puntos_mysql += peso
            hallazgos_mysql.append(f"{etq} (+{peso})")

    for patron, peso, etq in PATRONES_POSTGRES:
        if re.search(patron, limpio, re.I | re.S):
            puntos_postgres += peso
            hallazgos_postgres.append(f"{etq} (+{peso})")

    val_my, _ = validar_sintaxis_estatica(sql, "mysql")
    val_pg, _ = validar_sintaxis_estatica(sql, "postgres")
    if val_my and not val_pg:
        puntos_mysql += 4
        hallazgos_mysql.append("parseo exclusivo sqlglot (+4)")
    elif val_pg and not val_my:
        puntos_postgres += 4
        hallazgos_postgres.append("parseo exclusivo sqlglot (+4)")

    dialecto: Dialecto = "postgres" if puntos_postgres > puntos_mysql else "mysql"
    return dialecto, {
        "dialecto": dialecto,
        "puntos_mysql": puntos_mysql,
        "puntos_postgres": puntos_postgres,
        "hallazgos_mysql": hallazgos_mysql,
        "hallazgos_postgres": hallazgos_postgres,
    }


def limpiar_base_relacional(dialecto: Dialecto, bd_activa: Optional[str] = None) -> None:
    if dialecto == "postgres":
        conn = conectar_sql("postgres", database_override=bd_activa)
        try:
            conn.autocommit = True
            cur = conn.cursor()
            cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
            cur.close()
        finally:
            conn.close()
    else:
        bd = bd_activa or SQL_CONFIG["mysql"]["database"]
        conn = conectar_sql("mysql", database_override="mysql")
        try:
            conn.autocommit = True
            cur = conn.cursor()
            cur.execute(f"DROP DATABASE IF EXISTS `{bd}`;")
            cur.execute(f"CREATE DATABASE `{bd}`;")
            cur.close()
        finally:
            conn.close()


def validar_en_docker(sql: str, dialecto: Dialecto) -> Tuple[bool, Optional[str]]:
    sentencias = dividir_sentencias_sql(sql, dialecto)
    if dialecto == "postgres":
        conn = None
        try:
            conn = conectar_sql("postgres")
            conn.autocommit = False
            with conn.cursor() as cur:
                cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
                for stmt in sentencias:
                    cur.execute(stmt)
            conn.rollback()
            return True, None
        except Exception as e:
            if conn:
                conn.rollback()
            return False, f"[PostgreSQL Docker ROLLBACK] {e}"
        finally:
            if conn:
                conn.close()
    else:
        conn = None
        try:
            conn = conectar_sql("mysql", database_override="mysql")
            conn.autocommit = False
            cur = conn.cursor()
            cur.execute("DROP DATABASE IF EXISTS validacion_tmp;")
            cur.execute("CREATE DATABASE validacion_tmp;")
            cur.execute("USE validacion_tmp;")
            for stmt in sentencias:
                if es_sentencia_bd_mysql(stmt):
                    continue
                cur.execute(stmt)
                if cur.with_rows:
                    cur.fetchall()
            conn.rollback()
            cur.execute("DROP DATABASE IF EXISTS validacion_tmp;")
            cur.close()
            return True, None
        except Exception as e:
            if conn:
                try:
                    conn.rollback()
                except Exception:
                    pass
            return False, f"[MySQL Docker] {e}"
        finally:
            if conn and conn.is_connected():
                conn.close()


def agente_corregir_sql(
    client: genai.Client,
    sql_original: str,
    dialecto: Dialecto,
    log: LogFn,
    max_reintentos: int = 3,
) -> str:
    sql_limpio = limpiar_comentarios_y_literales(sql_original, conservar_etiquetas_dolar=True).strip()
    base_trabajo = sql_limpio if sql_limpio else sql_original.strip()

    ok, error = validar_sintaxis_estatica(base_trabajo, dialecto)
    if ok:
        ok, error = validar_en_docker(base_trabajo, dialecto)
    if ok:
        log(f"[Fase 1] Script limpio y válido en sintaxis y en {dialecto.upper()} Docker.", 20)
        return base_trabajo

    log(f"[Fase 1] Error detectado: {error}", 12)
    log("[Fase 1] Agente Corrector Gemini trabajando...", 15)

    sql_actual = base_trabajo
    ultimo_error = error or ""

    for intento in range(1, max_reintentos + 1):
        prompt = f"""Eres un DBA experto en {dialecto.upper()}.
Corrige el siguiente script SQL (tablas, PK, FK, restricciones CHECK/UNIQUE, procedimientos/funciones y consultas) para que ejecute sin errores en {dialecto.upper()}.
- Mantén el dialecto {dialecto.upper()}, las tablas, columnas, procedimientos y relaciones originales.
- En MySQL, si hay procedimientos/funciones, usa DELIMITER // ... DELIMITER ;.
- En PostgreSQL, si hay procedimientos/funciones, usa bloques $$ ... $$ y LANGUAGE plpgsql.
- Devuelve ÚNICAMENTE el código SQL corregido, sin explicaciones ni markdown.

Error reportado:
{ultimo_error}

Script SQL:
{sql_actual}
"""
        texto_resp = llamar_gemini_seguro(client, prompt, log=log)
        candidato = limpiar_bloques_codigo(texto_resp)

        ok_sin, err_sin = validar_sintaxis_estatica(candidato, dialecto)
        if not ok_sin:
            sql_actual, ultimo_error = candidato, err_sin or ""
            log(f"  [Intento {intento}/{max_reintentos}] Error de sintaxis: {err_sin}", 16)
            continue

        ok_doc, err_doc = validar_en_docker(candidato, dialecto)
        if ok_doc:
            log(f"[Fase 1] Script corregido y verificado en Docker (intento {intento}).", 22)
            return candidato

        sql_actual, ultimo_error = candidato, err_doc or ""
        log(f"  [Intento {intento}/{max_reintentos}] Error en Docker: {err_doc}", 18)

    raise RuntimeError(f"No se pudo corregir el script tras {max_reintentos} intentos: {ultimo_error}")


# ==============================================================================
# FASE 2: MATERIALIZAR DDL/PROCEDIMIENTOS E INSPECCIONAR ESQUEMA
# ==============================================================================
def materializar_esquema(
    sql_corregido: str,
    dialecto: Dialecto,
    log: LogFn,
) -> Tuple[List[str], Optional[str]]:
    bd_script = extraer_bd_objetivo(sql_corregido, dialecto)
    bd_activa: Optional[str] = bd_script if dialecto == "mysql" and bd_script else None

    limpiar_base_relacional(dialecto, bd_activa=bd_activa)
    sentencias = dividir_sentencias_sql(sql_corregido, dialecto)
    consultas_usuario: List[str] = []

    conn = conectar_sql(dialecto, database_override=bd_activa)
    try:
        conn.autocommit = False
        cur = conn.cursor()
        aplicadas = 0
        for stmt in sentencias:
            if dialecto == "mysql" and es_sentencia_bd_mysql(stmt):
                continue
            if es_consulta_o_llamada(stmt):
                consultas_usuario.append(stmt)
                continue
            if es_dml_datos(stmt):
                continue
            cur.execute(stmt)
            aplicadas += 1
        conn.commit()
        cur.close()
        destino = bd_activa or SQL_CONFIG[dialecto].get("database") or SQL_CONFIG[dialecto].get("dbname")
        log(f"[Fase 2] Materializadas {aplicadas} sentencias DDL/procedimientos en {dialecto.upper()} ({destino}).", 32)
    except Exception as e:
        conn.rollback()
        raise RuntimeError(f"Error al materializar DDL (ROLLBACK aplicado): {e}")
    finally:
        conn.close()

    return consultas_usuario, bd_activa


def inspeccionar_esquema(
    dialecto: Dialecto,
    sql_corregido: str,
    log: LogFn,
    bd_activa: Optional[str] = None,
) -> Dict[str, Any]:
    conn = conectar_sql(dialecto, database_override=bd_activa)
    esquema: Dict[str, Any] = {
        "base_datos": bd_activa or SQL_CONFIG[dialecto].get("database") or SQL_CONFIG[dialecto].get("dbname"),
        "tablas": {},
        "relaciones": [],
        "procedimientos": [],
        "dependencias_tablas": analizar_dependencias_tablas(sql_corregido, dialecto),
    }
    try:
        cur = conn.cursor()
        if dialecto == "postgres":
            cur.execute("""
                SELECT table_name, column_name, data_type, is_nullable
                FROM information_schema.columns
                WHERE table_schema = 'public'
                ORDER BY table_name, ordinal_position;
            """)
            for tabla, col, tipo, nulo in cur.fetchall():
                esquema["tablas"].setdefault(tabla, {"columnas": [], "pk": []})
                esquema["tablas"][tabla]["columnas"].append(
                    {"nombre": col, "tipo": tipo, "nullable": nulo == "YES"}
                )

            cur.execute("""
                SELECT tc.table_name, kcu.column_name
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                  ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
                WHERE tc.constraint_type = 'PRIMARY KEY' AND tc.table_schema = 'public';
            """)
            for tabla, col in cur.fetchall():
                if tabla in esquema["tablas"]:
                    esquema["tablas"][tabla]["pk"].append(col)

            cur.execute("""
                SELECT tc.table_name, kcu.column_name, ccu.table_name, ccu.column_name
                FROM information_schema.table_constraints AS tc
                JOIN information_schema.key_column_usage AS kcu
                  ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
                JOIN information_schema.constraint_column_usage AS ccu
                  ON ccu.constraint_name = tc.constraint_name AND ccu.table_schema = tc.table_schema
                WHERE tc.constraint_type = 'FOREIGN KEY' AND tc.table_schema = 'public';
            """)
            for t_o, c_o, t_d, c_d in cur.fetchall():
                esquema["relaciones"].append({
                    "desde_tabla": t_o, "desde_columna": c_o,
                    "hacia_tabla": t_d, "hacia_columna": c_d,
                })

            cur.execute("""
                SELECT routine_name, routine_type
                FROM information_schema.routines
                WHERE specific_schema = 'public';
            """)
            for nom, tipo in cur.fetchall():
                esquema["procedimientos"].append({"nombre": nom, "tipo": tipo})
        else:
            bd = bd_activa or SQL_CONFIG["mysql"]["database"]
            cur.execute("""
                SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE, IS_NULLABLE, COLUMN_KEY
                FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = %s
                ORDER BY TABLE_NAME, ORDINAL_POSITION;
            """, (bd,))
            for tabla, col, tipo, nulo, key in cur.fetchall():
                esquema["tablas"].setdefault(tabla, {"columnas": [], "pk": []})
                esquema["tablas"][tabla]["columnas"].append(
                    {"nombre": col, "tipo": tipo, "nullable": nulo == "YES"}
                )
                if key == "PRI":
                    esquema["tablas"][tabla]["pk"].append(col)

            cur.execute("""
                SELECT TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME
                FROM information_schema.KEY_COLUMN_USAGE
                WHERE TABLE_SCHEMA = %s AND REFERENCED_TABLE_NAME IS NOT NULL;
            """, (bd,))
            for t_o, c_o, t_d, c_d in cur.fetchall():
                esquema["relaciones"].append({
                    "desde_tabla": t_o, "desde_columna": c_o,
                    "hacia_tabla": t_d, "hacia_columna": c_d,
                })

            cur.execute("""
                SELECT ROUTINE_NAME, ROUTINE_TYPE
                FROM information_schema.ROUTINES
                WHERE ROUTINE_SCHEMA = %s;
            """, (bd,))
            for nom, tipo in cur.fetchall():
                esquema["procedimientos"].append({"nombre": nom, "tipo": tipo})
        cur.close()
    finally:
        conn.close()

    log(
        f"[Fase 2] Esquema inspeccionado ({esquema['base_datos']}): {len(esquema['tablas'])} tablas, "
        f"{len(esquema['relaciones'])} FKs, {len(esquema['procedimientos'])} procedimientos.",
        40,
    )
    return esquema


# ==============================================================================
# FASE 3: POBLADO SINTÉTICO CON INTEGRIDAD REFERENCIAL Y ROLLBACK
# ==============================================================================
def contar_filas_por_tabla(
    dialecto: Dialecto,
    tablas: List[str],
    bd_activa: Optional[str] = None,
) -> Dict[str, int]:
    conteos: Dict[str, int] = {}
    conn = conectar_sql(dialecto, database_override=bd_activa)
    try:
        cur = conn.cursor()
        for tabla in tablas:
            if dialecto == "postgres":
                cur.execute(f'SELECT COUNT(*) FROM "{tabla}";')
            else:
                cur.execute(f"SELECT COUNT(*) FROM `{tabla}`;")
            conteos[tabla] = int(cur.fetchone()[0])
        cur.close()
    finally:
        conn.close()
    return conteos


def agente_poblar_sql(
    client: genai.Client,
    esquema: Dict[str, Any],
    sql_ddl: str,
    dialecto: Dialecto,
    registros_por_tabla: int,
    log: LogFn,
    max_reintentos: int = 4,
    bd_activa: Optional[str] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    ultimo_error = ""
    orden = esquema.get("dependencias_tablas", {}).get("orden_insercion") or list(esquema["tablas"].keys())
    independientes = esquema.get("dependencias_tablas", {}).get("independientes", [])
    dependientes = esquema.get("dependencias_tablas", {}).get("dependientes", [])

    for intento in range(1, max_reintentos + 1):
        prompt = f"""Eres un ingeniero de datos experto en {dialecto.upper()}.
Genera sentencias INSERT para poblar TODAS las tablas del esquema con EXACTAMENTE {registros_por_tabla} registros por tabla (ni más ni menos de {registros_por_tabla} filas en cada tabla).
Reglas obligatorias:
1. Tablas independientes (sin FK): {independientes}.
2. Tablas dependientes (con FK): {dependientes}.
3. Orden obligatorio de inserción: {orden}. Inserta primero las tablas padre y luego las tablas hijo usando llaves foráneas válidas.
4. Cada tabla debe tener EXACTAMENTE {registros_por_tabla} filas insertadas.
5. Respeta NOT NULL, UNIQUE, CHECK y llaves foráneas del DDL.
6. Devuelve ÚNICAMENTE sentencias INSERT válidas para {dialecto.upper()}, sin explicaciones.

DDL:
{sql_ddl}

Metadatos del esquema:
{serializar_json_seguro(esquema)}
{f'Error o diferencia de conteo anterior (corrígelo): {ultimo_error}' if ultimo_error else ''}
"""
        texto_resp = llamar_gemini_seguro(client, prompt, log=log)
        sql_inserts = limpiar_bloques_codigo(texto_resp)

        conn = conectar_sql(dialecto, database_override=bd_activa)
        try:
            conn.autocommit = False
            cur = conn.cursor()
            for tabla in reversed(orden):
                if dialecto == "postgres":
                    cur.execute(f'TRUNCATE TABLE "{tabla}" RESTART IDENTITY CASCADE;')
                else:
                    cur.execute("SET FOREIGN_KEY_CHECKS = 0;")
                    cur.execute(f"TRUNCATE TABLE `{tabla}`;")
                    cur.execute("SET FOREIGN_KEY_CHECKS = 1;")

            for stmt in dividir_sentencias_sql(sql_inserts, dialecto):
                if dialecto == "mysql" and es_sentencia_bd_mysql(stmt):
                    continue
                cur.execute(stmt)
            conn.commit()
            cur.close()
        except Exception as e:
            conn.rollback()
            ultimo_error = str(e)
            log(f"  [Poblador intento {intento}/{max_reintentos}] ROLLBACK por error: {ultimo_error}", 46)
            if intento == max_reintentos:
                raise RuntimeError(f"Error al poblar SQL: {ultimo_error}")
            continue
        finally:
            conn.close()

        conteos = contar_filas_por_tabla(dialecto, list(esquema["tablas"].keys()), bd_activa=bd_activa)
        descuadres = {t: c for t, c in conteos.items() if c != registros_por_tabla}
        if not descuadres:
            log(
                f"[Fase 3] Verificado: EXACTAMENTE {registros_por_tabla} registros por tabla en {dialecto.upper()} ({conteos}).",
                52,
            )
            break

        ultimo_error = (
            f"Se solicitaron {registros_por_tabla} filas por tabla, pero los conteos reales fueron {conteos}. "
            f"Ajusta para que cada tabla tenga exactamente {registros_por_tabla} filas."
        )
        log(f"  [Poblador intento {intento}/{max_reintentos}] Conteo no exacto: {conteos}", 48)
        if intento == max_reintentos:
            raise RuntimeError(f"No se logró el conteo exacto de {registros_por_tabla} filas/tabla: {conteos}")

    datos: Dict[str, List[Dict[str, Any]]] = {}
    conn = conectar_sql(dialecto, database_override=bd_activa)
    try:
        cur = conn.cursor()
        for tabla in esquema["tablas"]:
            q_tabla = f'"{tabla}"' if dialecto == "postgres" else f"`{tabla}`"
            cur.execute(f"SELECT * FROM {q_tabla};")
            cols = [d[0] for d in cur.description]
            filas = [dict(zip(cols, fila)) for fila in cur.fetchall()]
            datos[tabla] = json.loads(serializar_json_seguro(filas))
        cur.close()
    finally:
        conn.close()
    return datos


def ejecutar_consultas_sql(
    consultas: List[str],
    esquema: Dict[str, Any],
    dialecto: Dialecto,
    log: LogFn,
    bd_activa: Optional[str] = None,
) -> List[Dict[str, Any]]:
    if not consultas:
        consultas = [
            f'SELECT * FROM "{t}" LIMIT 5' if dialecto == "postgres" else f"SELECT * FROM `{t}` LIMIT 5"
            for t in esquema["tablas"]
        ]
    resultados: List[Dict[str, Any]] = []
    conn = conectar_sql(dialecto, database_override=bd_activa)
    try:
        cur = conn.cursor()
        for q in consultas:
            try:
                cur.execute(q)
                if cur.description:
                    cols = [d[0] for d in cur.description]
                    filas = [dict(zip(cols, f)) for f in cur.fetchall()]
                    filas = json.loads(serializar_json_seguro(filas))
                else:
                    conn.commit()
                    filas = [{"mensaje": "Sentencia/procedimiento ejecutado correctamente."}]
                resultados.append({"consulta": q, "filas": filas})
            except Exception as e:
                conn.rollback()
                resultados.append({"consulta": q, "error": str(e), "filas": []})
        cur.close()
    finally:
        conn.close()
    log(f"[Fase 3] Ejecutadas {len(resultados)} consultas/procedimientos en {dialecto.upper()}.", 58)
    return resultados


# ==============================================================================
# FASES 4, 5 Y 6: PERSISTENCIA POLÍGLOTA (MONGODB, CASSANDRA Y NEO4J)
# ==============================================================================
def agente_migrar_mongodb(
    client: genai.Client,
    esquema: Dict[str, Any],
    datos_sql: Dict[str, List[Dict[str, Any]]],
    consultas_sql: List[str],
    log: LogFn,
) -> Dict[str, Any]:
    prompt = f"""Eres un arquitecto experto en MongoDB.
1. Diseña colecciones a partir del esquema y datos SQL (embebe relaciones 1:N fuertes como subdocumentos y referencia N:M o entidades independientes por ID).
2. Traduce las consultas SQL a pipelines de agregación JSON de MongoDB.
Devuelve ÚNICAMENTE un JSON con esta estructura:
{{
  "justificacion_modelado": "Explicación de qué se embebió y qué se referenció y por qué",
  "colecciones": {{ "nombre_coleccion": [ {{ ... }} ] }},
  "consultas_equivalentes": [
    {{ "sql_original": "...", "coleccion": "nombre_coleccion", "pipeline": [ {{ "$limit": 5 }} ] }}
  ]
}}

Esquema: {serializar_json_seguro(esquema)}
Datos: {serializar_json_seguro(datos_sql)}
Consultas: {serializar_json_seguro(consultas_sql)}
"""
    texto_resp = llamar_gemini_seguro(
        client,
        prompt,
        log=log,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    plan = json.loads(limpiar_bloques_codigo(texto_resp))

    mongo_client = MongoClient(MONGO_URI)
    db = mongo_client[MONGO_DB]
    resumen_cols = {}
    muestras = {}
    for col_nombre, docs in plan["colecciones"].items():
        col = db[col_nombre]
        col.drop()
        if docs:
            col.insert_many(docs)
        resumen_cols[col_nombre] = len(docs)
        muestras[col_nombre] = json.loads(serializar_json_seguro(docs[:2]))

    consultas_res = []
    for item in plan.get("consultas_equivalentes", []):
        col_nombre = item["coleccion"]
        pipeline = item.get("pipeline", [])
        try:
            docs_res = list(db[col_nombre].aggregate(pipeline))
            docs_res = json.loads(serializar_json_seguro(docs_res))
            consultas_res.append({
                "sql_original": item["sql_original"],
                "consulta_mongo": f"db.{col_nombre}.aggregate({json.dumps(pipeline, ensure_ascii=False)})",
                "resultados": docs_res,
            })
        except Exception as e:
            consultas_res.append({
                "sql_original": item["sql_original"],
                "consulta_mongo": f"db.{col_nombre}.aggregate({json.dumps(pipeline, ensure_ascii=False)})",
                "error": str(e),
                "resultados": [],
            })
    mongo_client.close()

    log(f"[Fase 4 - MongoDB] Migradas {len(resumen_cols)} colecciones.", 72)
    return {
        "justificacion": plan.get("justificacion_modelado", ""),
        "colecciones": resumen_cols,
        "muestras": muestras,
        "consultas": consultas_res,
    }


def ejecutar_cql_docker(script_cql: str) -> str:
    res = subprocess.run(
        ["docker", "exec", "-i", CASSANDRA_CONTAINER, "cqlsh"],
        input=script_cql,
        text=True,
        capture_output=True,
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or res.stdout.strip())
    return res.stdout.strip()


def agente_migrar_cassandra(
    client: genai.Client,
    esquema: Dict[str, Any],
    datos_sql: Dict[str, List[Dict[str, Any]]],
    consultas_sql: List[str],
    log: LogFn,
    max_reintentos: int = 3,
) -> Dict[str, Any]:
    ultimo_error = ""
    for intento in range(1, max_reintentos + 1):
        prompt = f"""Eres un arquitecto experto en Apache Cassandra (CQL 3).
1. Diseña tablas desnormalizadas orientadas a consultas (sin JOINs ni FOREIGN KEYs), con partition key y clustering columns válidas.
2. Usa solo tipos CQL válidos: int, bigint, text, decimal, double, boolean, timestamp, uuid.
3. Traduce las consultas SQL a SELECT CQL válidos.
Devuelve ÚNICAMENTE un JSON con esta estructura:
{{
  "justificacion_modelado": "Explicación de partition keys, clustering y desnormalización",
  "create_tables": ["CREATE TABLE IF NOT EXISTS ...;"],
  "inserts": ["INSERT INTO ... VALUES (...);"],
  "consultas_cql": [ {{ "sql_original": "...", "cql": "SELECT * FROM ... LIMIT 5;" }} ]
}}

Esquema: {serializar_json_seguro(esquema)}
Datos: {serializar_json_seguro(datos_sql)}
Consultas: {serializar_json_seguro(consultas_sql)}
{f'Error CQL anterior (corrígelo): {ultimo_error}' if ultimo_error else ''}
"""
        texto_resp = llamar_gemini_seguro(
            client,
            prompt,
            log=log,
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        plan = json.loads(limpiar_bloques_codigo(texto_resp))
        script_carga = (
            f"DROP KEYSPACE IF EXISTS {CASSANDRA_KEYSPACE};\n"
            f"CREATE KEYSPACE {CASSANDRA_KEYSPACE} "
            f"WITH replication = {{'class': 'SimpleStrategy', 'replication_factor': 1}};\n"
            f"USE {CASSANDRA_KEYSPACE};\n"
            + "\n".join(plan["create_tables"]) + "\n"
            + "\n".join(plan["inserts"]) + "\n"
        )
        try:
            ejecutar_cql_docker(script_carga)
            consultas_res = []
            for item in plan.get("consultas_cql", []):
                cql_q = item["cql"]
                try:
                    salida = ejecutar_cql_docker(f"USE {CASSANDRA_KEYSPACE};\n{cql_q}\n")
                    consultas_res.append({
                        "sql_original": item["sql_original"],
                        "cql": cql_q,
                        "salida_cqlsh": salida,
                    })
                except Exception as e:
                    consultas_res.append({
                        "sql_original": item["sql_original"],
                        "cql": cql_q,
                        "error": str(e),
                    })
            log(f"[Fase 5 - Cassandra] Migradas {len(plan['create_tables'])} tablas CQL.", 86)
            return {
                "justificacion": plan.get("justificacion_modelado", ""),
                "tablas": plan["create_tables"],
                "consultas": consultas_res,
            }
        except Exception as e:
            ultimo_error = str(e)
            log(f"  [Cassandra intento {intento}/{max_reintentos}] Error: {ultimo_error}", 78)
            if intento == max_reintentos:
                raise RuntimeError(f"Error al migrar a Cassandra: {ultimo_error}")
    return {}


def agente_migrar_neo4j(
    client: genai.Client,
    esquema: Dict[str, Any],
    datos_sql: Dict[str, List[Dict[str, Any]]],
    consultas_sql: List[str],
    log: LogFn,
    max_reintentos: int = 3,
) -> Dict[str, Any]:
    diccionario_neo4j = construir_diccionario_neo4j(esquema)
    ultimo_error = ""

    for intento in range(1, max_reintentos + 1):
        prompt = f"""Eres un arquitecto experto en Neo4j (Cypher).
Usa este diccionario de nodos y relaciones como base:
{serializar_json_seguro(diccionario_neo4j)}

1. Convierte entidades en nodos (:Etiqueta) con propiedades y llaves foráneas / tablas puente en relaciones dirigidas [:TIPO_RELACION].
2. Traduce las consultas SQL a consultas Cypher (MATCH ... RETURN ...).
Cada sentencia en 'nodos' y 'relaciones' debe ser una sola sentencia Cypher sin punto y coma.
Devuelve ÚNICAMENTE un JSON con esta estructura:
{{
  "justificacion_modelado": "Explicación de nodos, etiquetas, propiedades y relaciones creadas",
  "nodos": ["CREATE (:Entidad {{id: 1}})"],
  "relaciones": ["MATCH (a), (b) CREATE (a)-[:REL]->(b)"],
  "consultas_cypher": [ {{ "sql_original": "...", "cypher": "MATCH (n) RETURN n LIMIT 5" }} ]
}}

Esquema: {serializar_json_seguro(esquema)}
Datos: {serializar_json_seguro(datos_sql)}
Consultas: {serializar_json_seguro(consultas_sql)}
{f'Error Cypher anterior (corrígelo): {ultimo_error}' if ultimo_error else ''}
"""
        texto_resp = llamar_gemini_seguro(
            client,
            prompt,
            log=log,
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        plan = json.loads(limpiar_bloques_codigo(texto_resp))

        driver = GraphDatabase.driver(NEO4J_URI, auth=NEO4J_AUTH)
        try:
            with driver.session() as session:
                session.run("MATCH (n) DETACH DELETE n")
                for stmt in plan["nodos"]:
                    session.run(stmt)
                for stmt in plan["relaciones"]:
                    session.run(stmt)

                consultas_res = []
                for item in plan.get("consultas_cypher", []):
                    cypher_q = item["cypher"]
                    try:
                        records = [r.data() for r in session.run(cypher_q)]
                        records = json.loads(serializar_json_seguro(records))
                        consultas_res.append({
                            "sql_original": item["sql_original"],
                            "cypher": cypher_q,
                            "resultados": records,
                        })
                    except Exception as e:
                        consultas_res.append({
                            "sql_original": item["sql_original"],
                            "cypher": cypher_q,
                            "error": str(e),
                            "resultados": [],
                        })
            log(
                f"[Fase 6 - Neo4j] Cargados {len(plan['nodos'])} nodos y {len(plan['relaciones'])} relaciones.",
                98,
            )
            return {
                "justificacion": plan.get("justificacion_modelado", ""),
                "diccionario": diccionario_neo4j,
                "nodos": len(plan["nodos"]),
                "relaciones": len(plan["relaciones"]),
                "consultas": consultas_res,
            }
        except Exception as e:
            ultimo_error = str(e)
            log(f"  [Neo4j intento {intento}/{max_reintentos}] Error: {ultimo_error}", 90)
            if intento == max_reintentos:
                raise RuntimeError(f"Error al migrar a Neo4j: {ultimo_error}")
        finally:
            driver.close()
    return {}


# ==============================================================================
# ORQUESTADOR PRINCIPAL (PERSISTENCIA LÓGICA / POLÍGLOTA)
# ==============================================================================
def ejecutar_pipeline_completo(
    sql_original: str,
    registros_por_tabla: int,
    log: LogFn,
) -> Dict[str, Any]:
    client = obtener_cliente_gemini()

    dialecto, detalles = detectar_dialecto(sql_original)
    log(
        f"[Fase 1] Dialecto detectado: {dialecto.upper()} "
        f"(MySQL={detalles['puntos_mysql']} pts, Postgres={detalles['puntos_postgres']} pts)",
        8,
    )
    sql_corregido = agente_corregir_sql(client, sql_original, dialecto, log)

    consultas_usuario, bd_activa = materializar_esquema(sql_corregido, dialecto, log)
    esquema = inspeccionar_esquema(dialecto, sql_corregido, log, bd_activa=bd_activa)

    datos_sql = agente_poblar_sql(
        client, esquema, sql_corregido, dialecto, registros_por_tabla, log, bd_activa=bd_activa
    )
    resultados_sql = ejecutar_consultas_sql(
        consultas_usuario, esquema, dialecto, log, bd_activa=bd_activa
    )
    consultas_efectivas = [r["consulta"] for r in resultados_sql]

    res_mongo = agente_migrar_mongodb(client, esquema, datos_sql, consultas_efectivas, log)
    res_cassandra = agente_migrar_cassandra(client, esquema, datos_sql, consultas_efectivas, log)
    res_neo4j = agente_migrar_neo4j(client, esquema, datos_sql, consultas_efectivas, log)

    log("=== PIPELINE POLÍGLOTA COMPLETADO CON ÉXITO ===", 100)
    return {
        "detalles_dialecto": detalles,
        "sql_original": sql_original,
        "sql_corregido": sql_corregido,
        "esquema": esquema,
        "datos_sql": datos_sql,
        "resultados_sql": resultados_sql,
        "mongodb": res_mongo,
        "cassandra": res_cassandra,
        "neo4j": res_neo4j,
    }