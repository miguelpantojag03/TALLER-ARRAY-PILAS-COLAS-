import tkinter as tk
from tkinter import ttk, messagebox
import random
from datetime import datetime
from collections import deque


# ── Modelos ───────────────────────────────────────────────────

class Transaccion:
    _contador = 1

    def __init__(self, paciente: str, procedimiento: str, monto: float):
        self.id = f"TXN-{Transaccion._contador:04d}"
        Transaccion._contador += 1
        self.paciente = paciente
        self.procedimiento = procedimiento
        self.monto = monto
        self.timestamp = datetime.now().strftime("%H:%M:%S")
        self.estado = "PENDIENTE"
        self.pasos_completados: list[str] = []

    def __repr__(self):
        return f"[{self.id}] {self.paciente} | {self.procedimiento} | ${self.monto:,.0f}"


# ── Estructuras de Datos ──────────────────────────────────────

class ColaDePagos:
    """
    Cola FIFO para recibir transacciones entrantes.
    Cuando el servidor esta ocupado, los pagos se encolan
    para no perder ninguna solicitud del paciente.
    """

    def __init__(self):
        self._cola: deque[Transaccion] = deque()

    def encolar(self, transaccion: Transaccion) -> None:
        transaccion.estado = "EN_COLA"
        self._cola.append(transaccion)

    def desencolar(self) -> Transaccion | None:
        if self._cola:
            txn = self._cola.popleft()
            txn.estado = "EN_PROCESO"
            return txn
        return None

    def ver_siguiente(self) -> Transaccion | None:
        return self._cola[0] if self._cola else None

    def esta_vacia(self) -> bool:
        return len(self._cola) == 0

    def tamanio(self) -> int:
        return len(self._cola)

    def listar(self) -> list[Transaccion]:
        return list(self._cola)


class PilaDeCompensacion:
    """
    Pila LIFO para el procesamiento de transacciones anidadas.
    Cuando una transferencia implica varios pasos y uno falla,
    la pila deshace los pasos en orden inverso (compensacion).
    """

    def __init__(self):
        self._pila: list[dict] = []

    def apilar_paso(self, paso: str, descripcion: str) -> None:
        self._pila.append({
            "paso": paso,
            "descripcion": descripcion,
            "timestamp": datetime.now().strftime("%H:%M:%S")
        })

    def deshacer_ultimo(self) -> dict | None:
        return self._pila.pop() if self._pila else None

    def deshacer_todo(self) -> list[dict]:
        revertidos = []
        while self._pila:
            revertidos.append(self._pila.pop())
        return revertidos

    def esta_vacia(self) -> bool:
        return len(self._pila) == 0

    def tamanio(self) -> int:
        return len(self._pila)

    def listar(self) -> list[dict]:
        return list(reversed(self._pila))


class ArrayAuditoria:
    """
    Array circular de tamanio fijo para registrar fallos.
    Almacena las ultimas N transacciones fallidas para auditoria
    rapida sin consumo excesivo de memoria.
    """

    def __init__(self, capacidad: int = 10):
        self._capacidad = capacidad
        self._datos: list[dict | None] = [None] * capacidad
        self._indice = 0
        self._total = 0

    def registrar_fallo(self, transaccion: Transaccion, motivo: str) -> None:
        self._datos[self._indice] = {
            "id": transaccion.id,
            "paciente": transaccion.paciente,
            "procedimiento": transaccion.procedimiento,
            "monto": transaccion.monto,
            "motivo": motivo,
            "timestamp": datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        }
        self._indice = (self._indice + 1) % self._capacidad
        self._total += 1

    def obtener_fallos(self) -> list[dict]:
        if self._total == 0:
            return []

        registros = []
        if self._total < self._capacidad:
            for i in range(self._total - 1, -1, -1):
                if self._datos[i]:
                    registros.append(self._datos[i])
        else:
            inicio = (self._indice - 1) % self._capacidad
            for i in range(self._capacidad):
                idx = (inicio - i) % self._capacidad
                if self._datos[idx]:
                    registros.append(self._datos[idx])
        return registros

    def capacidad(self) -> int:
        return self._capacidad

    def ocupacion(self) -> int:
        return min(self._total, self._capacidad)

    def total_historico(self) -> int:
        return self._total


