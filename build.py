"""Builds the launcher for the system this runs on"""
import importlib.util
import os
import subprocess
import sys

os.chdir(os.path.dirname(os.path.abspath(__file__)))

# Without Tkinter the build works but the launcher won't open
try:
    import tkinter
except ImportError:
    sys.exit("Tkinter is missing. Install it for this Python (on Debian and Ubuntu: sudo apt install python3-tk) and try again")

# Install PyInstaller only if it is missing
if importlib.util.find_spec("PyInstaller") is None:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller>=6,<7"])

subprocess.check_call([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "ikemen_go_quick_launch.spec"])
