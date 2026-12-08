#!/usr/bin/env bash
# Baut Handbücher im S2A-Layout aus Markdown: PDF über Pandoc + Typst,
# optional DOCX und XWiki.
#
#   build.sh docs/handbuch/benutzer/handbuch.md [weitere.md ...]
#
# Umgebungsvariablen (alle optional):
#   OUT=build/handbuch        Ausgabeordner
#   FORMATS="pdf docx"        pdf, docx, xwiki
#   VERSION=1.2.3             sonst aus metadata.yaml / YAML-Kopf, sonst leer
#   METADATA=pfad.yaml        sonst metadata.yaml neben der .md bzw. eine Ebene höher
#   NAME=Dateiname            Ausgabename ohne Endung (nur bei einer .md sinnvoll)
#   TEMPLATE_DIR=pfad         eigene Kopie von assets/ (z. B. im Projekt eingecheckt)
#   LOGO / LOGO_DARK          eigenes Logo fürs Deckblatt (hell auf Navy) / Kopfzeile
#
# Benötigt nur Docker (Pandoc und Typst laufen als Images) und ImageMagick für
# Bild-Platzhalter. Fehlende Bilder werden als grauer Platzhalter in OUT
# erzeugt, nie im Quellordner.
set -euo pipefail

PANDOC_IMAGE="${PANDOC_IMAGE:-pandoc/core:3.6}"
TYPST_IMAGE="${TYPST_IMAGE:-ghcr.io/typst/typst:v0.13.1}"
FORMATS="${FORMATS:-pdf docx}"
SKILL="$(cd "$(dirname "$0")" && pwd)"
TPL="$(cd "${TEMPLATE_DIR:-$SKILL/../docs/handbuch/vorlage}" && pwd)"
OUT="$(mkdir -p "${OUT:-build/handbuch}" && cd "${OUT:-build/handbuch}" && pwd)"
STAND="$(date +%d.%m.%Y)"
# Version: VERSION=..., sonst aus pyproject.toml (die Version steht nicht in metadata.yaml)
if [ -z "${VERSION:-}" ]; then
  VERSION="$(sed -n '/^\[project\]/,/^\[/{s/^version *= *"\(.*\)"/\1/p}' "$SKILL/../pyproject.toml" | head -1)"
  export VERSION
fi

if [ $# -eq 0 ]; then
  sed -n '2,/^set -e/p' "$0" | sed '$d; s/^# \{0,1\}//'
  exit 1
fi

# Logo: Standard ist das offizielle S2A-Logo (assets/s2a-logo-invertiert.svg für
# das Navy-Deckblatt, assets/s2a-logo-normal.svg für die weiße Kopfzeile).
LOGO="${LOGO:-$TPL/s2a-logo-invertiert.svg}"
LOGO_DARK="${LOGO_DARK:-$TPL/s2a-logo-normal.svg}"
mkdir -p "$OUT/assets"
cp "$LOGO" "$OUT/assets/logo-white.svg"
cp "$LOGO_DARK" "$OUT/assets/logo-dark.svg"

for md in "$@"; do
  md="$(cd "$(dirname "$md")" && pwd)/$(basename "$md")"
  src="$(dirname "$md")"
  stem="$(basename "$md" .md)"
  case "$stem" in handbuch|index|README) stem="$(basename "$src")" ;; esac

  meta="${METADATA:-}"
  if [ -z "$meta" ]; then
    for cand in "$src/metadata.yaml" "$src/../metadata.yaml"; do
      [ -f "$cand" ] && { meta="$cand"; break; }
    done
  fi
  # Pandoc sieht nur /src; metadata.yaml liegt evtl. eine Ebene höher.
  [ -n "$meta" ] && cp "$meta" "$OUT/.metadata.yaml"

  # Referenzierte lokale Bilder nach OUT kopieren (Typst kompiliert in OUT),
  # gesucht neben der .md und eine Ebene höher (docs/handbuch/bilder/),
  # fehlende als Platzhalter erzeugen. Pfade mit ../ werden nicht unterstützt.
  grep -oE '!\[[^]]*\]\([^)[:space:]]+' "$md" | sed -E 's/^.*\(//' |
    grep -vE '^(https?:|/|\.\./)' | sort -u |
    while read -r img; do
      mkdir -p "$(dirname "$OUT/$img")"
      if [ -f "$src/$img" ]; then
        cp "$src/$img" "$OUT/$img"
      elif [ -f "$src/../$img" ]; then
        cp "$src/../$img" "$OUT/$img"
      else
        convert -size 1600x900 xc:'#e5e7eb' -gravity center -fill '#6b7280' \
          -pointsize 48 -annotate 0 "Bild fehlt\n$(basename "$img")" "$OUT/$img"
        echo "  Platzhalter: $img"
      fi
    done

  args=(/src/"$(basename "$md")" -M stand="$STAND")
  [ -n "$meta" ] && args+=(--metadata-file=/out/.metadata.yaml)
  [ -n "${VERSION:-}" ] && args+=(-M version="$VERSION")

  # Version aus den Metadaten für den Dateinamen
  ver="${VERSION:-$(cat "$md" ${meta:+"$meta"} | grep -m1 -E '^version:' |
    sed -E 's/^version:[[:space:]]*"?([^"]*)"?.*/\1/' || true)}"
  name="${NAME:-$stem${ver:+-$ver}}"

  run_pandoc() {
    docker run --rm -u "$(id -u):$(id -g)" \
      -v "$src:/src:ro" -v "$OUT:/out" -v "$TPL:/tpl:ro" -w /src \
      --entrypoint pandoc "$PANDOC_IMAGE" --resource-path=/out:/src "$@"
  }

  for fmt in $FORMATS; do
    case "$fmt" in
      pdf)
        run_pandoc "${args[@]}" --template=/tpl/handbuch.typst -t typst \
          -o "/out/$name.typ"
        docker run --rm -u "$(id -u):$(id -g)" \
          -v "$OUT:/out" -v "$TPL/fonts:/fonts:ro" -w /out \
          --entrypoint typst "$TYPST_IMAGE" compile --root /out \
          --font-path /fonts --ignore-system-fonts "$name.typ" "$name.pdf"
        echo "→ $OUT/$name.pdf" ;;
      docx)
        refdoc=()
        [ -f "$TPL/reference.docx" ] && refdoc=(--reference-doc=/tpl/reference.docx)
        run_pandoc "${args[@]}" "${refdoc[@]}" -M date="${ver:+Version $ver · }Stand $STAND" \
          --toc --toc-depth=2 --number-sections -o "/out/$name.docx"
        echo "→ $OUT/$name.docx" ;;
      xwiki)
        run_pandoc "${args[@]}" -t xwiki -o "/out/$name.xwiki"
        echo "→ $OUT/$name.xwiki" ;;
      *) echo "Unbekanntes Format: $fmt" >&2; exit 1 ;;
    esac
  done
  rm -f "$OUT/.metadata.yaml"
done
