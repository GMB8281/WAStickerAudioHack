#!/usr/bin/env python3
# inject_sticker_pack.py — v5
# • Rotação de hash SEMPRE ativa (implícita): cada webp ganha EXIF/nonce único.
# • --sticker aceita VÁRIAS figurinhas de uma vez (pares webp opus).
# • --replace ressicroniza um pack existente (remove membros antigos).
# • Sem --replace, apenas ADICIONA ao pack (ordem continua do fim).
# ⚠️ Use CONTA SECUNDÁRIA. Mexer no banco oficial viola ToS / risco de ban.
import argparse, base64, hashlib, struct, subprocess, sys, time, uuid, zlib, json, os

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
        print('ERRO push:',src,'->',dst,'\n',r.stderr or r.stdout); sys.exit(1)
def b64sha(b): return base64.b64encode(hashlib.sha256(b).digest()).decode()
def q(s): return str(s).replace("'","''")
def solid_png(w,h,rgba):
    def chunk(t,d):
        return struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d)&0xffffffff)
    raw=b''.join(b'\x00'+bytes(rgba)*w for _ in range(h))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,6,0,0,0))
            +chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b''))
def query_db(sql,tag):
    loc=f'/tmp/wa_q_{tag}.sql'; rem=f'/data/local/tmp/wa_q_{tag}.sql'
    open(loc,'w').write(sql.rstrip()+';\n'); push(loc,rem)
    out=su(f'sqlite3 "{DB}" < "{rem}"',check=False)
    su(f'rm -f "{rem}"',check=False); return out

# ---------- rotação de hash: reescreve/injeta EXIF com nonce ----------
def make_chunk(fourcc,payload):
    pad=b'\x00' if len(payload)&1 else b''
    return fourcc+struct.pack('<I',len(payload))+payload+pad
def build_exif(json_str):
    s=json_str.encode()+b'\x00'; n=len(s)
    b=bytearray(); b+=b'II'; b+=struct.pack('<H',42); b+=struct.pack('<I',8)
    b+=struct.pack('<H',1); b+=struct.pack('<H',0x010E); b+=struct.pack('<H',2)
    b+=struct.pack('<I',n)
    if n<=4: b+=s+b'\x00'*(4-n)
    else: b+=struct.pack('<I',26)
    b+=struct.pack('<I',0)
    if n>4: b+=s
    return bytes(b)
def build_exif_payload(name,publisher):
    meta={"sticker-pack-id":str(uuid.uuid4()),"sticker-pack-name":name or "",
          "sticker-pack-publisher":publisher or "","nonce":os.urandom(8).hex()}
    return build_exif(json.dumps(meta,ensure_ascii=False))
def uniquify_webp(data,name='',publisher=''):
    if data[:4]!=b'RIFF' or data[8:12]!=b'WEBP': raise ValueError('webp inválido (não é RIFF/WEBP)')
    pos=12; body=bytearray(b'WEBP'); done=False
    payload=build_exif_payload(name,publisher)
    while pos+8<=len(data):
        fourcc=data[pos:pos+4]; size=struct.unpack('<I',data[pos+4:pos+8])[0]
        total=8+size+(size&1)
        if fourcc==b'EXIF': body+=make_chunk(b'EXIF',payload); done=True
        else: body+=data[pos:pos+total]
        pos+=total
    if not done: body+=make_chunk(b'EXIF',payload)
    return b'RIFF'+struct.pack('<I',len(body))+bytes(body)

ap=argparse.ArgumentParser()
ap.add_argument('--name'); ap.add_argument('--publisher',default='')
ap.add_argument('--tray'); ap.add_argument('--emoji',default='')
ap.add_argument('--pack-id',default=None)
ap.add_argument('--sticker',nargs='+',action='append',metavar='FILE',default=[],
                help='pares webp opus; pode repetir a flag ou listar vários de uma vez')
ap.add_argument('--replace',action='store_true',help='com --pack-id: remove membros antigos e ressincroniza')
ap.add_argument('--list',action='store_true'); ap.add_argument('--dry-run',action='store_true')
a=ap.parse_args()
ts=int(time.time()*1000)

if a.list:
    su(f'am force-stop {PKG}')
    print(query_db("SELECT installed_id||'  |  '||installed_name||'  |  '||COALESCE(installed_publisher,'') FROM installed_sticker_packs ORDER BY installed_name",'l1'))
    print('\nfigurinhas por pack:')
    print(query_db("SELECT COALESCE(sticker_pack_id,'(sem pack)')||'  ->  '||COUNT(*) FROM stickers GROUP BY sticker_pack_id",'l2'))
    su(f'monkey -p {PKG} 1 >/dev/null 2>&1'); sys.exit(0)

# ---------- coleta e validação dos pares ----------
flat=[]
for g in a.sticker: flat.extend(g)
if not a.name or not flat:
    print('faltou --name e/ou --sticker WEBP OPUS [...]'); sys.exit(1)
if len(flat)%2!=0:
    print('ERRO: número ímpar de arquivos em --sticker. Esperado pares: webp opus webp opus ...'); sys.exit(1)
pairs=[(flat[i],flat[i+1]) for i in range(0,len(flat),2)]

