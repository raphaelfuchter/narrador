#!/bin/sh
# Gera narrador.zip no formato do "Install Plugin from ZIP" do Decky.
set -e
cd "$(dirname "$0")/.."
rm -rf build && mkdir -p build/narrador
cp -r plugin.json package.json main.py backend perfis dist LICENSE README.md build/narrador/
find build -name __pycache__ -prune -exec rm -rf {} +
(cd build && zip -qr ../narrador.zip narrador)
echo "narrador.zip pronto"
