"""Run this next to main.py:  python patch_main.py
Makes a backup (main.py.bak) and applies 3 small web fixes."""
import shutil
from pathlib import Path

p = Path("main.py")
src = p.read_text(encoding="utf-8").replace("\r\n", "\n")

edits = [
    (
        "if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):",
        "if (not WEB) and (e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE)):",
    ),
    (
        "    h = (BUDGET / aspect) ** 0.5\n    return max(56, int(h * aspect // CW)), max(36, int(h // CH))",
        "    budget = BUDGET * (0.55 if (WEB and min(win_w, win_h) < 700) else 1.0)\n"
        "    h = (budget / aspect) ** 0.5\n"
        "    return max(30, int(h * aspect // CW)), max(24, int(h // CH))",
    ),
    (
        "t += min(dt, 1 / 15)",
        "t += min(dt, 0.25 if WEB else 1 / 15)",
    ),
]

for old, new in edits:
    if new in src:
        continue  # already patched
    if old not in src:
        raise SystemExit("Patch failed: this line was not found in main.py:\n" + old)
    src = src.replace(old, new, 1)

shutil.copy(p, "main.py.bak")
p.write_text(src, encoding="utf-8")
print("Done. Backup saved as main.py.bak")