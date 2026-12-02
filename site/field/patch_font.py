"""Run next to main.py:  python patch_font.py
Replaces load_font() with a version that detects broken (box) glyphs
and falls back to pygame's built-in font. Backup: main.py.fontbak"""
import shutil
from pathlib import Path

p = Path("main.py")
src = p.read_text(encoding="utf-8").replace("\r\n", "\n")

old = """def load_font(px):
    if os.path.exists(FONT_FILE):
        return pygame.font.Font(FONT_FILE, px)
    return pygame.font.SysFont(MONO, px)
"""

new = '''def _glyph_ok(font):
    # Broken fonts draw the same empty box for every character.
    try:
        a = font.render("A", True, (255, 255, 255))
        b = font.render("i", True, (255, 255, 255))
        if a.get_width() < 2 or b.get_width() < 1:
            return False
        same = a.get_size() == b.get_size() and pygame.image.tostring(a, "RGBA") == pygame.image.tostring(b, "RGBA")
        return not same
    except Exception:
        return False


def load_font(px):
    if os.path.exists(FONT_FILE):
        try:
            f = pygame.font.Font(FONT_FILE, px)
            if _glyph_ok(f):
                return f
        except Exception:
            pass
    if not WEB:
        try:
            f = pygame.font.SysFont(MONO, px)
            if _glyph_ok(f):
                return f
        except Exception:
            pass
    return pygame.font.Font(None, px + 2)
'''

if "_glyph_ok" in src:
    raise SystemExit("Already patched.")
if old not in src:
    raise SystemExit("Patch failed: load_font() not found in main.py (file changed?)")

shutil.copy(p, "main.py.fontbak")
p.write_text(src.replace(old, new, 1), encoding="utf-8")
print("Done. Backup saved as main.py.fontbak")