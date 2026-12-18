#!/usr/bin/env python3
"""
tagmaker.py - make a colored / animated tag for the TAB plugin + LuckPerms.

It edits plugins/TAB/animations.yml for you (with a backup) and prints the
LuckPerms command to paste in console.

Colors can be hex codes (FF8800), preset names (red, blue, green, yellow, rainbow,
fire, ocean ... see --list-presets), or any mix of the two.

Modes:
  static    one solid color                       (first color/preset used)
  gradient  fixed gradient across the text        (2+ colors)
  cycle     whole tag fades through your colors   (2+ colors, animated)
  wave      gradient that scrolls along the text  (2+ colors, animated)

Examples:
  python tagmaker.py --name vip --text "[VIP]" --mode wave \
      --colors FF0000 FFAA00 FFFF00 --group vip --weight 100
  python tagmaker.py --name hot --text "[HOT]" --mode cycle --colors red --group hot
  python tagmaker.py --name mix --text "[MIX]" --mode wave --colors blue FF00FF yellow
  python tagmaker.py        (no args = interactive prompts)
"""
import argparse
import copy
import re
import shutil
import sys
import time
from pathlib import Path

# Your TAB plugin folder (change this if the server ever moves)
DEFAULT_TAB_DIR = r"D:\Minecraft Server\Minecraft server paper\plugins\TAB"


# ---------- presets ----------
# name: (6 hex codes, index of the "main" color used by static mode)
# single-hue presets run light -> dark; edit freely
PRESETS = {
    "red": (["FFB8B8", "FF7A7A", "FF3D3D", "FF0000", "C20000", "850000"], 3),
    "orange": (["FFDBB8", "FFBD7A", "FF9E3D", "FF8000", "C26100", "854200"], 3),
    "yellow": (["FFF5B8", "FFED7A", "FFE53D", "FFDD00", "C2A800", "857300"], 3),
    "gold": (["FFECB8", "FFDC7A", "FFCB3D", "FFBB00", "C28E00", "856100"], 3),
    "green": (["B8FFB8", "7AFF7A", "3DFF3D", "00FF00", "00C200", "008500"], 3),
    "aqua": (["B8FFFF", "7AFFFF", "3DFFFF", "00FFFF", "00C2C2", "008585"], 3),
    "blue": (["B8C9FF", "7A9CFF", "3D6EFF", "0040FF", "0030C2", "002185"], 3),
    "purple": (["E1B8FF", "C87AFF", "AE3DFF", "9500FF", "7100C2", "4D0085"], 3),
    "pink": (["FFB8DB", "FF7ABD", "FF3D9E", "FF0080", "C20061", "850042"], 3),
    "white": (["FFFFFF", "EDEDED", "DBDBDB", "C9C9C9", "B7B7B7", "A5A5A5"], 0),
    "gray": (["D0D0D0", "B4B4B4", "989898", "7C7C7C", "606060", "444444"], 3),
    "rainbow": (["FF0000", "FF9900", "FFEE00", "00DD44", "0088FF", "8844FF"], 0),
    "fire": (["FFE066", "FFB300", "FF7A00", "FF4500", "D62800", "8B0000"], 3),
    "ocean": (["B8F2FF", "5EDFFF", "00B4D8", "0077BE", "004E92", "002A5C"], 3),
    "sunset": (["FFD36E", "FFAA5E", "FF7F66", "FF5E7E", "C44FA0", "7A4FD0"], 1),
    "galaxy": (["C77DFF", "9D4EDD", "7B2CBF", "5A189A", "3C096C", "240046"], 2),
    "toxic": (["E4FF70", "CCFF00", "8CF51A", "39FF14", "1FB80B", "0B6B0B"], 3),
    "ice": (["FFFFFF", "DDF4FF", "B8E6FF", "8BD3FF", "5BB8FF", "2E94E8"], 3),
}


def list_presets():
    print("Presets (use the name anywhere hex colors are accepted):")
    for name, (cols, _) in PRESETS.items():
        print(f"  {name:8} {' '.join(cols)}")


def resolve_colors(tokens):
    """Turn a mix of preset names and hex codes into (color list, static-mode color)."""
    colors, main = [], None
    for raw in tokens:
        for tok in raw.split(","):
            tok = tok.strip()
            if not tok:
                continue
            if tok.lower() in PRESETS:
                hexes, mi = PRESETS[tok.lower()]
                rgb = [parse_hex(h) for h in hexes]
                colors.extend(rgb)
                if main is None:
                    main = rgb[mi]
            else:
                rgb = parse_hex(tok)
                colors.append(rgb)
                if main is None:
                    main = rgb
    return colors, main


# ---------- color helpers ----------
def parse_hex(s):
    s = s.strip().lstrip("#&")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", s):
        raise SystemExit(f"'{s}' is not a hex color (e.g. FF8800) or a preset name - try --list-presets")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def sample(colors, t, loop):
    """Color at position t (0..1) across the list of colors."""
    if len(colors) == 1:
        return colors[0]
    pts = colors + [colors[0]] if loop else colors
    segs = len(pts) - 1
    t = (t % 1.0) if loop else min(max(t, 0.0), 1.0)
    pos = t * segs
    i = min(int(pos), segs - 1)
    return lerp(pts[i], pts[i + 1], pos - i)


def code(c, bold):
    s = "&#{:02X}{:02X}{:02X}".format(*(round(x) for x in c))
    return s + ("&l" if bold else "")


def paint(text, colors, bold=False, offset=0.0, loop=False):
    """Color each non-space character individually."""
    n = sum(1 for ch in text if not ch.isspace())
    out, k = [], 0
    for ch in text:
        if ch.isspace():
            out.append(ch)
            continue
        if loop:
            t = k / n + offset
        else:
            t = k / (n - 1) if n > 1 else 0.0
        out.append(code(sample(colors, t, loop), bold) + ch)
        k += 1
    return "".join(out)