# ── Motor de Negocio ──────────────────────────────────────────

class MotorTransacciones:
    PASOS = [
        ("VERIFICAR_SEGURO", "Verificando cobertura de seguro medico"),
        ("CALCULAR_COPAGO",  "Calculando copago del paciente"),
        ("DEBITAR_CUENTA",   "Debitando de cuenta del paciente"),
        ("EMITIR_FACTURA",   "Emitiendo factura electronica"),
        ("ACREDITAR_MEDICO", "Acreditando honorarios al medico"),
    ]

    def __init__(self):
        self.cola_pagos        = ColaDePagos()
        self.pila_compensacion = PilaDeCompensacion()
        self.array_auditoria   = ArrayAuditoria(capacidad=10)
        self.transacciones_exitosas: list[Transaccion] = []
        self._observers: list = []

    def registrar_observer(self, callback) -> None:
        self._observers.append(callback)

    def _notificar(self, mensaje: str) -> None:
        entrada = f"[{datetime.now().strftime('%H:%M:%S')}] {mensaje}"
        for cb in self._observers:
            cb(entrada)

    def recibir_pago(self, paciente: str, procedimiento: str, monto: float) -> Transaccion:
        txn = Transaccion(paciente, procedimiento, monto)
        self.cola_pagos.encolar(txn)
        self._notificar(f"ENCOLADO   {txn.id} | {paciente} | {procedimiento}")
        return txn

    def procesar_siguiente(self, forzar_fallo: bool = False) -> dict:
        if self.cola_pagos.esta_vacia():
            return {"exito": False, "transaccion": None, "mensaje": "La cola de pagos esta vacia."}

        txn = self.cola_pagos.desencolar()
        self._notificar(f"PROCESANDO {txn.id} | {txn.paciente}")

        while not self.pila_compensacion.esta_vacia():
            self.pila_compensacion.deshacer_ultimo()

        paso_fallo = random.randint(1, len(self.PASOS) - 1) if forzar_fallo else -1

        for i, (nombre, descripcion) in enumerate(self.PASOS):
            if i == paso_fallo:
                motivo = f"Fallo en paso {i + 1}: {descripcion}"
                self._notificar(f"FALLIDO    {txn.id} | {nombre}")
                pasos_revertidos = self.pila_compensacion.deshacer_todo()
                txn.estado = "FALLIDA"
                self.array_auditoria.registrar_fallo(txn, motivo)
                self._notificar(f"REVERTIDO  {len(pasos_revertidos)} paso(s) compensados")
                return {
                    "exito": False,
                    "transaccion": txn,
                    "paso_fallo": nombre,
                    "pasos_revertidos": pasos_revertidos,
                    "mensaje": motivo
                }

            self.pila_compensacion.apilar_paso(nombre, descripcion)
            txn.pasos_completados.append(nombre)
            self._notificar(f"  OK  {descripcion}")

        txn.estado = "EXITOSA"
        self.transacciones_exitosas.append(txn)
        self._notificar(f"COMPLETADA {txn.id} | ${txn.monto:,.0f}")
        return {
            "exito": True,
            "transaccion": txn,
            "mensaje": f"Transaccion {txn.id} procesada correctamente."
        }

    def estadisticas(self) -> dict:
        return {
            "en_cola":  self.cola_pagos.tamanio(),
            "exitosas": len(self.transacciones_exitosas),
            "fallidas": self.array_auditoria.total_historico(),
            "en_pila":  self.pila_compensacion.tamanio(),
        }


# ── Paleta y Fuentes ──────────────────────────────────────────

