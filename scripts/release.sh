#!/usr/bin/env bash
# Local release pipeline: run all tests and checks, build both Docker images, and (only with --push)
# upload them to Docker Hub using the account you are logged in with (`docker login`).
#
#   scripts/release.sh                 # tests + checks + build images, nothing is uploaded
#   scripts/release.sh --push          # ... and push to Docker Hub
#   scripts/release.sh --push --version v1.0.0
#
# Options:
#   --push           upload the images (refuses if the git working tree has uncommitted changes)
#   --version TAG    also tag the images with TAG (e.g. v1.0.0)
#   --latest         also tag :latest (done automatically on the main branch)
#   --user NAME      Docker Hub namespace (default: $DOCKERHUB_USER, else the account you are logged in as)
#   --allow-dirty    allow --push with uncommitted changes (the image then does not match a commit)
#   --skip-tests     skip the test/lint/build checks (not recommended)
#
# The frontend bakes NEXT_PUBLIC_API_URL into its image at build time (default http://localhost:8001).
set -euo pipefail
cd "$(dirname "$0")/.."

PUSH=false; ALLOW_DIRTY=false; SKIP_TESTS=false; FORCE_LATEST=false; VERSION=""; USER_NS="${DOCKERHUB_USER:-}"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --push) PUSH=true ;;
    --allow-dirty) ALLOW_DIRTY=true ;;
    --skip-tests) SKIP_TESTS=true ;;
    --latest) FORCE_LATEST=true ;;
    --version) VERSION="${2:?--version needs a value}"; shift ;;
    --user) USER_NS="${2:?--user needs a value}"; shift ;;
    -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (try --help)" >&2; exit 2 ;;
  esac
  shift
done

step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
die()  { printf '\033[31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

command -v docker >/dev/null || die "docker is not installed"
docker info >/dev/null 2>&1 || die "the Docker daemon is not running"

if [[ -z "$USER_NS" ]]; then
  USER_NS="$(docker info 2>/dev/null | awk '/^ *Username:/ {print $2; exit}')"
fi
[[ -n "$USER_NS" ]] || die "no Docker Hub account found: run 'docker login' or pass --user NAME"

SHA="$(git rev-parse --short HEAD)"
BRANCH="$(git rev-parse --abbrev-ref HEAD)"
DIRTY=false; [[ -n "$(git status --porcelain)" ]] && DIRTY=true
if $PUSH && $DIRTY && ! $ALLOW_DIRTY; then
  die "uncommitted changes: commit them first so the image matches a commit (or pass --allow-dirty)"
fi
$DIRTY && echo "note: the working tree has uncommitted changes; images are built from them, not from commit $SHA"

TAGS=("sha-$SHA")
[[ -n "$VERSION" ]] && TAGS+=("$VERSION")
if $FORCE_LATEST || [[ "$BRANCH" == "main" ]]; then TAGS+=("latest"); fi
API_URL="${NEXT_PUBLIC_API_URL:-http://localhost:8001}"
DEMO_LOGINS="${NEXT_PUBLIC_DEMO_LOGINS:-true}"

echo "Docker Hub account : $USER_NS"
echo "Commit / branch    : $SHA on $BRANCH"
echo "Tags               : ${TAGS[*]}"
echo "Frontend API URL   : $API_URL (baked into the frontend image)"
echo "Demo sign-ins      : $DEMO_LOGINS (baked into the frontend image)"
echo "Upload             : $PUSH"

if ! $SKIP_TESTS; then
  step "Backend tests"
  (cd backend && uv run --frozen pytest -q)

  step "Frontend: install, lint, build, type check"
  (cd frontend && { [[ -d node_modules ]] || npm ci --no-audit --no-fund; } && npm run lint && npm run build && npx tsc --noEmit)
fi

build() {  # build <name> <context> [extra docker build args...]
  local name="$1" ctx="$2"; shift 2
  local args=() t
  for t in "${TAGS[@]}"; do args+=(-t "$USER_NS/$name:$t"); done
  step "Build $USER_NS/$name"
  docker build "${args[@]}" "$@" "$ctx"
}
build vajah-backend backend
build vajah-frontend frontend --build-arg "NEXT_PUBLIC_API_URL=$API_URL" --build-arg "NEXT_PUBLIC_DEMO_LOGINS=$DEMO_LOGINS"

if $PUSH; then
  step "Push to Docker Hub"
  for name in vajah-backend vajah-frontend; do
    for t in "${TAGS[@]}"; do docker push "$USER_NS/$name:$t"; done
  done
  echo; echo "Pushed: https://hub.docker.com/r/$USER_NS/vajah-backend  and  https://hub.docker.com/r/$USER_NS/vajah-frontend"
else
  echo; echo "Built locally, nothing uploaded. Add --push to upload:"
  echo "  scripts/release.sh --push"
fi
