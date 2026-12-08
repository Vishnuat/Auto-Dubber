#!/usr/bin/env bash
set -e

echo "Updating system packages and installing ffmpeg..."
if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update -y
    sudo apt-get install -y ffmpeg libsndfile1
fi

if [ ! -d ".venv" ]; then
    echo "Creating virtual environment (.venv)..."
    python3 -m venv .venv
fi

source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
pip install six
pip install -r requirements.txt

echo "Setup completed successfully!"