# ---------- TAB animations.yml ----------
ANIM_KEY = re.compile(r"^animations\s*:\s*(\{\s*\})?\s*(#.*)?$")


def backup(path, backup_dir=None):
    """Copy `path` to a timestamped .bak file. backup_dir: None = next to the file,
    a folder path = save there, "none" = no backup. Returns the backup path or None."""
    if backup_dir and backup_dir.strip().lower() in ("none", "no", "off"):
        return None
    dest = Path(backup_dir) if backup_dir else path.parent
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"{path.name}.bak-{int(time.time())}"
    shutil.copy(path, out)
    return out


def backup_text(bak):
    return f"backup saved to {bak}" if bak else "no backup made"


def has_content(lines):
    return any(l.strip() not in ("", "{}") and not l.lstrip().startswith("#") for l in lines)


def find_animations(lines):
    """Work out how this animations.yml is laid out. Returns (index of the 'animations:' line
    or None, entry indent, wrapped).
      wrapped  -> tags sit under a single top-level 'animations:' key
      flat     -> tags are top-level keys themselves (MyAnimation1:, ...), as in many TAB versions"""
    hits = [i for i, l in enumerate(lines) if ANIM_KEY.match(l)]
    if len(hits) > 1:
        raise ValueError(f"found {len(hits)} 'animations:' sections (lines "
                         f"{', '.join(str(i + 1) for i in hits)}) but there can only be one")
    if hits:
        i = hits[0]
        ind = 2
        for l in lines[i + 1:]:
            if l.strip() and not l.lstrip().startswith("#"):
                lead = len(l) - len(l.lstrip(" "))
                if lead > 0:
                    ind = lead      # match whatever indentation the file already uses
                break
        return i, ind, True
    # no 'animations:' key: accept the flat layout (tags are the top-level keys themselves,
    # possibly indented as a whole, e.g. every "  MyAnimation1:" starting with 2 spaces)
    first = next((l for l in lines if l.strip() and not l.lstrip().startswith("#")), "")
    has_anim_fields = any(re.match(r"^\s+(change-interval|texts)\s*:", l) for l in lines)
    if re.match(r"^ *[^\s#-][^:]*:\s*$", first) and has_anim_fields:
        return None, len(first) - len(first.lstrip(" ")), False
    raise ValueError("couldn't recognise the animations in this file (no 'animations:' section and "
                     "no animations like MyAnimation1 with texts)")


def strip_block(lines, name, ind=2):
    """Return (lines without the animation called `name`, whether it was found)."""
    pat = re.compile(rf"^ {{{ind}}}{re.escape(name)}:\s*$")
    kept, skipping, found, blank = [], False, False, False
    for line in lines:
        if pat.match(line):
            skipping = found = True
            blank = False
            continue
        if skipping:
            if not line.strip():
                blank = True
                continue
            if len(line) - len(line.lstrip(" ")) <= ind:
                skipping = False
                if blank:
                    kept.append("")      # keep the blank line that separated entries
            else:
                continue
        kept.append(line)
    return kept, found


def check_yaml(lines, what):
    """Refuse to go on if the text isn't sane YAML (full parse if PyYAML is installed)."""
    text = "\n".join(lines) + "\n"
    if "\t" in text:
        raise ValueError(f"{what}: the file contains tab characters (YAML only allows spaces)")
    try:
        import yaml
    except ImportError:
        return
    try:
        yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ValueError(f"{what}: {str(e).splitlines()[0]}")


def squeeze_blank(lines):
    """Collapse runs of blank / whitespace-only lines into a single empty line."""
    out = []
    for l in lines:
        if l.strip():
            out.append(l)
        elif not out or out[-1] != "":
            out.append("")
    return out


def read_lines(path):
    return path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []


