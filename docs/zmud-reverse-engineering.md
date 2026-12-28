# zMUD → mMud reverse-engineering roadmap — target v0.9.0

Source of truth for zMUD's feature set: <https://www.zuggsoft.com/page.php?file=zmud/zmudinfo.htm>
(mirror of the classic zMUD 7.x feature page).

Current mMud baseline: **v0.2.0** (`meta.py`), commit `2212d3f`.

This document compares zMUD with mMud feature-by-feature, decides what
"reverse engineering zMUD into mMud" means for a cross-platform Python
client, and phases the work into milestones that land in **v0.9.0**.

---

## 1. What zMUD offers (feature inventory)

Grouped from the feature page:

**Automation / scripting**

- Aliases — `#ALIAS ef {eat @food}`
- Triggers — `#TRIGGER {You are hungry.} {eat @food}`, PCRE regular
  expressions with captured/named substrings, multi-state triggers (a full
  state machine), command input triggers (ON INPUT)
- Variables — text and numeric, saved with the session (`food = bread`)
- Macro keys — text/commands bound to key combinations
- Built-in + user-defined functions (`%concat(@name,@class)`, …), a full
  scripting language, Windows Scripting host (VBScript/JScript), COM
  automation, syntax checker, debugger

**Movement & mapping**

- Automapper — graphical, database-backed; 8 standard directions plus
  custom exits, doors, levels, zones, one-way links, room colors, custom
  labels; double-click a room to speedwalk there via the shortest path
- Paths & speedwalking — `#path temple .2se4n .temple` records directions,
  plays them back (even in reverse); SlowWalking (trigger-safe robots)

**UI**

- MDI multiplaying, dockable windows, tabbed/rolled dialogs
- Button bar, visual gauges (HP/mana bars), status line, status icons
- Settings editor with nested classes (folders), trigger wizard
- Character database (per-character notes), searchable MUD list
- Tab completion (plain + dynamic shift-tab from recent MUD text)
- Split output (scrollback + live text), word wrap, history (default 20,
  configurable)

**Session utilities**

- Logging (including ANSI color info), timers, alarms (time/interval
  commands), auto-login, auto-reconnect, `#WAIT` in loops

**Protocols**

- ANSI / VT100 (incl. scrolling regions), full Telnet option negotiation
- MXP (HTML/XML-like tags), MCCP (compression), MSP (sound), MCP
  (simpleedit), Simutronics GSL + Pueblo emulation
- SOCKS4 / SOCKS5 / Telnet proxies

**Misc**

- FTP client, as-you-type spell checking, international customization,
  ~90% TinTin++ compatibility, XP themes, free lifetime upgrades

---

## 2. Parity table — mMud v0.2.0 today

| zMUD feature | mMud status | Notes |
|---|---|---|
| MDI multi-session | ✅ | `QMdiArea` child windows (`frame_window.py`) |
| Character database | ✅ | `profiles.json`, zMUD-style dialog |
| ANSI colors | ✅ | 16 / xterm-256 / truecolor + Foreground Mapping |
| Command history | ✅ | 500 entries, draft-preserving Up/Down |
| Repeat timers | ✅ | `timers.json`, live countdown bar |
| Triggers | 🟡 | wildcard/substring only; no regex, no captures, no multi-state |
| Auto-login | ✅ | prompt detection, captured prompts saved to profile |
| Auto-reconnect | 🟡 | manual only (Enter after disconnect); no auto-retry |
| Button bar / hotkeys | ✅ | `hotkeys.json`, multi-line commands |
| Split output | ✅ | frozen top pane + live bottom pane |
| Aliases | ❌ | — |
| Variables | ❌ | — |
| Multi-state triggers | ❌ | — |
| Command input triggers (ON INPUT) | ❌ | — |
| Speedwalk / paths | ❌ | — |
| Automapper | ❌ | — |
| Gauges / status line | ❌ | — |
| Alarms (one-shot) | ❌ | timers repeat only |
| Logging | ❌ | `MUD_RAW_DUMP` is a debug-only raw dump, not a session log |
| Macros (key bindings) | ❌ | — |
| Tab completion | ❌ | — |
| Scripting / functions | ❌ | — |
| MCCP / MXP / MSP / MCP | ❌ | all telnet options are politely refused |
| SOCKS proxy | ❌ | direct connections only |
| VT100 scrolling regions | ❌ | — |
| GSL / Pueblo | ❌ | Simutronics-specific |
| COM / FTP / spellcheck / MUD list | ❌ | deliberately out of scope (see §7) |

---

## 3. What "reverse engineering" means here

