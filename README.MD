# Proyecto Final: Persistencia Políglota con Agentes de IA

Aplicación de escritorio en **Tkinter** que orquesta un flujo multi-agente sobre contenedores **Docker** para recibir scripts SQL (**MySQL** o **PostgreSQL**), detectar su dialecto, validar y corregir errores automáticamente con **Gemini**, inspeccionar el esquema (`information_schema`), poblar una cantidad exacta de registros (`1` a `50`) respetando llaves foráneas y migrar los datos hacia **MongoDB**, **Apache Cassandra** y **Neo4j**.

## Estructura del proyecto

- `docker-compose.yml`: levanta los 5 motores (`mysql_db`, `postgres_db`, `mongodb`, `cassandra_db`, `neo4j_db`).
- `config.py`: configuración de conexiones, modelo de Gemini y patrones ponderados por dialecto.
- `motor_agentes.py`: flujo multi-agente (detección, corrección, materialización, inspección, poblado y migraciones NoSQL).
- `app_gui.py`: interfaz gráfica en Tkinter con ejecución en hilo secundario y pestañas de auditoría y resultados.
- `ejemplos_sql/`: scripts de prueba de MySQL y PostgreSQL con relaciones PK/FK y errores intencionales.
- `.env.example`: plantilla de variables de entorno (sin claves reales).
- `.gitignore`: exclusión de `.env`, entornos virtuales y archivos temporales/caché.

## Requisitos previos

- Python 3.10+
- Docker y Docker Compose activos
- Una clave de API de Google Gemini (`GEMINI_API_KEY`)

## Instalación y puesta en marcha

1. **Clonar el repositorio y entrar a la carpeta del proyecto:**
   ```bash
   git clone <URL_DE_TU_REPOSITORIO>
   cd <CARPETA_DEL_PROYECTO>

python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate

pip install -r requirements.txt

cp .env.example .env

docker compose up -d

python app_gui.py