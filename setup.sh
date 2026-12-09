#!/usr/bin/env bash
set -e

echo "Checking system dependencies..."

if command -v apt-get >/dev/null 2>&1; then
    if [ "$(id -u)" -eq 0 ]; then
        apt-get update -y
        apt-get install -y python3 python3-venv python3-pip ffmpeg libsndfile1
    elif command -v sudo >/dev/null 2>&1; then
        sudo apt-get update -y
        sudo apt-get install -y python3 python3-venv python3-pip ffmpeg libsndfile1
    else
        echo "Warning: Neither root nor sudo is available. Ensure ffmpeg and libsndfile1 are installed."
    fi
fi

echo "Setting up virtual environment (.venv)..."
python3 -m venv .venv
source .venv/bin/activate

echo "Upgrading pip and installing Python dependencies..."
pip install --no-cache-dir --upgrade pip

echo "Installing CPU-only PyTorch and torchaudio..."
pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch torchaudio

pip install --no-cache-dir -r requirements.txt

echo "Installing CPU-only TorchCodec wheel..."
pip uninstall -y torchcodec || true
pip install --no-cache-dir --no-deps --index-url https://download.pytorch.org/whl/cpu torchcodec

echo "Setup complete! Activate with: source .venv/bin/activate"
