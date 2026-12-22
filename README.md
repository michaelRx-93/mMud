# mMud

A lightweight, cross-platform Python 3 desktop MUD client (Windows 11 /
macOS).  zMUD-style arrangement (menu bar, toolbar, big output page, bottom
command input, status bar), black-by-default output page with a
user-changeable background color, ANSI colour support tuned to the page
color, UTF-8 with legacy-encoding fallback, non-destructive `Up`/`Down`
command history that keeps the last command selected (Enter repeats it),
saved profiles, auto-login, and Telnet + SSH transports.

## File layout

```
mMud/
├── app.py               # entry point: QApplication, theme, painted "M" icon
├── frame_window.py      # app frame: menu/toolbar + QMdiArea hosting sessions
├── main_window.py       # session pane: output, hotkey row, input, status
├── telnet_client.py     # asyncio telnet client (IAC stripping, encoding fallback)
├── ssh_client.py        # SSH transport via paramiko (credentials optional)
├── ansi_parser.py       # incremental ANSI/SGR parser: 16/256/truecolor
├── history_buffer.py    # command history with draft-preserving Up/Down recall
├── profiles.py          # saved profiles, hotkeys, keywords (JSON config dir)
├── profile_dialog.py    # profile manager (list + tabbed editor), zMUD-style
├── quick_dialogs.py     # hotkey + keyword-response config dialogs
├── color_map_dialog.py  # foreground color mapping (zMUD Foreground Mapping)
├── triggers.py          # zMUD-style triggers: pattern -> commands
├── timers.py            # zMUD-style repeat timers with live countdowns
├── appearance.py        # personal font family / size / text colour
├── settings.py          # GUI preferences (language, right-click paste)
├── login_watcher.py     # detects login prompts, drives auto-login
└── requirements.txt     # PySide6 + paramiko
```

Still **not** included (per spec): automapper/speedwalk, aliases/scripting
engines, gauges/sidebars/plugin systems.  Triggers and timers *are*
included now (Options menu), matching the zMUD behaviours users asked for.

## Install & run

### macOS

```bash
cd mMud
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

### Windows 11

```powershell
cd mMud
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Then use **Connect...** (Ctrl+O) or the toolbar **Connect** button - both
open the Profiles window; pick a profile and press **Connect** (or
double-click a row).  Press Enter in the input box to send commands; the
command stays in the box, selected, so Enter repeats it.

## Features

- **MDI sessions**: one app frame (menu + toolbar) with every session as a
  child window inside it, like zMUD (image5.gif).  **New Session Window**
  (Ctrl+Shift+N) adds a child; the frame toolbar/menus act on the active
  session; clicking a session or switching to it focuses its input box.
- **Hotkeys**: named buttons above the input (default 1-0, renameable in
  **Hotkeys...**); each button's command box is multi-line - every
  non-empty line is sent top to bottom when pressed (saved to
  `hotkeys.json`).
- **Keyword responses**: **Options -> Keyword Responses...** maps
  keyword -> reply; when the keyword appears in server text mMud
  auto-sends the reply (saved to `keywords.json`).
- **Triggers** (zMUD `#TRIGGER`): **Options -> Triggers...** maps a
  pattern -> command(s).  When a line of server output matches, the
  commands are sent.  Patterns are case-insensitive; `*` and `?` are
  wildcards (`*die*` catches "You are dead!"-style lines), a plain
  pattern is a substring match.  Commands may be `;`-separated.  A
  command that contains its own trigger pattern cannot echo-loop (2 s
  guard).  Saved to `triggers.json`.
- **Timers** (zMUD timers): **Options -> Timers...** configures repeat
  timers (name, seconds, command).  A timer bar above the command box
  shows each timer's live countdown; when it reaches zero the command(s)
  are sent and the countdown restarts from the same interval - exactly
  the zMUD behaviour.  Start/Stop each timer from the bar.  Saved to
  `timers.json`.
- **Auto-copy**: selecting text in the output (drag, double-click word,
  triple-click line) copies it to the clipboard automatically - no menu
  or Ctrl+C needed.  Right-click on the output still offers **Copy** as
  a manual fallback.
