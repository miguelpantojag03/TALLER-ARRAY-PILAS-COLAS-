import tkinter as tk
from tkinter import ttk, messagebox
import random
from datetime import datetime
from collections import deque


# ── Models ────────────────────────────────────────────────────

class Transaction:
    _counter = 1

    def __init__(self, patient: str, procedure: str, amount: float):
        self.id = f"TXN-{Transaction._counter:04d}"
        Transaction._counter += 1
        self.patient = patient
        self.procedure = procedure
        self.amount = amount
        self.timestamp = datetime.now().strftime("%H:%M:%S")
        self.status = "PENDING"
        self.completed_steps: list[str] = []

    def __repr__(self):
        return f"[{self.id}] {self.patient} | {self.procedure} | ${self.amount:,.0f}"


# ── Data Structures ───────────────────────────────────────────

class PaymentQueue:
    """
    FIFO queue for incoming transactions.
    When the server is busy, payments are queued
    so no patient request is lost.
    """

    def __init__(self):
        self._queue: deque[Transaction] = deque()

    def enqueue(self, transaction: Transaction) -> None:
        transaction.status = "QUEUED"
        self._queue.append(transaction)

    def dequeue(self) -> Transaction | None:
        if self._queue:
            txn = self._queue.popleft()
            txn.status = "PROCESSING"
            return txn
        return None

    def peek(self) -> Transaction | None:
        return self._queue[0] if self._queue else None

    def is_empty(self) -> bool:
        return len(self._queue) == 0

    def size(self) -> int:
        return len(self._queue)

    def list_all(self) -> list[Transaction]:
        return list(self._queue)


class CompensationStack:
    """
    LIFO stack for nested transaction processing.
    When a transfer involves multiple steps and one fails,
    the stack undoes each step in reverse order (compensation).
    """

    def __init__(self):
        self._stack: list[dict] = []

    def push(self, step: str, description: str) -> None:
        self._stack.append({
            "step": step,
            "description": description,
            "timestamp": datetime.now().strftime("%H:%M:%S")
        })

    def pop(self) -> dict | None:
        return self._stack.pop() if self._stack else None

    def rollback_all(self) -> list[dict]:
        rolled_back = []
        while self._stack:
            rolled_back.append(self._stack.pop())
        return rolled_back

    def is_empty(self) -> bool:
        return len(self._stack) == 0

    def size(self) -> int:
        return len(self._stack)

    def list_all(self) -> list[dict]:
        return list(reversed(self._stack))


class AuditArray:
    """
    Fixed-size circular array for recording failed transactions.
    Stores the last N failures for quick auditing
    without excessive memory consumption.
    """

    def __init__(self, capacity: int = 10):
        self._capacity = capacity
        self._data: list[dict | None] = [None] * capacity
        self._index = 0
        self._total = 0

    def record_failure(self, transaction: Transaction, reason: str) -> None:
        self._data[self._index] = {
            "id": transaction.id,
            "patient": transaction.patient,
            "procedure": transaction.procedure,
            "amount": transaction.amount,
            "reason": reason,
            "timestamp": datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        }
        self._index = (self._index + 1) % self._capacity
        self._total += 1

    def get_failures(self) -> list[dict]:
        if self._total == 0:
            return []

        records = []
        if self._total < self._capacity:
            for i in range(self._total - 1, -1, -1):
                if self._data[i]:
                    records.append(self._data[i])
        else:
            start = (self._index - 1) % self._capacity
            for i in range(self._capacity):
                idx = (start - i) % self._capacity
                if self._data[idx]:
                    records.append(self._data[idx])
        return records

    def capacity(self) -> int:
        return self._capacity

    def occupancy(self) -> int:
        return min(self._total, self._capacity)

    def total_recorded(self) -> int:
        return self._total


# ── Business Engine ───────────────────────────────────────────

