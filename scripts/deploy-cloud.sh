#!/usr/bin/env bash
# Deploy magma-cloud to Fly.io with the current store catalog and signed repo.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
FLY=${FLY:-$(command -v flyctl || echo "$HOME/.fly/bin/flyctl")}
cd "$ROOT/cloud"
cp "$ROOT/packages/magma-store/catalog.json" catalog.json
rm -rf repo && mkdir repo
cp -L "$ROOT"/out/repo/magma.db "$ROOT"/out/repo/magma.db.sig "$ROOT"/out/repo/magma.files "$ROOT"/out/repo/magma.files.sig repo/
cp "$ROOT"/out/repo/*.pkg.tar.zst "$ROOT"/out/repo/*.pkg.tar.zst.sig repo/
if ! "$FLY" apps list 2>/dev/null | grep -q '^ *magma-linux '; then
    "$FLY" apps create magma-linux
    "$FLY" volumes create magma_data --app magma-linux --region fra --size 1 --yes
fi
"$FLY" deploy --app magma-linux --ha=false
