import json
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

from motor_agentes import ejecutar_pipeline_completo


class AplicacionPoliglota(tk.Tk):
    BG_MAIN = "#0f172a"
    BG_CARD = "#1e293b"
    BG_CODE = "#020617"
    FG_TEXT = "#f1f5f9"
    FG_MUTED = "#94a3b8"
    ACCENT = "#38bdf8"
    SUCCESS = "#22c55e"
    DANGER = "#ef4444"
    WARNING = "#f59e0b"

    def __init__(self):
        super().__init__()
        self.title("Orquestador Políglota Multi-Agente • SQL + MongoDB + Cassandra + Neo4j")
        self.geometry("1220x830")
        self.minsize(980, 680)
        self.configure(bg=self.BG_MAIN)
        self.ultimo_sql_corregido: str = ""
        self._configurar_estilos()
        self._construir_interfaz()

    def _configurar_estilos(self):
        estilo = ttk.Style(self)
        estilo.theme_use("clam")

        estilo.configure("TFrame", background=self.BG_MAIN)
        estilo.configure("Card.TFrame", background=self.BG_CARD)
        estilo.configure("TLabel", background=self.BG_MAIN, foreground=self.FG_TEXT, font=("Segoe UI", 10))
        estilo.configure("Card.TLabel", background=self.BG_CARD, foreground=self.FG_TEXT, font=("Segoe UI", 10))
        estilo.configure("Muted.TLabel", background=self.BG_CARD, foreground=self.FG_MUTED, font=("Segoe UI", 9))

        estilo.configure(
            "TLabelframe",
            background=self.BG_CARD,
            foreground=self.ACCENT,
            bordercolor="#334155",
            font=("Segoe UI", 10, "bold"),
        )
        estilo.configure(
            "TLabelframe.Label",
            background=self.BG_CARD,
            foreground=self.ACCENT,
            font=("Segoe UI", 10, "bold"),
        )

        estilo.configure(
            "TButton",
            background="#334155",
            foreground=self.FG_TEXT,
            borderwidth=0,
            padding=(12, 6),
            font=("Segoe UI", 9, "bold"),
        )
        estilo.map("TButton", background=[("active", "#475569")])

        estilo.configure(
            "Primary.TButton",
            background="#0284c7",
            foreground="#ffffff",
            padding=(12, 6),
            font=("Segoe UI", 9, "bold"),
        )
        estilo.map("Primary.TButton", background=[("active", "#0369a1")])

        estilo.configure(
            "Success.TButton",
            background="#16a34a",
            foreground="#ffffff",
            padding=(14, 6),
            font=("Segoe UI", 9, "bold"),
        )
        estilo.map("Success.TButton", background=[("active", "#15803d")])

        estilo.configure("TNotebook", background=self.BG_CARD, borderwidth=0)
        estilo.configure(
            "TNotebook.Tab",
            background="#334155",
            foreground="#cbd5e1",
            padding=(12, 6),
            font=("Segoe UI", 9, "bold"),
        )
        estilo.map(
            "TNotebook.Tab",
            background=[("selected", "#0284c7")],
            foreground=[("selected", "#ffffff")],
        )

        estilo.configure(
            "Ok.Horizontal.TProgressbar",
            troughcolor="#020617",
            background=self.SUCCESS,
            bordercolor="#334155",
        )
        estilo.configure(
            "Err.Horizontal.TProgressbar",
            troughcolor="#020617",
            background=self.DANGER,
            bordercolor="#334155",
        )

    def _construir_interfaz(self):
        # Encabezado
        header = tk.Frame(self, bg="#0b1120", padx=14, pady=10)
        header.pack(fill=tk.X)
        tk.Label(
            header,
            text="ORQUESTADOR DE PERSISTENCIA POLÍGLOTA CON AGENTES IA",
            bg="#0b1120",
            fg=self.ACCENT,
            font=("Segoe UI", 12, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(
            header,
            text="MySQL / PostgreSQL  →  MongoDB  •  Cassandra  •  Neo4j",
            bg="#0b1120",
            fg=self.WARNING,
            font=("Segoe UI", 9, "bold"),
        ).pack(side=tk.RIGHT)

        # Barra de acciones
        barra = ttk.Frame(self, padding=(12, 10))
        barra.pack(fill=tk.X)

        ttk.Button(barra, text="Cargar .sql", style="Primary.TButton", command=self.cargar_archivo).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(barra, text="Guardar SQL corregido", command=self.guardar_sql_corregido).pack(side=tk.LEFT, padx=(0, 14))

        ttk.Label(barra, text="Registros (1-50):").pack(side=tk.LEFT)
        self.var_registros = tk.IntVar(value=5)
        spin = tk.Spinbox(
            barra,
            from_=1,
            to=50,
            width=5,
            textvariable=self.var_registros,
            bg=self.BG_CODE,
            fg=self.FG_TEXT,
            insertbackground=self.FG_TEXT,
            font=("Segoe UI", 10, "bold"),
            relief=tk.FLAT,
        )
        spin.pack(side=tk.LEFT, padx=(6, 14))

        self.btn_ejecutar = ttk.Button(barra, text="Ejecutar Pipeline", style="Success.TButton", command=self.iniciar_pipeline)
        self.btn_ejecutar.pack(side=tk.LEFT)

        self.progreso = ttk.Progressbar(
            barra,
            style="Ok.Horizontal.TProgressbar",
            mode="determinate",
            maximum=100,
            length=190,
        )
        self.progreso.pack(side=tk.RIGHT)

        self.lbl_estado = tk.Label(
            barra,
            text="ESTADO: LISTO",
            bg=self.BG_MAIN,
            fg=self.ACCENT,
            font=("Segoe UI", 9, "bold"),
        )
        self.lbl_estado.pack(side=tk.RIGHT, padx=12)

        # Panel dividido vertical
        panel = ttk.PanedWindow(self, orient=tk.VERTICAL)
        panel.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 12))

        marco_entrada = ttk.LabelFrame(panel, text="Script SQL de Entrada (pega, escribe o carga un archivo .sql)", padding=8)
        self.txt_entrada = scrolledtext.ScrolledText(
            marco_entrada,
            height=10,
            bg=self.BG_CODE,
            fg="#7dd3fc",
            insertbackground="#ffffff",
            font=("Consolas", 10),
            relief=tk.FLAT,
        )
        self.txt_entrada.pack(fill=tk.BOTH, expand=True)
        panel.add(marco_entrada, weight=1)

        self.notebook = ttk.Notebook(panel)
        self.txt_consola = self._crear_pestana("1. Consola y Auditoría", "#4ade80")
        self.txt_comparativa = self._crear_pestana("2. SQL Original vs Corregido", "#e2e8f0")
        self.txt_sql = self._crear_pestana("3. Esquema y Datos SQL", "#93c5fd")
        self.txt_mongo = self._crear_pestana("4. MongoDB", "#86efac")
        self.txt_cassandra = self._crear_pestana("5. Apache Cassandra", "#fde047")
        self.txt_neo4j = self._crear_pestana("6. Neo4j", "#f9a8d4")
        panel.add(self.notebook, weight=2)

    def _crear_pestana(self, titulo: str, color_texto: str) -> scrolledtext.ScrolledText:
        frame = tk.Frame(self.notebook, bg=self.BG_CARD, padx=6, pady=6)
        txt = scrolledtext.ScrolledText(
            frame,
            bg=self.BG_CODE,
            fg=color_texto,
            font=("Consolas", 10),
            state=tk.DISABLED,
            relief=tk.FLAT,
        )
        txt.pack(fill=tk.BOTH, expand=True)
        self.notebook.add(frame, text=titulo)
        return txt

    def _escribir(self, widget: scrolledtext.ScrolledText, texto: str, limpiar: bool = True):
        widget.config(state=tk.NORMAL)
        if limpiar:
            widget.delete("1.0", tk.END)
        widget.insert(tk.END, texto)
        widget.see(tk.END)
        widget.config(state=tk.DISABLED)

    def _actualizar_log_y_progreso(self, mensaje: str, progreso: int | None):
        def _ui():
            self._escribir(self.txt_consola, mensaje + "\n", limpiar=False)
            if progreso is not None:
                val = max(0, min(100, progreso))
                self.progreso["value"] = val
                self.lbl_estado.config(text=f"ESTADO: EJECUTANDO ({int(val)}%)", fg=self.WARNING)

        self.after(0, _ui)

    def cargar_archivo(self):
        ruta = filedialog.askopenfilename(
            title="Seleccionar script SQL",
            filetypes=[("Archivos SQL", "*.sql"), ("Todos los archivos", "*.*")],
        )
        if ruta:
            contenido = Path(ruta).read_text(encoding="utf-8")
            self.txt_entrada.delete("1.0", tk.END)
            self.txt_entrada.insert(tk.END, contenido)
            self.lbl_estado.config(text=f"CARGADO: {Path(ruta).name}", fg=self.ACCENT)

    def guardar_sql_corregido(self):
        if not self.ultimo_sql_corregido.strip():
            messagebox.showinfo("Sin SQL corregido", "Primero ejecuta el pipeline para generar un script corregido.")
            return
        ruta = filedialog.asksaveasfilename(
            title="Guardar script SQL corregido",
            defaultextension=".sql",
            initialfile="script_corregido.sql",
            filetypes=[("Archivos SQL", "*.sql"), ("Todos los archivos", "*.*")],
        )
        if ruta:
            Path(ruta).write_text(self.ultimo_sql_corregido, encoding="utf-8")
            messagebox.showinfo("Guardado", f"Script guardado en:\n{ruta}")

    def iniciar_pipeline(self):
        sql = self.txt_entrada.get("1.0", tk.END).strip()
        if not sql:
            messagebox.showwarning("Script vacío", "Escribe, pega o carga un script SQL antes de ejecutar.")
            return

        try:
            registros = int(self.var_registros.get())
        except (tk.TclError, ValueError):
            messagebox.showwarning("Valor inválido", "Ingresa un número entero entre 1 y 50.")
            return

        if not (1 <= registros <= 50):
            messagebox.showwarning("Rango inválido", "La cantidad de registros por tabla debe estar entre 1 y 50.")
            return

        self.ultimo_sql_corregido = ""
        self.btn_ejecutar.config(state=tk.DISABLED)
        self.progreso.configure(style="Ok.Horizontal.TProgressbar")
        self.progreso["value"] = 3
        self.lbl_estado.config(text="ESTADO: INICIANDO...", fg=self.WARNING)

        for w in (
            self.txt_consola,
            self.txt_comparativa,
            self.txt_sql,
            self.txt_mongo,
            self.txt_cassandra,
            self.txt_neo4j,
        ):
            self._escribir(w, "", limpiar=True)

        self.notebook.select(0)
        threading.Thread(target=self._worker, args=(sql, registros), daemon=True).start()

    def _worker(self, sql: str, registros: int):
        try:
            resultado = ejecutar_pipeline_completo(sql, registros, self._actualizar_log_y_progreso)
            self.after(0, lambda: self._mostrar_resultados(resultado))
            self.after(0, self._finalizar_exito)
        except Exception as e:
            self.after(0, lambda err=str(e): self._finalizar_fallo(err))

    def _finalizar_exito(self):
        self.progreso.configure(style="Ok.Horizontal.TProgressbar")
        self.progreso["value"] = 100
        self.btn_ejecutar.config(state=tk.NORMAL)
        self.lbl_estado.config(text="ESTADO: COMPLETADO (100%)", fg=self.SUCCESS)

    def _finalizar_fallo(self, error_msg: str):
        self.progreso.configure(style="Err.Horizontal.TProgressbar")
        self.btn_ejecutar.config(state=tk.NORMAL)
        self.lbl_estado.config(text="ESTADO: FALLÓ LA EJECUCIÓN", fg=self.DANGER)
        self._escribir(
            self.txt_consola,
            f"\n========================================\n[FALLO] El pipeline se detuvo con error:\n{error_msg}\n========================================\n",
            limpiar=False,
        )
        messagebox.showerror("Ejecución Fallida", f"El flujo falló:\n\n{error_msg}")

    def _mostrar_resultados(self, res: dict):
        self.ultimo_sql_corregido = res.get("sql_corregido", "")

        det = res["detalles_dialecto"]
        deps = res["esquema"].get("dependencias_tablas", {})
        auditoria = (
            "\n--- AUDITORÍA DE DETECCIÓN, DEPENDENCIAS Y ESQUEMA ---\n"
            f"Dialecto detectado     : {det['dialecto'].upper()}\n"
            f"Puntaje MySQL          : {det['puntos_mysql']} -> {', '.join(det['hallazgos_mysql']) or 'Ninguno'}\n"
            f"Puntaje PostgreSQL     : {det['puntos_postgres']} -> {', '.join(det['hallazgos_postgres']) or 'Ninguno'}\n"
            f"Tablas independientes  : {deps.get('independientes', [])}\n"
            f"Tablas dependientes    : {deps.get('dependientes', [])}\n"
            f"Orden inserción (FK)   : {deps.get('orden_insercion', [])}\n"
            f"Relaciones FK          : {json.dumps(res['esquema']['relaciones'], ensure_ascii=False)}\n"
            f"Procedimientos/Rutinas : {json.dumps(res['esquema']['procedimientos'], ensure_ascii=False)}\n"
        )
        self._escribir(self.txt_consola, auditoria, limpiar=False)

        comp = (
            "=== SCRIPT ORIGINAL ===\n\n"
            + res.get("sql_original", "")
            + "\n\n========================================\n\n"
            + "=== SCRIPT CORREGIDO Y VALIDADO ===\n\n"
            + self.ultimo_sql_corregido
        )
        self._escribir(self.txt_comparativa, comp)

        bloque_sql = (
            "=== ESQUEMA VERIFICADO (information_schema) ===\n"
            + json.dumps(res["esquema"], indent=2, ensure_ascii=False)
            + "\n\n=== REGISTROS POBLADOS POR TABLA ===\n"
            + json.dumps(res["datos_sql"], indent=2, ensure_ascii=False)
            + "\n\n=== RESULTADOS DE CONSULTAS / PROCEDIMIENTOS ===\n"
        )
        for item in res["resultados_sql"]:
            bloque_sql += f"\n>> {item['consulta']}\n"
            if "error" in item:
                bloque_sql += f"   ERROR: {item['error']}\n"
            else:
                bloque_sql += json.dumps(item["filas"], indent=2, ensure_ascii=False) + "\n"
        self._escribir(self.txt_sql, bloque_sql)

        m = res["mongodb"]
        bloque_mongo = (
            f"=== JUSTIFICACIÓN DE MODELADO MONGODB ===\n{m['justificacion']}\n\n"
            f"Colecciones y conteo de documentos: {json.dumps(m['colecciones'], ensure_ascii=False)}\n\n"
            f"Muestra de documentos:\n{json.dumps(m['muestras'], indent=2, ensure_ascii=False)}\n\n"
            "=== CONSULTAS EQUIVALENTES ===\n"
        )
        for q in m["consultas"]:
            bloque_mongo += f"\n>> SQL     : {q['sql_original']}\n>> MONGODB : {q['consulta_mongo']}\n"
            if "error" in q:
                bloque_mongo += f"   ERROR: {q['error']}\n"
            else:
                bloque_mongo += json.dumps(q["resultados"], indent=2, ensure_ascii=False) + "\n"
        self._escribir(self.txt_mongo, bloque_mongo)

        c = res["cassandra"]
        bloque_cass = (
            f"=== JUSTIFICACIÓN DE MODELADO CASSANDRA ===\n{c['justificacion']}\n\n"
            "Tablas CQL creadas:\n" + "\n".join(c["tablas"]) + "\n\n"
            "=== CONSULTAS EQUIVALENTES CQL ===\n"
        )
        for q in c["consultas"]:
            bloque_cass += f"\n>> SQL : {q['sql_original']}\n>> CQL : {q['cql']}\n"
            if "error" in q:
                bloque_cass += f"   ERROR: {q['error']}\n"
            else:
                bloque_cass += q.get("salida_cqlsh", "") + "\n"
        self._escribir(self.txt_cassandra, bloque_cass)

        n = res["neo4j"]
        bloque_neo = (
            f"=== JUSTIFICACIÓN DE MODELADO NEO4J ===\n{n['justificacion']}\n\n"
            f"Diccionario Neo4j:\n{json.dumps(n.get('diccionario', {}), indent=2, ensure_ascii=False)}\n\n"
            f"Grafo cargado: {n['nodos']} nodos y {n['relaciones']} relaciones (Neo4j Browser: http://localhost:7474)\n\n"
            "=== CONSULTAS EQUIVALENTES CYPHER ===\n"
        )
        for q in n["consultas"]:
            bloque_neo += f"\n>> SQL    : {q['sql_original']}\n>> CYPHER : {q['cypher']}\n"
            if "error" in q:
                bloque_neo += f"   ERROR: {q['error']}\n"
            else:
                bloque_neo += json.dumps(q["resultados"], indent=2, ensure_ascii=False) + "\n"
        self._escribir(self.txt_neo4j, bloque_neo)

        self.notebook.select(1)


if __name__ == "__main__":
    app = AplicacionPoliglota()
    app.mainloop()