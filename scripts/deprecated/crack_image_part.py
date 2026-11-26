#!/usr/bin/env python3
# crack_image_part.py — brute-force do hash_of_image_part via ffmpeg (sem Pillow)
# Uso: python3 crack_image_part.py wa_probe/sound_pair/pack.webp wa_probe/sound_pair/saved.webp
import base64, hashlib, struct, subprocess, sys
from pathlib import Path

EXPECTED = 'uGcL+Wp2u/hNVZZ8DN/nA2bvY24Ny+O86yBe/7eh5cg='
META = (b'EXIF', b'XMP ', b'ICCP')

def b64sha(b): return base64.b64encode(hashlib.sha256(b).digest()).decode()

def parse_chunks(data):
    out, pos = [], 12
    while pos + 8 <= len(data):
        fourcc = data[pos:pos+4]
        size = struct.unpack('<I', data[pos+4:pos+8])[0]
        total = 8 + size + (size & 1)
        out.append((fourcc, data[pos+8:pos+8+size], data[pos:pos+total], pos))
        pos += total
    return out

def ff_pixels(path, fmt='rgba', frames=1, size=None):
    cmd = ['ffmpeg','-v','error','-i',str(path)]
    if frames: cmd += ['-frames:v',str(frames)]
    if size:   cmd += ['-vf',f'scale={size[0]}:{size[1]}']
    cmd += ['-f','rawvideo','-pix_fmt',fmt,'pipe:1']
    try: return subprocess.run(cmd, capture_output=True, check=True).stdout
    except Exception: return None

def test(path):
    data = Path(path).read_bytes()
    chunks = parse_chunks(data)
    img = [c for c in chunks if c[0] not in META]
    print(f'\n== {path} ({len(data)} bytes) ==')
    print('  chunks:', [(c[0].decode(errors="replace"), len(c[1])) for c in chunks])

    cands = {}
    body = b'WEBP' + b''.join(c[2] for c in img)
    cands['RIFF rebuild sem meta']      = b'RIFF'+struct.pack('<I',len(body))+body
    cands['chunks sem RIFF header']     = b''.join(c[2] for c in img)
    cands['payloads imagem (sem hdr)']  = b''.join(c[1] for c in img)
    for c in chunks:
        if c[0] in (b'VP8 ', b'VP8L', b'VP8X'):
            cands[c[0].decode().strip()+' payload'] = c[1]
    meta_off = [c[3] for c in chunks if c[0] in META]
    if meta_off:
        m = min(meta_off)
        cands['prefixo antes de meta']  = data[:m]
        ex = next(c for c in chunks if c[0]==b'EXIF')
        cands['original menos EXIF']    = data[:ex[3]] + data[ex[3]+len(ex[2]):]
    for fmt in ('rgba','rgb','bgra'):
        px = ff_pixels(path, fmt, 1)
        if px: cands[f'pixels {fmt} frame0'] = px
    pxall = ff_pixels(path,'rgba',None)
    if pxall: cands['pixels rgba ALL frames'] = pxall
    px64 = ff_pixels(path,'rgba',1,(64,64))
    if px64: cands['pixels rgba 64x64'] = px64

    hit = False
    for name, b in cands.items():
        h = b64sha(b)
        if h == EXPECTED:
            print(f'  ✅✅✅ {name:34}: {h}  <<< MATCH!'); hit = True
        else:
            print(f'       {name:34}: {h}')
    if not hit: print('  (nenhuma bateu nesta passada)')

for p in (sys.argv[1:] or ['wa_probe/sound_pair/pack.webp','wa_probe/sound_pair/saved.webp']):
    test(p)