class TransactionEngine:
    STEPS = [
        ("VERIFY_INSURANCE",  "Verifying medical insurance coverage"),
        ("CALCULATE_COPAY",   "Calculating patient copayment"),
        ("DEBIT_ACCOUNT",     "Debiting patient account"),
        ("ISSUE_INVOICE",     "Issuing electronic invoice"),
        ("CREDIT_DOCTOR",     "Crediting doctor fees"),
    ]

    def __init__(self):
        self.payment_queue   = PaymentQueue()
        self.comp_stack      = CompensationStack()
        self.audit_array     = AuditArray(capacity=10)
        self.successful: list[Transaction] = []
        self._observers: list = []

    def add_observer(self, callback) -> None:
        self._observers.append(callback)

    def _notify(self, message: str) -> None:
        entry = f"[{datetime.now().strftime('%H:%M:%S')}] {message}"
        for cb in self._observers:
            cb(entry)

    def receive_payment(self, patient: str, procedure: str, amount: float) -> Transaction:
        txn = Transaction(patient, procedure, amount)
        self.payment_queue.enqueue(txn)
        self._notify(f"QUEUED     {txn.id} | {patient} | {procedure}")
        return txn

    def process_next(self, force_failure: bool = False) -> dict:
        if self.payment_queue.is_empty():
            return {"success": False, "transaction": None, "message": "The payment queue is empty."}

        txn = self.payment_queue.dequeue()
        self._notify(f"PROCESSING {txn.id} | {txn.patient}")

        while not self.comp_stack.is_empty():
            self.comp_stack.pop()

        fail_at = random.randint(1, len(self.STEPS) - 1) if force_failure else -1

        for i, (name, description) in enumerate(self.STEPS):
            if i == fail_at:
                reason = f"Failure at step {i + 1}: {description}"
                self._notify(f"FAILED     {txn.id} | {name}")
                rolled_back = self.comp_stack.rollback_all()
                txn.status = "FAILED"
                self.audit_array.record_failure(txn, reason)
                self._notify(f"ROLLED BACK  {len(rolled_back)} step(s) compensated")
                return {
                    "success": False,
                    "transaction": txn,
                    "failed_step": name,
                    "rolled_back": rolled_back,
                    "message": reason
                }

            self.comp_stack.push(name, description)
            txn.completed_steps.append(name)
            self._notify(f"  OK  {description}")

        txn.status = "SUCCESS"
        self.successful.append(txn)
        self._notify(f"COMPLETED  {txn.id} | ${txn.amount:,.0f}")
        return {
            "success": True,
            "transaction": txn,
            "message": f"Transaction {txn.id} processed successfully."
        }

    def stats(self) -> dict:
        return {
            "in_queue":   self.payment_queue.size(),
            "successful": len(self.successful),
            "failed":     self.audit_array.total_recorded(),
            "stack_size": self.comp_stack.size(),
        }


# ── Color Palette and Fonts ───────────────────────────────────

COLOR = {
    "bg":       "#0D1117",
    "panel":    "#161B22",
    "card":     "#1C2330",
    "border":   "#30363D",
    "blue":     "#58A6FF",
    "green":    "#3FB950",
    "red":      "#F85149",
    "yellow":   "#D29922",
    "white":    "#E6EDF3",
    "gray":     "#8B949E",
    "purple":   "#BC8CFF",
    "orange":   "#FFA657",
}

F_TITLE  = ("Consolas", 18, "bold")
F_HEADER = ("Consolas", 11, "bold")
F_NORMAL = ("Consolas", 10)
F_SMALL  = ("Consolas", 9)
F_MONO   = ("Courier New", 9)


# ── Graphical Interface ───────────────────────────────────────

