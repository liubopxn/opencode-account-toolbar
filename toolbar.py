import ctypes
import ctypes.wintypes
from datetime import datetime, timezone
import faulthandler
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
import urllib.error
import urllib.parse
import urllib.request
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from pathlib import Path

APP_NAME = "OpenCode Multi-Account Toolbar"
APP_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "OpenCodeAccountToolbar"
DATA_FILE = APP_DIR / "accounts.dat"
# Each account gets its own Chrome profile so the console login follows the
# account picked in the toolbar instead of the browser's default session.
BROWSER_DIR = APP_DIR / "browser"
CONFIG_FILE = Path.home() / ".config" / "opencode" / "opencode.json"
AUTH_FILE = Path.home() / ".local" / "share" / "opencode" / "auth.json"
FIELDS = [("5 小时", "five_hour"), ("本周", "weekly"), ("本月", "monthly")]
CONSOLE_URL = "https://opencode.ai/zh/console"
# Each account's Chrome listens on its own debug port, so the toolbar can
# bring that account's console tab forward instead of stacking duplicates.
CONSOLE_PORT_BASE = 9300
SETTINGS_FILE = APP_DIR / "settings.json"
GO_USAGE_URL = "https://opencode.ai/inference/go/v1/usage"
AUTO_REFRESH_MS = 60_000
LOG_FILE = APP_DIR / "lifecycle.log"


def opencode_cli_path():
    """Locate the bundled OpenCode V2 CLI used for native credential switching."""
    candidates = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata) / "ai.opencode.desktop" / "cli"
        if base.exists():
            candidates.extend(sorted(base.glob("*/opencode-cli.exe"), reverse=True))
    for name in ("opencode-cli", "opencode-cli.exe", "opencode", "opencode.cmd"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    return next((str(path) for path in candidates if path.exists()), None)


def native_go_credentials():
    """Return (opencode-go credentials from OpenCode V2, cli path)."""
    cli = opencode_cli_path()
    if not cli:
        return [], None
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run([cli, "auth", "export"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", creationflags=flags)
    except OSError:
        return [], cli
    if proc.returncode != 0:
        return [], cli
    text = proc.stdout or ""
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end < 0:
        return [], cli
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return [], cli
    return [item for item in data if item.get("integrationID") == "opencode-go"], cli


def active_native_go_label():
    """Label of the currently active native OpenCode Go credential, if any."""
    creds, _cli = native_go_credentials()
    active = next((c for c in creds if c.get("active")), None)
    return active.get("label") if active else None


def switch_native_go_account(account):
    """Switch the active OpenCode V2 credential for opencode-go (takes effect live)."""
    creds, cli = native_go_credentials()
    if not creds or not cli:
        return False
    key = ((account.get("auth") or {}).get("key") or "").strip()
    name = account.get("name") or ""
    preferred = account.get("native_label") or ""
    match = None
    if preferred:
        match = next((c for c in creds if c.get("label") == preferred), None)
    if not match and key:
        match = next((c for c in creds
                      if ((c.get("value") or {}).get("key") or "").strip() == key), None)
    if not match and name:
        match = next((c for c in creds if c.get("label") == name), None)
    if not match:
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run([cli, "auth", "switch", "opencode-go", str(match.get("label"))],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", creationflags=flags)
    except OSError:
        return False
    return proc.returncode == 0


def log(message: str) -> None:
    """Append one timestamped line; a windowed EXE has no console to print to."""
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as file:
            file.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} [{os.getpid()}] {message}\n")
    except OSError:
        pass


def install_diagnostics(root: tk.Tk) -> None:
    """Capture every way a windowed build can die silently.

    In a PyInstaller --windowed app sys.stderr is None, so a traceback raised in
    a Tk callback used to disappear without a trace. Send stderr to the log,
    record exceptions from callbacks and worker threads, and let faulthandler
    dump every thread's stack on a hard crash (access violation, Tcl panic).
    """
    APP_DIR.mkdir(parents=True, exist_ok=True)
    try:
        stream = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    except OSError:
        stream = None
    if stream is not None:
        sys.stderr = stream
        sys.stdout = stream
        faulthandler.enable(file=stream, all_threads=True)

    def record(exc_type, exc_value, exc_tb):
        detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb)).strip()
        log("EXCEPTION " + detail.replace("\n", " | "))

    sys.excepthook = record
    root.report_callback_exception = lambda exc, value, tb: record(exc, value, tb)
    threading.excepthook = lambda args: record(args.exc_type, args.exc_value, args.exc_traceback)
    root.protocol("WM_DELETE_WINDOW", lambda: (log("window closed by user"), root.destroy()))


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", ctypes.wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def protect(data: bytes, decrypt=False) -> bytes:
    if os.name != "nt":
        return data
    raw = ctypes.create_string_buffer(data)
    inp = DATA_BLOB(len(data), ctypes.cast(raw, ctypes.POINTER(ctypes.c_byte)))
    out = DATA_BLOB()
    crypt = ctypes.windll.crypt32
    crypt.CryptProtectData.argtypes = [ctypes.POINTER(DATA_BLOB), ctypes.wintypes.LPCWSTR,
                                       ctypes.POINTER(DATA_BLOB), ctypes.wintypes.LPVOID,
                                       ctypes.wintypes.LPVOID, ctypes.wintypes.DWORD,
                                       ctypes.POINTER(DATA_BLOB)]
    crypt.CryptProtectData.restype = ctypes.wintypes.BOOL
    crypt.CryptUnprotectData.argtypes = [ctypes.POINTER(DATA_BLOB),
                                         ctypes.POINTER(ctypes.wintypes.LPWSTR),
                                         ctypes.POINTER(DATA_BLOB), ctypes.wintypes.LPVOID,
                                         ctypes.wintypes.LPVOID, ctypes.wintypes.DWORD,
                                         ctypes.POINTER(DATA_BLOB)]
    crypt.CryptUnprotectData.restype = ctypes.wintypes.BOOL
    if decrypt:
        ok = crypt.CryptUnprotectData(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out))
    else:
        ok = crypt.CryptProtectData(ctypes.byref(inp), APP_NAME, None, None, None, 0, ctypes.byref(out))
    if not ok:
        raise OSError("Windows 数据保护操作失败")
    result = ctypes.string_at(out.pbData, out.cbData)
    ctypes.windll.kernel32.LocalFree(out.pbData)
    return result


