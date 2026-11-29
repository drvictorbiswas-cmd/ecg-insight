#!/usr/bin/env bash
# Fetch the PTB-XL 1.0.3 archive and extract ONLY what the evaluation needs:
# the 100 Hz low-resolution records (24 KB each) plus the metadata CSVs.
# Data lives in /tmp so it never enters the chat checkpoint.
set -euo pipefail

ZIP=/tmp/ptbxl-1.0.3.zip
DEST=/tmp/ptbxl
URL=https://physionet-open.s3.amazonaws.com/ptb-xl/ptb-xl-1.0.3.zip

mkdir -p /tmp
if [ ! -s "$ZIP" ]; then
  echo "[fetch] downloading $URL"
  curl -fL --retry 3 --retry-delay 2 -o "$ZIP" "$URL"
fi
echo "[fetch] archive size: $(du -h "$ZIP" | cut -f1)"

rm -rf "$DEST"
mkdir -p "$DEST"
echo "[fetch] top-level entries:"
unzip -l "$ZIP" | head -8

# Root prefix inside the archive is discovered, not assumed.
ROOT=$(unzip -Z1 "$ZIP" | head -1 | cut -d/ -f1)
echo "[fetch] archive root: $ROOT"
unzip -q -o "$ZIP" "${ROOT}/records100/*" "${ROOT}/*.csv" -d "$DEST"
echo "[fetch] extracted:"
du -sh "$DEST"
find "$DEST" -maxdepth 2 -name '*.csv' | head
find "$DEST" -name '*_lr.dat' | wc -l
echo "[fetch] done"
