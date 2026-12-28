# -*- coding: utf-8 -*-
"""
Launcher de Juegos - servidor local + interfaz web.
Solo usa la libreria estandar de Python (no hay que instalar nada extra).
"""
import os, sys, re, json, time, shutil, hashlib, threading, mimetypes, subprocess, webbrowser, socket
import urllib.request, urllib.error, unicodedata, html
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, urlencode, unquote

if getattr(sys, "frozen", False):          # ejecutando como .exe
    BASE = os.path.dirname(sys.executable)  # junto al .exe: config.json y Juegos/
    BUNDLE = getattr(sys, "_MEIPASS", BASE)  # recursos empaquetados dentro del .exe
else:                                       # ejecutando desde el codigo fuente
    BASE = os.path.dirname(os.path.abspath(__file__))
    BUNDLE = BASE
CONFIG_PATH = os.path.join(BASE, "config.json")
# Si existe una carpeta "web" junto al .exe se usa esa (permite modificar la
# interfaz sin recompilar); si no, se usa la que va dentro del .exe.
WEB = os.path.join(BASE, "web") if os.path.isdir(os.path.join(BASE, "web")) else os.path.join(BUNDLE, "web")

if sys.stdout is None:                      # el .exe sin consola no tiene stdout
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

LAUNCH_EXT = {".lnk", ".url", ".exe", ".bat", ".cmd", ".appref-ms"}
IMG_EXT = [".jpg", ".jpeg", ".png", ".webp", ".gif"]
VID_EXT = [".mp4", ".webm", ".m4v", ".ogv"]
COVER_NAMES = ["cover", "caratula", "portada", "poster", "folder"]
VIDEO_NAMES = ["video", "preview", "trailer"]
MAX_UPLOAD = 1024 * 1024 * 1024  # 1 GB

DEFAULTS = {
    "title": "Mis Juegos",
    "games_folder": "Juegos",
    "covers_folder": "Caratulas",
    "videos_folder": "Videos",
    "theme": {"background": "#0f1115", "accent": "#4f8cff", "text": "#f1f3f7"},
    "card_width": 220,
    "card_height": 330,
    "card_ratio": "2/3",
    "gap": 18,
    "radius": 12,
    "video_delay_ms": 300,
    "video_muted": True,
    "video_volume": 0.5,
    "sort": "name",          # name | last_played | favorites
    "close_on_launch": False,
    "auto_descriptions": True,   # buscarlas en Steam y Wikipedia
    "show_pick": True,       # seccion "Prueba este juego"
    "window_mode": "native",
    "fullscreen": False,
    "update_beta": False,    # recibir versiones beta al buscar actualizaciones
    "games": {},
}

lock = threading.Lock()
state = {"port": 0, "last_ping": 0.0, "seen_ping": False, "window": None}


