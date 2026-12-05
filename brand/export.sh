#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXPORTS_DIR="${SCRIPT_DIR}/exports"

for cmd in rsvg-convert magick; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "Error: required tool '$cmd' not found in PATH." >&2
    exit 1
  fi
done

mkdir -p "${EXPORTS_DIR}"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

# GitHub Organization Avatar (512x512 PNG from App Badge)
rsvg-convert -w 512 -h 512 "${SCRIPT_DIR}/logo-badge.svg" -o "${EXPORTS_DIR}/github-avatar-512.png"

# GitHub Social Preview & Open Graph Banner (1280x640 PNG)
rsvg-convert -w 1280 -h 640 "${SCRIPT_DIR}/social-preview.svg" -o "${EXPORTS_DIR}/social-preview-1280x640.png"

# Apple Touch Icon (180x180 PNG from App Badge)
rsvg-convert -w 180 -h 180 "${SCRIPT_DIR}/logo-badge.svg" -o "${EXPORTS_DIR}/apple-touch-icon-180.png"

# Multi-resolution Favicon ICO (exact 16x16 + 32x32 layers)
rsvg-convert -w 16 -h 16 "${SCRIPT_DIR}/logo-badge.svg" -o "${TMP_DIR}/favicon-16.png"
rsvg-convert -w 32 -h 32 "${SCRIPT_DIR}/logo-badge.svg" -o "${TMP_DIR}/favicon-32.png"
magick "${TMP_DIR}/favicon-16.png" "${TMP_DIR}/favicon-32.png" "${EXPORTS_DIR}/favicon.ico"

echo "Generated brand exports in ${EXPORTS_DIR}:"
magick identify "${EXPORTS_DIR}/github-avatar-512.png" \
  "${EXPORTS_DIR}/social-preview-1280x640.png" \
  "${EXPORTS_DIR}/apple-touch-icon-180.png" \
  "${EXPORTS_DIR}/favicon.ico"
