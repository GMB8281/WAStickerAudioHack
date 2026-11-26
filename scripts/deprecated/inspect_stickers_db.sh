#!/usr/bin/env bash
# inspect_stickers_db.sh — despeja schema + linhas do stickers.db privado
# Uso: bash inspect_stickers_db.sh ./wa_probe/databases_stickers.db
set -u
DB="${1:-./wa_probe/databases_stickers.db}"
[ -f "$DB" ] || { echo "não achei: $DB"; exit 1; }

echo "== TABELAS =="
sqlite3 "$DB" '.tables'

for t in stickers sticker_audio starred_stickers recent_stickers installed_sticker_packs; do
    echo; echo "================ $t ================"
    echo "-- schema --"
    sqlite3 "$DB" ".schema $t"
    echo "-- contagem --"
    sqlite3 "$DB" "SELECT COUNT(*) FROM $t;"
    echo "-- até 5 linhas --"
    sqlite3 "$DB" -header -column "SELECT * FROM $t LIMIT 5;"
done

echo; echo "== file_path em sticker_audio existem no disco? =="
sqlite3 "$DB" "SELECT file_path FROM sticker_audio LIMIT 20;" | while read -r p; do
    [ -n "$p" ] || continue
    if [ -f "$p" ]; then echo "EXISTE: $p ($(stat -c %s "$p") bytes)"
    else echo "sumido: $p"
    fi
done