# ---------------------------------------------------------------- config
def deep_merge(base, extra):
    out = dict(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return deep_merge(DEFAULTS, json.load(f))
    except Exception:
        return json.loads(json.dumps(DEFAULTS))


def save_config(cfg):
    with lock:
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        os.replace(tmp, CONFIG_PATH)


def folder_root(cfg, key, default):
    p = cfg.get(key) or default
    if not os.path.isabs(p):
        p = os.path.join(BASE, p)
    p = os.path.normpath(p)
    os.makedirs(p, exist_ok=True)
    return p


def games_root(cfg):
    return folder_root(cfg, "games_folder", "Juegos")


# tipo -> (extensiones, nombres genericos, clave de config, carpeta por defecto)
KINDS = {
    "cover": (IMG_EXT, COVER_NAMES, "covers_folder", "Caratulas"),
    "video": (VID_EXT, VIDEO_NAMES, "videos_folder", "Videos"),
}


def clean_label(v):
    return " ".join(str(v or "").split())[:30]


def clean_tags(values):
    """Quita vacios y repetidos (sin distinguir mayusculas)."""
    out = {}
    for v in values if isinstance(values, list) else []:
        t = clean_label(v)
        if t:
            out.setdefault(t.lower(), t)
    return list(out.values())


# ---------------------------------------------------------------- escaneo
def find_media(files_lc, stems, exts):
    for stem in stems:
        for ext in exts:
            name = files_lc.get((stem + ext).lower())
            if name:
                return name
    return None


def find_in_dir(d, stems, exts, cache=None):
    if cache is not None and d in cache:
        files_lc = cache[d]
    else:
        try:
            files_lc = {f.lower(): f for f in os.listdir(d)}
        except OSError:
            files_lc = {}
        if cache is not None:
            cache[d] = files_lc
    return find_media(files_lc, stems, exts)


def media_dir(cfg, launcher_path, kind):
    """Carpeta de caratulas/videos que corresponde a un acceso directo.
    Replica las subcarpetas de Juegos/ (Juegos/RPG/x.lnk -> Caratulas/RPG/x.jpg)."""
    base = folder_root(cfg, KINDS[kind][2], KINDS[kind][3])
    sub = os.path.relpath(os.path.dirname(launcher_path), games_root(cfg))
    return base if sub == "." else os.path.join(base, sub)


def media_file(cfg, launcher_path, kind, cache=None):
    """Ruta de la caratula/video de un juego, o None.
    1) carpeta separada (Caratulas/ o Videos/)  2) junto al acceso directo (compatibilidad)."""
    exts, generic = KINDS[kind][0], KINDS[kind][1]
    stem = os.path.splitext(os.path.basename(launcher_path))[0]
    d = os.path.dirname(launcher_path)
    sep = media_dir(cfg, launcher_path, kind)
    n = find_in_dir(sep, [stem], exts, cache)
    if n:
        return os.path.join(sep, n)
    n = find_in_dir(d, [stem], exts, cache)
    if n:
        return os.path.join(d, n)
    if d != games_root(cfg):  # carpeta propia del juego con caratula.jpg / video.mp4
        try:
            alone = sum(os.path.splitext(f)[1].lower() in LAUNCH_EXT for f in os.listdir(d)) == 1
        except OSError:
            alone = False
        if alone:
            n = find_in_dir(d, generic, exts, cache)
            if n:
                return os.path.join(d, n)
    return None


def migrate_media(cfg):
    """Mueve las caratulas y videos que estan junto a los accesos directos
    a las carpetas Caratulas/ y Videos/ (solo si alli todavia no existen)."""
    root = games_root(cfg)
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for f in files:
            if os.path.splitext(f)[1].lower() not in LAUNCH_EXT:
                continue
            lp = os.path.join(dirpath, f)
            stem = os.path.splitext(f)[0]
            for kind in KINDS:
                exts = KINDS[kind][0]
                src_name = find_in_dir(dirpath, [stem], exts)
                if not src_name:
                    continue
                dest = media_dir(cfg, lp, kind)
                if find_in_dir(dest, [stem], exts):
                    continue
                try:
                    os.makedirs(dest, exist_ok=True)
                    shutil.move(os.path.join(dirpath, src_name), os.path.join(dest, src_name))
                except OSError:
                    pass


def scan_games(cfg):
    root = games_root(cfg)
    meta = cfg.get("games", {})
    cache = {}
    result = []
    history = steam_history()
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        launchers = [f for f in files if os.path.splitext(f)[1].lower() in LAUNCH_EXT]
        for f in sorted(launchers):
            stem = os.path.splitext(f)[0]
            alone = len(launchers) == 1 and dirpath != root
            lp = os.path.join(dirpath, f)
            cover = media_file(cfg, lp, "cover", cache)
            video = media_file(cfg, lp, "video", cache)
            rel = os.path.relpath(lp, root).replace("\\", "/")
            m = meta.get(rel, {})

            def mt(path):
                try:
                    return int(os.path.getmtime(path)) if path else 0
                except OSError:
                    return 0
            appid = shortcut_appid(lp)
            if appid:
                steam_shortcuts[rel] = appid
            else:
                shortcut_paths[rel] = lp
            played = history.get(appid)
            result.append({
                "steam_last": played[0] if played else 0,
                "minutes": played[1] if played else None,     # None = no se sabe
                "id": rel,
                "name": m.get("name") or (os.path.basename(dirpath) if alone else stem),
                "cover": bool(cover), "cover_v": mt(cover),
                "video": bool(video), "video_v": mt(video),
                "favorite": bool(m.get("favorite")),
                "hidden": bool(m.get("hidden")),
                "category": m.get("category", ""),
                "tags": m.get("tags", []),
                "description": m.get("description") or m.get("auto_description", ""),   # manda la tuya
                "last_played": m.get("last_played", 0),
            })
    return root, result


def safe_path(cfg, rel):
    root = games_root(cfg)
    p = os.path.normpath(os.path.join(root, rel))
    if os.path.commonpath([root, p]) != root or not os.path.isfile(p):
        return None
    return p


# ---------------------------------------------------------------- acciones
def allow_foreground():
    """Permite que el juego que se va a abrir pase al frente (Windows)."""
    try:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)   # -1 = cualquier programa
    except Exception:
        pass


def minimize_soon(delay=2.0):
    """Minimiza la ventana del launcher un momento despues de abrir un juego."""
    window = state["window"]
    if window is None:          # modo navegador: no hay ventana propia que minimizar
        return

    def run():
        try:
            window.minimize()
        except Exception:
            pass
    threading.Timer(delay, run).start()


# ---------------------------------------------------------------- juego en ejecucion
steam_shortcuts = {}      # id del juego -> appid de Steam (se llena al leer la lista)
shortcut_paths = {}       # id del juego -> ruta del acceso directo (juegos fuera de Steam)
processes = {}            # id del juego -> numeros de proceso (PID) abiertos desde el launcher
targets = {}              # ruta del acceso directo -> (fecha, programa al que apunta)


def start_windows(path, folder):
    """Como os.startfile, pero devuelve el proceso abierto (None si Windows no lo entrega)."""
    import ctypes
    from ctypes import wintypes

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]
    info = Info(fMask=0x40, lpFile=path, lpDirectory=folder, nShow=1)   # 0x40: pedir el proceso
    info.cbSize = ctypes.sizeof(info)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
        raise ctypes.WinError()
    return info.hProcess