def put_block(path, name, make_block, backup_dir=None):
    """Add or replace the animation `name`. make_block(indent) returns its lines.
    Returns the backup path (or None). Nothing is written unless the edited file is still valid."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = read_lines(path)

    if has_content(lines):
        try:
            i, ind, wrapped = find_animations(lines)
        except ValueError as e:
            raise ValueError(f"{path.name} wasn't changed: {e}. Fix or restore it first.")
        check_yaml(lines, f"{path.name} wasn't changed because it is already invalid")
        if wrapped:
            lines[i] = "animations:"                  # also turns 'animations: {}' into a real section
        else:
            lines = [l for l in lines if l.strip() != "{}"]
        lines, _ = strip_block(lines, name, ind)     # replace an older version of the same tag
    else:
        wrapped, ind, i = False, 0, None             # empty file: use the flat layout
        lines = [l for l in lines if l.strip() != "{}"]

    block = make_block(ind)
    if wrapped:
        lines[i + 1:i + 1] = block                   # right under 'animations:'
    else:
        while lines and not lines[-1].strip():
            lines.pop()
        if lines:
            lines.append("")                         # blank line between entries, like the rest of the file
        lines.extend(block)                          # flat layout: add at the end

    lines = squeeze_blank(lines)
    check_yaml(lines, f"{path.name} wasn't changed because the result would be invalid")
    bak = backup(path, backup_dir) if path.exists() else None
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return bak


def write_animation(path, name, frames, interval, backup_dir=None):
    """Add/replace an animation made of `frames`. Returns the backup path (or None)."""
    def make(ind):
        pad = " " * ind
        block = [f"{pad}{name}:", f"{pad}  change-interval: {interval}", f"{pad}  texts:"]
        for f in frames:
            esc = f.replace("\\", "\\\\").replace('"', '\\"')
            block.append(f'{pad}    - "{esc}"')
        return block
    return put_block(path, name, make, backup_dir)


def current_block(path, name):
    """The existing lines of animation `name` (so an undo can put them back), or None."""
    lines = read_lines(path)
    if not has_content(lines):
        return None
    try:
        _, ind, _ = find_animations(lines)
    except ValueError:
        return None
    pat = re.compile(rf"^ {{{ind}}}{re.escape(name)}:\s*$")
    out = None
    for line in lines:
        if out is None:
            if pat.match(line):
                out = [line]
            continue
        if line.strip() and len(line) - len(line.lstrip(" ")) <= ind:
            break
        out.append(line)
    while out and not out[-1].strip():
        out.pop()
    return out


def remove_animation(path, name, backup_dir=None):
    """Delete an animation from animations.yml. Returns (was it there, backup path or None)."""
    lines = read_lines(path)
    if not has_content(lines):
        return False, None
    try:
        i, ind, wrapped = find_animations(lines)
    except ValueError as e:
        raise ValueError(f"{path.name} wasn't changed: {e}. Fix or restore it first.")
    kept, found = strip_block(lines, name, ind)
    if not found:
        return False, None
    if wrapped:
        if not has_content(kept[i + 1:]):
            kept[i] = "animations: {}"               # last tag removed: keep the file valid
    elif not has_content(kept):
        kept.append("{}")
    kept = squeeze_blank(kept)
    check_yaml(kept, f"{path.name} wasn't changed because the result would be invalid")
    bak = backup(path, backup_dir)
    path.write_text("\n".join(kept) + "\n", encoding="utf-8")
    return True, bak


# ---------- popup ----------
def show_dialog(title, status=None, message=None, rows=(), note=None, loop=False):
    """Pop up a result window.
    status: None, "ok" or "fail" (shows a Success / Failed heading)
    rows:   [(heading, value, button label), ...] with a copy button each
    loop:   True  -> buttons "Quit and close" / "Close and continue"
            False -> a single "Close" button
    Returns "quit" or "continue", or None if no window could be opened."""
    try:
        import tkinter as tk
        from tkinter import ttk
        root = tk.Tk()
    except Exception:
        return None  # no tkinter / no display

    result = {"v": "continue" if loop else "quit"}
    root.title(title)
    root.attributes("-topmost", True)
    root.resizable(False, False)
    frm = ttk.Frame(root, padding=14)
    frm.grid()

    def finish(v):
        result["v"] = v
        root.destroy()

    def copy(text, btn, label):
        root.clipboard_clear()
        root.clipboard_append(text)
        root.update()
        btn.config(text="Copied!")
        root.after(1500, lambda: btn.config(text=label))

    r = 0
    if status:
        ok = status == "ok"
        ttk.Label(frm, text="Success" if ok else "Failed", font=("Segoe UI", 13, "bold"),
                  foreground="#1a7f37" if ok else "#c62828").grid(row=r, column=0, columnspan=2, sticky="w")
        r += 1
    if message:
        ttk.Label(frm, text=message, wraplength=520, justify="left").grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(4, 0))
        r += 1

    buttons = []
    for heading, value, label in rows:
        ttk.Label(frm, text=heading, font=("Segoe UI", 10, "bold")).grid(row=r, column=0, sticky="w", pady=(8, 2))
        var = tk.StringVar(value=value)
        ttk.Entry(frm, textvariable=var, width=70, state="readonly").grid(row=r + 1, column=0, sticky="we")
        btn = ttk.Button(frm, text=label)
        btn.config(command=lambda v=value, b=btn, l=label: copy(v, b, l))
        btn.grid(row=r + 1, column=1, padx=(8, 0))
        buttons.append(btn)
        r += 2

    if note:
        ttk.Label(frm, text=note, foreground="#555", wraplength=520, justify="left").grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(10, 0))
        r += 1

    bar = ttk.Frame(frm)
    bar.grid(row=r, column=0, columnspan=2, sticky="e", pady=(14, 0))
    if loop:
        ttk.Button(bar, text="Quit and close", command=lambda: finish("quit")).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(bar, text="Close and continue", command=lambda: finish("continue")).grid(row=0, column=1)
    else:
        ttk.Button(bar, text="Close", command=lambda: finish("quit")).grid(row=0, column=0)
    root.protocol("WM_DELETE_WINDOW", lambda: finish(result["v"]))  # the X button

    if rows:
        copy(rows[0][1], buttons[0], rows[0][2])  # first value is on the clipboard right away
    root.mainloop()
    return result["v"]


def report(res, no_popup, loop):
    """Show a result (popup, or console fallback). Returns "quit" or "continue"."""
    if not no_popup:
        choice = show_dialog(res["title"], res.get("status"), res.get("message"),
                             res.get("rows", ()), res.get("note"), loop)
        if choice:
            return choice
    if loop:
        v = input("\nPress Enter to do another, or type q to quit: ").strip().lower()
        return "quit" if v.startswith("q") else "continue"
    return "quit"


# ---------- tab list sorting (config.yml) ----------
GROUPS_LINE = re.compile(r"""^(\s*-\s*)(["']?)(GROUPS)\s*:\s*([^"'#\n]*?)\s*(["']?)\s*(#.*)?$""", re.I)


def read_sorting(tab_dir):
    """Find the 'GROUPS:a,b,c' sorting line in TAB's config.yml.
    Returns {"path", "items"} or None if there isn't one."""
    path = Path(tab_dir) / "config.yml"
    if not path.exists():
        return None
    for l in read_lines(path):
        m = GROUPS_LINE.match(l)
        if m:
            return {"path": path, "items": [x.strip() for x in m.group(4).split(",") if x.strip()]}
    return None


def new_order(items, group, plan):
    """Where `group` ends up. plan = ("before", name) or ("end",)."""
    if plan[0] == "before" and plan[1] == group:
        return list(items)                      # asked to go above itself: nothing to change
    rest = [i for i in items if i != group]
    if plan[0] == "end":
        return rest + [group]
    if plan[1] not in rest:
        raise ValueError(f"'{plan[1]}' isn't in the sorting list ({', '.join(items)})")
    rest.insert(rest.index(plan[1]), group)
    return rest


def edit_groups(tab_dir, fn, backup_dir=None):
    """Rewrite the GROUPS: line of config.yml with fn(items) -> new items (None = no change).
    Only that one line changes. Returns (old items, new items, backup path or None)."""
    path = Path(tab_dir) / "config.yml"
    if not path.exists():
        raise ValueError(f"{path} doesn't exist")
    raw = path.read_bytes().decode("utf-8-sig")      # bytes, so Windows line endings are detected
    nl = "\r\n" if "\r\n" in raw else "\n"
    lines = raw.splitlines()
    idx = next((i for i, l in enumerate(lines) if GROUPS_LINE.match(l)), None)
    if idx is None:
        raise ValueError("couldn't find a GROUPS: sorting line in config.yml")
    pre, q1, kw, body, q2, comment = GROUPS_LINE.match(lines[idx]).groups()
    items = [x.strip() for x in body.split(",") if x.strip()]
    result = fn(items)
    if result is None or result == items:
        return items, items, None

    edited = list(lines)
    edited[idx] = f"{pre}{q1}{kw}:{','.join(result)}{q2}" + (f" {comment}" if comment else "")
    try:  # never turn a valid config into an invalid one
        check_yaml(lines, "")
    except ValueError:
        pass
    else:
        check_yaml(edited, "config.yml wasn't changed because the result would be invalid")
    bak = backup(path, backup_dir)
    path.write_bytes((nl.join(edited) + nl).encode("utf-8"))   # keep the file's own line endings
    return items, result, bak


def apply_sorting(tab_dir, group, plan, backup_dir=None):
    """Put `group` into the GROUPS sorting list in config.yml.
    Returns (message for the user, undo info or None)."""
    before, after, bak = edit_groups(tab_dir, lambda items: new_order(items, group, plan), backup_dir)
    if before == after:
        return f'Sorting: "{group}" is already where you wanted it in config.yml (nothing changed).', None
    where = "at the end" if plan[0] == "end" else f'above "{plan[1]}"'
    msg = f'Sorting: placed "{group}" {where} in config.yml ({backup_text(bak)}).'
    return msg, {"before": before, "after": after}


def revert_sorting(tab_dir, sort, backup_dir=None):
    """Undo apply_sorting, but only if the list is still exactly what we wrote."""
    def fn(items):
        if items != sort["after"]:
            raise ValueError("the GROUPS list in config.yml has changed since, so it was left alone")
        return sort["before"]
    before, after, bak = edit_groups(tab_dir, fn, backup_dir)
    return f"Sorting reverted in config.yml ({backup_text(bak)})."


def sorting_dialog(items, group):
    """Dialog showing the sorting list so you can choose where the group goes.
    Returns {"ok": bool, "plan": None | ("before", name) | ("end",)} or None if no window is possible."""
    try:
        import tkinter as tk
        from tkinter import ttk
        root = tk.Tk()
    except Exception:
        return None

    root.title("Tab list sorting")
    root.resizable(False, False)
    root.attributes("-topmost", True)
    root.after(400, lambda: root.attributes("-topmost", False))
    root.lift()
    root.focus_force()
    frm = ttk.Frame(root, padding=14)
    frm.grid()
    result = {"ok": False, "plan": None}

    ttk.Label(frm, text=f'Where should "{group}" go in the tab list order?',
              font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=2, sticky="w")
    ttk.Label(frm, text="Top of the list = shown first. Pick a group, then choose where to place yours.",
              foreground="#555").grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 8))

    box = tk.Listbox(frm, height=min(max(len(items), 3), 14), width=42, exportselection=False,
                     activestyle="none")
    for n, name in enumerate(items, 1):
        box.insert("end", f"{n}.  {name}" + ("      <- currently here" if name == group else ""))
    box.grid(row=2, column=0, sticky="nsew")
    sb = ttk.Scrollbar(frm, orient="vertical", command=box.yview)
    sb.grid(row=2, column=1, sticky="ns")
    box.config(yscrollcommand=sb.set)
    msg = ttk.Label(frm, text="", foreground="#c62828")
    msg.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def done(ok, plan=None):
        result.update(ok=ok, plan=plan)
        root.destroy()

    def above():
        sel = box.curselection()
        if not sel:
            msg.config(text="Click a group in the list first.")
            return
        done(True, ("before", items[sel[0]]))

    bar = ttk.Frame(frm)
    bar.grid(row=4, column=0, columnspan=2, sticky="e", pady=(10, 0))
    ttk.Button(bar, text="Place above selected", command=above).grid(row=0, column=0, padx=(0, 6))
    ttk.Button(bar, text="Place at the end", command=lambda: done(True, ("end",))).grid(row=0, column=1, padx=(0, 6))
    ttk.Button(bar, text="Don't change sorting", command=lambda: done(True, None)).grid(row=0, column=2, padx=(0, 6))
    ttk.Button(bar, text="Cancel", command=lambda: done(False)).grid(row=0, column=3)
    root.protocol("WM_DELETE_WINDOW", lambda: done(False))
    root.mainloop()
    return result


