import os
from typing import List, Literal, Tuple
from dotenv import load_dotenv

load_dotenv()

Dialecto = Literal["mysql", "postgres"]

MODELO_GEMINI = "gemini-3.5-flash-lite"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

SQL_CONFIG = {
    "mysql": {
        "host": "127.0.0.1",
        "port": 3306,
        "user": "root",
        "password": os.getenv("MYSQL_ROOT_PASSWORD", "medellin123"),
        "database": "basedatos",
    },
    "postgres": {
        "host": "127.0.0.1",
        "port": 5433,
        "user": "root",
        "password": os.getenv("POSTGRES_PASSWORD", "medellin123"),
        "dbname": "basedatos",
    },
}

MONGO_URI = (
    f"mongodb://root:{os.getenv('MONGO_PASSWORD', 'medellin123')}"
    "@127.0.0.1:27017/?authSource=admin"
)
MONGO_DB = "migracion_poliglota"

CASSANDRA_CONTAINER = "cassandra_db"
CASSANDRA_KEYSPACE = "migracion_poliglota"

NEO4J_URI = "bolt://127.0.0.1:7687"
NEO4J_AUTH = ("neo4j", os.getenv("NEO4J_PASSWORD", "medellin123"))

# Patrones ponderados para detectar MySQL
PATRONES_MYSQL: List[Tuple[str, int, str]] = [
    # Muy distintivos de MySQL
    (r"`[a-zA-Z_][a-zA-Z0-9_$]*`", 5, "identificadores con backticks"),
    (r"\bAUTO_INCREMENT\b", 5, "AUTO_INCREMENT"),
    (r"\bENGINE\s*=\s*(?:InnoDB|MyISAM|MEMORY|ARCHIVE|CSV|NDB)\b", 5, "ENGINE=..."),
    (r"\bON\s+DUPLICATE\s+KEY\s+UPDATE\b", 5, "ON DUPLICATE KEY UPDATE"),
    (r"\bDELIMITER\s+\S+", 5, "DELIMITER"),
    (r"\bUNSIGNED\b", 5, "UNSIGNED"),
    (r"\bZEROFILL\b", 5, "ZEROFILL"),
    (r"\bINSERT\s+IGNORE\b", 5, "INSERT IGNORE"),
    (r"\bREPLACE\s+INTO\b", 5, "REPLACE INTO"),
    (r"\bSHOW\s+(?:TABLES|DATABASES|COLUMNS|INDEX|CREATE\s+TABLE|STATUS|VARIABLES)\b", 5, "SHOW ..."),
    (r"\bLOCK\s+TABLES\b", 5, "LOCK TABLES"),
    (r"\bUNLOCK\s+TABLES\b", 4, "UNLOCK TABLES"),
    (r"\bSTRAIGHT_JOIN\b", 4, "STRAIGHT_JOIN"),
    (r"\bSQL_CALC_FOUND_ROWS\b", 4, "SQL_CALC_FOUND_ROWS"),

    # Tipos y funciones propios de MySQL
    (r"\b(?:TINYINT|MEDIUMINT|LONGTEXT|LONGBLOB|MEDIUMTEXT|MEDIUMBLOB|TINYTEXT|TINYBLOB)\b", 4, "tipos propios MySQL"),
    (r"\b(?:IFNULL|GROUP_CONCAT|DATE_FORMAT|STR_TO_DATE|LAST_INSERT_ID|UNIX_TIMESTAMP|FROM_UNIXTIME)\s*\(", 4, "funciones MySQL"),
    (r"\bMATCH\s*\(.*?\)\s*AGAINST\s*\(", 4, "FULLTEXT MATCH ... AGAINST"),
    (r"\bLIMIT\s+\d+\s*,\s*\d+\b", 4, "LIMIT offset, count"),
    (r"\b(?:JSON_EXTRACT|JSON_OBJECT|JSON_ARRAY|JSON_SET|JSON_UNQUOTE)\s*\(", 3, "funciones JSON MySQL"),
    (r"\b(?:ENUM|SET)\s*\(", 3, "tipos ENUM / SET"),
    (r"\bREGEXP_LIKE\s*\(", 3, "REGEXP_LIKE"),
    (r"\b(?:YEAR|MONTH|DAY|HOUR|MINUTE|SECOND|DATEDIFF|TIMESTAMPDIFF)\s*\(", 2, "funciones fecha/hora MySQL"),
    (r"\b(?:CHARACTER\s+SET|CHARSET)\s*=?\s*\w+", 3, "CHARSET"),
    (r"\bCOLLATE\s*=?\s*\w+", 2, "COLLATE"),
    (r"\bDATETIME(?:\s*\(\d+\))?\b", 1, "DATETIME"),
]

