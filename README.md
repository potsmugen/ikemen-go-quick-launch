# Ikemen GO Quick Launch

![Ikemen GO Quick Launch icon](assets/icon.png)

A small launcher for [Ikemen GO](https://github.com/ikemen-engine/Ikemen-GO) that builds the command line for you. Set up a quick versus match with any team combination, or start the game with the flags you want.

![Launcher window with a Tag team against a Simul team](../../releases/latest/download/screenshot.png)

## Features

- Fields for teams, characters, stage and game options, so you don't have to type flags
- Character and stage lists read from your `select.def`, with a filter
- Random characters, stages and team modes, picked at each launch
- Points out invalid values before you launch
- Presets, and your last setup is remembered
- Shows the full command line, ready to copy into a `.bat` file

## How to use

1. Download one of these from the [latest release](../../releases/latest):
   - `ikemen_go_quick_launch.exe`: Windows, no Python needed
   - `ikemen_go_quick_launch.pyw`: needs [Python](https://www.python.org/downloads/) 3.10 or newer
2. Put it in your Ikemen GO folder, so it finds the game by itself. Anywhere else works too, but you have to pick the executable.
3. Double click it.

Rest the mouse on any field to see what it does and which flag it uses. The flags are explained in the [Ikemen GO wiki](https://github.com/ikemen-engine/Ikemen-GO/wiki/Miscellaneous-info#command-line-arguments).

Windows may warn that the exe is from an unknown publisher, because it isn't signed. To avoid that, use the `.pyw` instead.

Settings and presets are saved in `ikemen_go_quick_launch.json`, next to the launcher.

## Limitations

- **Platforms:** made for Windows. The `.pyw` may also run on Linux and macOS with Tkinter installed, but you have to pick the game yourself.
- **Older Ikemen GO versions:** the launcher doesn't read their `save/config.json`, so you have to pick the motif yourself.

## Building the exe

```
py build.py
```

This installs PyInstaller if it's missing. The exe is created in the `dist` folder.

## Notes

This is an AI-assisted project.
