#!/bin/bash
# Bregma - macOS installer
# Double-click this file in Finder. It creates a conda environment, installs
# Bregma, downloads the Allen atlas once, and puts a Bregma app in
# ~/Applications so you can launch it like any other program.

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_NAME="bregma"
ATLAS="${BREGMA_ATLAS:-allen_mouse_25um}"
APP_DIR="$HOME/Applications/Bregma.app"

printf '\n\033[1;36m  Bregma installer\033[0m\n'
printf '  %s\n\n' "$REPO_DIR"

# ---------------------------------------------------------------- conda --- #
find_conda() {
  if command -v conda >/dev/null 2>&1; then
    conda info --base
    return
  fi
  for base in "$HOME/miniconda3" "$HOME/miniforge3" "$HOME/anaconda3" \
              "/opt/miniconda3" "/opt/miniforge3" "/opt/anaconda3" \
              "/opt/homebrew/Caskroom/miniconda/base"; do
    if [ -x "$base/bin/conda" ]; then
      echo "$base"
      return
    fi
  done
  return 1
}

if ! CONDA_BASE="$(find_conda)"; then
  cat <<'MSG'
  Miniconda was not found.

  Install it first (Apple silicon build):
    https://repo.anaconda.com/miniconda/Miniconda3-latest-MacOSX-arm64.pkg

  Then run this installer again.
MSG
  read -r -p "  Press return to close. " _
  exit 1
fi

echo "  Using conda at $CONDA_BASE"
# shellcheck disable=SC1091
source "$CONDA_BASE/etc/profile.d/conda.sh"

# ------------------------------------------------------------ environment -- #
if conda env list | awk '{print $1}' | grep -qx "$ENV_NAME"; then
  echo "  Updating the '$ENV_NAME' environment ..."
  conda env update -n "$ENV_NAME" -f "$REPO_DIR/environment.yml" --prune
else
  echo "  Creating the '$ENV_NAME' environment ..."
  conda env create -n "$ENV_NAME" -f "$REPO_DIR/environment.yml"
fi

conda activate "$ENV_NAME"
echo "  Installing Bregma ..."
python -m pip install --quiet -e "$REPO_DIR"

# ----------------------------------------------------------------- atlas -- #
echo "  Fetching $ATLAS (first time only, a few hundred MB) ..."
python - "$ATLAS" <<'PY'
import sys
from brainglobe_atlasapi import BrainGlobeAtlas

atlas = BrainGlobeAtlas(sys.argv[1])
print(f"    ready: {atlas.atlas_name}, shape {atlas.annotation.shape}")
PY

# ------------------------------------------------------------------ icon -- #
ICNS="$REPO_DIR/assets/bregma.icns"
if [ ! -f "$ICNS" ] && command -v iconutil >/dev/null 2>&1; then
  echo "  Building the app icon ..."
  ICONSET="$(mktemp -d)/bregma.iconset"
  mkdir -p "$ICONSET"
  for pair in "16 16x16" "32 16x16@2x" "32 32x32" "64 32x32@2x" \
              "128 128x128" "256 128x128@2x" "256 256x256" \
              "512 256x256@2x" "512 512x512" "1024 512x512@2x"; do
    set -- $pair
    src="$REPO_DIR/assets/bregma_$1.png"
    [ -f "$src" ] && cp "$src" "$ICONSET/icon_$2.png"
  done
  iconutil -c icns "$ICONSET" -o "$ICNS" || echo "    (icon build skipped)"
fi

# ------------------------------------------------------------ app bundle -- #
echo "  Creating $APP_DIR ..."
rm -rf "$APP_DIR"
mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources"

cat > "$APP_DIR/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Bregma</string>
  <key>CFBundleDisplayName</key><string>Bregma</string>
  <key>CFBundleIdentifier</key><string>hu.pte.jerjely.bregma</string>
  <key>CFBundleVersion</key><string>0.1.0</string>
  <key>CFBundleShortVersionString</key><string>0.1.0</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleExecutable</key><string>bregma</string>
  <key>CFBundleIconFile</key><string>bregma.icns</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

cat > "$APP_DIR/Contents/MacOS/bregma" <<LAUNCH
#!/bin/bash
source "$CONDA_BASE/etc/profile.d/conda.sh"
conda activate "$ENV_NAME"
exec python -m bregma --atlas "$ATLAS"
LAUNCH
chmod +x "$APP_DIR/Contents/MacOS/bregma"

[ -f "$ICNS" ] && cp "$ICNS" "$APP_DIR/Contents/Resources/bregma.icns"

printf '\n\033[1;32m  Done.\033[0m\n'
printf '  Launch it from ~/Applications/Bregma.app, or run Bregma.command here.\n\n'
read -r -p "  Press return to close. " _