def notice(text, use_popup=True, title="Tab list sorting"):
    """Print a message and, if possible, show it in a small window so it can't be missed."""
    print("\n" + text)
    if not use_popup:
        return
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        messagebox.showinfo(title, text, parent=root)
        root.destroy()
    except Exception:
        pass


def sorting_hint(tab_dir):
    """The part of config.yml that looks like the sorting settings (to show when no GROUPS: list is found)."""
    path = Path(tab_dir) / "config.yml"
    if not path.exists():
        return f"config.yml wasn't found in {tab_dir}"
    lines = read_lines(path)
    for i, l in enumerate(lines):
        if re.search(r"sorting", l, re.I):
            return "\n".join(lines[i:i + 7])
    hits = [l for l in lines if re.search(r"groups\s*:", l, re.I)]
    return "\n".join(hits[:6]) or "(no lines mentioning sorting or GROUPS in config.yml)"


def ask_sorting(tab_dir, group, use_popup=True):
    """Interactive step: read the sorting list from config.yml and let the user place the group.
    Returns a plan, or None to leave sorting alone. Cancelling cancels the whole action."""
    info = read_sorting(tab_dir)
    if info is None:
        notice("The sorting step was skipped: no  GROUPS:...  sorting list was found in your "
               "TAB config.yml.\n\nHere is what the config has for sorting:\n\n" + sorting_hint(tab_dir),
               use_popup)
        return None
    items = info["items"]
    if use_popup:
        r = sorting_dialog(items, group)
        if r is not None:
            if not r["ok"]:
                raise SystemExit("Cancelled.")
            return r["plan"]
    print(f'\nTab list order (top = first). Where should "{group}" go?')
    for n, name in enumerate(items, 1):
        print(f"  {n}. {name}" + ("   <- currently here" if name == group else ""))
    v = input("Number to place it above, Enter = at the end, s = don't change sorting: ").strip().lower()
    if v.startswith("s"):
        return None
    if not v:
        return ("end",)
    if v.isdigit() and 1 <= int(v) <= len(items):
        return ("before", items[int(v) - 1])
    raise SystemExit(f"'{v}' isn't a number from the list")