- **Right-click pastes** (default **off**): **Options -> Right-click
  Pastes Clipboard** turns the zMUD-style option on; with it on, a
  right-click in the command box (or output) pastes the clipboard
  directly instead of showing a menu.  The choice persists.
- **Personal font**: **Options -> Font...** picks the output font
  family, point size and text colour (each can stay "system default" /
  "automatic"); saved to `appearance.json` and applied to every session.
  Server-chosen ANSI colours always win over the personal text colour,
  and an auto-contrast guard keeps the choice readable on any page
  background.
- **Idle keep-alive**: after 30 s of input silence while connected, a blank
  line is sent so the server does not time the session out.
- **Toolbar / auto-scroll**: Connect, Disconnect, Reconnect, New Window,
  Clear, and an **Auto-scroll** toggle (on by default).  When off, new
  output never yanks the view to the bottom.
- **Split output**: with auto-scroll on, scrolling up splits the page into
  a frozen top pane (the region you inspect) and a live bottom pane; the
  splitter line is user-draggable and the split collapses again once both
  panes sit at the bottom.
- **Enter behavior**: an empty Enter still sends a bare line (like a
  terminal); a submitted command stays in the box, selected, so Enter
  repeats it; pressing Enter after the session ended (server quit or
  disconnect) triggers an automatic reconnect.
- **Command splitting**: like zMUD, `;` splits the typed line into several
  commands sent in order (`l;buy re;put re back` -> three lines).  The
  splitter never breaks inside an ANSI escape sequence, so a colour
  code's own `;` (`^[38;5;75m`) stays intact.
- **ANSI colours in commands** (zMUD-style): the `^[` notation is sent as
  a real ESC (0x1b), so you can colour what you send -
  `cname ^[38;5;75m蘭吉爾斯^[m` goes out as one line with real escape
  sequences.  `^[` is the Ctrl-key notation for ESC alone (like `^M` for
  CR), so a sequence is normally `^[[31m`; a sequence written without its
  bracket (`^[31m`, `^[m`) still gets one inserted, so both forms mean
  the same colour.  Works in the command box, hotkeys, keywords,
  triggers and timers.
- **Languages**: English, 繁體中文, 日本語, 한국어 via Options -> Language
  (live switch, choice persisted to `settings.json`).
- **Focus**: clicking anywhere in a session - including the output area -
  puts the cursor in the command box.
- **Background color**: Options -> Background Color... (or the toolbar
  button).  Default is **black**; the ANSI palette switches to a dark set
  on dark pages and a light-readable set on light pages, with an extra
  auto-contrast pass so text never disappears.
- **Extended ANSI colors**: the classic 16 colors plus **xterm-256**
  (`38;5;n` / `48;5;n`) and **truecolor** (`38;2;r;g;b` / `48;2;r;g;b`)
  for both foreground and background.  The standard 16 slots of the
  256-color palette follow the theme mapping (including Foreground
  Mapping edits); the 6x6x6 color cube and grayscale ramp are absolute
  values.  Malformed or truncated runs are swallowed safely, and the
  auto-contrast guard still applies so extended colors stay readable.
- **Foreground Mapping**: Options -> Foreground Mapping... edits the 16
  ANSI foreground colors per theme (dark/light page), with Reverse
  Bright/Dim and Set-to-default; saved to `colors.json` and reloaded at
  startup.
- **Profiles**: saved to `profiles.json` in `%APPDATA%\mMud` (Windows) or
  `~/.config/mMud` (macOS/Linux).  The dialog mirrors zMUD's Character
  Database: stored list on the left (ID / Char / Title), tabbed editor on
  the right, New / Copy / Delete and Connect / Cancel.  Double-click a row
  to connect.
- **SSH**: pick SSH as transport.  Username / password / key file are all
  optional - for telnet-over-SSH tunnels the character name is validated
  inside the tunnel, so the client falls back to SSH `none` auth.  Host
  keys are auto-accepted (like `ssh -o StrictHostKeyChecking=accept-new`).
  The session is a PTY session and commands end with `\r`, exactly like a
  real ssh client.