# Patrones ponderados para detectar PostgreSQL
PATRONES_POSTGRES: List[Tuple[str, int, str]] = [
    # Muy distintivos de PostgreSQL
    (r"\b(?:SMALLSERIAL|SERIAL|BIGSERIAL|SERIAL2|SERIAL4|SERIAL8)\b", 5, "tipos SERIAL"),
    (r"::[a-zA-Z_][a-zA-Z0-9_\[\]\s]*", 5, "cast ::tipo"),
    (r"\bILIKE\b", 5, "ILIKE"),
    (r"\bNOT\s+ILIKE\b", 5, "NOT ILIKE"),
    (r"\bON\s+CONFLICT\b", 5, "ON CONFLICT"),
    (r"\bCREATE\s+(?:OR\s+REPLACE\s+)?EXTENSION\b", 5, "CREATE EXTENSION"),
    (r"\bLANGUAGE\s+plpgsql\b", 5, "LANGUAGE plpgsql"),
    (r"\bRETURN\s+(?:QUERY|NEXT)\b", 5, "RETURN QUERY / NEXT"),
    (r"\bRAISE\s+(?:NOTICE|EXCEPTION|WARNING|INFO|DEBUG|LOG)\b", 5, "RAISE ..."),
    (r"\bDISTINCT\s+ON\s*\(", 5, "DISTINCT ON"),
    (r"\bCOPY\s+.+\s+FROM\s+(?:STDIN|PROGRAM)\b", 5, "COPY FROM"),
    (r"\bDO\s+\$\$", 5, "bloque anónimo DO $$"),

    # Tipos, operadores y funciones de PostgreSQL
    (r"\b(?:JSONB|BYTEA|TIMESTAMPTZ|TIMETZ|UUID|INET|CIDR|MACADDR|TSVECTOR|TSQUERY)\b", 4, "tipos nativos Postgres"),
    (r"\b(?:STRING_AGG|ARRAY_AGG|DATE_TRUNC|AGE|MAKE_DATE|MAKE_TIMESTAMP)\s*\(", 4, "funciones Postgres"),
    (r"\b(?:GENERATE_SERIES|UNNEST)\s*\(", 4, "funciones de conjuntos GENERATE_SERIES / UNNEST"),
    (r"\b(?:JSONB_BUILD_OBJECT|JSONB_AGG|TO_JSONB)\s*\(", 4, "funciones JSONB Postgres"),
    (r"\$[a-zA-Z_0-9]*\$.*?\$[a-zA-Z_0-9]*\$", 4, "bloque dollar-quoted $$...$$"),
    (r"~\*|!~|!~\*", 4, "operadores regex Postgres (~*, !~, !~*)"),
    (r"\b(?:LATERAL|SIMILAR\s+TO)\b", 3, "LATERAL / SIMILAR TO"),
    (r"\bFILTER\s*\(\s*WHERE\b", 3, "FILTER (WHERE ...)"),
    (r"\bRETURNING\s+(?:\*|[a-zA-Z_][\w,\s]*)", 3, "RETURNING"),
    (r"\b(?:VARCHAR\s*\(\d+\)|TEXT|INT(?:EGER)?|BIGINT|NUMERIC)\s*\[\s*\]", 3, "arrays tipo[]"),
    (r"\b(?:TO_CHAR|TO_DATE|TO_TIMESTAMP|TO_NUMBER)\s*\(", 2, "funciones TO_*"),
    (r"\bGENERATED\s+(?:ALWAYS|BY\s+DEFAULT)\s+AS\s+IDENTITY\b", 2, "GENERATED AS IDENTITY"),
    (r"\bEXPLAIN\s+(?:\([^)]*\)\s*)?ANALYZE\b", 2, "EXPLAIN ANALYZE"),
]