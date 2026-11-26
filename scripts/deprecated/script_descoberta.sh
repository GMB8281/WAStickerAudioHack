#!/usr/bin/env bash
# dump_sound_stickers.sh — localiza o áudio privado e despeja os sound stickers reais
# Uso: bash dump_sound_stickers.sh ./wa_probe/databases_stickers.db
set -u
DB="${1:-./wa_probe/databases_stickers.db}"
PKG=com.whatsapp

echo "== 1) Onde estão os .opus privados? =="
adb shell su -c "find /data/data/$PKG/files -name '*.opus' 2>/dev/null"

echo; echo "== 2) sticker_audio (chaves + arquivo) =="
sqlite3 -line "$DB" "SELECT plaintext_hash, file_path, mimetype, duration_seconds, file_length FROM sticker_audio;"

echo; echo "== 3) As figurinhas donas desses áudios, em cada tabela =="
sqlite3 "$DB" "SELECT plaintext_hash FROM sticker_audio;" | while IFS= read -r h; do
    [ -n "$h" ] || continue
    echo "---- hash: $h"
    echo "[stickers]"
    sqlite3 -line "$DB" "SELECT plain_file_hash, file_path, mime_type, file_size, hash_of_image_part, sticker_pack_id, is_lottie FROM stickers WHERE plain_file_hash='$h';"
    echo "[starred_stickers]"
    sqlite3 -line "$DB" "SELECT plaintext_hash, mimetype, file_size, width, height, hash_of_image_part, is_lottie FROM starred_stickers WHERE plaintext_hash='$h';"
    echo "[recent_stickers]"
    sqlite3 -line "$DB" "SELECT plaintext_hash, mimetype, file_size, width, height, hash_of_image_part, is_lottie FROM recent_stickers WHERE plaintext_hash='$h';"
done

echo; echo "== 4) Puxando os .opus reais =="
adb shell su -c "find /data/data/$PKG/files -name '*.opus' -exec cp {} /data/local/tmp/wa_probe/pull/ \;" 2>/dev/null
adb shell su -c "chmod 644 /data/local/tmp/wa_probe/pull/*.opus" 2>/dev/null
adb pull /data/local/tmp/wa_probe/pull ./wa_probe 2>/dev/null
echo "→ ouça: ffprobe ./wa_probe/pull/*.opus  (é o áudio da figurinha que você caçava desde o início)"

echo; echo "== 5) prefs de sticker (podem revelar o diretório do áudio) =="
cat ./wa_probe/shared_prefs_stickers.xml 2>/dev/null
echo
cat ./wa_probe/shared_prefs_pref_sticker_shared_file.xml 2>/dev/null
