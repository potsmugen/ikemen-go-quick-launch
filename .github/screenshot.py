"""Takes the README screenshot: python .github/screenshot.py <new demo folder> <image>

Opens the launcher with made-up characters, so it needs no game and shows no personal paths
"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import time

from PIL import ImageGrab

LAUNCHER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ikemen_go_quick_launch.pyw")
CHARS = ["Angry Librarian", "Captain Nap", "Disco Grandpa", "Kung Fu Goose", "Mild Steve", "Ninja Intern", "Sir Punchalot", "Tofu Titan"]
STAGES = ["Awkward Elevator", "Haunted Laundromat", "Parking Lot B"]
SETUP = {
    "versus": True,
    "teams": [
        {"mode": "Tag", "chars": [{"path": "disco_grandpa", "ai": "Human"}, {"path": "kung_fu_goose", "ai": "5"}]},
        {"mode": "Simul", "chars": [{"path": "ninja_intern", "ai": "6"}, {"path": "mild_steve", "ai": "4"}]},
    ],
    "stage": "stages/haunted_laundromat.def",
    "numbers": {"-rounds": "2"},
}


def file_name(name):
    return name.lower().replace(" ", "_")


def make_demo(folder):
    # Fails if the folder exists, so it can't write into a real game
    os.makedirs(folder)
    chars = [file_name(name) for name in CHARS]
    stages = [f"stages/{file_name(name)}.def" for name in STAGES]
    files = {
        "Ikemen_GO.exe": "",
        "save/config.ini": "[Config]\nMotif = data/system.def\n[Debug]\nStartStage = stages/parking_lot_b.def\n",
        "data/system.def": "[Files]\nselect = select.def\n",
        "data/select.def": "\n".join(["[Characters]", *chars, "[ExtraStages]", *stages]),
        "ikemen_go_quick_launch.json": json.dumps({"exe": "Ikemen_GO.exe", "folder": ".", "last": SETUP}),
    }
    files.update({f"chars/{path}/{path}.def": f'[Info]\nname = "{name}"\n' for path, name in zip(chars, CHARS)})
    files.update({path: f'[Info]\nname = "{name}"\n' for path, name in zip(stages, STAGES)})
    for path, text in files.items():
        path = os.path.join(folder, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    return shutil.copy(LAUNCHER, folder)


def load_launcher(path):
    loader = importlib.machinery.SourceFileLoader("launcher", path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("launcher", loader))
    loader.exec_module(module)
    return module


def window_area(app):
    if sys.platform != "win32":
        x, y = app.winfo_rootx(), app.winfo_rooty()
        return x, y, x + app.winfo_width(), y + app.winfo_height()
    import ctypes
    from ctypes import wintypes
    # Includes the title bar but not the invisible border around the window
    area = wintypes.RECT()
    window = wintypes.HWND(int(app.wm_frame(), 16))
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(window, 9, ctypes.byref(area), ctypes.sizeof(area)):
        sys.exit("Could not get the window position")
    return area.left, area.top, area.right, area.bottom


def fail(app, kind, err, trace):
    # The launcher would show a message and wait for a click
    sys.excepthook(kind, err, trace)
    os._exit(1)


def main():
    folder, image = map(os.path.abspath, sys.argv[1:3])
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    launcher = load_launcher(make_demo(folder))
    launcher.App.report_callback_exception = fail
    # The mouse could be over a field
    launcher.Tooltip.wait = lambda *_: None

    app = launcher.App()
    app.geometry("+20+20")
    app.attributes("-topmost", True)
    app.focus_force()
    end = time.time() + 3
    while time.time() < end:
        app.update()
        time.sleep(0.02)

    if len(app.roster["chars"]) < len(CHARS) or app.problem_label.cget("text"):
        sys.exit(f"The demo didn't load: {app.roster_label.cget('text')}. {app.problem_label.cget('text')}")
    area = window_area(app)
    screen = app.winfo_screenwidth(), app.winfo_screenheight()
    print(f"Window: {area}, screen: {screen}")
    if app.winfo_reqheight() > app.winfo_height() or area[2] > screen[0] or area[3] > screen[1]:
        sys.exit("The screen is too small for the whole window")
    ImageGrab.grab(area).save(image, optimize=True)
    app.destroy()


if __name__ == "__main__":
    main()