- **Auto-login**: when a profile has auto-login on, the client watches the
  fresh stream; the first colon-terminated prompt is treated as the
  username prompt and the second as the password prompt (the classic MUD
  order), and the stored character credentials are sent.  The captured
  prompt keywords are saved back into the profile automatically.

## Packaged builds (macOS / Windows 11)

PyInstaller cannot cross-compile, so each platform builds on itself:

- **macOS**: `./build_macos.sh` produces `dist/mMud.app` (+ ad-hoc
  signature) and `dist/mMud-macOS.zip`.
- **Windows 11**: `build_windows.bat` produces a single-file
  `dist\mMud.exe`.
- **CI**: `.github/workflows/build.yml` builds both on `workflow_dispatch`
  or a `v*` tag and uploads the artifacts.

`tools/make_icons.py` renders the painted "M" into `icon_*.png` and a
PNG-compressed `mMud.ico`; macOS turns them into `mMud.icns` via
`iconutil`.  Build artifacts are gitignored.

## Edge-case checklist

- [ ] ANSI on the default black page: bright yellow / white / cyan stay
      readable; on a light page they map to darker equivalents.
- [ ] Black-background + white-fg segments stay readable (auto-contrast).
- [ ] History: type text, press `Up` (draft saved), press `Down` past the
      newest entry - the draft comes back verbatim.
- [ ] After a command is sent it stays in the box, selected; Enter repeats.
- [ ] Incoming server text while typing never touches the input box.
- [ ] Auto-scroll off: scrolling up is not overridden by new output.
- [ ] Split view: scroll up splits; drag the line; collapse at the bottom.
- [ ] Enter on empty input sends a bare line; Enter while disconnected
      reconnects automatically.
- [ ] Multiple session windows each keep independent output/history.
- [ ] Hotkey buttons send their configured command; keyword triggers fire.
- [ ] Idle 30 s without input sends a blank keep-alive line.
- [ ] Foreground Mapping: swatch edits apply live and survive restarts.
- [ ] Background color change applies immediately and survives reconnects
      (stored in the profile).
- [ ] Profiles: New / Copy / Delete / save / reload round-trip; double-click
      connects.
- [ ] Auto-login: prompts answered automatically; captured prompts saved.
- [ ] Disconnect (menu / server closes) and Reconnect (Ctrl+R) work.
- [ ] Legacy encodings: a Big5/GB18030 server falls back cleanly instead of
      crashing; UTF-8 Traditional/Simplified Chinese renders correctly.
- [ ] Line endings: `\r\n` and PTY-doubled `\r\r\n` become a single
      newline; stray `\r` is dropped like a terminal carriage return
      (overwrites in place, does not advance).
- [ ] Telnet negotiation: `WILL ECHO` / `DO NAWS` / `SB ... SE` are handled
      without polluting the output.
- [ ] SSH: wrong password shows a clean status-bar error; credential-less
      tunnel (none auth) connects; closing the window with a live SSH
      session exits promptly.
- [ ] Long session: output log is capped (5000 blocks) so memory stays flat.
- [ ] Auto-copy: selecting output text (drag / word / line) puts it on the
      clipboard; a lingering selection stops polling after ~1.2 s so it
      never overwrites another app's clipboard.
- [ ] Triggers: wildcard and substring patterns fire their commands; a
      command containing its own pattern does not echo-loop.
- [ ] Timers: countdown reaches zero, commands are sent, countdown restarts;
      Start/Stop per timer; disabled timers stay hidden.
- [ ] Font: family / size / colour apply to output and input, survive
      restarts; ANSI-coloured text keeps the server colour.
- [ ] Right-click paste: off by default (standard menus); on, right-click
      pastes the clipboard with no menu; the choice persists.
- [ ] Config files are written owner-only (0600) on macOS/Linux.
- [ ] Extended ANSI: xterm-256 and truecolor fg/bg render; the 16 standard
      slots follow the theme mapping; chunk-split sequences never leak;
      malformed runs are swallowed without crashing.