def process_id(handle):
    """Numero de proceso (PID) a partir de lo que devuelve start_windows."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.windll.kernel32
    k.GetProcessId.argtypes = [wintypes.HANDLE]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    pid = k.GetProcessId(handle)
    k.CloseHandle(handle)
    return pid


def process_list():
    """Programas abiertos: [(pid, pid_del_padre, ruta_del_exe)]."""
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                             ctypes.POINTER(wintypes.DWORD)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k.CreateToolhelp32Snapshot(2, 0)                 # 2 = lista de procesos
    out, e = [], Entry()
    e.dwSize = ctypes.sizeof(e)
    ok = k.Process32FirstW(snap, ctypes.byref(e))
    while ok:
        path = ""
        h = k.OpenProcess(0x1000, False, e.th32ProcessID)   # solo consultar
        if h:
            buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                path = buf.value
            k.CloseHandle(h)
        out.append((e.th32ProcessID, e.th32ParentProcessID, path))
        ok = k.Process32NextW(snap, ctypes.byref(e))
    k.CloseHandle(snap)
    return out


def lnk_targets(paths):
    """Pregunta a Windows a que programa apunta cada acceso directo .lnk."""
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; $w=New-Object -ComObject WScript.Shell; "
              "$env:LNKS.Split('|') | ForEach-Object { $_ + '|' + $w.CreateShortcut($_).TargetPath }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, timeout=30,
                         env=dict(os.environ, LNKS="|".join(paths)), creationflags=0x08000000)   # sin ventana
    lines = out.stdout.decode("utf-8", "replace").splitlines()
    return dict(line.split("|", 1) for line in lines if "|" in line)


def game_targets():
    """{id del juego: programa .exe al que apunta su acceso directo}."""
    stamps = {}
    for path in list(shortcut_paths.values()):
        try:
            stamps[path] = os.path.getmtime(path)
        except OSError:
            pass
    new = [p for p, t in stamps.items() if targets.get(p, (None, ""))[0] != t]
    found = {}
    lnks = [p for p in new if p.lower().endswith(".lnk")]
    if lnks:
        try:
            found = lnk_targets(lnks)
        except Exception:
            pass
    for p in new:
        target = found.get(p, "")
        if p.lower().endswith(".exe"):
            target = p
        elif p.lower().endswith(".url"):
            m = re.search(r"URL=file:///([^\r\n]+)", read_text(p))
            target = unquote(m.group(1)) if m else ""
        targets[p] = (stamps[p], target)
    out = {}
    for gid, p in list(shortcut_paths.items()):
        target = targets.get(p, (None, ""))[1]
        if target.lower().endswith(".exe"):
            out[gid] = os.path.normcase(os.path.normpath(target))
    return out


def steam_running(appid):
    """Steam anota en el registro si el juego esta abierto (aunque no lo abras desde aqui)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam\Apps\%s" % appid) as k:
            return winreg.QueryValueEx(k, "Running")[0] == 1
    except Exception:
        return False


def running_games():
    ids = [gid for gid, appid in list(steam_shortcuts.items()) if steam_running(appid)]
    running = process_list()
    alive = {pid for pid, _, _ in running}
    paths = {os.path.normcase(os.path.normpath(path)) for _, _, path in running if path}
    # 1) Abiertos desde el launcher: tambien cuentan los programas que ellos abran (.bat, lanzadores).
    for gid, known in list(processes.items()):
        for pid, parent, _ in running:
            if parent in known:
                known.add(pid)
        if known & alive:
            ids.append(gid)
        else:
            processes.pop(gid, None)
    # 2) El .exe del acceso directo esta abierto, aunque no lo hayas abierto desde aqui.
    #    Si varios juegos usan el mismo .exe (un emulador), no se puede saber cual es: se omiten.
    exes = game_targets()
    shared = list(exes.values())
    ids += [gid for gid, exe in exes.items() if exe in paths and shared.count(exe) == 1 and gid not in ids]
    return ids


def launch(path):
    d = os.path.dirname(path)
    if os.name == "nt":
        allow_foreground()
        return start_windows(path, d)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def open_folder(path):
    if os.name == "nt":
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def open_browser(url):
    webbrowser.open(url)


def quit_soon(delay=0.5):
    threading.Timer(delay, lambda: os._exit(0)).start()


def watchdog():
    while True:
        time.sleep(5)
        if state["seen_ping"] and time.time() - state["last_ping"] > 120:
            os._exit(0)


# ---------------------------------------------------------------- actualizaciones
APP_VERSION = "1.0.0"      # al publicar con una etiqueta (v1.1.0) GitHub pone aqui la version solo
GITHUB_REPO = "sloorawork/launcher-juegos"   # repositorio de GitHub con el formato "usuario/repositorio"
UPDATE_API = os.environ.get("LAUNCHER_UPDATE_API") or "https://api.github.com"   # el entorno solo se usa en pruebas
TESTING = bool(os.environ.get("LAUNCHER_UPDATE_API"))
update = {"state": "idle", "progress": 0, "error": "", "path": ""}   # idle | downloading | ready | error