class App:

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Transaction Engine — Salud Plus Clinic")
        self.root.geometry("1280x820")
        self.root.minsize(1100, 700)
        self.root.configure(bg=COLOR["bg"])

        self.engine = TransactionEngine()
        self.engine.add_observer(self._on_event)

        self._build_ui()
        self._refresh_all()

    def _build_ui(self):
        self._build_header()
        self._build_stats()
        self._build_body()

    def _build_header(self):
        frame = tk.Frame(self.root, bg=COLOR["panel"],
                         highlightbackground=COLOR["border"], highlightthickness=1)
        frame.pack(fill="x", padx=8, pady=(8, 0))

        tk.Label(frame, text="Transaction Engine",
                 font=F_TITLE, bg=COLOR["panel"], fg=COLOR["white"]).pack(side="left", padx=16, pady=10)

        tk.Label(frame, text="Salud Plus Clinic  |  Medical Billing System",
                 font=F_SMALL, bg=COLOR["panel"], fg=COLOR["gray"]).pack(side="left", pady=10)

        tk.Label(frame, text=" Python  |  OOP  |  Data Structures ",
                 font=F_SMALL, bg=COLOR["blue"], fg=COLOR["bg"]).pack(side="right", padx=16, pady=14)

    def _build_stats(self):
        frame = tk.Frame(self.root, bg=COLOR["bg"])
        frame.pack(fill="x", padx=8, pady=6)

        self.stat_queue   = self._badge(frame, "IN QUEUE",   COLOR["yellow"])
        self.stat_success = self._badge(frame, "SUCCESSFUL", COLOR["green"])
        self.stat_failed  = self._badge(frame, "FAILED",     COLOR["red"])
        self.stat_stack   = self._badge(frame, "STACK STEPS",COLOR["purple"])

    def _build_body(self):
        paned = tk.PanedWindow(self.root, orient="horizontal",
                               bg=COLOR["bg"], sashwidth=5, sashrelief="flat")
        paned.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        left = tk.Frame(paned, bg=COLOR["bg"])
        paned.add(left, minsize=400)
        self._panel_form(left)
        self._panel_queue(left)

        right = tk.Frame(paned, bg=COLOR["bg"])
        paned.add(right, minsize=400)
        self._panel_stack(right)
        self._panel_audit(right)
        self._panel_log(right)

    def _panel_form(self, parent):
        card = self._card(parent, "NEW TRANSACTION")

        self._label(card, "Patient:")
        self.ent_patient = self._entry(card)

        self._label(card, "Procedure:")
        self.cmb_proc = ttk.Combobox(card, font=F_NORMAL, state="readonly", values=[
            "General Consultation", "Outpatient Surgery", "Laboratory Test",
            "Ultrasound / X-Ray", "Hospitalization (1 day)",
            "Chemotherapy", "Hemodialysis", "Emergency",
        ])
        self.cmb_proc.set("General Consultation")
        self.cmb_proc.pack(fill="x", padx=10, pady=2)
        self._apply_combobox_style()

        self._label(card, "Amount ($):")
        self.ent_amount = self._entry(card, "150000")

        row1 = tk.Frame(card, bg=COLOR["card"])
        row1.pack(fill="x", padx=10, pady=(8, 2))
        self._btn(row1, "QUEUE PAYMENT", self._queue_payment, COLOR["blue"]).pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._btn(row1, "LOAD DEMO",     self._load_demo,     COLOR["orange"]).pack(side="left")

        row2 = tk.Frame(card, bg=COLOR["card"])
        row2.pack(fill="x", padx=10, pady=(0, 10))
        self._btn(row2, "PROCESS — SUCCESS", self._process_success, COLOR["green"]).pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._btn(row2, "PROCESS — FAILURE", self._process_failure, COLOR["red"]).pack(side="left", fill="x", expand=True)

    def _panel_queue(self, parent):
        card = self._card(parent, "PAYMENT QUEUE  [FIFO]")
        self.list_queue = self._listbox(card, height=7)

    def _panel_stack(self, parent):
        card = self._card(parent, "COMPENSATION STACK  [LIFO]")
        self.list_stack = self._listbox(card, height=6)

    def _panel_audit(self, parent):
        card = self._card(parent, "FAILURE AUDIT  [Circular Array]")
        self.list_audit = self._listbox(card, height=6)

    def _panel_log(self, parent):
        card = self._card(parent, "EVENT LOG")
        self.txt_log = tk.Text(card, height=8, font=F_MONO,
                               bg="#0A0E14", fg=COLOR["green"],
                               insertbackground=COLOR["green"],
                               relief="flat", wrap="word", state="disabled")
        sb = ttk.Scrollbar(card, orient="vertical", command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", padx=(0, 6), pady=6)
        self.txt_log.pack(fill="both", expand=True, padx=(6, 0), pady=6)

        self.txt_log.tag_configure("ok",     foreground=COLOR["green"])
        self.txt_log.tag_configure("error",  foreground=COLOR["red"])
        self.txt_log.tag_configure("info",   foreground=COLOR["blue"])
        self.txt_log.tag_configure("neutral",foreground=COLOR["gray"])

    # ── UI Builder Helpers ────────────────────────────────────

    def _card(self, parent, title: str) -> tk.Frame:
        outer = tk.Frame(parent, bg=COLOR["panel"],
                         highlightbackground=COLOR["border"], highlightthickness=1)
        outer.pack(fill="both", expand=True, pady=4, padx=2)

        tk.Label(outer, text=title, font=F_HEADER,
                 bg=COLOR["panel"], fg=COLOR["blue"], anchor="w").pack(fill="x", padx=10, pady=(8, 0))
        tk.Frame(outer, bg=COLOR["border"], height=1).pack(fill="x", padx=10, pady=4)

        content = tk.Frame(outer, bg=COLOR["card"])
        content.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        return content

    def _badge(self, parent, label: str, color: str) -> tk.Label:
        frame = tk.Frame(parent, bg=COLOR["panel"],
                         highlightbackground=color, highlightthickness=2)
        frame.pack(side="left", padx=4, ipadx=14, ipady=6)
        tk.Label(frame, text=label, font=("Consolas", 8, "bold"),
                 bg=COLOR["panel"], fg=color).pack()
        lbl = tk.Label(frame, text="0", font=("Consolas", 22, "bold"),
                       bg=COLOR["panel"], fg=COLOR["white"])
        lbl.pack()
        return lbl

    def _label(self, parent, text: str):
        tk.Label(parent, text=text, font=F_SMALL,
                 bg=COLOR["card"], fg=COLOR["gray"], anchor="w").pack(fill="x", padx=10, pady=(6, 0))

    def _entry(self, parent, value: str = "") -> tk.Entry:
        e = tk.Entry(parent, font=F_NORMAL,
                     bg="#0D1117", fg=COLOR["white"],
                     insertbackground=COLOR["blue"],
                     relief="flat",
                     highlightbackground=COLOR["border"],
                     highlightthickness=1)
        e.insert(0, value)
        e.pack(fill="x", padx=10, pady=2)
        return e

    def _btn(self, parent, text: str, command, color: str) -> tk.Button:
        return tk.Button(parent, text=text, command=command,
                         font=("Consolas", 9, "bold"),
                         bg=color, fg=COLOR["bg"],
                         relief="flat", cursor="hand2",
                         activebackground=COLOR["white"],
                         padx=8, pady=6)

    def _listbox(self, parent, height: int = 6) -> tk.Listbox:
        frame = tk.Frame(parent, bg=COLOR["card"])
        frame.pack(fill="both", expand=True, padx=6, pady=6)
        lb = tk.Listbox(frame, height=height, font=F_MONO,
                        bg="#0A0E14", fg=COLOR["white"],
                        selectbackground=COLOR["blue"],
                        selectforeground=COLOR["bg"],
                        relief="flat", activestyle="none",
                        highlightthickness=0)
        sb = ttk.Scrollbar(frame, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        lb.pack(side="left", fill="both", expand=True)
        return lb

    def _apply_combobox_style(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TCombobox",
                        fieldbackground="#0D1117",
                        background=COLOR["panel"],
                        foreground=COLOR["white"],
                        selectbackground=COLOR["blue"],
                        selectforeground=COLOR["bg"],
                        bordercolor=COLOR["border"])

    # ── Event Handlers ────────────────────────────────────────

    def _queue_payment(self):
        patient = self.ent_patient.get().strip()
        procedure = self.cmb_proc.get().strip()
        amount_txt = self.ent_amount.get().strip()

        if not patient:
            messagebox.showwarning("Empty field", "Please enter the patient name.")
            return
        try:
            amount = float(amount_txt.replace(",", "").replace("$", ""))
            if amount <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid amount", "Amount must be a number greater than zero.")
            return

        self.engine.receive_payment(patient, procedure, amount)
        self.ent_patient.delete(0, "end")
        self.ent_amount.delete(0, "end")
        self.ent_amount.insert(0, "150000")
        self._refresh_all()

    def _process_success(self):
        result = self.engine.process_next(force_failure=False)
        self._show_result(result)

    def _process_failure(self):
        result = self.engine.process_next(force_failure=True)
        self._show_result(result)

    def _show_result(self, result: dict):
        self._refresh_all()
        txn = result.get("transaction")

        if not txn and not result["success"]:
            messagebox.showinfo("Queue empty", result["message"])
            return

        if result["success"]:
            messagebox.showinfo(
                "Transaction Successful",
                f"ID: {txn.id}\n"
                f"Patient: {txn.patient}\n"
                f"Procedure: {txn.procedure}\n"
                f"Amount: ${txn.amount:,.0f}\n\n"
                f"All steps completed successfully."
            )
        else:
            steps = result.get("rolled_back", [])
            detail = "\n".join(f"  <- {s['step']}" for s in steps) or "  (none)"
            messagebox.showerror(
                "Transaction Failed — Compensation Activated",
                f"ID: {txn.id}\n"
                f"Patient: {txn.patient}\n"
                f"Reason: {result['message']}\n\n"
                f"Rolled back steps (LIFO):\n{detail}\n\n"
                f"Recorded in failure audit."
            )

    def _load_demo(self):
        demos = [
            ("Carlos Andrade",  "Outpatient Surgery",   850000),
            ("Maria Cifuentes", "Laboratory Test",        95000),
            ("Luis Guerrero",   "Hemodialysis",          320000),
            ("Ana Rosero",      "Emergency",             210000),
            ("Pedro Bastidas",  "Ultrasound / X-Ray",   145000),
        ]
        for patient, proc, amount in demos:
            self.engine.receive_payment(patient, proc, amount)
        self._refresh_all()
        messagebox.showinfo("Demo loaded", f"{len(demos)} demo transactions queued.")

    def _on_event(self, message: str):
        self.root.after(0, self._append_log, message)

    def _append_log(self, message: str):
        self.txt_log.configure(state="normal")

        if "COMPLETED" in message or "OK" in message:
            tag = "ok"
        elif "FAILED" in message or "ROLLED BACK" in message:
            tag = "error"
        elif "QUEUED" in message or "PROCESSING" in message:
            tag = "info"
        else:
            tag = "neutral"

        self.txt_log.insert("end", message + "\n", tag)
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    # ── View Updates ──────────────────────────────────────────

    def _refresh_all(self):
        self._update_stats()
        self._update_queue()
        self._update_stack()
        self._update_audit()

    def _update_stats(self):
        s = self.engine.stats()
        self.stat_queue.config(text=str(s["in_queue"]))
        self.stat_success.config(text=str(s["successful"]))
        self.stat_failed.config(text=str(s["failed"]))
        self.stat_stack.config(text=str(s["stack_size"]))

    def _update_queue(self):
        self.list_queue.delete(0, "end")
        txns = self.engine.payment_queue.list_all()
        if not txns:
            self.list_queue.insert("end", "  (queue is empty)")
            self.list_queue.itemconfig(0, fg=COLOR["gray"])
            return
        for i, txn in enumerate(txns):
            line = f"  #{i+1:<3} {txn.id} | {txn.patient[:20]:20} | ${txn.amount:>10,.0f}"
            self.list_queue.insert("end", line)
            self.list_queue.itemconfig(i, fg=COLOR["yellow"])

    def _update_stack(self):
        self.list_stack.delete(0, "end")
        steps = self.engine.comp_stack.list_all()
        if not steps:
            self.list_stack.insert("end", "  (stack is empty)")
            self.list_stack.itemconfig(0, fg=COLOR["gray"])
            return
        for i, step in enumerate(steps):
            prefix = "  TOP ->" if i == 0 else f"  {i + 1:2}.   "
            line = f"{prefix} {step['step']:25} {step['timestamp']}"
            self.list_stack.insert("end", line)
            self.list_stack.itemconfig(i, fg=COLOR["purple"] if i == 0 else COLOR["white"])

    def _update_audit(self):
        self.list_audit.delete(0, "end")
        occ   = self.engine.audit_array.occupancy()
        cap   = self.engine.audit_array.capacity()
        total = self.engine.audit_array.total_recorded()

        self.list_audit.insert("end", f"  Array [{occ}/{cap}]  |  Total recorded: {total}")
        self.list_audit.itemconfig(0, fg=COLOR["gray"])

        failures = self.engine.audit_array.get_failures()
        if not failures:
            self.list_audit.insert("end", "  (no failures recorded)")
            self.list_audit.itemconfig(1, fg=COLOR["gray"])
            return

        for i, f in enumerate(failures):
            line = f"  {f['id']} | {f['patient'][:15]:15} | ${f['amount']:>9,.0f} | {f['reason'][:35]}"
            self.list_audit.insert("end", line)
            self.list_audit.itemconfig(i + 1, fg=COLOR["red"])

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = App()
    app.run()
