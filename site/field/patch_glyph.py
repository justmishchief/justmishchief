"""Run next to main.py:  python patch_glyph.py
Fixes the 'solid boxes instead of letters' bug in the browser.
Backup: main.py.glyphbak"""
import shutil
from pathlib import Path

p = Path("main.py")
src = p.read_text(encoding="utf-8").replace("\r\n", "\n")

if "s.fill((0, 0, 0))" in src:
    raise SystemExit("Already patched.")

edits = [
    (
        "            s = pygame.Surface((cw, ch), pygame.SRCALPHA)\n"
        "            g = font.render(chr(code), True, (255, 255, 255))\n",
        "            s = pygame.Surface((cw, ch))\n"
        "            s.fill((0, 0, 0))\n"
        "            g = font.render(chr(code), True, (255, 255, 255), (0, 0, 0))\n",
    ),
    (
        "self.art.blit(g_copy, (c * cw, r * ch))",
        "self.art.blit(g_copy, (c * cw, r * ch), special_flags=pygame.BLEND_ADD)",
    ),
    (
        "self.art.blit(g_copy, (int(hx - cw / 2), int(hy - ch / 2)))",
        "self.art.blit(g_copy, (int(hx - cw / 2), int(hy - ch / 2)), special_flags=pygame.BLEND_ADD)",
    ),
    (
        "self.art.blit(g_copy, (int(sx - cw / 2), int(sy - ch / 2)))",
        "self.art.blit(g_copy, (int(sx - cw / 2), int(sy - ch / 2)), special_flags=pygame.BLEND_ADD)",
    ),
]

for old, new in edits:
    if old not in src:
        raise SystemExit("Patch failed, this part was not found in main.py:\n" + old)
    src = src.replace(old, new, 1)

shutil.copy(p, "main.py.glyphbak")
p.write_text(src, encoding="utf-8")
print("Done. Backup saved as main.py.glyphbak")