# ---------- actions ----------
def name_reset(value):
    """What goes after the tag so its color/bold doesn't spill onto the player's name."""
    v = (value or "f").strip().lstrip("&#")
    if v.lower() == "none":
        return ""
    if re.fullmatch(r"[0-9a-fA-F]{6}", v):
        return f"&#{v.upper()}"
    if re.fullmatch(r"[0-9a-fA-Fr]", v):
        return f"&{v.lower()}"
    raise SystemExit("--name-color must be a hex code (FFFFFF), a color letter/digit (f, 7, r) or none")


def bracketed(text, off=False):
    """Wrap the tag text in [ ] unless it already is (or brackets are turned off)."""
    t = text.strip()
    if off or (t.startswith("[") and t.endswith("]")):
        return t
    return f"[{t}]"


def backup_setting(a):
    """"none" if backups are off, a folder path if one was given, else None (next to the file)."""
    if a.no_backup:
        return "none"
    return (a.backup_dir or "").strip().strip('"') or None


def create_tag(a, p):
    if not (a.name and a.text and a.mode and a.colors):
        p.error("--name, --text, --mode and --colors are required")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", a.name):
        p.error("name may only contain letters, numbers, _ and -")

    a.text = bracketed(a.text, a.no_brackets)   # SILLYBOI -> [SILLYBOI], [VIP] stays [VIP]

    colors, main = resolve_colors(a.colors)
    if a.mode != "static" and len(colors) < 2:
        p.error(f"mode '{a.mode}' needs at least 2 colors")

    # TAB/Minecraft update in 50 ms ticks, so snap the interval to a multiple of 50
    interval = a.interval or 100
    snapped = max(50, round(interval / 50) * 50)
    if snapped != interval:
        print(f"Interval {interval} ms isn't a multiple of 50 (server tick), using {snapped} ms.")
    interval = snapped

    # pick the frame count automatically so one loop lasts about --loop-seconds
    if a.frames:
        nframes = a.frames
    else:
        nframes = round(a.loop_seconds * 1000 / interval)
        nframes = min(max(nframes, 2 * len(colors), 8), 120)
    weight = a.weight if a.weight is not None else 100

    old_block = None
    if a.mode == "static":
        prefix = code(main, a.bold) + a.text
        animated = False
    elif a.mode == "gradient":
        prefix = paint(a.text, colors, a.bold)
        animated = False
    else:
        frames = []
        for f in range(nframes):
            if a.mode == "cycle":
                frames.append(code(sample(colors, f / nframes, True), a.bold) + a.text)
            else:
                frames.append(paint(a.text, colors, a.bold, offset=f / nframes, loop=True))
        animated = True
        existed = (Path(a.tab_dir) / "animations.yml").exists()
        old_block = current_block(Path(a.tab_dir) / "animations.yml", a.name)   # for undo
        bak = write_animation(Path(a.tab_dir) / "animations.yml", a.name, frames, interval,
                              backup_setting(a))
        prefix = f"%animation:{a.name}%"
        print(f"\nWrote animation '{a.name}' ({nframes} frames, {interval} ms each = "
              f"{1000 / interval:.1f} fps, {nframes * interval / 1000:.1f}s loop) to "
              f"{Path(a.tab_dir) / 'animations.yml'} "
              f"({backup_text(bak) if existed else 'new file, nothing to back up'}).")

    if a.spaces < 0:
        p.error("--spaces can't be negative")
    prefix += " " * a.spaces + name_reset(a.name_color)   # [tag]<spaces>, then reset so the name isn't colored

    sort_msg, sort_rec = None, None
    plan = getattr(a, "sort_plan", None)
    if plan and a.group:
        try:
            sort_msg, sort_rec = apply_sorting(a.tab_dir, a.group, plan, backup_setting(a))
        except ValueError as e:
            sort_msg = f"Sorting wasn't changed: {e}."
        print("\n" + sort_msg)
    elif plan:
        sort_msg = "Sorting wasn't changed: sorting works on groups, and this tag is for a user."
        print("\n" + sort_msg)

    target = f"group {a.group}" if a.group else (f"user {a.user}" if a.user else "group <group>")
    command = f'lp {target} meta addprefix {weight} "{prefix}"'
    node = f"prefix.{weight}.{prefix}"   # what the LuckPerms web editor's node box expects
    print("\nNode for the LuckPerms web editor (paste into a new node):\n")
    print(node)
    print("\nOr run this in console / in-game:\n")
    print(command)
    changed_sort = bool(sort_msg and sort_msg.startswith("Sorting: placed"))
    if animated or changed_sort:
        print("\nThen run:  tab reload")
    else:
        print("\n(Static/gradient needs no TAB file changes - nothing was edited.)")

    undo = {"name": a.name, "animated": animated, "old_block": old_block, "tab_dir": a.tab_dir,
            "backup": backup_setting(a), "sort": sort_rec,
            "lp_command": f'lp {target} meta removeprefix {weight} "{prefix}"'}
    return {
        "undo": undo,
        "title": "Tag ready",
        "rows": [("Node for the LuckPerms editor (paste into a new node):", node, "Copy"),
                 ("Or paste this command into the console:", command, "Copy")],
        "note": "\n".join(x for x in (
            "Run  tab reload  after adding it." if (animated or changed_sort) else None,
            sort_msg) if x) or None,
    }


