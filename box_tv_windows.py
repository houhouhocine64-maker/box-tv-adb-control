#!/usr/bin/env python3
"""Box_TV ADB Control Tool - Windows Edition."""

import msvcrt
import sys

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.request

try:
    from google import genai  # type: ignore
except ImportError:
    genai = None

DEFAULT_IP = os.environ.get("BOX_TV_IP", os.environ.get("MECOOL_IP", "192.168.1.100:5555"))
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
WORK_DIR = Path.home() / ".box_tv_tool"
STATE_FILE = WORK_DIR / "launchers_state.json"

PROTECTED_PACKAGES = {
    "android",
    "com.android.systemui",
    "com.android.shell",
    "com.google.android.tv",
    "com.google.android.apps.tv.launcherx",
    "com.google.android.apps.tv.launcher",
    "com.google.android.leanbacklauncher",
    "com.google.android.tungsten.setupwraith",
}

LAUNCHERS = {
    "projectivy": {
        "name": "Projectivy Launcher",
        "pkg": "com.spocky.projengmenu",
        "github": "spocky/miproja1",
        "play": "com.spocky.projengmenu",
    },
    "couchy": {
        "name": "Couchy Launcher",
        "pkg": "com.conreo.couchytv",
        "fdroid": "com.conreo.couchytv",
    },
    "at4k": {
        "name": "AT4K Launcher",
        "pkg": "com.overdevs.at4k",
        "github": "avadhesh18/at4k",
        "play": "com.overdevs.at4k",
    },
    "plume": {
        "name": "Plume Launcher",
        "pkg": "dev.plume",
        "github": "aradhyas8/Plume_Launcher",
    },
    "secreto": {
        "name": "Secreto TV Launcher",
        "pkg": "com.secreto.tvlauncher",
        "github": "mohamedlalah/SecretoTVLauncher",
    },
    "nexfy": {
        "name": "Nexfy Launcher",
        "pkg": "com.nexfy.launcher",
        "play": "com.nexfy.launcher",
    },
}

LAUNCHER_ALIASES = {
    "projectivity": "projectivy",
    "couchytv": "couchy",
    "secretotv": "secreto",
    "nextfy": "nexfy",
}

ABI_KEYS = {
    "arm64-v8a": ("arm64", "v8a", "aarch64"),
    "armeabi-v7a": ("armeabi", "v7a", "armv7", "arm32"),
    "x86_64": ("x86_64", "x64"),
    "x86": ("x86",),
}
ANY_ABI = ("arm64", "armeabi", "v7a", "v8a", "armv7", "aarch64", "x86")


