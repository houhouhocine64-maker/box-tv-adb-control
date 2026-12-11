# box-tv-adb-control
Open-source Python ADB controller for Box_TV with dedicated scripts for Linux, Windows, and Android.

# Box_TV ADB Control
A simple, portable Python command-line tool to manage and control Android TV Boxes over Wi-Fi using **ADB** (without external Python libraries).

---

## Features
- **Menu & Live Remote Mode:** Navigate your TV Box using keyboard arrows or numbered menus.
- **Storage & Cache Cleaner:** Free up space safely with `pm trim-caches` and auto-recovery if ADB goes offline.
- **App & Launcher Manager:** Open, inspect, or switch launchers and installed apps.
- **Offline Smart Commands:** Control settings using simple English phrases (e.g., `set screensaver to 10min`).
- **Screenshot Capture:** Save TV screenshots directly to your device.

---

## Requirements
- **Python 3**
- **ADB** (`adb` installed and added to your system PATH)
- Your **TV Box** and your device connected to the **same Wi-Fi network**, with **ADB Debugging** enabled on the TV Box.

---

## Quick Start

### 1. Download
Download this repository or click **Code → Download ZIP** and extract it.

### 2. Run on Your System

**Linux:**
```bash

python3 box_tv_linux.py --ip YOUR_TV_IP:5555

Windows:
DOS

python box_tv_windows.py --ip YOUR_TV_IP:5555

Android (Termux):
Bash

pkg install -y python android-tools
python3 box_tv_android.py --ip YOUR_TV_IP:5555

(Replace YOUR_TV_IP with your TV Box local IP address, for example 192.168.1.100:5555)