def read_accounts():
    if not DATA_FILE.exists():
        return []
    try:
        return json.loads(protect(DATA_FILE.read_bytes(), True).decode("utf-8"))
    except Exception:
        return []


def write_accounts(accounts):
    APP_DIR.mkdir(parents=True, exist_ok=True)
    blob = protect(json.dumps(accounts, ensure_ascii=False).encode("utf-8"))
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_bytes(blob)
    os.replace(tmp, DATA_FILE)


def read_settings():
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_settings(data):
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


# 127.0.0.1 must never go through the system proxy (Clash and friends), hence
# a dedicated opener with an empty ProxyHandler.
CDP_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def cdp_request(port, path, method="GET", timeout=2.0):
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
    with CDP_OPENER.open(request, timeout=timeout) as response:
        return response.read().decode("utf-8", "replace")


def cdp_targets(port):
    """Tab list of the Chrome instance owning this port, or None if it is down."""
    try:
        data = json.loads(cdp_request(port, "/json/list"))
    except Exception:
        return None
    return data if isinstance(data, list) else None


def cdp_activate(port, target_id):
    try:
        cdp_request(port, "/json/activate/" + target_id)
        return True
    except Exception:
        return False


def cdp_new_tab(port):
    try:
        cdp_request(port, "/json/new?" + urllib.parse.quote(CONSOLE_URL, safe=":/"), method="PUT")
        return True
    except Exception:
        return False


def set_path(obj, path, value):
    cur = obj
    for part in path.split(".")[:-1]:
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    if isinstance(cur, dict):
        return cur.get(path.split(".")[-1])
    return None


def find_value(obj, names):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key.lower() in names and isinstance(value, (int, float)):
                return float(value)
        for value in obj.values():
            found = find_value(value, names)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = find_value(value, names)
            if found is not None:
                return found
    return None


def find_chrome():
    """Locate chrome.exe without relying on the webbrowser module registry."""
    for env_name in ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)"):
        base = os.environ.get(env_name)
        if not base:
            continue
        path = Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"
        if path.is_file():
            return str(path)
    chrome = shutil.which("chrome")
    if chrome and Path(chrome).is_file():
        return chrome
    if os.name == "nt":
        try:
            import winreg
        except ImportError:
            return None
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
                try:
                    with winreg.OpenKey(
                        hive,
                        r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe",
                        0,
                        winreg.KEY_READ | view,
                    ) as key:
                        value = winreg.QueryValue(key, None)
                except OSError:
                    continue
                if value and Path(value).is_file():
                    return value
    return None


def console_profile_dir(account):
    """Stable per-account Chrome profile directory for the console page."""
    if not account:
        return BROWSER_DIR / "console-unassigned"
    raw = "|".join(str(account.get(key, "")) for key in ("kind", "provider_id", "name"))
    return BROWSER_DIR / ("console-" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12])


