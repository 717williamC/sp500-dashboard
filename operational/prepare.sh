#!/usr/bin/env bash
# Local packaging only. No remote, credentials, production workflow or git history.
set -euo pipefail
mode=${3:---pages}
[[ "$mode" == --pages || "$mode" == --owner ]]
state=$(realpath "$1")
dest=$(realpath -m "$2")
cd "$(dirname "$0")/.."
[[ "$dest" != "$PWD" && "$dest" != "$PWD/"* && "$dest" != "$state/"* ]]
umask 077
mkdir "$dest"
mkdir -p "$dest"/{app/{dashboard_v2,operational,research},.github/workflows}
if [[ "$mode" == --owner ]]; then
  mkdir "$dest/owner"
  cp operational/owner/{package.json,package-lock.json,worker.mjs,test.mjs,wrangler.jsonc} "$dest/owner/"
  cp operational/refresh.yml.example "$dest/.github/workflows/close.yml"
else
  cp operational/pages.yml.example "$dest/.github/workflows/close.yml"
fi
cp requirements-test.txt "$dest/app/"
cp dashboard_v2/{__init__.py,build.py,contracts.py,index.tpl,style.css,app.js,research.js,discovery.js} "$dest/app/dashboard_v2/"
cp operational/{__init__.py,export.py,sidecar.py,refresh.py,launch.py,movement.py,schedule.py,history.css,history.js,library.py,weekly.js,weekly.css,tools.js} "$dest/app/operational/"
cp research/{__init__.py,discovery.py} "$dest/app/research/"
test -z "$(find "$state" -type l -print -quit)"
cp -R "$state" "$dest/state"
cd "$dest/app"
testdir=$(mktemp -d)
python -B -m operational.launch ../state "$testdir/site"
cmp ../state/index.html "$testdir/site/index.html"
printf 'Private staging only. Verified HTML in %s/site\n' "$testdir"