zMUD is a Windows-only shareware from ~1995–2009. We are **not** cloning
its UI or code. We clone the *behavioral contract* that made it the
standard for 25 years:

1. **The `#command` surface** — `#ALIAS`, `#VAR`, `#TRIGGER`, `#PATH`,
   `#ECHO`, `#ALARM`. This is the muscle memory every veteran MUD player
   already has.
2. **The automation pipeline** — ON INPUT → `#command` parse → alias
   expansion → variable substitution → `;` split → send.
3. **zMUD trigger semantics** — wildcard *and* regex patterns, `%1`-style
   captures, multi-state machines, echo-loop guard (mMud already has the
   guard from the keyword/trigger work).
4. **Speedwalking as a first-class citizen** — directions, paths, speed
   control.
5. **Gauges** — HP/mana bars bound to server output.

**The differentiator:** mMud is Python. zMUD's scripting story was
"zMUD Script + whatever Windows Script hosts"; ours is "zMUD-compatible
surface for compatibility, real Python for power users". We keep the
zMUD vocabulary and expose hooks — never a COM/VBScript clone.

---

## 4. Architecture mapping — where the code goes

Current pipelines in `main_window.py`:

- **Outgoing:** `_submit_command()` → `split_commands()` →
  `expand_escapes()` → `_send_line()`
- **Incoming:** `_on_text()` → `ansi_parser` → `_append_segment()` →
  `_fire_triggers()` / `_fire_keywords()`

New / extended modules:

| Module | Role | zMUD counterpart |
|---|---|---|
| `scripting.py` (new) | `#command` interpreter: parse + dispatch, small function library | zMUD Script |
| `variables.py` (new) | session + global variable store, `@name` substitution, arithmetic | `#VAR`, `#ADD`… |
| `aliases.py` (new) | alias store + expansion | `#ALIAS` |
| `triggers.py` (v2) | regex patterns, `%1` captures, multi-state, ON INPUT | `#TRIGGER`, ON INPUT |
| `speedwalk.py` (new) | direction table, path record/playback, speed control | `#PATH`, speedwalk |
| `gauges.py` (new) | gauge widget row bound to trigger captures | Gauges |
| `session_log.py` (new) | per-session log file (ANSI-stripped or raw) | Logging |
| `timers.py` (v2) | add one-shot alarm mode | `#ALARM` |
| `main_window.py` | pipeline wiring, auto-reconnect, macros, tab completion | — |

Design rules kept from the existing codebase:

- **One JSON file per feature** in the config dir (`aliases.json`,
  `variables.json`, `paths.json`, `gauges.json`, …), written owner-only —
  consistent with `triggers.json` / `timers.json` / `hotkeys.json`.
- **All new UI strings go through `i18n.tr()`** (en / zh_TW / ja / ko).
- **The echo-loop guard is reused** by every new send path (triggers,
  aliases, speedwalk, gauges).
- **Network callbacks never touch input widgets** — same rule as
  `history_buffer.py`; automation runs on the GUI thread via Qt signals.

### Outgoing pipeline (target)

```
user input
  → ON INPUT triggers            (may cancel / rewrite the line)
  → #command interpreter         (#ALIAS/#VAR/#ECHO/... consume the line)
  → alias expansion              (first word matches an alias)
  → variable substitution        (@name, %1 from last trigger match)
  → ; split                      (existing, ANSI-safe)
  → send                         (existing)
```

### Incoming pipeline (target)

```
server text
  → ANSI parse → render          (existing)
  → trigger matching             wildcard | regex (%1..%9) | multi-state
      → action: send commands / set variables / run #commands
  → keyword responses            (existing, kept as the simple layer)
  → gauge updates                (regex captures feed the bars)
```

---

## 5. Milestones toward v0.9.0

Each milestone is 1–2 PRs through the usual branch → PR → merge flow,
with tests before merge.

### M1 — scripting core: variables + aliases

- `#VAR name value` (text and numeric), delete/unset, session-scoped
  store; optional global layer.
- `@name` substitution in **every** outgoing text path: command box,
  hotkeys, keywords, triggers, timers.
- `#ALIAS name {cmds}` / `#UNALIAS name`; first-word expansion in the
  outgoing pipeline.
- Arithmetic: `#ADD` / `#SUB` / `#MUL` / `#DIV` on numeric variables.
- `#ECHO text` — print locally without sending.
- Exact command names/syntax to be confirmed against the zMUD help files
  during implementation; the page itself documents `#ALIAS`, `#VAR` and
  `@var`.