def delete_tag(a, p):
    if a.name and not re.fullmatch(r"[A-Za-z0-9_-]+", a.name):
        p.error("name may only contain letters, numbers, _ and -")
    weight = a.weight if a.weight is not None else 100
    target = f"group {a.group}" if a.group else (f"user {a.user}" if a.user else "group <group>")
    command = f"lp {target} meta removeprefix {weight}"
    path = Path(a.tab_dir) / "animations.yml"

    removed, bak = False, None
    if not a.name:
        status = "ok"
        message = "No TAB animation to remove (static/gradient tags don't have one)."
    elif (res := remove_animation(path, a.name, backup_setting(a)))[0]:
        removed, bak = res
        status = "ok"
        message = f"Tag '{a.name}' was deleted from TAB (animations.yml); {backup_text(bak)}."
    else:
        status = "fail"
        message = (f"No animation named '{a.name}' was found in {path}, so nothing was deleted from TAB. "
                   "Check the name.")

    print(f"\n{'Success' if status == 'ok' else 'Failed'}: {message}")
    print("\nRun this in console / in-game to remove the prefix:\n")
    print(command)
    if removed:
        print("\nThen run:  tab reload")

    note = f"Also remove the prefix in LuckPerms:  {command}"
    if removed:
        note += "\nThen run  tab reload."
    return {"title": "Tag deleted" if status == "ok" else "Delete failed",
            "status": status, "message": message, "note": note}


def sort_group(a, p):
    """Add / move a group in TAB's GROUPS sorting list without creating a tag."""
    if not a.group or not re.fullmatch(r"[A-Za-z0-9_.-]+", a.group):
        raise ValueError("enter just the LuckPerms group name (letters, numbers, _ - .)")
    msg, rec = apply_sorting(a.tab_dir, a.group, a.sort_plan, backup_setting(a))
    print("\n" + msg)
    res = {"title": "Sorting updated" if rec else "Sorting", "status": "ok", "message": msg,
           "note": "Run  tab reload  for it to take effect." if rec else None}
    if rec:
        res["undo"] = {"name": None, "animated": False, "old_block": None, "tab_dir": a.tab_dir,
                       "backup": backup_setting(a), "sort": rec, "lp_command": None}
    return res


def undo_tag(rec):
    """Reverse the last tag that was created in this session."""
    path = Path(rec["tab_dir"]) / "animations.yml"
    bd = rec["backup"]
    done, problems = [], []
    name = rec["name"]
    if rec["animated"]:
        try:
            if rec["old_block"]:
                put_block(path, name, lambda ind: rec["old_block"], bd)
                done.append(f"Put the previous '{name}' animation back in animations.yml.")
            else:
                removed, _ = remove_animation(path, name, bd)
                (done if removed else problems).append(
                    f"Removed the '{name}' animation from animations.yml." if removed else
                    f"The '{name}' animation wasn't in animations.yml any more.")
        except ValueError as e:
            problems.append(str(e))
    if rec["sort"]:
        try:
            done.append(revert_sorting(rec["tab_dir"], rec["sort"], bd))
        except ValueError as e:
            problems.append(f"Sorting not reverted: {e}.")
    if not done and not problems:
        done.append("No TAB files had been changed for this tag, so there was nothing to put back.")

    message = "\n".join(done + problems)
    note = f"Also remove the prefix in LuckPerms:  {rec['lp_command']}" if rec.get("lp_command") else ""
    if rec["animated"] or rec["sort"]:
        note = (note + "\n" if note else "") + "Then run  tab reload."
    print(f"\n{'Undone' if not problems else 'Undo had problems'}:\n{message}" + (f"\n\n{note}" if note else ""))
    return {"title": "Undone" if not problems else "Undo had problems",
            "status": "ok" if not problems else "fail", "message": message, "note": note or None}


def safely(fn, a, p):
    """Run an action; turn unexpected errors into a 'Failed' result instead of crashing."""
    try:
        return fn(a, p)
    except SystemExit:
        raise
    except Exception as e:
        msg = str(e) if isinstance(e, ValueError) else f"{type(e).__name__}: {e}"
        print(f"\nFailed: {msg}")
        return {"title": "Failed", "status": "fail", "message": msg}


# ---------- main ----------
def ask(prompt, default=None):
    d = f" [{default}]" if default is not None else ""
    v = input(f"{prompt}{d}: ").strip()
    return v or default


