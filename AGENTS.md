# Ikemen GO Quick Launch — Agent notes

A small launcher that builds Ikemen GO command lines. Everything is in `ikemen_go_quick_launch.pyw`: standard library only, Tkinter GUI, icon built in.

Read the `.pyw` file. This doc is rules and landmines, not a changelog. After a session that changes behavior, update **this file** and keep it short.

## Rules

1. **It's just a flag launcher.** Keep it simple. Don't add clever detection or features the command line can't do.
2. **One file.** People drop it in their game folder, so no extra files to ship and no pip packages. PyInstaller is only for building the exe.
3. **Don't guess the engine.** Check flags and file lookups in the Ikemen GO source: `src/main.go` (`processCommandLine`) and `external/script/main.lua` (`main.f_commandLine`). The wiki and the `-h` help don't list every flag, and some entries are wrong.
4. **Don't block what the engine allows.** Only stop values that make it fail or that it ignores. Explain the rest in tooltips.
5. **The README is about the launcher.** It covers what the launcher does, not what Ikemen GO does.

## Engine facts (checked in the source, Dec 2026)

- Quick versus needs both `-p1` and `-p2`. Odd player numbers are P1's side, even ones are P2's.
- `-tmode1`/`-tmode2`: 0 single, 1 simul, 2 turns, 3 tag. Single with several characters becomes simul.
- Simul and Tag allow 4 characters per side. Turns has no limit, but AI and input settings only go up to player 12, which is 6 per side. The launcher allows 4 in every mode, on purpose.
- In Turns the first character's AI and input are used for the whole team.
- AI defaults to 0 (human). A missing `-s` uses `StartStage` from the config. There's no default character, so the launcher uses `TrainingChar` if it's set.
- `-time`, `-rounds`, `-loadmotif`, `-log` and `-ip` only work in quick versus. `-storyboard` plays the storyboard and quits, and never runs in quick versus without `-loadmotif`.
- `-ip` with no value hosts, but as the last argument it becomes `"true"`. Always put another flag after it.
- Netplay doesn't compare characters, stage, teams, time or rounds. Two games on one PC need different `-udpport` values.
- `randomselect` isn't accepted on the command line, so the launcher picks before starting the game.
- "Random" isn't an engine mode. `pick_random()` turns it into Simul, Turns or Tag at launch, and `build_args()` makes it Single with one character.
- `-stresstest` is documented, but nothing reads it. `-speed` takes -9 to 9, not percentages.
- Paths are relative to the folder the game runs in, not to the exe. That's why there are separate Executable and Game folder fields.
- `select.def` is found like the engine does it: config (`-config` or `save/config.ini`), motif (`-r` or `Motif`), `select` under `[Files]`, then next to the motif, in the game folder and in `data/`.

## Architecture

- `Game`: finds and reads the config, motif, `select.def` and def files. No GUI code.
- `build_args()`: turns a setup (a plain dict) into arguments and a list of problems. Any problem disables Launch.
- `App`, `TeamPanel`: the window. The roster is read in a thread that must not touch Tkinter.
- The tables at the top (`CHAR_FIELDS`, `VERSUS_*`, `FLAG_GROUPS`, `FILE_FLAGS`, `LIMITS`) define the fields. To add a flag, add it to a table, and to `LIMITS` if it takes a number.
- Settings are in `ikemen_go_quick_launch.json`, next to the launcher. Paths inside that folder are saved as relative, so a copied game folder uses its own exe.

## GUI conventions

- Quick VS tab: only what quick versus uses. Flags tab: what works in any mode, except Storyboard, which only works from the main menu.
- Group by theme, and keep controls next to what they affect.
- Every field, title and button has a tooltip. Fields that set a flag name it in the tooltip. Text that doesn't fit in a field or list row is shown in full there.
- The lists show names and paths together. A switch to show one at a time was tried, but duplicate names looked identical.
- Empty means the engine's default.
- The window doesn't change size as characters are added, up to 4 per side. On small screens it reserves fewer rows.
- Buttons that would do nothing are grayed out.
- `select.def` entries that aren't found are grayed out in the lists. They can't be added and random never picks them.
- Unexpected errors show a message to copy into a bug report (`report_callback_exception`). It leaves out file paths from the traceback, which can include the user's name.

## Build and release

- `ikemen_go_quick_launch.spec` leaves out files the launcher doesn't use. A single-file exe unpacks everything each time it opens, so fewer files means a faster start.
- Each push to `main` runs `.github/workflows/nightly.yml`. It replaces `VERSION = "dev"` with the build date and recreates the `latest` release with the exe and the `.pyw`. The files are uploaded to a draft called `next` first, so a failed upload keeps the old release.
- The README screenshot is taken by `.github/screenshot.py` during that build and uploaded to the release. It fills in a made-up setup, so update it if the setup format changes. If it fails, the release keeps the last one.
- Never commit the exe or the settings file.
- There are no automated tests. Try changes in the real game on Windows.

## Landmines

- **Don't change a path field's variable inside its own trace.** The field doesn't notice. `remove_quotes()` does it a moment later.
- **Don't show the window before it's built.** It opened piece by piece. Keep `withdraw()` and `deiconify()`.
- **Don't redraw a team once per character when loading.** Use `add_row()` and draw once.
- **Don't use UPX.** It makes antivirus false alarms more likely.
- **Don't switch to a folder build.** It opens faster, but it's no longer one file.
- **Don't try Shift-JIS first for character names.** It garbles accented names. Some old Japanese names look garbled instead, which only affects the list.

## To verify

- Netplay between two PCs, and between two games on one PC.
- `Language = system` with a region format different from the display language.
- Linux and macOS with the real game.

## To do

- Dark mode toggle (maybe, not decided). The native Windows theme ignores custom colors, so it needs the "clam" theme with its own colors, about 50-80 lines. Light mode can keep the native look. Also covers the preview, tooltips, dropdown lists, gray and red texts and the title bar (`DwmSetWindowAttribute`). Message boxes would stay light. Purely cosmetic.
- Drag and drop from the lists (maybe, not decided). Dropping on a character row replaces that character and keeps its settings, elsewhere on a team panel adds it, and a stage goes on the Stage box. One at a time, and only after the mouse moves a few pixels so double click still works. Plain Tkinter mouse events, about 40-60 lines. Not for files from Explorer, which Tkinter doesn't support.

## Parked / don't do unless asked

- Portraits or previews of any kind, for characters or stages. This is a lightweight launcher.
- Reading `save/config.json` from older Ikemen GO versions. The motif can be picked by hand.
- Finding the game by itself outside Windows.
