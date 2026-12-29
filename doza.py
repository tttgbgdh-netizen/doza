"""DoZa Launcher: лаунчер Minecraft: Java Edition."""
import json, queue, subprocess, threading, webbrowser
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from pathlib import Path
import minecraft_launcher_lib as mll

CLIENT_ID = ""  # ID приложения Azure (см. README)
REDIRECT = "http://localhost"
MC_DIR = mll.utils.get_minecraft_directory()
CONFIG = Path.home() / ".doza_launcher.json"
BG, PANEL, FG, ACCENT = "#1d2433", "#2b3550", "#eef2ff", "#ffb627"
LOADERS = {"Без модов": None, "Fabric": "fabric", "Forge": "forge",
           "NeoForge": "neoforge", "Quilt": "quilt"}


class DoZa(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("DoZa Launcher")
        self.geometry("520x400")
        self.resizable(False, False)
        self.configure(bg=BG)
        try:
            self.cfg = json.loads(CONFIG.read_text("utf-8"))
        except (OSError, ValueError):
            self.cfg = {}
        self.account = None
        self.events = queue.Queue()

        tk.Label(self, text="DoZa", font=("Segoe UI", 44, "bold"), bg=BG, fg=ACCENT).pack(pady=(18, 0))
        self.who = tk.Label(self, text="Вы не вошли", bg=BG, fg=FG)
        self.who.pack()
        self.login_btn = self.button("Войти через Microsoft", self.login, PANEL, FG)

        row = tk.Frame(self, bg=BG)
        row.pack(pady=12)
        self.version = ttk.Combobox(row, width=18, state="readonly")
        self.version.pack(side="left", padx=4)
        self.loader = ttk.Combobox(row, width=12, state="readonly", values=list(LOADERS))
        self.loader.current(0)
        self.loader.pack(side="left", padx=4)

        self.snap = tk.BooleanVar()
        tk.Checkbutton(self, text="Показывать снапшоты и старые версии", variable=self.snap,
                       command=self.load_versions, bg=BG, fg=FG, selectcolor=PANEL,
                       activebackground=BG, activeforeground=FG).pack()
        ram = tk.Frame(self, bg=BG)
        ram.pack(pady=6)
        tk.Label(ram, text="Память, ГБ", bg=BG, fg=FG).pack(side="left", padx=6)
        self.ram = tk.Spinbox(ram, from_=2, to=16, width=4)
        self.ram.delete(0, "end")
        self.ram.insert(0, self.cfg.get("ram", 4))
        self.ram.pack(side="left")

        self.play_btn = self.button("Играть", self.play, ACCENT, BG)
        self.bar = ttk.Progressbar(self, length=460)
        self.bar.pack(pady=(8, 2))
        self.status = tk.Label(self, text="Загружаю список версий…", bg=BG, fg=FG)
        self.status.pack()

        self.after(100, self.poll)
        self.load_versions()
        if CLIENT_ID and self.cfg.get("refresh"):
            self.run(self.refresh)

    def button(self, text, cmd, bg, fg):
        b = tk.Button(self, text=text, command=cmd, bg=bg, fg=fg, relief="flat",
                      font=("Segoe UI", 13, "bold"), width=24, cursor="hand2")
        b.pack(pady=6)
        return b

    # Фоновые задачи: окно не зависает, а менять его можно только из главного потока
    def ui(self, fn, *args):
        self.events.put((fn, args))

    def poll(self):
        while not self.events.empty():
            fn, args = self.events.get()
            fn(*args)
        self.after(100, self.poll)

    def say(self, text):
        self.ui(lambda: self.status.config(text=text[:70]))

    def run(self, job, *args):
        def work():
            try:
                job(*args)
            except Exception as e:
                self.ui(messagebox.showerror, "DoZa Launcher", f"{type(e).__name__}: {e}")
                self.say("Не получилось. Проверьте интернет и попробуйте снова")
            finally:
                self.ui(lambda: self.play_btn.config(state="normal"))
        threading.Thread(target=work, daemon=True).start()

    def load_versions(self):
        snap = self.snap.get()
        def job():
            ids = [v["id"] for v in mll.utils.get_version_list()
                   if snap or v["type"] == "release"]
            def show():
                self.version["values"] = ids
                self.version.current(0)
                self.status.config(text="Готово")
            self.ui(show)
        self.run(job)

    def set_account(self, data):
        if "id" not in data:
            raise RuntimeError("На этом аккаунте нет Minecraft: Java Edition")
        self.account = data
        self.cfg["refresh"] = data["refresh_token"]
        self.save()
        self.ui(lambda: self.who.config(text=f"Игрок: {data['name']}"))

    def save(self):
        CONFIG.write_text(json.dumps(self.cfg), "utf-8")

    def login(self):
        if not CLIENT_ID:
            messagebox.showinfo("Нужна настройка", "Впишите CLIENT_ID в doza.py. Как получить, написано в README.")
            return
        url, state, verifier = mll.microsoft_account.get_secure_login_data(CLIENT_ID, REDIRECT)
        webbrowser.open(url)
        answer = simpledialog.askstring("Вход", "После входа скопируйте адрес из браузера и вставьте сюда:")
        if not answer:
            return
        def job():
            code = mll.microsoft_account.parse_auth_code_url(answer, state)
            self.set_account(mll.microsoft_account.complete_login(
                CLIENT_ID, None, REDIRECT, code, verifier))
        self.run(job)

    def refresh(self):
        self.set_account(mll.microsoft_account.complete_refresh(
            CLIENT_ID, None, REDIRECT, self.cfg["refresh"]))

    def play(self):
        if not self.account:
            messagebox.showinfo("DoZa Launcher", "Сначала войдите через Microsoft.")
            return
        version, loader = self.version.get(), LOADERS[self.loader.get()]
        ram = self.ram.get()
        if not version or not ram.isdigit():
            return
        self.cfg["ram"] = int(ram)
        self.save()
        self.play_btn.config(state="disabled")
        self.run(self.launch, version, loader, int(ram))

    def launch(self, version, loader_id, ram):
        callback = {
            "setStatus": self.say,
            "setMax": lambda n: self.ui(lambda: self.bar.config(maximum=n)),
            "setProgress": lambda n: self.ui(lambda: self.bar.config(value=n)),
        }
        if loader_id:
            loader = mll.mod_loader.get_mod_loader(loader_id)
            if not loader.is_minecraft_version_supported(version):
                raise RuntimeError(f"{loader.get_name()} не поддерживает {version}")
            build = loader.get_latest_loader_version(version)
            loader.install(version, MC_DIR, loader_version=build, callback=callback)
            version = loader.get_installed_version(version, build)
        else:
            mll.install.install_minecraft_version(version, MC_DIR, callback=callback)
        options = {
            "username": self.account["name"], "uuid": self.account["id"],
            "token": self.account["access_token"], "launcherName": "DoZa",
            "jvmArguments": [f"-Xmx{ram}G"],
        }
        command = mll.command.get_minecraft_command(version, MC_DIR, options)
        self.say("Игра запущена")
        subprocess.Popen(command, cwd=MC_DIR)


if __name__ == "__main__":
    DoZa().mainloop()