def backup_dialog(last=""):
    """Dialog asking where to save the backup. Returns {"ok": bool, "value": str}
    (value: "" = next to the file, "none" = no backup, else a folder path),
    or None if a window can't be opened."""
    try:
        import tkinter as tk
        from tkinter import ttk, filedialog
        root = tk.Tk()
    except Exception:
        return None

    root.title("Backup")
    root.resizable(False, False)
    root.attributes("-topmost", True)                       # come to the front once,
    root.after(400, lambda: root.attributes("-topmost", False))  # then let Browse open on top
    root.lift()
    root.focus_force()
    frm = ttk.Frame(root, padding=14)
    frm.grid()

    low = (last or "").strip().lower()
    mode = tk.StringVar(value="none" if low in ("none", "no", "off") else ("folder" if last else "next"))
    folder = tk.StringVar(value=last if mode.get() == "folder" else "")
    result = {"ok": False, "value": ""}

    ttk.Label(frm, text="Where should the backup of animations.yml be saved?",
              font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
    ttk.Radiobutton(frm, text="Next to animations.yml (default)", variable=mode,
                    value="next").grid(row=1, column=0, columnspan=3, sticky="w", pady=(10, 0))
    ttk.Radiobutton(frm, text="In this folder:", variable=mode,
                    value="folder").grid(row=2, column=0, sticky="w", pady=(6, 0))
    ttk.Entry(frm, textvariable=folder, width=50).grid(row=2, column=1, padx=6, pady=(6, 0))
    folder.trace_add("write", lambda *_: mode.set("folder") if folder.get() else None)

    def browse():
        opts = {"parent": root, "title": "Choose backup folder"}
        if folder.get().strip():
            opts["initialdir"] = folder.get().strip()
        d = filedialog.askdirectory(**opts)
        if d:
            folder.set(str(Path(d)))
            mode.set("folder")

    ttk.Button(frm, text="Browse...", command=browse).grid(row=2, column=2, pady=(6, 0))
    ttk.Radiobutton(frm, text="Don't make a backup", variable=mode,
                    value="none").grid(row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))
    msg = ttk.Label(frm, text="", foreground="#c62828")
    msg.grid(row=4, column=0, columnspan=3, sticky="w", pady=(6, 0))

    def ok(_event=None):
        m = mode.get()
        if m == "folder":
            v = folder.get().strip().strip('"')
            if not v:
                msg.config(text="Type or browse to a folder first.")
                return
            result.update(ok=True, value=v)
        elif m == "none":
            result.update(ok=True, value="none")
        else:
            result.update(ok=True, value="")
        root.destroy()

    bar = ttk.Frame(frm)
    bar.grid(row=5, column=0, columnspan=3, sticky="e", pady=(12, 0))
    ttk.Button(bar, text="OK", command=ok).grid(row=0, column=0, padx=(0, 8))
    ttk.Button(bar, text="Cancel", command=root.destroy).grid(row=0, column=1)
    root.bind("<Return>", ok)
    root.bind("<Escape>", lambda _e: root.destroy())
    root.mainloop()
    return result


GROUP_RE = re.compile(r"[A-Za-z0-9_.-]+")


def ask_group(prompt):
    """Ask for a LuckPerms group name; re-ask if it isn't one. Blank = none."""
    while True:
        v = (ask(prompt, "") or "").strip()
        if not v or GROUP_RE.fullmatch(v):
            return v or None
        if v.lower().startswith("prefix.") or "%" in v or "&" in v:
            print("That looks like a prefix, not a group. Enter just the LuckPerms group name "
                  "(for example: sillyboi), or press Enter to skip.")
        else:
            print("Group names can only use letters, numbers, _ - and . (no spaces). "
                  "Try again, or press Enter to skip.")


def ask_backup(last, use_popup=True):
    """Ask where to save the backup (dialog, or console if no window is possible).
    Cancelling the dialog cancels the whole action."""
    if use_popup:
        r = backup_dialog(last)
        if r is not None:
            if not r["ok"]:
                raise SystemExit("Cancelled.")
            return r["value"]
    hint = f"Enter = {last}" if last else "Enter = next to the file"
    v = input(f'Backup folder ({hint}, type "none" for no backup): ').strip().strip('"')
    return v or last


class Parser(argparse.ArgumentParser):
    quiet = False   # True in the interactive menu: show just the message, not the whole usage text

    def error(self, message):
        if self.quiet:
            raise SystemExit(message)
        super().error(message)