def parse_version(tag):
    """'v1.2.3-beta.2' -> ((1, 2, 3), (0, 2)). Una version final vale mas que sus betas."""
    t = str(tag or "").strip().lstrip("vV")
    main, _, pre = t.partition("-")
    nums = []
    for part in main.split(".")[:3]:
        digits = "".join(ch for ch in part if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    while len(nums) < 3:
        nums.append(0)
    if pre:
        n = "".join(ch for ch in pre.split(".")[-1] if ch.isdigit())
        return (tuple(nums), (0, int(n) if n else 0))
    return (tuple(nums), (1, 0))


def update_repo(cfg):
    return (cfg.get("update_repo") or GITHUB_REPO or "").strip()


def can_self_update():
    return TESTING or (getattr(sys, "frozen", False) and os.name == "nt")


def http_open(url, timeout=15):
    req = urllib.request.Request(url, headers={
        "User-Agent": "LauncherJuegos/" + APP_VERSION,
        "Accept": "application/vnd.github+json",
    })
    return urllib.request.urlopen(req, timeout=timeout)


def pick_asset(release):
    exes = [a for a in release.get("assets", []) if str(a.get("name", "")).lower().endswith(".exe")]
    for a in exes:
        if a["name"].lower() == "launcherjuegos.exe":
            return a
    return exes[0] if exes else None


def latest_release(cfg, beta):
    """Devuelve (mejor, error). mejor = (clave_version, release, asset) o None."""
    repo = update_repo(cfg)
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        return None, "no_repo"
    try:
        with http_open("%s/repos/%s/releases?per_page=30" % (UPDATE_API, repo)) as r:
            releases = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return None, "http_%d" % e.code
    except Exception:
        return None, "offline"
    best = None
    for rel in releases:
        if rel.get("draft") or (rel.get("prerelease") and not beta):
            continue
        asset = pick_asset(rel)
        if not asset:
            continue
        key = parse_version(rel.get("tag_name"))
        if best is None or key > best[0]:
            best = (key, rel, asset)
    return best, None


def check_update(cfg, beta):
    best, error = latest_release(cfg, beta)
    if error:
        return {"error": error}
    info = {"current": APP_VERSION, "beta": bool(beta), "available": False, "can_install": can_self_update()}
    if best and best[0] > parse_version(APP_VERSION):
        key, rel, asset = best
        info.update(
            available=True,
            latest=str(rel.get("tag_name", "")).lstrip("vV"),
            prerelease=bool(rel.get("prerelease")),
            notes=(rel.get("body") or "")[:1500],
            size=asset.get("size", 0),
        )
    return info


def download_update(cfg, beta):
    """Descarga el .exe nuevo junto al programa y comprueba que llego completo y sin danos."""
    dest = os.path.join(BASE, "LauncherJuegos.update.exe")
    part = dest + ".part"
    try:
        update.update(state="downloading", progress=0, error="", path="")
        best, error = latest_release(cfg, beta)
        if error == "offline":
            raise ValueError("No se pudo conectar. Revisa tu conexion a internet.")
        if error or not best or best[0] <= parse_version(APP_VERSION):
            raise ValueError("No hay ninguna version nueva para descargar.")
        asset = best[2]
        url = asset.get("browser_download_url", "")
        if not TESTING and not url.startswith("https://github.com/%s/releases/download/" % update_repo(cfg)):
            raise ValueError("La direccion de descarga no es la oficial.")
        sha = hashlib.sha256()
        done = 0
        with http_open(url, timeout=30) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or asset.get("size") or 0)
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                f.write(chunk)
                sha.update(chunk)
                done += len(chunk)
                if total:
                    update["progress"] = min(99, int(done * 100 / total))
        if done < 1_000_000 or (asset.get("size") and done != asset["size"]):
            raise ValueError("La descarga quedo incompleta. Intentalo de nuevo.")
        with open(part, "rb") as f:
            if f.read(2) != b"MZ":
                raise ValueError("El archivo descargado no es un programa valido.")
        digest = str(asset.get("digest") or "")
        if digest.startswith("sha256:") and digest[7:].lower() != sha.hexdigest():
            raise ValueError("El archivo descargado esta danado (no coincide la firma).")
        os.replace(part, dest)
        update.update(state="ready", progress=100, path=dest)
    except Exception as e:
        try:
            os.remove(part)
        except OSError:
            pass
        update.update(state="error", error=str(e) or e.__class__.__name__)


def apply_update():
    """Cierra el programa, cambia el .exe por el nuevo y lo vuelve a abrir (un programa no puede
    reemplazarse a si mismo mientras corre, asi que lo hace un pequeno script aparte)."""
    new = update.get("path")
    if update.get("state") != "ready" or not new or not os.path.isfile(new):
        raise RuntimeError("No hay ninguna actualizacion descargada.")
    if os.name != "nt" or not getattr(sys, "frozen", False):
        raise RuntimeError("Solo se puede actualizar el programa compilado (.exe) en Windows.")
    exe = sys.executable
    bat = os.path.join(BASE, "actualizar.bat")
    script = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        "set n=0\r\n"
        ":retry\r\n"
        "set /a n+=1\r\n"
        'move /y "%s" "%s" >nul 2>&1\r\n'
        "if not errorlevel 1 goto ok\r\n"
        "if %%n%% GEQ 40 goto fail\r\n"
        "ping -n 2 127.0.0.1 >nul\r\n"
        "goto retry\r\n"
        ":ok\r\n"
        'start "" "%s"\r\n'
        '(goto) 2>nul & del "%%~f0"\r\n'
        ":fail\r\n"
        'start "" "%s"\r\n'
        '(goto) 2>nul & del "%%~f0"\r\n'
    ) % (new, exe, exe, exe)
    with open(bat, "w", encoding="utf-8", newline="") as f:
        f.write(script)
    env = dict(os.environ)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"   # el .exe nuevo no debe reutilizar la carpeta temporal del viejo
    env.pop("_MEIPASS2", None)
    subprocess.Popen(["cmd", "/c", bat], env=env, close_fds=True, cwd=BASE,
                     creationflags=0x08000000 | 0x00000200)   # sin ventana + proceso independiente
    quit_soon(0.8)