pid=a.pack_id or str(uuid.uuid4())
tray=open(a.tray,'rb').read() if a.tray else solid_png(64,64,(255,200,0,255))
items=[]; concat=b''; total=len(tray); animated=0
for i,(w,o) in enumerate(pairs):
    wb=open(w,'rb').read(); ob=open(o,'rb').read()
    if wb[:4]!=b'RIFF' or wb[8:12]!=b'WEBP': print(f'ERRO: {w} não é WebP válido'); sys.exit(1)
    if ob[:4]!=b'OggS':                    print(f'ERRO: {o} não é Ogg/Opus (esperado p/ áudio)'); sys.exit(1)
    wb=uniquify_webp(wb,a.name,a.publisher)              # rotação de hash (sempre)
    H=b64sha(wb); fn=H.replace('/','-')+'.webp'
    ofn=b64sha(ob).replace('/','-')+'.opus'
    concat+=wb; total+=len(wb)+len(ob); animated|=(b'ANIM' in wb)
    try:
        d=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',o],
                         capture_output=True,text=True,check=True).stdout.strip(); dur=int(float(d)) or 5
    except Exception: dur=5
    items.append((H,fn,wb,ofn,ob,len(wb),len(ob),dur,i))
imgdata=base64.b64encode(hashlib.sha256(concat).hexdigest().encode()).decode()

def build_sql(base):
    sql=f"""PRAGMA wal_checkpoint(TRUNCATE);
INSERT OR REPLACE INTO installed_sticker_packs
 (installed_id,installed_name,installed_publisher,installed_description,installed_size,
  installed_image_data_hash,installed_tray_image_id,installed_tray_image_preview_id,
  installed_animated_pack,installed_is_avatar_pack,installed_lottie_pack,installed_pack_type,
  is_created_by_me,installed_premium_pack)
 VALUES ('{q(pid)}','{q(a.name)}','{q(a.publisher)}','',{total},'{imgdata}','{STK}/{pid}.png','',{int(animated)},0,0,'user_created',1,0);
"""
    if a.replace and a.pack_id:
        sql+=f"DELETE FROM stickers WHERE sticker_pack_id='{q(pid)}';\n"
    for H,fn,wb,ofn,ob,sz,osz,dur,i in items:
        sql+=f"""INSERT OR REPLACE INTO stickers
 (plain_file_hash,mime_type,height,width,sticker_pack_id,file_path,file_size,hash_of_image_part,is_avatar,is_lottie,order_in_pack,premium,emojis)
 VALUES ('{H}','image/webp',512,512,'{q(pid)}','{STK}/{fn}',{sz},'{H}',0,0,{base+i},0,'{q(a.emoji)}');
INSERT OR REPLACE INTO sticker_audio
 (plaintext_hash,file_sha256,file_path,mimetype,duration_seconds,file_length,waveform)
 VALUES ('{H}',X'{hashlib.sha256(ob).hexdigest()}','{ofn}','audio/ogg; codecs=opus',{dur},{osz},NULL);
"""
    return sql+"PRAGMA wal_checkpoint(TRUNCATE);\n"

if a.dry_run:
    print(build_sql(0)); print(f'[dry-run] pack {pid} com {len(items)} figurinha(s)'); sys.exit(0)

su(f'am force-stop {PKG}')
base=0
if a.pack_id and not a.replace:
    out=query_db(f"SELECT COALESCE(MAX(order_in_pack),-1)+1 FROM stickers WHERE sticker_pack_id='{q(pid)}'",'ord')
    try: base=int(out.strip().splitlines()[0])
    except Exception: base=0
sql=build_sql(base)

P=f'/data/local/tmp/wa_pack_{ts}'
uidgid=su(f'stat -c "%u:%g" "{STK}"')
su(f'cp "{DB}" "{DB}.bak-{ts}"')
open('/tmp/_tray.png','wb').write(tray); push('/tmp/_tray.png',P+'.png')
for k,(H,fn,wb,ofn,ob,sz,osz,dur,i) in enumerate(items):
    open(f'/tmp/_w{k}','wb').write(wb); push(f'/tmp/_w{k}',P+f'.w{k}')
    open(f'/tmp/_o{k}','wb').write(ob); push(f'/tmp/_o{k}',P+f'.o{k}')
open('/tmp/_pack.sql','w').write(sql); push('/tmp/_pack.sql',P+'.sql')
su(f'cp "{P}.png" "{STK}/{pid}.png"')
for k,(H,fn,wb,ofn,ob,sz,osz,dur,i) in enumerate(items):
    su(f'cp "{P}.w{k}" "{STK}/{fn}"'); su(f'cp "{P}.o{k}" "{AUD}/{ofn}"')
    su(f'chown {uidgid} "{STK}/{fn}" "{AUD}/{ofn}"'); su(f'chmod 600 "{STK}/{fn}" "{AUD}/{ofn}"')
su(f'chown {uidgid} "{STK}/{pid}.png"'); su(f'chmod 600 "{STK}/{pid}.png"')
su(f'sqlite3 "{DB}" < "{P}.sql"')
su(f'chown {uidgid} "{DB}" "{DB}-wal" "{DB}-shm" 2>/dev/null',check=False)
su(f'rm -f "{P}".*')
su(f'monkey -p {PKG} 1 >/dev/null 2>&1')
modo='ressincronizado' if (a.replace and a.pack_id) else ('estendido' if a.pack_id else 'criado')
print(f'\n✅ pack "{a.name}" ({pid}) {modo} com {len(items)} figurinha(s) [hash girado]. Backup: {DB}.bak-{ts}')