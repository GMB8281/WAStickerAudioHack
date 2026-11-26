#!/usr/bin/env python3
# inject_sound_sticker.py — v3
# Fix: push direto em /data/local/tmp (shell-writable), sem subdir/chmod.
# ⚠️ Use CONTA SECUNDÁRIA. Mexer no banco do cliente oficial viola ToS / risco de ban.
import argparse, base64, hashlib, subprocess, sys, time

PKG='com.whatsapp'; DATA=f'/data/data/{PKG}'
STK=f'{DATA}/files/Stickers'; AUD=f'{DATA}/files/SavedStickerAudio'
DB=f'{DATA}/databases/stickers.db'

def su(cmd, check=True):
    r=subprocess.run(['adb','shell','su','-c',cmd],capture_output=True,text=True)
    if check and r.returncode!=0:
        print('ERRO su:',cmd,'\n',r.stderr or r.stdout); sys.exit(1)
    return r.stdout.strip()

def push(src,dst):
    r=subprocess.run(['adb','push',src,dst],capture_output=True,text=True)
    if r.returncode!=0:
        print('ERRO adb push:',src,'->',dst,'\n',r.stderr or r.stdout); sys.exit(1)

def b64sha(b): return base64.b64encode(hashlib.sha256(b).digest()).decode()

ap=argparse.ArgumentParser()
ap.add_argument('--webp'); ap.add_argument('--opus')
ap.add_argument('--image-part-hash',default='auto')
ap.add_argument('--duration',type=int,default=5)
ap.add_argument('--dry-run',action='store_true'); ap.add_argument('--restore',action='store_true')
a=ap.parse_args()

if a.restore:
    bak=su(f'ls -t "{DB}".bak-* 2>/dev/null | head -1')
    if not bak: print('nenhum backup'); sys.exit(1)
    uidgid=su(f'stat -c "%u:%g" "{DB}"')
    su(f'am force-stop {PKG}')
    su(f'cp "{bak}" "{DB}"'); su(f'rm -f "{DB}-wal" "{DB}-shm"')
    su(f'chown {uidgid} "{DB}"')
    su(f'monkey -p {PKG} 1 >/dev/null 2>&1')
    print('restaurado de',bak); sys.exit(0)

if not a.webp or not a.opus: print('faltou --webp/--opus'); sys.exit(1)
webp=open(a.webp,'rb').read(); opus=open(a.opus,'rb').read()
H_webp=b64sha(webp); webp_fn=H_webp.replace('/','-')+'.webp'
opus_sha=hashlib.sha256(opus).digest(); opus_fn=b64sha(opus).replace('/','-')+'.opus'
img_part=H_webp if a.image_part_hash=='auto' else a.image_part_hash
ts=int(time.time()*1000)
try:
    d=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',a.opus],
                     capture_output=True,text=True,check=True).stdout.strip()
    dur=int(float(d)) or a.duration
except Exception: dur=a.duration

sql=f"""PRAGMA wal_checkpoint(TRUNCATE);
INSERT OR REPLACE INTO stickers
 (plain_file_hash,mime_type,height,width,file_path,file_size,hash_of_image_part,is_avatar,is_lottie,order_in_pack,premium)
 VALUES ('{H_webp}','image/webp',512,512,'{STK}/{webp_fn}',{len(webp)},'{img_part}',0,0,-1,0);
INSERT OR REPLACE INTO sticker_audio
 (plaintext_hash,file_sha256,file_path,mimetype,duration_seconds,file_length,waveform)
 VALUES ('{H_webp}',X'{opus_sha.hex()}','{opus_fn}','audio/ogg; codecs=opus',{dur},{len(opus)},NULL);
INSERT OR REPLACE INTO starred_stickers
 (plaintext_hash,timestamp,hash_of_image_part,mimetype,file_size,width,height,is_first_party,is_avatar,is_lottie,premium)
 VALUES ('{H_webp}',{ts},'{img_part}','image/webp',{len(webp)},512,512,0,0,0,0);
PRAGMA wal_checkpoint(TRUNCATE);
"""
print(sql)
if a.dry_run:
    print(f'[dry-run] webp→{STK}/{webp_fn}\n[dry-run] opus→{AUD}/{opus_fn}'); sys.exit(0)

# push DIRETO em /data/local/tmp (shell-writable), nomes únicos, sem subdir
P=f'/data/local/tmp/wa_inject_{ts}'
uidgid=su(f'stat -c "%u:%g" "{STK}"')
push(a.webp, P+'.webp')
push(a.opus, P+'.opus')
open('/tmp/_inject.sql','w').write(sql)
push('/tmp/_inject.sql', P+'.sql')

su(f'am force-stop {PKG}')
su(f'cp "{DB}" "{DB}.bak-{ts}"')
su(f'cp "{P}.webp" "{STK}/{webp_fn}"')
su(f'cp "{P}.opus" "{AUD}/{opus_fn}"')
su(f'chown {uidgid} "{STK}/{webp_fn}" "{AUD}/{opus_fn}"')
su(f'chmod 600 "{STK}/{webp_fn}" "{AUD}/{opus_fn}"')
su(f'sqlite3 "{DB}" < "{P}.sql"')
su(f'chown {uidgid} "{DB}" "{DB}-wal" "{DB}-shm" 2>/dev/null', check=False)
su(f'rm -f "{P}.webp" "{P}.opus" "{P}.sql"')
su(f'monkey -p {PKG} 1 >/dev/null 2>&1')
print(f'\n✅ injetado: {H_webp}\nAbra WhatsApp → figurinhas → favoritos (★) e envie. Backup: {DB}.bak-{ts}')