# ---------------------------------------------------------------- descripciones automaticas
RETRY_SECONDS = 7 * 86400          # si un juego no se encontro, se vuelve a probar en una semana
searching = threading.Lock()


def simple_name(text):
    """'DREDGE(TM)' y 'Dredge' -> 'dredge'. Quita acentos, signos y lo que va entre parentesis."""
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(text)).replace("\u2122", " ").replace("\u00ae", " ")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", t))


def shorten(text, limit=200):
    t = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(text))).split())
    if len(t) <= limit:
        return t
    cut = t[:limit - 1]
    end = cut.rfind(". ")
    return cut[:end + 1] if end > 60 else cut.rsplit(" ", 1)[0] + "\u2026"


def http_json(url, params):
    req = urllib.request.Request(url + "?" + urlencode(params), headers={"User-Agent": "LauncherJuegos/" + APP_VERSION})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def steam_description(name):
    found = http_json("https://store.steampowered.com/api/storesearch/", {"term": name, "l": "spanish", "cc": "cl"})
    for item in found.get("items", []):
        if simple_name(item.get("name")) == simple_name(name):   # solo el mismo nombre, para no equivocarse
            d = http_json("https://store.steampowered.com/api/appdetails", {"appids": item["id"], "l": "spanish"})
            return shorten(d.get(str(item["id"]), {}).get("data", {}).get("short_description", ""))
    return ""


def wiki_description(name):
    found = http_json("https://es.wikipedia.org/w/api.php", {
        "action": "query", "format": "json", "generator": "search", "gsrsearch": name + " videojuego",
        "gsrlimit": 5, "prop": "extracts", "exintro": 1, "explaintext": 1, "exlimit": "max"})
    pages = found.get("query", {}).get("pages", {}).values()
    for page in sorted(pages, key=lambda p: p.get("index", 99)):
        text = page.get("extract", "")
        if simple_name(page.get("title")) == simple_name(name) and "juego" in text.lower():
            return shorten(text)
    return ""


def pending_descriptions(cfg, games):
    if not cfg.get("auto_descriptions", True):
        return []
    out = []
    for g in games:
        m = cfg.get("games", {}).get(g["id"], {})
        if m.get("description") or g["hidden"]:
            continue
        same = m.get("searched_name") == g["name"]          # si cambias el nombre, se busca de nuevo
        if same and (m.get("auto_description") or time.time() - m.get("searched_at", 0) < RETRY_SECONDS):
            continue
        out.append((g["id"], g["name"]))
    return out


def fill_descriptions(pending):
    try:
        for gid, name in pending:
            text, failed = "", False
            for source in (steam_description, wiki_description):
                try:
                    text = source(name)
                except Exception:
                    failed = True
                if text:
                    break
            if failed and not text:
                continue                    # sin internet o sitio caido: se reintenta mas tarde
            cfg = load_config()
            m = cfg.setdefault("games", {}).setdefault(gid, {})
            m.update(auto_description=text, searched_name=name, searched_at=int(time.time()))
            save_config(cfg)
    finally:
        searching.release()


def start_descriptions(cfg, games):
    """Busca en segundo plano. Devuelve True mientras haya una busqueda en marcha."""
    pending = pending_descriptions(cfg, games)
    if pending and searching.acquire(blocking=False):
        threading.Thread(target=fill_descriptions, args=(pending,), daemon=True).start()
    return searching.locked()


# ---------------------------------------------------------------- importar desde Steam
steam_status = {"running": False, "done": 0, "total": 0, "added": 0, "updated": 0, "error": ""}
STEAM_TOOLS = re.compile(r"redistributable|^proton\b|steam linux runtime|^steamvr$", re.I)
STEAM_MODES = {1: "Multijugador", 2: "Un jugador", 9: "Cooperativo"}   # ids de Steam


def steam_root():
    paths = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            paths.append(winreg.QueryValueEx(k, "SteamPath")[0])
    except Exception:
        pass
    paths.append(r"C:\Program Files (x86)\Steam")
    for p in paths:
        if os.path.isdir(os.path.join(p, "steamapps")):
            return os.path.normpath(p)
    return None


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    except OSError:
        return ""


def vdf_values(text, key):
    return [v.replace("\\\\", "\\") for v in re.findall(r'"%s"\s+"((?:[^"\\]|\\.)*)"' % key, text)]


def steam_games(root):
    """Juegos instalados en todas las bibliotecas de Steam: {appid: nombre}."""
    libs = [root] + vdf_values(read_text(os.path.join(root, "steamapps", "libraryfolders.vdf")), "path")
    found = {}
    for lib in libs:
        d = os.path.join(lib, "steamapps")
        try:
            files = os.listdir(d)
        except OSError:
            continue
        for f in files:
            if f.startswith("appmanifest_") and f.endswith(".acf"):
                text = read_text(os.path.join(d, f))
                appid, name = vdf_values(text, "appid"), vdf_values(text, "name")
                if appid and name and not STEAM_TOOLS.search(name[0]):
                    found[appid[0]] = name[0]
    return found