COLOR = {
    "bg":       "#0D1117",
    "panel":    "#161B22",
    "tarjeta":  "#1C2330",
    "borde":    "#30363D",
    "azul":     "#58A6FF",
    "verde":    "#3FB950",
    "rojo":     "#F85149",
    "amarillo": "#D29922",
    "blanco":   "#E6EDF3",
    "gris":     "#8B949E",
    "purpura":  "#BC8CFF",
    "naranja":  "#FFA657",
}

F_TITULO  = ("Consolas", 18, "bold")
F_HEADER  = ("Consolas", 11, "bold")
F_NORMAL  = ("Consolas", 10)
F_PEQUENA = ("Consolas", 9)
F_MONO    = ("Courier New", 9)


# ── Interfaz Grafica ──────────────────────────────────────────

class App:

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Motor de Transacciones — Clinica Salud Plus")
        self.root.geometry("1280x820")
        self.root.minsize(1100, 700)
        self.root.configure(bg=COLOR["bg"])

        self.motor = MotorTransacciones()
        self.motor.registrar_observer(self._on_evento)

        self._construir_ui()
        self._refrescar_todo()

    def _construir_ui(self):
        self._construir_header()
        self._construir_stats()
        self._construir_cuerpo()

    def _construir_header(self):
        frame = tk.Frame(self.root, bg=COLOR["panel"],
                         highlightbackground=COLOR["borde"], highlightthickness=1)
        frame.pack(fill="x", padx=8, pady=(8, 0))

        tk.Label(frame, text="Motor de Transacciones",
                 font=F_TITULO, bg=COLOR["panel"], fg=COLOR["blanco"]).pack(side="left", padx=16, pady=10)

        tk.Label(frame, text="Clinica Salud Plus  |  Sistema de Cobros Medicos",
                 font=F_PEQUENA, bg=COLOR["panel"], fg=COLOR["gris"]).pack(side="left", pady=10)

        tk.Label(frame, text=" Python  |  POO  |  Estructuras de Datos ",
                 font=F_PEQUENA, bg=COLOR["azul"], fg=COLOR["bg"]).pack(side="right", padx=16, pady=14)

    def _construir_stats(self):
        frame = tk.Frame(self.root, bg=COLOR["bg"])
        frame.pack(fill="x", padx=8, pady=6)

        self.stat_cola  = self._badge(frame, "EN COLA",    COLOR["amarillo"])
        self.stat_exito = self._badge(frame, "EXITOSAS",   COLOR["verde"])
        self.stat_fallo = self._badge(frame, "FALLIDAS",   COLOR["rojo"])
        self.stat_pila  = self._badge(frame, "PILA PASOS", COLOR["purpura"])

    def _construir_cuerpo(self):
        paned = tk.PanedWindow(self.root, orient="horizontal",
                               bg=COLOR["bg"], sashwidth=5, sashrelief="flat")
        paned.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        izq = tk.Frame(paned, bg=COLOR["bg"])
        paned.add(izq, minsize=400)
        self._panel_formulario(izq)
        self._panel_cola(izq)

        der = tk.Frame(paned, bg=COLOR["bg"])
        paned.add(der, minsize=400)
        self._panel_pila(der)
        self._panel_auditoria(der)
        self._panel_log(der)

    def _panel_formulario(self, parent):
        card = self._tarjeta(parent, "NUEVA TRANSACCION")

        self._label(card, "Paciente:")
        self.ent_paciente = self._entry(card)

        self._label(card, "Procedimiento:")
        self.cmb_proc = ttk.Combobox(card, font=F_NORMAL, state="readonly", values=[
            "Consulta General", "Cirugia Ambulatoria", "Examen de Laboratorio",
            "Ecografia / Radiografia", "Hospitalizacion (1 dia)",
            "Quimioterapia", "Hemodialisis", "Urgencias",
        ])
        self.cmb_proc.set("Consulta General")
        self.cmb_proc.pack(fill="x", padx=10, pady=2)
        self._aplicar_estilo_combobox()

        self._label(card, "Monto ($):")
        self.ent_monto = self._entry(card, "150000")

        fila1 = tk.Frame(card, bg=COLOR["tarjeta"])
        fila1.pack(fill="x", padx=10, pady=(8, 2))
        self._btn(fila1, "ENCOLAR PAGO", self._encolar_pago, COLOR["azul"]).pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._btn(fila1, "CARGAR DEMO",  self._cargar_demo,  COLOR["naranja"]).pack(side="left")

        fila2 = tk.Frame(card, bg=COLOR["tarjeta"])
        fila2.pack(fill="x", padx=10, pady=(0, 10))
        self._btn(fila2, "PROCESAR — EXITO", self._procesar_exito, COLOR["verde"]).pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._btn(fila2, "PROCESAR — FALLO", self._procesar_fallo, COLOR["rojo"]).pack(side="left", fill="x", expand=True)

    def _panel_cola(self, parent):
        card = self._tarjeta(parent, "COLA DE PAGOS  [FIFO]")
        self.lista_cola = self._listbox(card, height=7)

    def _panel_pila(self, parent):
        card = self._tarjeta(parent, "PILA DE COMPENSACION  [LIFO]")
        self.lista_pila = self._listbox(card, height=6)

    def _panel_auditoria(self, parent):
        card = self._tarjeta(parent, "AUDITORIA DE FALLOS  [Array circular]")
        self.lista_auditoria = self._listbox(card, height=6)

    def _panel_log(self, parent):
        card = self._tarjeta(parent, "LOG DE EVENTOS")
        self.txt_log = tk.Text(card, height=8, font=F_MONO,
                               bg="#0A0E14", fg=COLOR["verde"],
                               insertbackground=COLOR["verde"],
                               relief="flat", wrap="word", state="disabled")
        sb = ttk.Scrollbar(card, orient="vertical", command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", padx=(0, 6), pady=6)
        self.txt_log.pack(fill="both", expand=True, padx=(6, 0), pady=6)

        self.txt_log.tag_configure("ok",     foreground=COLOR["verde"])
        self.txt_log.tag_configure("error",  foreground=COLOR["rojo"])
        self.txt_log.tag_configure("info",   foreground=COLOR["azul"])
        self.txt_log.tag_configure("neutro", foreground=COLOR["gris"])

    # ── Helpers de construccion UI ────────────────────────────

    def _tarjeta(self, parent, titulo: str) -> tk.Frame:
        outer = tk.Frame(parent, bg=COLOR["panel"],
                         highlightbackground=COLOR["borde"], highlightthickness=1)
        outer.pack(fill="both", expand=True, pady=4, padx=2)

        tk.Label(outer, text=titulo, font=F_HEADER,
                 bg=COLOR["panel"], fg=COLOR["azul"], anchor="w").pack(fill="x", padx=10, pady=(8, 0))
        tk.Frame(outer, bg=COLOR["borde"], height=1).pack(fill="x", padx=10, pady=4)

        content = tk.Frame(outer, bg=COLOR["tarjeta"])
        content.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        return content

    def _badge(self, parent, label: str, color: str) -> tk.Label:
        frame = tk.Frame(parent, bg=COLOR["panel"],
                         highlightbackground=color, highlightthickness=2)
        frame.pack(side="left", padx=4, ipadx=14, ipady=6)
        tk.Label(frame, text=label, font=("Consolas", 8, "bold"),
                 bg=COLOR["panel"], fg=color).pack()
        lbl = tk.Label(frame, text="0", font=("Consolas", 22, "bold"),
                       bg=COLOR["panel"], fg=COLOR["blanco"])
        lbl.pack()
        return lbl

    def _label(self, parent, texto: str):
        tk.Label(parent, text=texto, font=F_PEQUENA,
                 bg=COLOR["tarjeta"], fg=COLOR["gris"], anchor="w").pack(fill="x", padx=10, pady=(6, 0))

    def _entry(self, parent, valor: str = "") -> tk.Entry:
        e = tk.Entry(parent, font=F_NORMAL,
                     bg="#0D1117", fg=COLOR["blanco"],
                     insertbackground=COLOR["azul"],
                     relief="flat",
                     highlightbackground=COLOR["borde"],
                     highlightthickness=1)
        e.insert(0, valor)
        e.pack(fill="x", padx=10, pady=2)
        return e

    def _btn(self, parent, texto: str, comando, color: str) -> tk.Button:
        return tk.Button(parent, text=texto, command=comando,
                         font=("Consolas", 9, "bold"),
                         bg=color, fg=COLOR["bg"],
                         relief="flat", cursor="hand2",
                         activebackground=COLOR["blanco"],
                         padx=8, pady=6)

    def _listbox(self, parent, height: int = 6) -> tk.Listbox:
        frame = tk.Frame(parent, bg=COLOR["tarjeta"])
        frame.pack(fill="both", expand=True, padx=6, pady=6)
        lb = tk.Listbox(frame, height=height, font=F_MONO,
                        bg="#0A0E14", fg=COLOR["blanco"],
                        selectbackground=COLOR["azul"],
                        selectforeground=COLOR["bg"],
                        relief="flat", activestyle="none",
                        highlightthickness=0)
        sb = ttk.Scrollbar(frame, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        lb.pack(side="left", fill="both", expand=True)
        return lb

    def _aplicar_estilo_combobox(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TCombobox",
                        fieldbackground="#0D1117",
                        background=COLOR["panel"],
                        foreground=COLOR["blanco"],
                        selectbackground=COLOR["azul"],
                        selectforeground=COLOR["bg"],
                        bordercolor=COLOR["borde"])

    # ── Eventos ───────────────────────────────────────────────

    def _encolar_pago(self):
        paciente = self.ent_paciente.get().strip()
        procedimiento = self.cmb_proc.get().strip()
        monto_txt = self.ent_monto.get().strip()

        if not paciente:
            messagebox.showwarning("Campo vacio", "Ingresa el nombre del paciente.")
            return
        try:
            monto = float(monto_txt.replace(",", "").replace("$", ""))
            if monto <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Monto invalido", "El monto debe ser un numero mayor a cero.")
            return

        self.motor.recibir_pago(paciente, procedimiento, monto)
        self.ent_paciente.delete(0, "end")
        self.ent_monto.delete(0, "end")
        self.ent_monto.insert(0, "150000")
        self._refrescar_todo()

    def _procesar_exito(self):
        resultado = self.motor.procesar_siguiente(forzar_fallo=False)
        self._mostrar_resultado(resultado)

    def _procesar_fallo(self):
        resultado = self.motor.procesar_siguiente(forzar_fallo=True)
        self._mostrar_resultado(resultado)

    def _mostrar_resultado(self, resultado: dict):
        self._refrescar_todo()
        txn = resultado.get("transaccion")

        if not txn and not resultado["exito"]:
            messagebox.showinfo("Cola vacia", resultado["mensaje"])
            return

        if resultado["exito"]:
            messagebox.showinfo(
                "Transaccion Exitosa",
                f"ID: {txn.id}\n"
                f"Paciente: {txn.paciente}\n"
                f"Procedimiento: {txn.procedimiento}\n"
                f"Monto: ${txn.monto:,.0f}\n\n"
                f"Todos los pasos completados correctamente."
            )
        else:
            pasos = resultado.get("pasos_revertidos", [])
            detalle = "\n".join(f"  <- {p['paso']}" for p in pasos) or "  (ninguno)"
            messagebox.showerror(
                "Transaccion Fallida — Compensacion Activada",
                f"ID: {txn.id}\n"
                f"Paciente: {txn.paciente}\n"
                f"Motivo: {resultado['mensaje']}\n\n"
                f"Pasos revertidos (LIFO):\n{detalle}\n\n"
                f"Registrada en auditoria de fallos."
            )

    def _cargar_demo(self):
        demos = [
            ("Carlos Andrade",  "Cirugia Ambulatoria",     850000),
            ("Maria Cifuentes", "Examen de Laboratorio",    95000),
            ("Luis Guerrero",   "Hemodialisis",            320000),
            ("Ana Rosero",      "Urgencias",               210000),
            ("Pedro Bastidas",  "Ecografia / Radiografia", 145000),
        ]
        for paciente, proc, monto in demos:
            self.motor.recibir_pago(paciente, proc, monto)
        self._refrescar_todo()
        messagebox.showinfo("Demo cargado", f"Se encolaron {len(demos)} transacciones de prueba.")

    def _on_evento(self, mensaje: str):
        self.root.after(0, self._agregar_log, mensaje)

    def _agregar_log(self, mensaje: str):
        self.txt_log.configure(state="normal")

        if "COMPLETADA" in mensaje or "OK" in mensaje:
            tag = "ok"
        elif "FALLIDO" in mensaje or "REVERTIDO" in mensaje:
            tag = "error"
        elif "ENCOLADO" in mensaje or "PROCESANDO" in mensaje:
            tag = "info"
        else:
            tag = "neutro"

        self.txt_log.insert("end", mensaje + "\n", tag)
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    # ── Actualizacion de vistas ───────────────────────────────

    def _refrescar_todo(self):
        self._actualizar_stats()
        self._actualizar_cola()
        self._actualizar_pila()
        self._actualizar_auditoria()

    def _actualizar_stats(self):
        s = self.motor.estadisticas()
        self.stat_cola.config(text=str(s["en_cola"]))
        self.stat_exito.config(text=str(s["exitosas"]))
        self.stat_fallo.config(text=str(s["fallidas"]))
        self.stat_pila.config(text=str(s["en_pila"]))

    def _actualizar_cola(self):
        self.lista_cola.delete(0, "end")
        txns = self.motor.cola_pagos.listar()
        if not txns:
            self.lista_cola.insert("end", "  (cola vacia)")
            self.lista_cola.itemconfig(0, fg=COLOR["gris"])
            return
        for i, txn in enumerate(txns):
            linea = f"  #{i+1:<3} {txn.id} | {txn.paciente[:20]:20} | ${txn.monto:>10,.0f}"
            self.lista_cola.insert("end", linea)
            self.lista_cola.itemconfig(i, fg=COLOR["amarillo"])

    def _actualizar_pila(self):
        self.lista_pila.delete(0, "end")
        pasos = self.motor.pila_compensacion.listar()
        if not pasos:
            self.lista_pila.insert("end", "  (pila vacia)")
            self.lista_pila.itemconfig(0, fg=COLOR["gris"])
            return
        for i, paso in enumerate(pasos):
            prefijo = "  TOP ->" if i == 0 else f"  {i + 1:2}.   "
            linea = f"{prefijo} {paso['paso']:25} {paso['timestamp']}"
            self.lista_pila.insert("end", linea)
            self.lista_pila.itemconfig(i, fg=COLOR["purpura"] if i == 0 else COLOR["blanco"])

    def _actualizar_auditoria(self):
        self.lista_auditoria.delete(0, "end")
        ocup  = self.motor.array_auditoria.ocupacion()
        cap   = self.motor.array_auditoria.capacidad()
        total = self.motor.array_auditoria.total_historico()

        self.lista_auditoria.insert("end", f"  Array [{ocup}/{cap}]  |  Total historico: {total}")
        self.lista_auditoria.itemconfig(0, fg=COLOR["gris"])

        fallos = self.motor.array_auditoria.obtener_fallos()
        if not fallos:
            self.lista_auditoria.insert("end", "  (sin fallos registrados)")
            self.lista_auditoria.itemconfig(1, fg=COLOR["gris"])
            return

        for i, f in enumerate(fallos):
            linea = f"  {f['id']} | {f['paciente'][:15]:15} | ${f['monto']:>9,.0f} | {f['motivo'][:35]}"
            self.lista_auditoria.insert("end", linea)
            self.lista_auditoria.itemconfig(i + 1, fg=COLOR["rojo"])

    def ejecutar(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = App()
    app.ejecutar()
