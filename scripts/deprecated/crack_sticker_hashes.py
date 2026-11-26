#!/usr/bin/env python3
# crack_sticker_hashes.py — verifica as relações de hash do sound sticker
# Uso: python3 crack_sticker_hashes.py ./wa_probe/sound_pair
import base64, hashlib, struct, sys
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    Image = None
    print("AVISO: Pillow ausente — hipótese de pixels será pulada. Instale: python3 -m pip install --user Pillow")

EXPECTED_IMG  = 'uGcL+Wp2u/hNVZZ8DN/nA2bvY24Ny+O86yBe/7eh5cg='   # hash_of_image_part
EXPECTED_OPUS = '6+7zsqMB8pirFrcxWMJwXFN+f+ZOu1bIEx65aSqtbk0='   # nome do .opus

def b64sha(b): return base64.b64encode(hashlib.sha256(b).digest()).decode()

def strip_chunks(data, drop):
    """Remove chunks RIFF cujo FourCC está em 'drop' e reconstrói o RIFF."""
    if data[:4] != b'RIFF' or data[8:12] != b'WEBP':
        return None
    out = bytearray(b'WEBP')
    pos = 12
    while pos + 8 <= len(data):
        fourcc = data[pos:pos+4]
        size = struct.unpack('<I', data[pos+4:pos+8])[0]
        total = 8 + size + (size & 1)
        if fourcc not in drop:
            out += data[pos:pos+total]
        pos += total
    return b'RIFF' + struct.pack('<I', len(out)) + bytes(out)

def analyze_webp(path, expected_plain):
    p = Path(path)
    if not p.exists():
        print(f"\n== {path}: NÃO ENCONTRADO =="); return
    data = p.read_bytes()
    print(f"\n== {path} ({len(data)} bytes) ==")
    fh = b64sha(data)
    print(f"  plaintext_hash esperado : {expected_plain}")
    print(f"  sha256(arquivo)         : {fh}   {'✅ BATE' if fh==expected_plain else '❌'}")
    if Image:
        im = Image.open(p).convert('RGBA')
        print(f"  dimensões reais         : {im.size}")
        ph = b64sha(im.tobytes())
        print(f"  sha256(pixels RGBA)     : {ph}   {'✅ = hash_of_image_part' if ph==EXPECTED_IMG else '❌'}")
    for drop in ({b'EXIF'}, {b'EXIF', b'XMP ', b'ICCP'}):
        s = strip_chunks(data, drop)
        if s:
            h = b64sha(s)
            tag = ','.join(x.decode().strip() for x in drop)
            print(f"  sha256(sem {tag:14}) : {h}   {'✅ = hash_of_image_part' if h==EXPECTED_IMG else '❌'}")

def analyze_opus(path):
    p = Path(path)
    if not p.exists():
        print(f"\n== {path}: NÃO ENCONTRADO =="); return
    data = p.read_bytes()
    h = b64sha(data)
    print(f"\n== {path} ({len(data)} bytes) ==")
    print(f"  nome esperado (sha256)  : {EXPECTED_OPUS}")
    print(f"  sha256(arquivo)         : {h}   {'✅ BATE' if h==EXPECTED_OPUS else '❌'}")

if __name__ == '__main__':
    d = Path(sys.argv[1] if len(sys.argv) > 1 else './wa_probe/sound_pair')
    analyze_webp(d/'pack.webp',  '6szwhi3dL79mxBSi7r3GCmq5HHNLC1FV2ItEvyCq1Hk=')
    analyze_webp(d/'saved.webp', 'HSxe/si17SPFVGCtA94V04Me4QRqprmXTD1dvymxytc=')
    analyze_opus(d/'audio.opus')