def parse_vdf(text):
    """Formato de Steam -> diccionarios anidados (claves en minusculas)."""
    root, key = {}, None
    stack = [root]
    for quoted, brace in re.findall(r'"((?:[^"\\]|\\.)*)"|([{}])', text):
        if brace == "{":
            child = stack[-1].setdefault(key or "", {})
            stack.append(child if isinstance(child, dict) else {})
            key = None
        elif brace == "}":
            if len(stack) > 1:
                stack.pop()
        elif key is None:
            key = quoted.lower()
        else:
            stack[-1][key] = quoted
            key = None
    return root


history_cache = {"stamp": None, "apps": {}}


def steam_history():
    """{appid: (ultima_vez, minutos_jugados)} de la ultima cuenta de Steam usada en este PC."""
    try:
        root = steam_root()
        base = os.path.join(root, "userdata")
        files = [os.path.join(base, u, "config", "localconfig.vdf") for u in os.listdir(base)]
        path = max((f for f in files if os.path.isfile(f)), key=os.path.getmtime)
        stamp = (path, os.path.getmtime(path), os.path.getsize(path))
        if stamp != history_cache["stamp"]:
            node = parse_vdf(read_text(path))
            for k in ("userlocalconfigstore", "software", "valve", "steam", "apps"):
                node = node.get(k, {})
            apps = {}
            for appid, data in node.items():
                if isinstance(data, dict):
                    last, mins = str(data.get("lastplayed", "")), str(data.get("playtime", ""))
                    apps[appid] = (int(last) if last.isdigit() else 0, int(mins) if mins.isdigit() else 0)
            history_cache.update(stamp=stamp, apps=apps)
        return history_cache["apps"]
    except Exception:                    # sin Steam o sin datos: no cambia nada
        return {}


def shortcut_appid(path):
    if not path.lower().endswith(".url"):
        return None
    m = re.search(r"steam://(?:rungameid|run)/(\d+)", read_text(path))
    return m.group(1) if m else None


def steam_details(appid):
    d = http_json("https://store.steampowered.com/api/appdetails", {"appids": appid, "l": "spanish"})
    return d.get(str(appid), {}).get("data", {})


def steam_cover(root, appid, info):
    """Caratula vertical: primero la que Steam ya guardo en el PC, despues internet."""
    cache = os.path.join(root, "appcache", "librarycache")
    old = os.path.join(cache, "%s_library_600x900.jpg" % appid)
    local = [old] if os.path.isfile(old) else []
    for dirpath, _, files in os.walk(os.path.join(cache, str(appid))):
        local += [os.path.join(dirpath, f) for f in sorted(files) if f.startswith("library_600x900")]
    if local:
        with open(local[0], "rb") as f:
            return f.read()
    urls = ["https://cdn.cloudflare.steamstatic.com/steam/apps/%s/library_600x900.jpg" % appid,
            info.get("header_image")]            # ultimo recurso: la imagen horizontal
    for url in filter(None, urls):
        try:
            with http_open(url) as r:
                data = r.read()
            if data[:2] == b"\xff\xd8":
                return data
        except Exception:
            pass
    return None


def existing_games(cfg):
    """Juegos que ya estan en el launcher, por appid de Steam y por nombre."""
    root, games = scan_games(cfg)
    ids, names = {}, {}
    for g in games:
        names[simple_name(g["name"])] = g["id"]
        appid = shortcut_appid(os.path.join(root, g["id"]))
        if appid:
            ids[appid] = g["id"]
    return ids, names


def import_one(root, appid, name, ids, names):
    try:
        info = steam_details(appid)
    except Exception:
        info = {}                        # sin internet: se crea igual y se completa al importar otra vez
    if info.get("type") not in (None, "game"):
        return
    cfg = load_config()
    games = games_root(cfg)
    gid = ids.get(appid) or names.get(simple_name(name))
    new = not gid
    if new:
        clean = " ".join(re.sub(r'[\\/:*?"<>|\u2122\u00ae]', " ", name).split()).rstrip(". ") or appid
        gid = clean + ".url"
        if os.path.exists(os.path.join(games, gid)):
            gid = "%s (%s).url" % (clean, appid)
        with open(os.path.join(games, gid), "w", encoding="utf-8") as f:
            f.write("[InternetShortcut]\nURL=steam://rungameid/%s\n" % appid)
    path = os.path.join(games, gid)
    changed = False
    m = cfg.setdefault("games", {}).setdefault(gid, {})
    shown = " ".join(name.replace("\u2122", "").replace("\u00ae", "").split())
    if new and shown != os.path.splitext(gid)[0]:
        m["name"] = shown                # nombre con los signos que un archivo no permite
    cats = [g.get("description") for g in info.get("genres", [])]
    cats += [STEAM_MODES[c["id"]] for c in info.get("categories", []) if c.get("id") in STEAM_MODES]
    if cats and not m.get("category"):   # nunca reemplaza lo que ya escribiste
        m["category"] = ", ".join(clean_tags(cats))
        changed = True
    text = shorten(info.get("short_description", ""))
    if text and not m.get("description") and m.get("auto_description") != text:
        m.update(auto_description=text, searched_name=m.get("name") or os.path.splitext(gid)[0],
                 searched_at=int(time.time()))
        changed = True
    if not media_file(cfg, path, "cover"):
        data = steam_cover(root, appid, info)
        if data:
            d = media_dir(cfg, path, "cover")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, os.path.splitext(os.path.basename(gid))[0] + ".jpg"), "wb") as f:
                f.write(data)
            changed = True
    save_config(cfg)
    if new:
        steam_status["added"] += 1
    elif changed:
        steam_status["updated"] += 1