class Toolbar:
    def __init__(self, root):
        self.root = root
        self.root.title("OpenCode 账号")
        # The wider row fits the overview toggle and the online-usage fallback.
        self.root.geometry("306x62")
        self.root.resizable(False, False)
        self.root.attributes("-topmost", True)
        self.root.configure(bg="#101318")
        saved_accounts = read_accounts()
        self.accounts = [
            account for account in saved_accounts
            if isinstance(account, dict) and account.get("name")
        ]
        if self.accounts != saved_accounts:
            write_accounts(self.accounts)
        if not self.accounts:
            try:
                config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            except Exception:
                config = {}
            # 首次启动：优先从 OpenCode V2 的原生凭据导入 OpenCode Go 账号
            try:
                model_cfg = str(config.get("model", ""))
                model_id = model_cfg.split("/", 1)[1] if model_cfg.startswith("opencode-go/") else ""
                credentials, _cli = native_go_credentials()
                for credential in credentials:
                    label = str(credential.get("label") or "").strip()
                    value = credential.get("value") or {}
                    key = str(value.get("key") or "").strip()
                    if not label:
                        continue
                    self.accounts.append({
                        "name": label,
                        "kind": "opencode_go",
                        "native_label": label,
                        "model_id": model_id or "gpt-5.6-luna",
                        "auth": {"type": value.get("type") or "api key", "key": key},
                        "quota_url": "",
                    })
            except Exception:
                pass
            if not self.accounts:
                for provider_id, provider in config.get("provider", {}).items():
                    if not isinstance(provider, dict):
                        continue
                    for model_id in provider.get("models", {}):
                        self.accounts.append({
                            "name": provider.get("name", provider_id),
                            "provider_id": provider_id,
                            "model_id": model_id,
                            "provider": provider,
                            "quota_url": "",
                        })
            if self.accounts:
                write_accounts(self.accounts)
        self.selected = tk.StringVar()
        active_label = active_native_go_label()
        active_name = next((a["name"] for a in self.accounts
                            if a.get("native_label") == active_label), "")
        if active_name:
            self.selected.set(active_name)
        self.settings = read_settings()
        self.sync_console_var = tk.BooleanVar(
            value=bool(self.settings.get("sync_console_on_switch", True))
        )
        self.status = tk.StringVar(value="就绪")
        self.status.trace_add("write", self.update_title)
        self.update_title()
        self.values = {}
        self.reset_times = {}
        self.reset_tooltip = None
        # Every account is polled in the background; the window only renders
        # whatever the cache holds, so switching never triggers a blank wait.
        self.quota_generation = 0
        self.quota_cache = {}
        self.pending = 0
        self.overview = None
        self.overview_body = None
        self.build()
        self.refresh_list()
        self.fit_width()
        self.refresh_quota()
        self.root.after(AUTO_REFRESH_MS, self.auto_refresh_quota)
        self.position_bottom_right()
        self.root.after(300, self.position_bottom_right)
        if not self.accounts:
            self.status.set("尚未登录或配置官网账号")

    def build(self):
        style = ttk.Style()
        style.theme_use("clam")
        # Give the account selector an explicit high-contrast dark treatment.
        # Readonly comboboxes have their own themed state, so configure both
        # the normal style and state maps instead of relying on the OS theme.
        style.configure(
            "Account.TCombobox",
            fieldbackground="#202630",
            background="#202630",
            foreground="#f4f7fb",
            selectbackground="#36475e",
            selectforeground="#ffffff",
            arrowcolor="#e8edf5",
            bordercolor="#465365",
            lightcolor="#465365",
            darkcolor="#465365",
            padding=(6, 2),
        )
        style.map(
            "Account.TCombobox",
            fieldbackground=[("readonly", "#202630"), ("disabled", "#202630"), ("active", "#293342")],
            foreground=[("readonly", "#f4f7fb"), ("disabled", "#b8c3d1")],
            selectbackground=[("readonly", "#36475e")],
            selectforeground=[("readonly", "#ffffff")],
        )
        # Use a dark trough and a saturated fill so the remaining quota is
        # visible at a glance against the toolbar's dark cards.
        style.configure(
            "Quota.Horizontal.TProgressbar",
            troughcolor="#080b10",
            background="#35d07f",
            bordercolor="#080b10",
            lightcolor="#35d07f",
            darkcolor="#35d07f",
            thickness=7,
        )
        # The dropdown list is a Tk listbox inside ttk's popdown window.
        self.root.option_add("*TCombobox*Listbox.background", "#202630")
        self.root.option_add("*TCombobox*Listbox.foreground", "#f4f7fb")
        self.root.option_add("*TCombobox*Listbox.selectBackground", "#1769aa")
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        style.configure("TButton", background="#273140", foreground="#e8edf5", borderwidth=0, padding=(6, 2))
        style.map("TButton", background=[("active", "#37465b")])
        row = tk.Frame(self.root, bg="#101318")
        row.pack(fill="x", padx=8, pady=(3, 2))
        self.combo = ttk.Combobox(row, textvariable=self.selected, state="readonly", width=10, style="Account.TCombobox", font=("Segoe UI", 9))
        self.combo.pack(side="left", fill="x", expand=True)
        self.combo.bind("<<ComboboxSelected>>", self.switch_selected)
        ttk.Button(row, text="＋", width=3, command=self.add_account).pack(side="left", padx=(5, 0))
        ttk.Button(row, text="⋯", width=3, command=self.edit_account).pack(side="left", padx=(4, 0))
        ttk.Button(row, text="↻", width=2, command=self.refresh_quota).pack(side="left", padx=(4, 0))
        overview_button = ttk.Button(row, text="总", width=2, command=self.toggle_overview)
        overview_button.pack(side="left", padx=(4, 0))
        overview_button.bind("<Enter>", lambda event: self.show_text_tooltip(event, "全部账号额度总览：后台每分钟自动查询，点一行即可切换"))
        overview_button.bind("<Leave>", self.hide_reset_tooltip)
        console_button = ttk.Button(row, text="\u5728\u7ebf\u989d\u5ea6", command=self.open_console)
        console_button.pack(side="left", padx=(4, 0))
        console_button.bind("<Enter>", lambda event: self.show_text_tooltip(event, "\u989d\u5ea6\u6309\u6240\u9009\u8d26\u53f7\u7684 API Key \u8bfb\u53d6\uff1bConsole \u4f7f\u7528\u8be5\u8d26\u53f7\u72ec\u7acb\u4f1a\u8bdd\uff0c\u53f3\u952e\u53ef\u91cd\u65b0\u767b\u5f55"))
        console_button.bind("<Leave>", self.hide_reset_tooltip)
        console_button.bind("<Button-3>", self.show_console_menu)
        self.cards = tk.Frame(self.root, bg="#101318")
        self.cards.pack(fill="x", padx=8)
        compact_labels = {"five_hour": "5时余", "weekly": "周余", "monthly": "月余"}
        for label, key in FIELDS:
            card = tk.Frame(self.cards, bg="#191f28")
            card.pack(side="left", fill="both", expand=True, padx=(0, 4), pady=2)
            line = tk.Frame(card, bg="#191f28")
            line.pack(fill="x", padx=3, pady=(1, 0))
            tk.Label(line, text=compact_labels[key], anchor="w", fg="#c3cddd", bg="#191f28", font=("Segoe UI", 7)).pack(side="left")
            value = tk.Label(line, text="—", anchor="e", fg="#ffffff", bg="#191f28", font=("Segoe UI", 7, "bold"))
            value.pack(side="right")
            bar = ttk.Progressbar(card, maximum=100, length=48, style="Quota.Horizontal.TProgressbar")
            bar.pack(fill="x", padx=4, pady=(1, 3))
            bar.bind("<Enter>", lambda event, period=key: self.show_reset_tooltip(event, period))
            bar.bind("<Leave>", self.hide_reset_tooltip)
            self.values[key] = (value, bar)

    def update_title(self, *_):
        status = self.status.get().strip()
        self.root.title("OpenCode 账号" + (" · " + status[:24] if status and status != "就绪" else ""))

    def fit_width(self):
        """Size the window to the content instead of a fixed width.

        Packed buttons silently clip their last glyph when the row is a few
        pixels short, and the required width changes with DPI/text scaling.
        """
        self.root.update_idletasks()
        needed = self.combo.master.winfo_reqwidth() + 16
        width = max(306, needed + 8)
        self.root.geometry(f"{width}x62")

    def position_bottom_right(self):
        """Place the toolbar in the bottom-right corner above the taskbar."""
        self.root.update_idletasks()
        work_area = ctypes.wintypes.RECT()
        try:
            ok = ctypes.windll.user32.SystemParametersInfoW(
                0x0030, 0, ctypes.byref(work_area), 0  # SPI_GETWORKAREA
            )
        except Exception:
            ok = False
        if ok:
            left, top = work_area.left, work_area.top
            right, bottom = work_area.right, work_area.bottom
        else:
            left = top = 0
            right, bottom = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        # Tk reports client dimensions; include room for the Windows frame and
        # leave a small gap from the screen edge/taskbar.
        width = self.root.winfo_width() + 16
        height = self.root.winfo_height() + 39
        x = max(left + 8, right - width - 14)
        y = max(top + 8, bottom - height - 14)
        self.root.geometry(f"+{x}+{y}")
        # Re-assert with Win32 in physical pixels once the window is mapped;
        # Tk geometry can land off-screen after DPI/monitor changes.
        try:
            self.root.update_idletasks()
            hwnd = int(self.root.wm_frame(), 16)
            rect = ctypes.wintypes.RECT()
            ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w > 0 and h > 0:
                px = max(left + 8, right - w - 14)
                py = max(top + 8, bottom - h - 14)
                ctypes.windll.user32.SetWindowPos(hwnd, 0, px, py, 0, 0, 0x0001 | 0x0004 | 0x0010)
        except Exception:
            pass

    def refresh_list(self):
        names = [a["name"] for a in self.accounts]
        self.combo["values"] = names
        if names and self.selected.get() not in names:
            self.selected.set(names[0])
        if not names:
            # Keep a visible, non-selectable placeholder in the popdown too;
            # an empty values list renders as a blank white dropdown on some
            # Windows ttk builds.
            self.combo["values"] = ("暂无官网账号",)
            self.selected.set("暂无官网账号")

    def current(self):
        return next((a for a in self.accounts if a["name"] == self.selected.get()), None)

    def add_account(self):
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            cfg = {"provider": {}}
        providers = {key: value for key, value in cfg.get("provider", {}).items()
                     if isinstance(value, dict)}
        if not providers:
            messagebox.showinfo("添加官网账号", "当前没有已配置的官网 Provider。请先完成 OpenCode 官方 OpenAI 登录，再添加官方 Provider。")
            return
        provider_id = simpledialog.askstring("添加账号", "Provider ID（从 opencode.json 的 provider 配置读取）：", initialvalue=next(iter(providers)), parent=self.root)
        if not provider_id or provider_id not in providers:
            return
        provider = providers[provider_id]
        model_id = simpledialog.askstring("添加账号", "模型 ID：", initialvalue=next(iter(provider.get("models", {})), ""), parent=self.root)
        if not model_id:
            return
        name = simpledialog.askstring("添加账号", "工具栏显示名称：", initialvalue=provider.get("name", provider_id), parent=self.root)
        if not name:
            return
        key = simpledialog.askstring("添加账号", "API Key（留空则沿用当前配置）：", show="*", parent=self.root)
        quota_url = simpledialog.askstring("额度接口", "可选：额度查询 URL（服务商提供时填写）", parent=self.root) or ""
        if key:
            provider = json.loads(json.dumps(provider))
            provider.setdefault("options", {})["apiKey"] = key
        self.accounts.append({"name": name, "provider_id": provider_id, "model_id": model_id, "provider": provider, "quota_url": quota_url})
        write_accounts(self.accounts)
        self.refresh_list()
        self.selected.set(name)
        self.activate(self.current())

    def edit_account(self):
        account = self.current()
        if not account:
            return
        url = simpledialog.askstring("额度接口", "额度查询 URL（留空表示未配置）", initialvalue=account.get("quota_url", ""), parent=self.root)
        if url is not None:
            account["quota_url"] = url.strip()
            write_accounts(self.accounts)
            self.refresh_quota()

    def switch_selected(self, _event=None):
        account = self.current()
        if account:
            self.activate(account)

    def activate(self, account):
        try:
            config = json.loads(CONFIG_FILE.read_text(encoding="utf-8")) if CONFIG_FILE.exists() else {}
            if account.get("kind") == "opencode_go":
                switched = switch_native_go_account(account)
                if not switched:
                    auth = json.loads(AUTH_FILE.read_text(encoding="utf-8")) if AUTH_FILE.exists() else {}
                    auth["opencode-go"] = account["auth"]
                    AUTH_FILE.parent.mkdir(parents=True, exist_ok=True)
                    fd, auth_temp = tempfile.mkstemp(dir=AUTH_FILE.parent, suffix=".tmp")
                    with os.fdopen(fd, "w", encoding="utf-8") as file:
                        json.dump(auth, file, ensure_ascii=False, indent=2)
                    os.replace(auth_temp, AUTH_FILE)
                model_id = account.get("model_id", "gpt-5.6-luna")
                config["model"] = "opencode-go/" + model_id
                CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
                fd, temp = tempfile.mkstemp(dir=CONFIG_FILE.parent, suffix=".tmp")
                with os.fdopen(fd, "w", encoding="utf-8") as file:
                    json.dump(config, file, ensure_ascii=False, indent=2)
                os.replace(temp, CONFIG_FILE)
                self.status.set("\u5df2\u5207\u6362 | " + account["name"])
                self.apply_cached_selected()
                self.render_overview()
                self.sync_console(account)
                return
            config.setdefault("provider", {})[account["provider_id"]] = account["provider"]
            config["model"] = account["provider_id"] + "/" + account["model_id"]
            CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
            fd, temp = tempfile.mkstemp(dir=CONFIG_FILE.parent, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump(config, file, ensure_ascii=False, indent=2)
            os.replace(temp, CONFIG_FILE)
            self.status.set("\u5df2\u5207\u6362 | " + account["name"])
            self.apply_cached_selected()
            self.render_overview()
            self.sync_console(account)
        except Exception as exc:
            messagebox.showerror("\u5207\u6362\u5931\u8d25", str(exc))

    def refresh_quota(self):
        """Poll every account in background threads; nothing blocks the window."""
        accounts = list(self.accounts)
        self.quota_generation += 1
        generation = self.quota_generation
        self.hide_reset_tooltip()
        if not accounts:
            self.status.set("请先选择账号")
            return
        self.pending = len(accounts)
        self.status.set(f"后台刷新 {len(accounts)} 个账号…")
        for account in accounts:
            threading.Thread(target=self.fetch_account_quota, args=(account, generation), daemon=True).start()

    def auto_refresh_quota(self):
        self.refresh_quota()
        self.root.after(AUTO_REFRESH_MS, self.auto_refresh_quota)

    def console_port(self, account):
        """Stable debug port per account, persisted in the account record."""
        port = account.get("console_port")
        if isinstance(port, int) and CONSOLE_PORT_BASE <= port < CONSOLE_PORT_BASE + 100:
            return port
        taken = {
            item.get("console_port")
            for item in self.accounts
            if isinstance(item.get("console_port"), int)
        }
        port = next(
            (candidate for candidate in range(CONSOLE_PORT_BASE, CONSOLE_PORT_BASE + 100)
             if candidate not in taken),
            CONSOLE_PORT_BASE,
        )
        account["console_port"] = port
        write_accounts(self.accounts)
        return port

    def sync_console(self, account):
        """Make the browser follow the toolbar: show that account's console tab."""
        if not account or not self.sync_console_var.get():
            return
        name = account.get("name", "")
        port = self.console_port(account)
        targets = cdp_targets(port)
        if targets is not None:
            console = next(
                (item for item in targets
                 if item.get("type") == "page" and "opencode.ai" in (item.get("url") or "")),
                None,
            )
            if console and cdp_activate(port, console.get("id", "")):
                self.status.set("控制台已切到 | " + name)
                return
            if cdp_new_tab(port):
                self.status.set("已打开控制台 | " + name)
                return
        # No debug port yet (profile never opened, or Chrome restarted without
        # the flag): fall back to a normal launch, which focuses that profile.
        self.open_console(account=account)

    def save_sync_pref(self):
        self.settings["sync_console_on_switch"] = bool(self.sync_console_var.get())
        write_settings(self.settings)

    def open_console(self, account=None, relogin=False, default_browser=False):
        account = account or self.current()
        name = account.get("name", "") if account else ""
        if default_browser:
            self.launch_default_browser()
            self.status.set("已用默认浏览器打开 Console（沿用该浏览器现有登录）")
            return
        chrome = find_chrome()
        if not chrome:
            self.launch_default_browser()
            self.status.set("未找到 Chrome，已改用默认浏览器打开")
            return
        profile = console_profile_dir(account)
        fresh = not profile.exists()
        if relogin and profile.exists():
            # A running window would keep the cookies alive, so the clear only
            # counts once the profile directory is really gone.
            if not self.clear_console_session(profile):
                messagebox.showwarning(
                    "无法清除登录",
                    "请先关闭该账号打开的 Console 窗口，再试一次。",
                    parent=self.root,
                )
                return
            fresh = True
        try:
            profile.mkdir(parents=True, exist_ok=True)
            # --user-data-dir isolates cookies per account: the console then
            # shows whoever logged in inside that account's own profile.
            # The debug port is what lets a later account switch focus this
            # window's console tab instead of opening yet another one.
            subprocess.Popen(
                [
                    chrome,
                    "--user-data-dir=" + str(profile),
                    f"--remote-debugging-port={self.console_port(account)}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--new-window",
                    CONSOLE_URL,
                ],
                close_fds=True,
            )
        except Exception as exc:
            self.status.set("打开 Chrome 失败：" + str(exc)[:55])
            return
        if fresh:
            self.status.set("已按「" + name + "」独立会话打开，请登录该账号")
        else:
            self.status.set("额度: " + name + " | Console=该账号独立会话")

    @staticmethod
    def launch_default_browser():
        try:
            os.startfile(CONSOLE_URL)
        except OSError:
            import webbrowser
            webbrowser.open(CONSOLE_URL)

    @staticmethod
    def clear_console_session(profile):
        """Delete one account's browser profile so its console starts logged out."""
        try:
            target = Path(profile).resolve()
            if target.parent != BROWSER_DIR.resolve():
                return False
        except OSError:
            return False
        shutil.rmtree(target, ignore_errors=True)
        return not target.exists()

    def open_console_folder(self):
        target = console_profile_dir(self.current())
        try:
            target.mkdir(parents=True, exist_ok=True)
            os.startfile(str(target))
        except OSError as exc:
            self.status.set("打开会话文件夹失败：" + str(exc)[:55])

    def show_console_menu(self, event):
        account = self.current()
        name = account.get("name", "") if account else "未选择账号"
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="打开「" + name + "」的控制台", command=self.open_console)
        menu.add_command(label="重新登录「" + name + "」（清除会话）",
                         command=lambda: self.open_console(relogin=True))
        menu.add_separator()
        menu.add_checkbutton(
            label="切换账号时自动同步控制台",
            variable=self.sync_console_var,
            command=self.save_sync_pref,
        )
        menu.add_command(label="用默认浏览器打开（沿用其登录）",
                         command=lambda: self.open_console(default_browser=True))
        menu.add_separator()
        menu.add_command(label="打开会话配置文件夹", command=self.open_console_folder)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def fetch_account_quota(self, account, generation):
        """Worker thread: query one account and hand the result to the UI thread."""
        parsed, resets, error = self.query_quota(account)
        try:
            self.root.after(0, self.apply_quota_result, account, generation, parsed, resets, error)
        except (RuntimeError, tk.TclError):
            pass

    @staticmethod
    def query_quota(account):
        """Blocking read for one account: returns (parsed, resets, error)."""
        if account.get("kind") == "opencode_go":
            return Toolbar.query_go_usage(account)
        url = (account.get("quota_url") or "").strip()
        if not url:
            return {}, {}, "未配置额度接口"
        return Toolbar.query_custom_quota(account, url)

    @staticmethod
    def query_go_usage(account):
        key = (account.get("auth") or {}).get("key")
        if not key:
            return {}, {}, "缺少 OpenCode Go API Key"
        request = urllib.request.Request(
            GO_USAGE_URL,
            headers={
                "Accept": "application/json",
                "Authorization": "Bearer " + key,
                "User-Agent": "OpenCodeAccountToolbar/1.0",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=12) as response:
                data = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            return {}, {}, str(exc)[:80]
        usage = data.get("usage", {})
        parsed = {}
        resets = {}
        for period, official_period in (("five_hour", "rolling"), ("weekly", "weekly"), ("monthly", "monthly")):
            meter = usage.get(official_period, {})
            used = meter.get("percent") if isinstance(meter, dict) else None
            parsed[period] = 100 - float(used) if isinstance(used, (int, float)) else None
            resets[period] = meter.get("resetsAt") if isinstance(meter, dict) else None
        return parsed, resets, None

    def apply_quota_result(self, account, generation, parsed, resets, error):
        if generation != self.quota_generation:
            return
        name = account.get("name", "")
        self.quota_cache[name] = {
            "parsed": parsed,
            "resets": resets,
            "error": error,
            "at": datetime.now(),
        }
        if name == self.selected.get():
            self.reset_times = resets
            if error and not any(value is not None for value in parsed.values()):
                self.show_quota({})
            else:
                self.show_quota(parsed)
        self.pending = max(0, self.pending - 1)
        self.render_overview()
        if not self.pending:
            self.report_refresh_result()

    def report_refresh_result(self):
        failures = sum(1 for entry in self.quota_cache.values() if entry.get("error"))
        text = f"{len(self.accounts)} 个账号 · {datetime.now():%H:%M} 更新"
        if failures:
            text += f" · {failures} 个异常"
        self.status.set(text)

    def show_text_tooltip(self, event, text):
        self.hide_reset_tooltip()
        popup = tk.Toplevel(self.root)
        popup.wm_overrideredirect(True)
        popup.attributes("-topmost", True)
        tk.Label(
            popup, text=text, bg="#fff8e7", fg="#303030", relief="solid", bd=1,
            font=("Segoe UI", 8), padx=7, pady=4,
        ).pack()
        popup.update_idletasks()
        x = min(event.x_root + 10, self.root.winfo_screenwidth() - popup.winfo_width() - 4)
        y = max(2, min(event.y_root - 30, self.root.winfo_screenheight() - popup.winfo_height() - 4))
        popup.geometry(f"+{x}+{y}")
        self.reset_tooltip = popup

    def show_reset_tooltip(self, event, period, resets=None):
        self.hide_reset_tooltip()
        source = self.reset_times if resets is None else resets
        reset_at = source.get(period)
        text = self.reset_countdown(reset_at) if reset_at else "\u8be5\u5468\u671f\u6682\u65e0\u91cd\u7f6e\u65f6\u95f4"
        popup = tk.Toplevel(self.root)
        popup.wm_overrideredirect(True)
        popup.attributes("-topmost", True)
        tk.Label(
            popup, text=text, bg="#fff8e7", fg="#303030", relief="solid", bd=1,
            font=("Segoe UI", 8), padx=7, pady=4,
        ).pack()
        x = event.x_root + 10
        y = event.y_root - 30
        screen_w, screen_h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        popup.update_idletasks()
        x = min(x, screen_w - popup.winfo_width() - 4)
        y = max(2, min(y, screen_h - popup.winfo_height() - 4))
        popup.geometry(f"+{x}+{y}")
        self.reset_tooltip = popup

    def hide_reset_tooltip(self, _event=None):
        if self.reset_tooltip is not None:
            try:
                self.reset_tooltip.destroy()
            except tk.TclError:
                pass
            self.reset_tooltip = None

    @staticmethod
    def reset_countdown(reset_at):
        try:
            reset = datetime.fromisoformat(reset_at.replace("Z", "+00:00"))
            if reset.tzinfo is None:
                reset = reset.replace(tzinfo=timezone.utc)
            seconds = max(0, int((reset - datetime.now(timezone.utc)).total_seconds()))
        except (AttributeError, TypeError, ValueError):
            return "\u65e0\u6cd5\u89e3\u6790\u91cd\u7f6e\u65f6\u95f4"
        if seconds == 0:
            return "\u5373\u5c06\u91cd\u7f6e"
        days, seconds = divmod(seconds, 86400)
        hours, seconds = divmod(seconds, 3600)
        minutes = seconds // 60
        if days:
            return f"{days}\u5929{hours}\u5c0f\u65f6\u540e\u91cd\u7f6e"
        if hours:
            return f"{hours}\u5c0f\u65f6{minutes}\u5206\u949f\u540e\u91cd\u7f6e"
        return f"{minutes}\u5206\u949f\u540e\u91cd\u7f6e"

    @staticmethod
    def query_custom_quota(account, url):
        request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "OpenCodeAccountToolbar/1.0"})
        key = account.get("provider", {}).get("options", {}).get("apiKey")
        if key:
            request.add_header("Authorization", "Bearer " + key)
        try:
            with urllib.request.urlopen(request, timeout=12) as response:
                data = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            return {}, {}, str(exc)[:80]
        keys = {
            "five_hour": ({"five_hour_remaining", "remaining_5h", "5h_remaining", "fivehourremaining"}, {"five_hour_used", "used_5h", "5h_used"}),
            "weekly": ({"weekly_remaining", "remaining_week", "week_remaining", "weeklyremaining"}, {"weekly_used", "used_week", "week_used"}),
            "monthly": ({"monthly_remaining", "remaining_month", "month_remaining", "monthlyremaining"}, {"monthly_used", "used_month", "month_used"}),
        }
        parsed = {}
        for period, (remaining_names, used_names) in keys.items():
            remaining = find_value(data, remaining_names)
            used = find_value(data, used_names)
            if remaining is None and used is not None:
                remaining = max(0, 100 - used) if used <= 100 else None
            parsed[period] = remaining
        return parsed, {}, None

    def show_quota(self, parsed):
        for key, (value, bar) in self.values.items():
            amount = parsed.get(key)
            if amount is None:
                value.configure(text="—")
                bar["value"] = 0
            else:
                shown = max(0, min(100, amount))
                value.configure(text=f"{amount:g}%")
                bar["value"] = shown

    def apply_cached_selected(self):
        """Render the selected account straight from cache; no network, no wait."""
        account = self.current()
        if not account:
            return
        entry = self.quota_cache.get(account.get("name", ""))
        if entry is None:
            self.show_quota({})
            return
        self.reset_times = entry.get("resets") or {}
        self.show_quota(entry.get("parsed") or {})

    def toggle_overview(self):
        if self.overview is not None:
            self.close_overview()
            return
        self.build_overview()
        self.render_overview()

    def close_overview(self):
        if self.overview is not None:
            try:
                self.overview.destroy()
            except tk.TclError:
                pass
        self.overview = None
        self.overview_body = None

    def build_overview(self):
        panel = tk.Toplevel(self.root)
        panel.wm_overrideredirect(True)
        panel.attributes("-topmost", True)
        panel.configure(bg="#101318", highlightthickness=1, highlightbackground="#2c3746")
        header = tk.Frame(panel, bg="#101318")
        header.pack(fill="x", padx=8, pady=(5, 1))
        tk.Label(header, text="全部账号", width=13, anchor="w", fg="#7e8b9b", bg="#101318",
                 font=("Segoe UI", 7)).pack(side="left")
        for text in ("5 小时", "本周", "本月"):
            tk.Label(header, text=text, width=6, anchor="e", fg="#7e8b9b", bg="#101318",
                     font=("Segoe UI", 7)).pack(side="left")
        self.overview_body = tk.Frame(panel, bg="#101318")
        self.overview_body.pack(fill="x", padx=8, pady=(0, 5))
        self.overview = panel
        self.position_overview()

    def position_overview(self):
        panel = self.overview
        if panel is None:
            return
        panel.update_idletasks()
        width = panel.winfo_width()
        height = panel.winfo_height()
        x = max(8, self.root.winfo_x() + self.root.winfo_width() - width)
        y = max(8, self.root.winfo_y() - height - 6)
        panel.geometry(f"+{x}+{y}")

    def render_overview(self):
        if self.overview is None or self.overview_body is None:
            return
        for child in self.overview_body.winfo_children():
            child.destroy()
        for account in self.accounts:
            name = account.get("name", "")
            entry = self.quota_cache.get(name) or {}
            parsed = entry.get("parsed") or {}
            chosen = name == self.selected.get()
            background = "#1d2836" if chosen else "#151b23"
            row = tk.Frame(self.overview_body, bg=background, cursor="hand2")
            row.pack(fill="x", pady=1)
            label = tk.Label(
                row, text=name[:13], width=13, anchor="w", bg=background,
                fg="#ffffff" if chosen else "#c3cddd",
                font=("Segoe UI", 8, "bold" if chosen else "normal"),
            )
            label.pack(side="left", padx=(4, 0), pady=2)
            widgets = [row, label]
            for key in ("five_hour", "weekly", "monthly"):
                amount = parsed.get(key)
                value = tk.Label(
                    row, text="—" if amount is None else f"{amount:g}%", width=6, anchor="e",
                    bg=background, fg=self.quota_color(amount), font=("Segoe UI", 8),
                )
                value.pack(side="left")
                value.bind("<Enter>", lambda event, period=key, entry=entry: self.show_reset_tooltip(
                    event, period, (entry.get("resets") or {})) if entry else None)
                value.bind("<Leave>", self.hide_reset_tooltip)
                widgets.append(value)
            if entry.get("error"):
                label.configure(fg="#ff8a8a")
                label.bind("<Enter>", lambda event, text="额度读取失败：" + str(entry["error"]): self.show_text_tooltip(event, text))
                label.bind("<Leave>", self.hide_reset_tooltip)
            for widget in widgets:
                widget.bind("<Button-1>", lambda event, target=name: self.quick_switch(target))
        self.position_overview()

    @staticmethod
    def quota_color(amount):
        if amount is None:
            return "#7e8b9b"
        if amount <= 10:
            return "#ff7b7b"
        if amount <= 30:
            return "#f5c451"
        return "#6fe3a4"

    def quick_switch(self, name):
        if name not in [account["name"] for account in self.accounts]:
            return
        self.selected.set(name)
        account = self.current()
        if account:
            self.activate(account)


if __name__ == "__main__":
    log("start " + (sys.executable if getattr(sys, "frozen", False) else __file__))
    root = tk.Tk()
    install_diagnostics(root)
    Toolbar(root)
    root.mainloop()
    log("mainloop returned, exiting normally")
