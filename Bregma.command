#!/bin/bash
# Bregma - starter. Double-click to launch after running the installer once.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_NAME="bregma"
ATLAS="${BREGMA_ATLAS:-allen_mouse_25um}"

find_conda() {
  if command -v conda >/dev/null 2>&1; then conda info --base; return; fi
  for base in "$HOME/miniconda3" "$HOME/miniforge3" "$HOME/anaconda3" \
              "/opt/miniconda3" "/opt/miniforge3" "/opt/anaconda3" \
              "/opt/homebrew/Caskroom/miniconda/base"; do
    [ -x "$base/bin/conda" ] && { echo "$base"; return; }
  done
  return 1
}

if ! CONDA_BASE="$(find_conda)"; then
  echo "  Miniconda not found. Run installers/install_macos.command first."
  read -r -p "  Press return to close. " _
  exit 1
fi

# shellcheck disable=SC1091
source "$CONDA_BASE/etc/profile.d/conda.sh"

if ! conda env list | awk '{print $1}' | grep -qx "$ENV_NAME"; then
  echo "  The '$ENV_NAME' environment is missing."
  echo "  Run installers/install_macos.command first."
  read -r -p "  Press return to close. " _
  exit 1
fi

conda activate "$ENV_NAME"
cd "$REPO_DIR"
exec python -m bregma --atlas "$ATLAS"
