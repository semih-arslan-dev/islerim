"""islerim.ico üretir (yalnızca standart kütüphane)."""
import math, os, struct, zlib
def seg(px, py, ax, ay, bx, by):
    t = max(0, min(1, ((px-ax)*(bx-ax)+(py-ay)*(by-ay))/((bx-ax)**2+(by-ay)**2)))
    return math.hypot(px-ax-t*(bx-ax), py-ay-t*(by-ay))
def png(n):
    rows = b""
    for y in range(n):
        rows += b"\0"
        for x in range(n):
            u, v = (x+.5)/n, (y+.5)/n
            dx, dy = max(abs(u-.5)-.26, 0), max(abs(v-.5)-.26, 0)
            kutu = max(0, min(1, (.21-math.hypot(dx, dy))*n+.5))
            d = min(seg(u, v, .27, .40, .37, .50), seg(u, v, .37, .50, .55, .29))-.05
            d = min(d, seg(u, v, .66, .40, .74, .40)-.04, seg(u, v, .28, .70, .74, .70)-.04)
            m = max(0, min(1, -d*n+.5))
            c = [round(a+(255-a)*m) for a in (40, 85, 184)]
            rows += bytes(c+[round(kutu*255)])
    ch = lambda t, d: struct.pack(">I", len(d))+t+d+struct.pack(">I", zlib.crc32(t+d))
    return b"\x89PNG\r\n\x1a\n"+ch(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))+ch(b"IDAT", zlib.compress(rows, 9))+ch(b"IEND", b"")
bs = [(n, png(n)) for n in (16, 24, 32, 48, 64, 256)]
off, h, b = 6+16*len(bs), struct.pack("<HHH", 0, 1, len(bs)), b""
for n, d in bs:
    h += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(d), off+len(b)); b += d
open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "islerim.ico"), "wb").write(h+b)
