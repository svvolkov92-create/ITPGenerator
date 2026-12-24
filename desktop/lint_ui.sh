#!/bin/sh
# Проверка экранной части: оформление (prettier) и ошибки (eslint) — все файлы одной областью имён, как на странице.
set -e
cd "$(dirname "$0")"
npx -y prettier@3.10.3 --check ui/js/*.js ui/view.js ui/scheme.js
mkdir -p .lint
for f in $(sed -n 's/.*<script src="\([^"]*\)".*/\1/p' ui/index.html); do cat "ui/$f"; done > .lint/ui.js
npx -y eslint@10.17.0 .lint/ui.js
echo "экранная часть: замечаний нет"
