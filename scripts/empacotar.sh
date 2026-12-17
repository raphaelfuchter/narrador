#!/bin/sh
# Gera subvoice.zip no formato do "Install Plugin from ZIP" do Decky.
set -e
cd "$(dirname "$0")/.."
rm -rf build && mkdir -p build/subvoice
cp -r plugin.json package.json main.py backend perfis dist LICENSE README.md build/subvoice/
find build -name __pycache__ -prune -exec rm -rf {} +
(cd build && zip -qr ../subvoice.zip subvoice)
echo "subvoice.zip pronto"