def import_steam():
    with searching:                      # no se mezcla con la busqueda de descripciones
        try:
            root = steam_root()
            found = steam_games(root) if root else {}
            if not found:
                raise ValueError("No se encontraron juegos instalados de Steam.")
            steam_status["total"] = len(found)
            ids, names = existing_games(load_config())
            for appid, name in sorted(found.items(), key=lambda x: x[1].lower()):
                import_one(root, appid, name, ids, names)
                steam_status["done"] += 1
        except Exception as e:
            steam_status["error"] = str(e)
        finally:
            steam_status["running"] = False


# ---------------------------------------------------------------- servidor
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "LauncherJuegos"

    def log_message(self, *a):
        pass

    # --- utilidades
    def host_ok(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            return False
        origin = self.headers.get("Origin")
        if origin:
            o = urlparse(origin).hostname
            if o not in ("127.0.0.1", "localhost"):
                return False
        return True

    def json(self, obj, status=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def err(self, status, msg):
        self.json({"error": msg}, status)

    def read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 5_000_000:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception:
            return {}

    def send_file(self, path, ctype=None, cache=False):
        size = os.path.getsize(path)
        ctype = ctype or mimetypes.guess_type(path)[0] or "application/octet-stream"
        start, end, status = 0, size - 1, 200
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes=") and size > 0:
            s, _, e = rng[6:].partition("-")
            try:
                if s == "":
                    start = max(0, size - int(e))
                else:
                    start = int(s)
                    if e:
                        end = min(int(e), size - 1)
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */%d" % size)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
            except ValueError:
                start, end, status = 0, size - 1, 200
        length = end - start + 1 if size else 0
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "max-age=3600" if cache else "no-cache")
        if status == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.end_headers()
        if self.command == "HEAD" or not size:
            return
        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = length
                while left > 0:
                    chunk = f.read(min(65536, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    # --- GET
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.host_ok():
            return self.err(403, "forbidden")
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        cfg = load_config()
        if u.path == "/api/ping":
            state["last_ping"] = time.time()
            state["seen_ping"] = True
            return self.json({"ok": True})
        if u.path == "/api/config":
            return self.json(cfg)
        if u.path == "/api/version":
            return self.json({"version": APP_VERSION, "repo": bool(update_repo(cfg))})
        if u.path == "/api/update/check":
            beta = q.get("beta") == "1" if "beta" in q else bool(cfg.get("update_beta"))
            return self.json(check_update(cfg, beta))
        if u.path == "/api/running":
            return self.json({"ids": running_games()})
        if u.path == "/api/steam/status":
            return self.json(steam_status)
        if u.path == "/api/update/status":
            return self.json({k: update[k] for k in ("state", "progress", "error")})
        if u.path == "/api/games":
            root, games = scan_games(cfg)
            return self.json({"folder": root, "games": games, "searching": start_descriptions(cfg, games)})
        if u.path == "/media":
            p = safe_path(cfg, q.get("id", ""))
            kind = q.get("kind")
            if not p or kind not in ("cover", "video"):
                return self.err(404, "not found")
            mp = media_file(cfg, p, kind)
            if not mp:
                return self.err(404, "not found")
            return self.send_file(mp, cache=True)
        # estaticos
        rel = "index.html" if u.path == "/" else u.path.lstrip("/")
        p = os.path.normpath(os.path.join(WEB, rel))
        if os.path.commonpath([WEB, p]) != WEB or not os.path.isfile(p):
            return self.err(404, "not found")
        return self.send_file(p)

    # --- POST
    def do_POST(self):
        if not self.host_ok():
            return self.err(403, "forbidden")
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        cfg = load_config()

        if u.path == "/api/config":
            data = self.read_json()
            data.pop("games", None)  # los datos por juego se guardan aparte
            new = deep_merge(cfg, data)
            save_config(new)
            return self.json({"ok": True})

        if u.path == "/api/game_meta":
            d = self.read_json()
            gid = d.get("id", "")
            if not safe_path(cfg, gid):
                return self.err(404, "not found")
            m = cfg.setdefault("games", {}).setdefault(gid, {})
            for k in ("name", "favorite", "hidden"):
                if k in d:
                    m[k] = d[k]
            if "category" in d:
                m["category"] = ", ".join(clean_tags(str(d["category"] or "").split(",")))
            if "tags" in d:
                m["tags"] = clean_tags(d["tags"])
            if "description" in d:
                m["description"] = " ".join(str(d["description"] or "").split())[:200]
            for k in ("category", "tags", "description"):
                if not m.get(k):
                    m.pop(k, None)
            if not m.get("name"):
                m.pop("name", None)
            save_config(cfg)
            return self.json({"ok": True})

        if u.path == "/api/steam/import":
            self.read_json()
            with lock:
                start = not steam_status["running"]
                if start:
                    steam_status.update(running=True, done=0, total=0, added=0, updated=0, error="")
            if start:
                threading.Thread(target=import_steam, daemon=True).start()
            return self.json({"ok": True})

        if u.path == "/api/launch":
            body = self.read_json()
            gid = body.get("id", "")
            p = safe_path(cfg, gid)
            if not p:
                return self.err(404, "not found")
            try:
                handle = launch(p)
            except Exception as e:
                return self.err(500, str(e))
            if handle and gid not in steam_shortcuts:
                processes[gid] = {process_id(handle)}
            cfg.setdefault("games", {}).setdefault(gid, {})["last_played"] = int(time.time())
            save_config(cfg)
            if cfg.get("close_on_launch"):
                quit_soon(1.5)
            elif body.get("gamepad"):
                minimize_soon()
            return self.json({"ok": True})

        if u.path == "/api/open_folder":
            try:
                open_folder(games_root(cfg))
            except Exception as e:
                return self.err(500, str(e))
            return self.json({"ok": True})

        if u.path == "/api/upload":
            gid, kind, ext = q.get("id", ""), q.get("kind"), (q.get("ext") or "").lower()
            p = safe_path(cfg, gid)
            if not p or kind not in KINDS or ext not in KINDS[kind][0]:
                self.close_connection = True      # el cuerpo no se leyo: no reutilizar la conexion
                return self.err(400, "datos invalidos")
            exts = KINDS[kind][0]
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_UPLOAD:
                self.close_connection = True
                return self.err(413, "archivo demasiado grande")
            d = media_dir(cfg, p, kind)          # Caratulas/ o Videos/
            os.makedirs(d, exist_ok=True)
            stem = os.path.splitext(os.path.basename(p))[0]
            target = os.path.join(d, stem + ext)
            part = target + ".part"
            left = n
            with open(part, "wb") as f:
                while left > 0:
                    chunk = self.rfile.read(min(65536, left))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            if left > 0:                          # subida incompleta: no tocar lo anterior
                try:
                    os.remove(part)
                except OSError:
                    pass
                return self.err(400, "subida incompleta")
            for e in exts:                        # quita versiones anteriores
                old = os.path.join(d, stem + e)
                if os.path.isfile(old):
                    try:
                        os.remove(old)
                    except OSError:
                        pass
            os.replace(part, target)
            return self.json({"ok": True})

        if u.path == "/api/update/install":
            body = self.read_json()              # siempre se lee el cuerpo (mantiene bien la conexion)
            if not can_self_update():
                return self.err(400, "Las actualizaciones solo funcionan con el programa compilado (.exe) en Windows.")
            if update["state"] == "downloading":
                return self.json({"ok": True})
            beta = bool(body.get("beta", cfg.get("update_beta")))
            update.update(state="downloading", progress=0, error="")
            threading.Thread(target=download_update, args=(cfg, beta), daemon=True).start()
            return self.json({"ok": True})

        if u.path == "/api/update/apply":
            self.read_json()
            try:
                apply_update()
            except Exception as e:
                return self.err(400, str(e))
            return self.json({"ok": True})

        if u.path == "/api/quit":
            self.json({"ok": True})
            quit_soon(0.3)
            return

        return self.err(404, "not found")


def free_port(start=8765):
    for port in range(start, start + 50):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("No hay puertos libres")


def main():
    cfg = load_config()
    if not os.path.isfile(CONFIG_PATH):
        save_config(DEFAULTS)
    games_root(cfg)
    for kind in KINDS:                       # crea Caratulas/ y Videos/ si faltan
        folder_root(cfg, KINDS[kind][2], KINDS[kind][3])
    try:
        migrate_media(cfg)                   # ordena lo que estaba mezclado en Juegos/
    except Exception:
        pass
    for leftover in ("LauncherJuegos.update.exe", "LauncherJuegos.update.exe.part"):   # restos de una actualizacion fallida
        try:
            os.remove(os.path.join(BASE, leftover))
        except OSError:
            pass
    port = free_port()
    state["port"] = port
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    url = "http://127.0.0.1:%d/" % port
    print("Launcher de Juegos funcionando en", url)

    native = cfg.get("window_mode") != "browser"
    webview = None
    if native:
        try:
            import webview  # pywebview: ventana propia (usa WebView2 en Windows)
        except Exception:
            webview = None

    if webview is not None:
        # Ventana propia: el servidor va en un hilo y la ventana en el principal.
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        state["window"] = webview.create_window(
            cfg.get("title") or "Mis Juegos", url,
            width=1280, height=800, min_size=(820, 520),
            fullscreen=bool(cfg.get("fullscreen")),
            background_color=cfg["theme"]["background"],
        )
        webview.start()      # vuelve cuando se cierra la ventana
        os._exit(0)
    else:
        # Sin pywebview: se abre en el navegador y se cierra al dejar de responder.
        print("Cierra la ventana del launcher para terminar.")
        threading.Thread(target=watchdog, daemon=True).start()
        threading.Timer(0.6, lambda: open_browser(url)).start()
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()