#!/system/bin/sh
# wa_root_sticker_probe.sh — roda NO celular com root (mksh/toybox compatível).
#
#   adb push wa_root_sticker_probe.sh /data/local/tmp/
#   adb shell su -c 'sh /data/local/tmp/wa_root_sticker_probe.sh 5'
#   adb pull /data/local/tmp/wa_probe/pull ./wa_probe
#
# Antes de rodar: receba um sound sticker, toque o som, favorite e reenvie pela bandeja.

MIN="${1:-5}"
BASE=/data/data/com.whatsapp
OUT=/data/local/tmp/wa_probe
PULL="$OUT/pull"
mkdir -p "$PULL"

echo "== Modificados nos últimos $MIN min (files/ + databases/) =="
find "$BASE/files" "$BASE/databases" -type f -mmin "-$MIN" \
    -exec stat -c '%Y|%s|%n' {} + 2>/dev/null | sort -rn > "$OUT/recent.txt"
cat "$OUT/recent.txt"

echo
echo "== Copiando recentes + bancos de sticker para $PULL =="
while IFS='|' read -r mt sz path; do
    [ -f "$path" ] || continue
    # pula arquivos gigantes que não sejam de sticker (msgstore.db etc.)
    case "$path" in
        *sticker*) ;;
        *) [ "$sz" -gt 52428800 ] && continue ;;
    esac
    rel="${path#$BASE/}"
    enc=$(echo "$rel" | tr '/' '_')
    cp "$path" "$PULL/$enc" 2>/dev/null
done < "$OUT/recent.txt"

find "$BASE" -type f -iname '*sticker*' 2>/dev/null | while read -r path; do
    rel="${path#$BASE/}"
    enc=$(echo "$rel" | tr '/' '_')
    cp "$path" "$PULL/$enc" 2>/dev/null
done
chmod -R 755 "$OUT" 2>/dev/null

echo
echo "== Schema dos bancos de sticker =="
if command -v sqlite3 >/dev/null 2>&1; then
    for db in "$PULL"/*sticker*.db*; do
        [ -f "$db" ] || continue
        echo "--- $(basename "$db")"
        sqlite3 "$db" '.tables'
        sqlite3 "$db" '.schema' > "$PULL/schema_$(basename "$db").sql" 2>/dev/null
        grep -i -E 'audio|opus|sound' "$PULL/schema_$(basename "$db").sql" || echo "(sem coluna audio/sound neste)"
    done
else
    echo "(sqlite3 ausente no device — faça o adb pull e inspecione no PC)"
fi

echo
echo "Pronto. No PC:  adb pull $PULL ./wa_probe"
