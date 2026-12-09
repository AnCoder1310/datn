#!/usr/bin/env bash
# Build the backend and frontend images for Oracle Cloud ARM64 (linux/arm64), tagged with the Git SHA.
#
#   IMAGE_REGISTRY=ghcr.io/<owner> scripts/ops/build_arm64.sh            # build + load locally
#   IMAGE_REGISTRY=ghcr.io/<owner> scripts/ops/build_arm64.sh --push     # build + push to GHCR
#
# The build context (a temporary copy) holds only files Git can see in the working tree (tracked plus untracked
# but not ignored), so .env files, data/*.db, data/*.txt and data/scenarios/custom_scenarios.json
# never reach an image. .dockerignore still applies on top.
#
# The tag is the commit SHA, so it must describe the code: with uncommitted changes the script
# refuses to run unless ALLOW_DIRTY=1, then tags "<sha>-dirty" and refuses --push.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"

push=0
if [[ "${1:-}" == "--push" ]]; then push=1; elif [[ $# -gt 0 ]]; then echo "usage: $0 [--push]" >&2; exit 2; fi

registry="${IMAGE_REGISTRY:?Set IMAGE_REGISTRY, e.g. ghcr.io/<owner> (lowercase)}"
if [[ "$registry" =~ [A-Z] ]]; then echo "IMAGE_REGISTRY must be lowercase" >&2; exit 2; fi

sha="$(git rev-parse --short=12 HEAD)"
tag="$sha"
if [[ -n "$(git status --porcelain)" ]]; then
  if [[ "${ALLOW_DIRTY:-0}" != "1" ]]; then
    echo "Working tree has uncommitted changes; commit first or set ALLOW_DIRTY=1 for a local-only build." >&2
    exit 1
  fi
  if [[ $push -eq 1 ]]; then echo "Refusing to push an image built from uncommitted changes." >&2; exit 1; fi
  tag="${sha}-dirty"
fi

output=(--load)
if [[ $push -eq 1 ]]; then output=(--push); fi

# Copy the Git-visible files of a directory into a fresh build context directory.
workdir="$(mktemp -d)"
trap 'rm -rf "$workdir"' EXIT

make_context() {
  local dir="$1" target="$2"
  mkdir -p "$target"
  (
    cd "$dir"
    git ls-files -z --cached --others --exclude-standard . |
      while IFS= read -r -d '' file; do if [[ -e "$file" ]]; then printf '%s\0' "$file"; fi; done |
      COPYFILE_DISABLE=1 tar --null -T - -cf -  # macOS tar would otherwise add ._* AppleDouble files
  ) | tar -xf - -C "$target"
}

build() {
  local name="$1" dir="$2" image="${registry}/ai-sale-$1:${tag}"
  local context="${workdir}/${name}"
  echo "==> ${image} (linux/arm64) from ${dir}"
  make_context "$dir" "$context"
  docker buildx build \
    --platform linux/arm64 \
    --label "org.opencontainers.image.revision=$(git rev-parse HEAD)" \
    --label "org.opencontainers.image.source=ai-sale" \
    -t "$image" \
    "${output[@]}" \
    "$context"
  if [[ $push -eq 0 ]]; then
    echo "    architecture: $(docker image inspect -f '{{.Os}}/{{.Architecture}}' "$image")"
  fi
}

build backend .
build frontend frontend

echo "IMAGE_REGISTRY=${registry}"
echo "IMAGE_TAG=${tag}"
