"""Generate the original WU hard-drive and growth-curve artwork."""
import pathlib
import struct
import zlib

ROOT = pathlib.Path(__file__).resolve().parent


def distance(x, y, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    along = min(1, max(0, ((x-a[0])*dx + (y-a[1])*dy) / (dx*dx + dy*dy)))
    return ((x-a[0]-along*dx)**2 + (y-a[1]-along*dy)**2)**.5


def pixel(x, y):
    if (max(9-x, 0, x-57)**2 + max(16-y, 0, y-48)**2) > 49:
        return (0, 0, 0, 0)
    if (x-11)**2 + (y-44)**2 < 7 or (x-19)**2 + (y-44)**2 < 7:
        return (136, 242, 208, 255)
    curve = [(11,35), (23,26), (33,30), (51,15), (51,24)]
    if min(distance(x, y, a, b) for a, b in zip(curve, curve[1:])) < 1.9 or distance(x,y,(42,15),(51,15)) < 1.9:
        return (255, 255, 255, 255)
    return (7, 96, 171, 255)


def png(n):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind+data))
    rows = b"".join(b"\0" + bytes(c for x in range(n)
                                  for c in pixel((x+.5)*64/n, (y+.5)*64/n)) for y in range(n))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", n,n,8,6,0,0,0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def make():
    sizes = (16, 32, 48, 256)
    offset = 6 + len(sizes)*16
    header = bytearray(struct.pack("<3H",0,1,len(sizes)))
    images = []
    for size in sizes:
        image = png(size)
        header.extend(struct.pack("<4B2H2I",size%256,size%256,0,0,1,32,len(image),offset))
        offset += len(image)
        images.append(image)
    (ROOT / "wu.ico").write_bytes(header+b"".join(images))
    (ROOT / "wu.png").write_bytes(images[1])


if __name__ == "__main__":
    make()
