#!/bin/sh
# Run the distribution, not an editable checkout. Never reuse an extracted binary.
set -eu
cd "$(dirname "$0")/.."
repo=$PWD
uv=${UV:-uv}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
unset VIRTUAL_ENV PYTHONPATH ZENSICAL_TYPST_DIAGRAMS_RUNTIME
export UV_PROJECT_ENVIRONMENT="$work/venv"
"$uv" sync --locked --no-dev --no-install-project
bin=$UV_PROJECT_ENVIRONMENT/bin
"$uv" pip install --no-deps --offline --python "$bin/python" dist/zensical_typst_diagrams-*.whl

cd "$work"
"$bin/zensical-typst-diagrams" setup --runtime "$work/connected" "$@"
export ZENSICAL_TYPST_DIAGRAMS_RUNTIME="$work/offline"
"$bin/zensical-typst-diagrams" setup --offline
# No system diagramming, PDF conversion or other executables on the test PATH.
PATH="$bin" "$bin/python" -m unittest discover -s "$repo/tests" -v
PATH="$bin" "$bin/zensical-typst-diagrams" build --offline --strict --clean -f "$repo/zensical.toml"