- **Acceptance:** `#VAR food bread` → type `eat @food` → server receives
  `eat bread`; `#ALIAS g {look;get gold}` → typing `g` sends both lines;
  echo-loop guard still holds.

### M2 — trigger v2: regex, captures, multi-state, ON INPUT

- Per-trigger pattern type: *text* (substring, existing), *wildcard*
  (existing), *regex* (Python `re` — zMUD used PCRE; close enough),
  *multi-state* (named states + per-state conditions = state machine).
- Capture substitution `%1`..`%9` in trigger actions (zMUD semantics).
- ON INPUT triggers: match outgoing commands before send; may cancel or
  rewrite.
- Settings dialog upgrade: pattern-type column; multi-state editor.
- **Acceptance:** regex trigger `You (?:are|feel) (.+) hungry` fires with
  `%1` substituted; a two-state trigger walks "You are hungry" → "You are
  full" correctly; ON INPUT can rewrite a typed line.

### M3 — movement: speedwalk + gauges

- Direction table: `n/north`, `s/south`, `e/east`, `w/west`, `u/up`,
  `d/down`, `ne/northeast`, `nw`, `se`, `sw` + custom exits (doors,
  special).
- `#PATH name {dirs}` record + playback (zMUD: `#path temple .2se4n
  .temple`); `speedwalk` command with a speed setting (ms per direction;
  optional "one direction per room change" mode for MUDs that restrict
  speedwalking).
- Gauges: widget row above the input; each gauge = label + regex to
  capture a number + max value; rendered as a bar; updated from trigger
  captures.
- **Acceptance:** a recorded path plays back at the configured speed and
  survives restart; an HP gauge updates when the server prints the HP
  line.
- *The graphical automapper itself is deferred to 0.11+ (see §6).*

### M4 — session polish: logging, alarms, reconnect, macros, completion

- Session logging: one file per session in the config dir, optional
  timestamp, ANSI-stripped or raw option.
- Alarms: one-shot `#ALARM` (extend `timers.py`), time- or interval-based.
- Auto-reconnect: retry with backoff after an unexpected disconnect
  (per-profile flag).
- Macros: key combinations bound to command text.
- Tab completion: plain completion from history; shift-tab dynamic
  completion from recently received MUD text (zMUD behaviour).
- **Acceptance:** the log file matches what was on screen; an alarm fires
  once at the set time; a dropped connection reconnects without user
  action; Tab completes a previous command.

### Release 0.9.0

- Bump `meta.py` `VERSION` → `0.9.0` (MSIX stamps `0.9.0.0`).
- README: replace the "Still **not** included (per spec)" note — 0.9.0
  supersedes it for aliases/scripting/speedwalk/gauges; keep automapper
  listed as not-yet.
- i18n: translate every new string (en / zh_TW / ja / ko).
- Rebuild macOS app + Windows exe + MSIX artifacts; resubmit to the
  Store after the current certification cycle settles.

Estimated size: **6–8 PRs** total across M1–M4.

---

## 6. After 0.9.0 (outlook)

- **0.10 — protocols:** MCCP (zlib decompression), MXP (practical tag
  subset: color, font, links), MSP (sound), SOCKS5 proxy, VT100 scrolling
  regions.
- **0.11+ — mapping & power:** graphical automapper (room database,
  zones, double-click speedwalk), Python scripting hooks for power users,
  trigger wizard, curated MUD list.
- **1.0 — polish:** Store release candidate, docs site, performance pass.

---

## 7. Deliberately out of scope

| zMUD feature | Why we skip it |
|---|---|
| COM automation, VBScript/JScript host | Windows-only legacy tech; Python *is* mMud's scripting story |
| FTP client | Not a MUD-client concern; users have real tools |
| GSL / Pueblo emulation | Simutronics-specific, tiny audience |
| As-you-type spell checking | Editor concern, not client concern |
| MUD Connector searchable list | Third-party service; a curated list may return in 0.11+ |
| zMapper graphical editor | Covered by the 0.11+ automapper if ever needed |
| 16-bit / Windows 95-era chrome | Historically interesting, practically irrelevant |

---

## 8. Loose ends that fold into 0.9.0 naturally

- **U+FFFD ANSI leniency** (treat U+FFFD before `[…m` as ESC — the
  saint.spike.tw corrupted-MUD-code workaround): lands cleanly in M2 as an
  ANSI/trigger edge-case fix.
- **Node-20-deprecated Actions bump**: unrelated to features; do it as a
  standalone chore PR whenever.
- **Store-listing title sync** (`mMud` → `mMud.CJ` in
  `docs/store/store-listing.md`): standalone docs PR.