def main():
    p = Parser(description="TAB + LuckPerms tag maker")
    p.quiet = len(sys.argv) == 1
    p.add_argument("--name", help="internal tag/animation name, e.g. vip")
    p.add_argument("--text", help='tag text, e.g. "[VIP]"')
    p.add_argument("--mode", choices=["static", "gradient", "cycle", "wave"])
    p.add_argument("--colors", nargs="+",
                   help="hex codes and/or preset names, mixed freely, e.g. FF0000 00FF00 or red blue")
    p.add_argument("--list-presets", action="store_true", help="show preset color names and exit")
    p.add_argument("--interval", type=int,
                   help="ms per frame (animated only), default 100; snapped to a multiple of 50")
    p.add_argument("--frames", type=int,
                   help="frames per loop (animated only); leave out to pick automatically")
    p.add_argument("--loop-seconds", type=float, default=3.0,
                   help="target length of one full loop when frames is automatic, default 3")
    p.add_argument("--bold", action="store_true")
    p.add_argument("--no-brackets", action="store_true",
                   help="don't wrap the tag text in [ ] (brackets are added automatically by default)")
    p.add_argument("--spaces", type=int, default=2,
                   help="spaces between the tag and the player name, default 2")
    p.add_argument("--name-color", default="f",
                   help="color the player name is reset to after the tag: a hex code, a color "
                        "letter/digit (f = white, r = reset) or none. Default f")
    p.add_argument("--group", help="LuckPerms group to give the prefix to")
    p.add_argument("--user", help="LuckPerms user to give the prefix to")
    p.add_argument("--weight", type=int, default=None, help="LuckPerms prefix priority")
    p.add_argument("--delete", action="store_true",
                   help="delete a tag: remove its animation from TAB and print the LuckPerms "
                        "command that removes the prefix (use with --name, --group/--user, --weight)")
    p.add_argument("--backup-dir", help="folder to save animations.yml backups in "
                                        "(default: next to animations.yml)")
    p.add_argument("--no-backup", action="store_true", help="don't make a backup before editing")
    p.add_argument("--sort-before", metavar="GROUP",
                   help="also put --group into TAB's GROUPS sorting list (config.yml), just above this group")
    p.add_argument("--sort-end", action="store_true",
                   help="also put --group at the end of TAB's GROUPS sorting list")
    p.add_argument("--no-popup", action="store_true", help="don't show the popup window")
    p.add_argument("--tab-dir", default=DEFAULT_TAB_DIR, help="path to the TAB folder")
    base = p.parse_args()
    base.sort_plan = (("before", base.sort_before) if base.sort_before
                      else (("end",) if base.sort_end else None))
    if base.list_presets:
        list_presets()
        return

    # with command-line arguments: do one thing and exit
    if len(sys.argv) > 1:
        res = safely(delete_tag if base.delete else create_tag, base, p)
        report(res, base.no_popup, loop=False)
        return

    # no arguments: interactive menu that keeps going until you quit
    last_backup = ""
    undo_stack = []      # tags created in this session, newest last
    while True:
        a = copy.copy(base)
        try:
            print()
            action = (ask("What do you want to do? (create / delete / sort / undo / quit)", "create") or "create").lower()
            if action.startswith("q"):
                return
            if action.startswith("s"):
                a.group = ask_group("LuckPerms group to put in the tab list order, just the name e.g. sillyboi (blank to cancel)")
                a.tab_dir = ask("TAB folder", DEFAULT_TAB_DIR)
                last_backup = a.backup_dir = ask_backup(last_backup, not a.no_popup)
                if not a.group:
                    raise SystemExit("No group entered.")
                a.sort_plan = ask_sorting(a.tab_dir, a.group, not a.no_popup)
                if a.sort_plan is None:
                    print("Sorting left as it was.")
                    continue
                res = safely(sort_group, a, p)
                if res.get("undo") and res.get("status") != "fail":
                    undo_stack.append(res["undo"])
                if report(res, base.no_popup, loop=True) == "quit":
                    return
                continue
            if action.startswith("u"):
                if not undo_stack:
                    notice("Nothing to undo yet - undo only covers tags created during this session.",
                           not base.no_popup, title="Undo")
                    continue
                res = safely(lambda _a, _p: undo_tag(undo_stack.pop()), a, p)
                if report(res, base.no_popup, loop=True) == "quit":
                    return
                continue
            if action.startswith("d"):
                a.name = ask("Tag/animation name to delete (blank if it was a static/gradient tag)", "") or None
                a.group = ask_group("LuckPerms group (blank to skip)")
                if not a.group:
                    a.user = ask("LuckPerms user (blank to skip)", "") or None
                a.weight = int(ask("Prefix weight it was added with", "100"))
                a.tab_dir = ask("TAB folder", DEFAULT_TAB_DIR)
                last_backup = a.backup_dir = ask_backup(last_backup, not a.no_popup)
                res = safely(delete_tag, a, p)
            else:
                a.name = ask("Tag name (letters/numbers/_/-)")
                a.text = ask("Tag text (e.g. VIP - the [ ] are added for you)")
                a.mode = ask("Mode: static / gradient / cycle / wave", "gradient")
                list_presets()
                a.colors = (ask("Colors: hex and/or preset names, space separated (e.g. red  or  FF0000 blue)") or "").split()
                if a.mode in ("cycle", "wave"):
                    a.interval = int(ask("Frame interval in ms", "100"))
                    fr = ask("Frames per loop (blank = automatic)", "")
                    a.frames = int(fr) if fr else None
                a.bold = (ask("Bold? y/n", "n") or "n").lower().startswith("y")
                a.spaces = int(ask("Spaces between the tag and the name", "2"))
                a.group = ask_group("LuckPerms group (blank to skip)")
                if not a.group:
                    a.user = ask("LuckPerms user (blank to skip)", "") or None
                a.weight = int(ask("Prefix weight", "100"))
                a.tab_dir = ask("TAB folder", DEFAULT_TAB_DIR)
                last_backup = a.backup_dir = ask_backup(last_backup, not a.no_popup)
                if a.group:   # second-to-last step: choose where the group sorts in the tab list
                    a.sort_plan = ask_sorting(a.tab_dir, a.group, not a.no_popup)
                else:
                    notice("The sorting step was skipped because no LuckPerms group was entered.\n"
                           "Sorting works on groups - run it again and type the group name to use it.",
                           not a.no_popup)
                res = safely(create_tag, a, p)
        except SystemExit as e:  # bad input (argparse error / bad color): say so and start over
            if isinstance(e.code, str):
                print(e.code)
            print("Nothing was changed - try again.")
            continue
        except ValueError as e:
            print(f"Invalid input: {e}\nNothing was changed - try again.")
            continue

        if res.get("undo") and res.get("status") != "fail":
            undo_stack.append(res["undo"])
        if report(res, a.no_popup, loop=True) == "quit":
            return


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.")
    except Exception:
        import traceback
        traceback.print_exc()
        if len(sys.argv) == 1:  # opened by double-click: keep the error readable
            input("\nPress Enter to close...")