class BoxTVController:
    def __init__(self, target: str, adb_bin: str, output_dir: Path):
        self.target = target if ":" in target else f"{target}:5555"
        self.adb_bin = adb_bin
        self.output_dir = output_dir

    def run_adb(self, *args: str, timeout: int = 60, use_target: bool = True):
        cmd = [self.adb_bin]
        if use_target and self.target:
            cmd.extend(["-s", self.target])
        cmd.extend(args)
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            output = (proc.stdout + proc.stderr).strip()
            return proc.returncode, output
        except subprocess.TimeoutExpired:
            return 1, "Command timed out."
        except Exception as exc:
            return 1, f"ADB execution error: {exc}"

    def connect(self) -> bool:
        print(f"[*] Connecting to Box_TV at {self.target} ...")
        self.run_adb("connect", self.target, timeout=15, use_target=False)
        rc, state = self.run_adb("get-state", timeout=10)
        if rc == 0 and "device" in state:
            print(f"[OK] Connected to {self.target}")
            return True
        print(f"[!] Could not connect to {self.target}. Verify power and ADB network debugging.")
        return False

    def disconnect(self) -> None:
        self.run_adb("disconnect", self.target, timeout=10, use_target=False)
        print("[*] Disconnected from ADB.")

    def speed_animations(self, scale: str = "0.5") -> None:
        print(f"[*] Setting system animation scale to ({scale}x)...")
        for setting in ("window_animation_scale", "transition_animation_scale", "animator_duration_scale"):
            self.run_adb("shell", "settings", "put", "global", setting, scale)
        print("[OK] Animation speed updated.")

    def apply_general_tweaks(self) -> None:
        print("[*] Applying general performance tweaks...")
        self.run_adb("shell", "settings", "put", "global", "activity_manager_constants", "max_cached_processes=8")
        self.run_adb("shell", "settings", "put", "secure", "send_action_app_error", "0")
        self.run_adb("shell", "settings", "put", "global", "wifi_sleep_policy", "2")
        print("[OK] General tweaks applied.")

    def toggle_fixed_performance(self, enabled: bool = True) -> None:
        val = "true" if enabled else "false"
        print(f"[*] Setting CPU fixed performance mode: {val} ...")
        _, out = self.run_adb("shell", "cmd", "power", "set-fixed-performance-mode-enabled", val)
        if out:
            print(out)
        print("[OK] Fixed performance mode updated.")

    def clear_cache(self) -> None:
        if not self.connect():
            return
        print("[*] 1/2 Trimming system cache (pm trim-caches)...")
        rc, out = self.run_adb("shell", "pm", "trim-caches", "10737418240", timeout=25)
        if "offline" in out.lower():
            print("  [!] Device went offline, reconnecting...")
            self.connect()
            rc, out = self.run_adb("shell", "pm", "trim-caches", "10737418240", timeout=25)
        print("  [OK] Cache cleared." if rc == 0 else f"  [!] Failed: {out or 'unknown error'}")

        print("[*] 2/2 Checking storage space...")
        _, storage = self.run_adb(
            "shell",
            "df -h /storage/emulated/0 | awk \'NR==2 {print \"Total: \" $2 \" | Used: \" $3 \" | Free: \" $4 \" | Usage: \" $5}\'",
            timeout=15,
        )
        print(f"  [i] Storage: {storage}" if storage else "  [!] Could not read storage space.")

    def compile_apps(self) -> None:
        print("[*] Compiling app profiles (speed-profile)... Please wait.")
        _, out = self.run_adb("shell", "cmd", "package", "compile", "-m", "speed-profile", "-a", timeout=300)
        if out:
            print(out)
        print("[OK] App compilation completed.")

    def list_third_party_packages(self):
        _, out = self.run_adb("shell", "pm", "list", "packages", "-3")
        pkgs = []
        for line in out.splitlines():
            line = line.strip()
            if line.startswith("package:"):
                pkg = line.replace("package:", "", 1).strip()
                if pkg:
                    pkgs.append(pkg)
        return sorted(set(pkgs))

    def close_background_apps(self) -> None:
        print("[*] Closing background apps...")
        pkgs = self.list_third_party_packages()
        closed = 0
        for pkg in pkgs:
            if pkg not in PROTECTED_PACKAGES:
                rc, _ = self.run_adb("shell", "am", "force-stop", pkg)
                if rc == 0:
                    closed += 1
        self.run_adb("shell", "am", "kill-all")
        print(f"[OK] Closed {closed} app(s) and cleaned background processes.")

    def clear_app_data_interactive(self) -> None:
        pkgs = self.list_third_party_packages()
        if not pkgs:
            print("[!] No third-party packages found.")
            return
        print("\nInstalled third-party apps:")
        for idx, pkg in enumerate(pkgs, 1):
            print(f"  {idx}) {pkg}")
        ans = input("Enter app number or package name to clear data (0 to cancel): ").strip()
        if not ans or ans == "0":
            return
        if ans.isdigit():
            pos = int(ans)
            if 1 <= pos <= len(pkgs):
                pkg_name = pkgs[pos - 1]
            else:
                print("[!] Invalid selection.")
                return
        else:
            pkg_name = ans
        confirm = input(f"Confirm clearing data and cache for ({pkg_name})? [y/N]: ").strip().lower()
        if confirm == "y":
            rc, out = self.run_adb("shell", "pm", "clear", pkg_name)
            print(out if out else ("[OK] App data cleared." if rc == 0 else "[!] Failed to clear app data."))

    def launch_or_stop_app(self) -> None:
        action = input("Do you want to [O]pen or [F]orce-stop an app? (O/F): ").strip().upper()
        pkg = input("Enter package name (e.g., org.videolan.vlc): ").strip()
        if not pkg:
            return
        if action == "F":
            rc, out = self.run_adb("shell", "am", "force-stop", pkg)
            print(out if out else ("[OK] App stopped." if rc == 0 else "[!] Failed to stop app."))
        else:
            rc, out = self.run_adb("shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1")
            print(out if out else ("[OK] App launched." if rc == 0 else "[!] Failed to launch app."))

    def install_apk(self, apk_path_str: str = "") -> None:
        if not apk_path_str:
            apk_path_str = input("Enter APK file path or drag & drop here: ").strip().strip("\'\"")
        apk_path = Path(apk_path_str).expanduser()
        if not apk_path.is_file():
            print(f"[!] File not found: {apk_path}")
            return
        print(f"[*] Installing {apk_path.name} ...")
        rc, out = self.run_adb("install", "-r", str(apk_path), timeout=240)
        print(out)
        if rc == 0 and "Success" in out:
            print("[OK] APK installed successfully.")

    def push_file(self, open_after: bool = False) -> None:
        src_str = input("Enter file, image, or folder path: ").strip().strip("\'\"")
        src = Path(src_str).expanduser()
        if not src.exists():
            print(f"[!] Path not found: {src}")
            return
        remote_dir = "/sdcard/Download"
        self.run_adb("shell", "mkdir", "-p", remote_dir)
        rc, out = self.run_adb("push", str(src), f"{remote_dir}/", timeout=240)
        print(out)
        if rc == 0:
            remote_file = f"{remote_dir}/{src.name}"
            print(f"[OK] Transferred to {remote_file}")
            if open_after and src.is_file():
                self.run_adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", f"file://{remote_file}")

    def open_video_url(self, url: str = "") -> None:
        if not url:
            url = input("Enter video URL (YouTube or direct stream): ").strip()
        if not url:
            return
        rc, out = self.run_adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", url)
        print(out if out else ("[OK] Video URL sent to Box_TV." if rc == 0 else "[!] Could not open URL."))

    def send_text(self) -> None:
        text = input("Enter text or search query to send: ").strip()
        if not text:
            return
        encoded = text.replace(" ", "%s").replace("\'", "\\\'")
        self.run_adb("shell", "input", "text", encoded)
        self.run_adb("shell", "input", "keyevent", "66")
        print("[OK] Text sent and submitted.")

    def take_screenshot(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        filename = f"box_tv_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        local_file = self.output_dir / filename
        remote_tmp = "/sdcard/box_tv_shot_tmp.png"
        print("[*] Taking screenshot and pulling to local directory...")
        rc1, _ = self.run_adb("shell", "screencap", "-p", remote_tmp)
        if rc1 != 0:
            print("[!] Failed to capture screenshot.")
            return
        rc2, _ = self.run_adb("pull", remote_tmp, str(local_file))
        self.run_adb("shell", "rm", "-f", remote_tmp)
        if rc2 == 0 and local_file.exists():
            print(f"[OK] Screenshot saved to: {local_file}")
        else:
            print("[!] Failed to pull screenshot.")

    def reboot_device(self) -> None:
        confirm = input("Confirm rebooting Box_TV? [y/N]: ").strip().lower()
        if confirm == "y":
            self.run_adb("reboot")
            print("[OK] Reboot command sent.")

    def _load_launcher_state(self):
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_launcher_state(self, state) -> None:
        WORK_DIR.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")

    def _device_abis(self):
        _, out = self.run_adb("shell", "getprop", "ro.product.cpu.abilist")
        return [a.strip() for a in out.split(",") if a.strip()] or ["armeabi-v7a"]

    def _current_home(self) -> str:
        _, out = self.run_adb(
            "shell", "cmd", "package", "resolve-activity", "--brief",
            "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME",
        )
        for line in reversed(out.splitlines()):
            if "/" in line and " " not in line.strip():
                return line.strip().split("/")[0]
        return "unknown"

    def _http_json(self, url: str):
        headers = {"User-Agent": "box-tv-unified-tool", "Accept": "application/json"}
        gh_tok = os.environ.get("GITHUB_TOKEN", "").strip()
        if gh_tok and "api.github.com" in url:
            headers["Authorization"] = f"Bearer {gh_tok}"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)

    def _download_file(self, url: str, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "box-tv-unified-tool"})
        with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as out:
            shutil.copyfileobj(resp, out)
        return dest

    def _pick_asset(self, assets, abis):
        apks = [a for a in assets if a.get("name", "").lower().endswith(".apk")]
        if not apks:
            return None

        def score(asset):
            name = asset["name"].lower()
            for idx, abi in enumerate(abis):
                if any(k in name for k in ABI_KEYS.get(abi, (abi,))):
                    return idx
            if "universal" in name:
                return len(abis)
            if any(k in name for k in ANY_ABI):
                return 99
            return len(abis) + 1

        best = min(apks, key=score)
        return best if score(best) < 99 else None

    def _fetch_launcher_apk(self, info: dict, abis, dl_dir: Path):
        if info.get("fdroid"):
            pkg = info["fdroid"]
            data = self._http_json(f"https://f-droid.org/api/v1/packages/{pkg}")
            vc = data.get("suggestedVersionCode") or max(p["versionCode"] for p in data["packages"])
            url = f"https://f-droid.org/repo/{pkg}_{vc}.apk"
            return self._download_file(url, dl_dir / f"{pkg}_{vc}.apk")
        if info.get("github"):
            repo = info["github"]
            try:
                rel = self._http_json(f"https://api.github.com/repos/{repo}/releases/latest")
            except Exception:
                rels = self._http_json(f"https://api.github.com/repos/{repo}/releases?per_page=5")
                rel = next((r for r in rels if not r.get("draft")), None)
            if not rel:
                raise RuntimeError("No release found on GitHub.")
            asset = self._pick_asset(rel.get("assets", []), abis)
            if not asset:
                raise RuntimeError("No compatible APK found for device CPU.")
            return self._download_file(asset["browser_download_url"], dl_dir / asset["name"])
        return None

    def install_launcher(self, key: str, set_default: bool = False) -> None:
        key = LAUNCHER_ALIASES.get(key.lower(), key.lower())
        if key not in LAUNCHERS:
            print(f"[!] Unknown launcher: {key}")
            return
        info = LAUNCHERS[key]
        print(f"\n[*] Setting up {info['name']} ...")
        installed = set(self.list_third_party_packages())
        pkg = info.get("pkg")
        abis = self._device_abis()
        dl_dir = WORK_DIR / "apks"

        if not pkg or pkg not in installed:
            try:
                apk_path = self._fetch_launcher_apk(info, abis, dl_dir)
            except Exception as exc:
                print(f"[!] Automatic download failed: {exc}")
                apk_path = None

            if apk_path and apk_path.is_file():
                rc, out = self.run_adb("install", "-r", str(apk_path), timeout=240)
                print(out)
            elif info.get("play"):
                print(f"[*] Opening {info['name']} page on Google Play...")
                self.run_adb("shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", f"market://details?id={info['play']}")
                input("Press Install on the TV, then press Enter here...")

        after_pkgs = set(self.list_third_party_packages())
        detected_pkg = pkg if (pkg and pkg in after_pkgs) else None
        if detected_pkg:
            state = self._load_launcher_state()
            state[key] = detected_pkg
            self._save_launcher_state(state)

        target_pkg = detected_pkg or pkg or self._load_launcher_state().get(key)
        if target_pkg:
            self.launch_package(target_pkg)
            if set_default:
                self.run_adb("shell", "appops", "set", target_pkg, "SYSTEM_ALERT_WINDOW", "allow")
                self.run_adb("shell", "pm", "disable-user", "--user", "0", "com.google.android.apps.tv.launcherx")
                self.run_adb("shell", "cmd", "package", "set-home-activity", target_pkg)
                print(f"[OK] Attempted to set {info['name']} as default launcher.")

    def launch_package(self, pkg: str) -> None:
        for cat in ("android.intent.category.LEANBACK_LAUNCHER", "android.intent.category.LAUNCHER"):
            rc, out = self.run_adb("shell", "monkey", "-p", pkg, "-c", cat, "1")
            if rc == 0 and "No activities found" not in out:
                print(f"[OK] Launched: {pkg}")
                return
        print(f"[!] Could not launch package: {pkg}")

    def restore_stock_launcher(self) -> None:
        print("[*] Restoring stock Google TV launcher...")
        self.run_adb("shell", "pm", "enable", "--user", "0", "com.google.android.apps.tv.launcherx")
        self.run_adb("shell", "pm", "enable", "--user", "0", "com.google.android.apps.tv.launcher")
        self.run_adb("shell", "pm", "enable", "--user", "0", "com.google.android.tungsten.setupwraith")
        self.run_adb("shell", "cmd", "package", "set-home-activity", "com.google.android.apps.tv.launcherx/.HomeActivity")
        self.run_adb("shell", "am", "start", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME")
        print("[OK] Stock launcher restored.")

    def launcher_menu(self) -> None:
        keys = list(LAUNCHERS.keys())
        while True:
            print(f"\n=== Launcher Manager (Current: {self._current_home()}) ===")
            for idx, key in enumerate(keys, 1):
                print(f"  {idx}) {LAUNCHERS[key]['name']}")
            print("  8) Launch an installed launcher")
            print("  9) Restore stock Google TV launcher")
            print("  0) Back to main menu")
            choice = input("Select an option: ").strip()
            if choice == "0":
                return
            if choice == "9":
                self.restore_stock_launcher()
            elif choice == "8":
                pkgs = self.list_third_party_packages()
                for i, p in enumerate(pkgs, 1):
                    print(f"  {i}) {p}")
                sel = input("Select package number to launch: ").strip()
                if sel.isdigit() and 1 <= int(sel) <= len(pkgs):
                    self.launch_package(pkgs[int(sel) - 1])
            elif choice.isdigit() and 1 <= int(choice) <= len(keys):
                k = keys[int(choice) - 1]
                make_def = input("Set as default launcher? [y/N]: ").strip().lower() == "y"
                self.install_launcher(k, set_default=make_def)
            else:
                print("[!] Invalid choice.")

    def run_local_nlp(self, prompt_text: str) -> bool:
        text = prompt_text.lower().strip()

        if text.startswith("adb "):
            raw_cmd = prompt_text[4:].strip()
            print(f"[*] Running direct ADB command: {raw_cmd}")
            rc, out = self.run_adb(*raw_cmd.split())
            print(out if out else ("[OK] Done." if rc == 0 else "[!] Command failed."))
            return True
        if text.startswith("shell "):
            raw_cmd = prompt_text[6:].strip()
            print(f"[*] Running direct shell command: {raw_cmd}")
            rc, out = self.run_adb("shell", raw_cmd)
            print(out if out else ("[OK] Done." if rc == 0 else "[!] Command failed."))
            return True

        if any(k in text for k in ("screensaver", "veille", "screen_off", "sleep", "timeout")):
            match = re.search(r"(\d+)\s*(mn|min|minute|minutes|m|s|sec|seconde|secondes|h|heure|heures)?", text)
            if match:
                val = int(match.group(1))
                unit = match.group(2) or "mn"
                if unit.startswith("s"):
                    ms = val * 1000
                    label = f"{val} second(s)"
                elif unit.startswith("h"):
                    ms = val * 3600 * 1000
                    label = f"{val} hour(s)"
                else:
                    ms = val * 60 * 1000
                    label = f"{val} minute(s)"

                print(f"[*] Setting screensaver / sleep timeout to {label} ({ms} ms)...")
                rc1, _ = self.run_adb("shell", "settings", "put", "system", "screen_off_timeout", str(ms))
                self.run_adb("shell", "settings", "put", "secure", "sleep_timeout", str(ms))
                if rc1 == 0:
                    print(f"[OK] Screensaver timeout set to {label}.")
                else:
                    print("[!] Could not update system timeout setting.")
                return True
            print("[!] Specify a duration (e.g., 'screensaver 10mn' or 'sleep 30s').")
            return True

        if any(k in text for k in ("volume", "son", "muet", "mute")):
            if any(k in text for k in ("volume up", "vol up", "augmente", "monte", "plus", "+", "haut")):
                self.run_adb("shell", "input", "keyevent", "24")
                print("[OK] Volume increased.")
                return True
            if any(k in text for k in ("volume down", "vol down", "baisse", "diminue", "moins", "-", "bas")):
                self.run_adb("shell", "input", "keyevent", "25")
                print("[OK] Volume decreased.")
                return True
            if any(k in text for k in ("muet", "mute", "coupe", "silence")):
                self.run_adb("shell", "input", "keyevent", "164")
                print("[OK] Mute toggled.")
                return True

        if "wifi" in text or "wi-fi" in text:
            state = "disable" if any(k in text for k in ("off", "disable", "desactive", "coupe", "eteins")) else "enable"
            self.run_adb("shell", "svc", "wifi", state)
            print(f"[OK] Wi-Fi {state}.")
            return True
        if "bluetooth" in text:
            state = "disable" if any(k in text for k in ("off", "disable", "desactive", "coupe", "eteins")) else "enable"
            self.run_adb("shell", "svc", "bluetooth", state)
            print(f"[OK] Bluetooth {state}.")
            return True

        if any(k in text for k in ("home", "accueil", "main menu")):
            self.run_adb("shell", "input", "keyevent", "3")
            print("[OK] Sent HOME key.")
            return True
        if any(k in text for k in ("back", "retour")):
            self.run_adb("shell", "input", "keyevent", "4")
            print("[OK] Sent BACK key.")
            return True
        if any(k in text for k in ("pause", "play", "lecture")):
            self.run_adb("shell", "input", "keyevent", "85")
            print("[OK] Play/Pause toggled.")
            return True
        if any(k in text for k in ("reboot", "redemarre", "restart")):
            self.reboot_device()
            return True
        if any(k in text for k in ("screenshot", "capture")):
            self.take_screenshot()
            return True
        if any(k in text for k in ("cache", "clean", "nettoie", "storage", "espace")):
            self.clear_cache()
            return True

        is_open = any(k in text for k in ("open", "launch", "start", "ouvre", "lance"))
        is_close = any(k in text for k in ("close", "stop", "kill", "ferme", "arrete"))
        if is_open or is_close:
            pkgs = self.list_third_party_packages()
            common_apps = {
                "youtube": "com.google.android.youtube.tv",
                "vlc": "org.videolan.vlc",
                "netflix": "com.netflix.ninja",
                "kodi": "org.xbmc.kodi",
                "spotify": "com.spotify.tv.android",
                "prime": "com.amazon.amazonvideo.livingroom",
                "disney": "com.disney.disneyplus",
                "smarttube": "com.teamsmart.videomanager.tv",
                "projectivy": "com.spocky.projengmenu",
            }
            target_pkg = None
            for name, pkg_id in common_apps.items():
                if name in text:
                    target_pkg = pkg_id
                    break
            if not target_pkg:
                words = [
                    w for w in re.findall(r"[a-z0-9]+", text)
                    if len(w) >= 3 and w not in ("open", "launch", "close", "stop", "app", "ouvre", "lance", "ferme", "box_tv")
                ]
                for w in words:
                    for p in pkgs:
                        if w in p.lower():
                            target_pkg = p
                            break
                    if target_pkg:
                        break

            if target_pkg:
                if is_close:
                    self.run_adb("shell", "am", "force-stop", target_pkg)
                    print(f"[OK] Stopped app: {target_pkg}")
                else:
                    self.launch_package(target_pkg)
                return True

        return False

    def run_ai_prompt(self, prompt_text: str) -> None:
        if self.run_local_nlp(prompt_text):
            return

        if not GEMINI_API_KEY or genai is None:
            print("[!] Command not recognized by local parser.")
            print("    Examples supported offline:")
            print("      - 'change screensaver timeout to 10mn'")
            print("      - 'open youtube' or 'close vlc'")
            print("      - 'volume up' or 'mute'")
            print("      - 'disable bluetooth' or 'enable wifi'")
            print("      - 'shell settings put system screen_off_timeout 600000'")
            print("    (Tip: set GEMINI_API_KEY for broader AI command translation).")
            return

        installed = ", ".join(self.list_third_party_packages())
        system_instruction = (
            f"You are an ADB control assistant for Box_TV on {self.target}. "
            f"Installed packages: [{installed}]. "
            f"Return ONLY executable commands, one per line, without markdown fences or explanations. "
            f"Use format: {self.adb_bin} -s {self.target} ... or SLEEP <seconds>."
        )
        try:
            print("[*] Analyzing with Gemini AI...")
            client = genai.Client(api_key=GEMINI_API_KEY)
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=f"{system_instruction}\n\nRequest: {prompt_text}",
            )
            for raw_line in (resp.text or "").splitlines():
                cmd = raw_line.strip()
                if not cmd or cmd.startswith("```"):
                    continue
                if cmd.startswith("SLEEP"):
                    parts = cmd.split()
                    sec = float(parts[1]) if len(parts) > 1 else 1.0
                    time.sleep(max(0.1, min(sec, 15.0)))
                else:
                    print(f"[AI] {cmd}")
                    subprocess.run(cmd, shell=True)
        except Exception as exc:
            print(f"[!] AI assistant error: {exc}")

    def interactive_menu(self) -> None:
        while True:
            print("\n========================================================")
            print(f"           Box_TV Control Panel ({self.target})")
            print("========================================================")
            print("  1) Speed up system animations (0.5x)")
            print("  2) Apply general performance tweaks")
            print("  3) Toggle CPU fixed performance mode (ON/OFF)")
            print("  4) Clear cache and check storage space")
            print("  5) Compile app profiles (speed-profile)")
            print("  6) Close background apps")
            print("  7) Clear app data / Open or stop an app")
            print("  8) Install an APK file")
            print("  9) Push file or image (with optional open)")
            print(" 10) Play video URL or send text")
            print(" 11) Take screenshot")
            print(" 12) Manage, select, and switch launchers")
            print(" 13) Live remote control mode")
            print(" 14) Type a free text command (e.g., screensaver 10mn, open vlc...)")
            print(" 15) Reboot Box_TV")
            print("  0) Exit")
            print("========================================================")
            choice = input("Choose an option (0-15) or type a command directly: ").strip()

            if choice == "0":
                break
            elif choice == "1":
                self.speed_animations("0.5")
            elif choice == "2":
                self.apply_general_tweaks()
            elif choice == "3":
                mode = input("Enable [1] or disable [0] fixed performance mode?: ").strip()
                self.toggle_fixed_performance(mode != "0")
            elif choice == "4":
                self.clear_cache()
            elif choice == "5":
                self.compile_apps()
            elif choice == "6":
                self.close_background_apps()
            elif choice == "7":
                sub = input("Choose [1] to clear app data or [2] to open/stop an app: ").strip()
                if sub == "2":
                    self.launch_or_stop_app()
                else:
                    self.clear_app_data_interactive()
            elif choice == "8":
                self.install_apk()
            elif choice == "9":
                open_it = input("Open file automatically after transfer? [y/N]: ").strip().lower() == "y"
                self.push_file(open_after=open_it)
            elif choice == "10":
                sub = input("Choose [1] to play video URL or [2] to send text: ").strip()
                if sub == "2":
                    self.send_text()
                else:
                    self.open_video_url()
            elif choice == "11":
                self.take_screenshot()
            elif choice == "12":
                self.launcher_menu()
            elif choice == "13":
                self.live_remote()
            elif choice == "14":
                req = input("Enter your request (e.g., change screensaver timeout to 10mn): ").strip()
                if req:
                    self.run_ai_prompt(req)
            elif choice == "15":
                self.reboot_device()
            elif choice != "":
                self.run_ai_prompt(choice)

    def _read_key(self) -> str:
        ch = msvcrt.getch()
        if ch in (b"\x00", b"\xe0"):
            ext = msvcrt.getch()
            arrow_map = {
                b"H": "19",  # Up
                b"P": "20",  # Down
                b"K": "21",  # Left
                b"M": "22",  # Right
            }
            return "KEY:" + arrow_map.get(ext, "")
        try:
            return ch.decode("utf-8", errors="ignore")
        except Exception:
            return ""

    def live_remote(self) -> None:
        print("\n=== Live Remote Mode (Arrows: navigate | Enter: OK | Backspace: Back | H: Home | Q: Quit) ===")
        char_map = {
            "\r": "23",
            "\n": "23",
            "\x08": "4",
            "h": "3",
            "H": "3",
            " ": "85",
            "+": "24",
            "-": "25",
            "m": "164",
            "M": "164",
        }
        while True:
            key = self._read_key()
            if key.lower() == "q":
                print("\n[*] Exited live remote mode.")
                break
            if key.startswith("KEY:"):
                code = key.split(":", 1)[1]
                if code:
                    self.run_adb("shell", "input", "keyevent", code)
            else:
                code = char_map.get(key)
                if code:
                    self.run_adb("shell", "input", "keyevent", code)


