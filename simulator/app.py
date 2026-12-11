# -*- coding: utf-8 -*-
"""Standalone Tkinter GUI & local HTTP runner for Cyber Autonomy Sandbox."""
import base64
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tkinter import filedialog, messagebox

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from engine import Engine, SANDBOX_MAP, START_CELL, make_bundle

ZONES = {
    "S": ("Старт", "#d7ead9"),
    "G": ("Реактор", "#f5d7d3"),
    "R": ("Катушка", "#f5e7c6"),
    "C": ("Управление", "#d8e7f4"),
    "H": ("Картриджи", "#eedcc2"),
    "M": ("Мастерская", "#dde7f5"),
    "K": ("Зарядка", "#e6dbf0"),
    "F": ("Регуляторы", "#def0dc"),
}

FINISH = {
    "returned": "Возврат на старт",
    "participant_stop": "Остановлено",
    "time_limit": "Лимит модельного времени (300 с)",
}


def load_source(file_path: Path) -> str:
    raw = file_path.read_text(encoding="utf-8-sig")
    if file_path.suffix.lower() != ".ipynb":
        return raw
    nb = json.loads(raw)
    chunks = []
    for cell in nb.get("cells", []):
        if cell.get("cell_type") == "code":
            src = cell.get("source", [])
            chunks.append("".join(src) if isinstance(src, list) else str(src))
    return "\n\n".join(chunks)