def resolve_adb_binary(custom_adb: str = "") -> str:
    if custom_adb and Path(custom_adb).expanduser().is_file():
        return str(Path(custom_adb).expanduser())
    for candidate in (
        Path(os.environ.get("LOCALAPPDATA", "")) / "Android/Sdk/platform-tools/adb.exe",
        Path("C:/platform-tools/adb.exe"),
    ):
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("adb.exe") or shutil.which("adb")
    if found:
        return found
    sys.exit("[!] ADB not found. Install Android Platform Tools and add adb.exe to PATH.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Box_TV ADB Control Tool (Windows)")
    parser.add_argument("--ip", default=DEFAULT_IP, help="Target IP address (e.g., 192.168.1.100:5555)")
    parser.add_argument("--adb", default="", help="Custom path to adb.exe")
    parser.add_argument("--out-dir", default=str(Path.home() / "Desktop"), help="Directory for screenshots")
    parser.add_argument("--clear-cache", action="store_true", help="Clear cache directly")
    parser.add_argument("--kill-bg", action="store_true", help="Close background apps directly")
    parser.add_argument("--install-apk", default="", help="Install an APK directly")
    parser.add_argument("--play-url", default="", help="Play a video URL directly")
    parser.add_argument("--launcher", default="", help="Install/launch a launcher directly")
    parser.add_argument("--cmd", default="", help="Run a free text command directly")
    args = parser.parse_args()

    adb_bin = resolve_adb_binary(args.adb)
    ctrl = BoxTVController(target=args.ip, adb_bin=adb_bin, output_dir=Path(args.out_dir).expanduser())
    if not ctrl.connect():
        sys.exit(1)

    try:
        if args.clear_cache:
            ctrl.clear_cache()
            return
        if args.kill_bg:
            ctrl.close_background_apps()
            return
        if args.install_apk:
            ctrl.install_apk(args.install_apk)
            return
        if args.play_url:
            ctrl.open_video_url(args.play_url)
            return
        if args.launcher:
            ctrl.install_launcher(args.launcher)
            return
        if args.cmd:
            ctrl.run_ai_prompt(args.cmd)
            return
        ctrl.interactive_menu()
    except KeyboardInterrupt:
        print("\n[!] Interrupted by user.")
    finally:
        ctrl.disconnect()


if __name__ == "__main__":
    main()