def make_handler(server_state):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send(self, code, payload):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.headers.get("Authorization") != "Bearer " + server_state["token"]:
                self._send(401, {"ok": False, "error": "unauthorized"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if self.path == "/rpc":
                try:
                    with server_state["lock"]:
                        res = server_state["engine"].call(data.get("method"), data.get("args"))
                    self._send(200, {"ok": True, "result": res})
                except Exception as exc:
                    self._send(200, {"ok": False, "error": str(exc)})
                return
            self._send(404, {"ok": False, "error": "not found"})

    return Handler


class SandboxApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Cyber Autonomy Sandbox — Учебный симулятор")
        self.root.geometry("1120x740")
        self.root.configure(bg="#f3f5f8")

        self.profile = tk.StringVar(value="A")
        self.script_path = tk.StringVar(value=str(HERE.parent / "examples" / "starter.py"))
        self.phase = tk.StringVar(value="Готов к запуску")
        self.clock = tk.StringVar(value="0 / 300 с")
        self.cell = tk.StringVar(value=str(START_CELL))
        self.cargo = tk.StringVar(value="Нет")
        self.errors = tk.StringVar(value="0")

        self.lock = threading.Lock()
        self.engine = Engine(profile="A")
        self.httpd = None
        self.process = None
        self.running_script = False
        self.seen_seq = 0
        self.trail = [START_CELL]
        self.session_file = None

        self._build_ui()
        self._draw_board()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(150, self._tick)

    def _build_ui(self):
        top = tk.Frame(self.root, bg="#16222f", padx=14, pady=10)
        top.pack(fill="x")
        tk.Label(top, text="Сценарий:", fg="#ffffff", bg="#16222f", font=("Arial", 10, "bold")).pack(side="left")
        for code, title in [("A", "A · Базовый"), ("B", "B · Обновления и ЭМП"), ("V", "V · Топливо и навигация"), ("G", "G · Полный")]:
            tk.Radiobutton(
                top, text=title, variable=self.profile, value=code,
                bg="#16222f", fg="#e2ecf5", selectcolor="#0b6e5c",
                activebackground="#16222f", activeforeground="#ffffff",
                command=self._reset_preview,
            ).pack(side="left", padx=6)

        bar = tk.Frame(self.root, bg="#f3f5f8", padx=14, pady=8)
        bar.pack(fill="x")
        tk.Label(bar, text="Файл (.py / .ipynb):", bg="#f3f5f8", font=("Arial", 10)).pack(side="left")
        tk.Entry(bar, textvariable=self.script_path, width=56, font=("Consolas", 10)).pack(side="left", padx=6)
        tk.Button(bar, text="Выбрать...", command=self._choose_file).pack(side="left", padx=4)
        self.run_btn = tk.Button(bar, text="▶ Запустить", bg="#0b6e5c", fg="#ffffff", padx=12, command=self._start)
        self.run_btn.pack(side="left", padx=6)
        self.stop_btn = tk.Button(bar, text="■ Остановить", bg="#b43c3c", fg="#ffffff", padx=10, command=self._stop, state="disabled")
        self.stop_btn.pack(side="left")

        cards = tk.Frame(self.root, bg="#f3f5f8", padx=14)
        cards.pack(fill="x", pady=(0, 8))
        for i, (lbl, var) in enumerate([("СТАТУС", self.phase), ("ВРЕМЯ", self.clock), ("КЛЕТКА", self.cell), ("ГРУЗ", self.cargo), ("НАРУШЕНИЯ", self.errors)]):
            c = tk.Frame(cards, bg="#ffffff", padx=10, pady=6)
            c.grid(row=0, column=i, sticky="nsew", padx=(0, 8 if i < 4 else 0))
            cards.columnconfigure(i, weight=1)
            tk.Label(c, text=lbl, fg="#627588", bg="#ffffff", font=("Arial", 8)).pack(anchor="w")
            tk.Label(c, textvariable=var, fg="#16222f", bg="#ffffff", font=("Arial", 11, "bold")).pack(anchor="w")

        body = tk.Frame(self.root, bg="#f3f5f8", padx=14, pady=4)
        body.pack(fill="both", expand=True)

        left = tk.Frame(body, bg="#ffffff", padx=12, pady=12)
        left.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(left, bg="#ffffff", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self._draw_board())
        tk.Label(
            left,
            text="S — старт | G — реактор | R — катушка | C — управление | H — картриджи | M — мастерская | K — зарядка | F — регуляторы",
            fg="#627588", bg="#ffffff", font=("Arial", 8),
        ).pack(anchor="w", pady=(6, 0))

        right = tk.Frame(body, bg="#ffffff", width=410, padx=12, pady=12)
        right.pack(side="right", fill="y", padx=(10, 0))
        right.pack_propagate(False)
        tk.Label(right, text="Журнал событий", bg="#ffffff", font=("Arial", 10, "bold")).pack(anchor="w")
        self.log_box = tk.Text(right, height=18, bg="#131d27", fg="#d8e7f2", font=("Consolas", 9), wrap="word", state="disabled")
        self.log_box.pack(fill="both", expand=True, pady=(4, 8))
        tk.Label(right, text="Вывод Python (stdout / stderr)", bg="#ffffff", font=("Arial", 10, "bold")).pack(anchor="w")
        self.out_box = tk.Text(right, height=11, bg="#1b1f24", fg="#f0f4f8", font=("Consolas", 9), wrap="word", state="disabled")
        self.out_box.pack(fill="both", expand=False, pady=(4, 0))

    def _choose_file(self):
        p = filedialog.askopenfilename(
            title="Выберите скрипт решения",
            filetypes=[("Python / Notebook", "*.py *.ipynb"), ("All files", "*.*")],
        )
        if p:
            self.script_path.set(p)

    def _set_text(self, widget, text):
        widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", text)
        widget.config(state="disabled")
        widget.see("end")

    def _reset_preview(self):
        if self.running_script:
            return
        with self.lock:
            self.engine = Engine(profile=self.profile.get())
            self.seen_seq = 0
            self.trail = [START_CELL]
        self.phase.set("Готов к запуску")
        self.clock.set("0 / 300 с")
        self.cell.set(str(START_CELL))
        self.cargo.set("Нет")
        self.errors.set("0")
        self._set_text(self.log_box, "")
        self._set_text(self.out_box, "")
        self._draw_board()

    def _draw_board(self):
        c = self.canvas
        c.delete("all")
        w = max(c.winfo_width(), 200)
        h = max(c.winfo_height(), 200)
        tile = max(16, min((w - 16) / 9, (h - 16) / 9))
        ox = (w - 9 * tile) / 2
        oy = (h - 9 * tile) / 2
        for y, row in enumerate(SANDBOX_MAP):
            for x, z in enumerate(row):
                a = ox + x * tile
                b = oy + y * tile
                fill = "#f1f4f7" if z == "." else "#dce5ed" if z == "#" else ZONES.get(z, ("", "#ffffff"))[1]
                c.create_rectangle(a + 2, b + 2, a + tile - 2, b + tile - 2, fill=fill, outline="")
                if z != ".":
                    num = (8 - y) * 9 + x + 1
                    c.create_text(a + 6, b + tile - 8, text=str(num), fill="#6f8295", anchor="w", font=("Arial", max(6, int(tile * 0.14))))
                    if z != "#":
                        c.create_text(a + tile / 2, b + tile * 0.36, text=z, fill="#16222f", font=("Arial", max(9, int(tile * 0.28)), "bold"))
        if len(self.trail) > 1:
            pts = []
            for pos in self.trail:
                gx, gy = (pos - 1) % 9, 8 - (pos - 1) // 9
                pts.extend([ox + (gx + 0.5) * tile, oy + (gy + 0.5) * tile])
            c.create_line(*pts, fill="#0b6e5c", width=3, smooth=True)
        with self.lock:
            pos = self.engine.s["pos"]
        gx, gy = (pos - 1) % 9, 8 - (pos - 1) // 9
        cx, cy = ox + (gx + 0.5) * tile, oy + (gy + 0.5) * tile
        r = tile * 0.26
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#f5b700", outline="#16222f", width=2)

    def _start(self):
        if self.running_script:
            return
        src_file = Path(self.script_path.get().strip())
        if not src_file.is_file():
            messagebox.showerror("Файл не найден", f"Не найден файл:\n{src_file}")
            return
        try:
            code = load_source(src_file)
        except Exception as exc:
            messagebox.showerror("Ошибка чтения файла", str(exc))
            return

        prof = self.profile.get()
        bundle, pub_b64 = None, None
        if prof in ("B", "G"):
            try:
                from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
                from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
                priv = Ed25519PrivateKey.generate()
                pub_b64 = base64.b64encode(priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode("ascii")
                bundle = make_bundle(priv, version=1)
            except ImportError:
                messagebox.showerror("Не установлена зависимость", "Для сценариев B и G требуется пакет cryptography.\nВыполните: pip install -r requirements.txt")
                return

        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()

        token = secrets.token_hex(16)
        with self.lock:
            self.engine = Engine(profile=prof, seed=17, bundle=bundle, public_key=pub_b64)
            self.seen_seq = 0
            self.trail = [START_CELL]

        state = {"token": token, "engine": self.engine, "lock": self.lock}
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(state))
        port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

        tf = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump({"url": f"http://127.0.0.1:{port}", "token": token, "public_key": pub_b64}, tf)
        tf.close()
        self.session_file = tf.name

        self._set_text(self.log_box, "")
        self._set_text(self.out_box, "")
        self.phase.set("Выполняется")
        self.running_script = True
        self.run_btn.config(state="disabled")
        self.stop_btn.config(state="normal")

        bootstrap = f"import sys; sys.path.insert(0, {repr(str(HERE))}); exec(compile(sys.stdin.read(), {repr(str(src_file))}, 'exec'))"
        env = dict(os.environ, CYBER_SESSION=self.session_file, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        self.process = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-c", bootstrap],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            cwd=str(src_file.parent), env=env,
        )

        def worker():
            out_bytes, _ = self.process.communicate(code.encode("utf-8"))
            out_text = out_bytes.decode("utf-8", errors="replace")
            rc = self.process.returncode
            self.root.after(0, lambda: self._on_finished(rc, out_text))

        threading.Thread(target=worker, daemon=True).start()

    def _on_finished(self, rc, out_text):
        self.running_script = False
        self.run_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        if self.session_file and os.path.exists(self.session_file):
            os.unlink(self.session_file)
            self.session_file = None
        if not out_text.strip():
            out_text = f"(завершено с кодом {rc})"
        self._set_text(self.out_box, out_text)
        with self.lock:
            fin = self.engine.s["finished"]
        self.phase.set(FINISH.get(fin, fin) if fin else f"Завершено (код {rc})")

    def _stop(self):
        if self.process and self.process.poll() is None:
            self.process.kill()
        with self.lock:
            self.engine.call("stop", {})

    def _tick(self):
        with self.lock:
            s = self.engine.s
            events = self.engine.events[self.seen_seq:]
            self.seen_seq = len(self.engine.events)
            t, pos, cargo, viols, fin = s["time"], s["pos"], s["cargo"], len(s["violations"]), s["finished"]

        if events:
            for e in events:
                if e["kind"] == "move":
                    cell = e["fields"].get("cell")
                    if cell and (not self.trail or self.trail[-1] != cell):
                        self.trail.append(cell)
            lines = [f"{e['time']:>3} с | {e['kind']} | {json.dumps(e['fields'], ensure_ascii=False)}" for e in events]
            self.log_box.config(state="normal")
            self.log_box.insert("end", "\n".join(lines) + "\n")
            self.log_box.config(state="disabled")
            self.log_box.see("end")
            self._draw_board()

        self.clock.set(f"{t} / 300 с")
        self.cell.set(str(pos))
        self.cargo.set(str(cargo or "Нет"))
        self.errors.set(str(viols))
        if fin and not self.running_script:
            self.phase.set(FINISH.get(fin, fin))
        self.root.after(150, self._tick)

    def _on_close(self):
        if self.process and self.process.poll() is None:
            self.process.kill()
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    SandboxApp(root)
    root.mainloop()
