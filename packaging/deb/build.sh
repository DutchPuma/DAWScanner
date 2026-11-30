#!/usr/bin/env bash
# Bouwt en test dawscanner_<versie>_amd64.deb in Docker op linux/amd64.
#
# Deze Mac is arm64; het pakket wordt dus nooit native gebouwd. Alles gebeurt in
# een ubuntu:24.04-container met --platform linux/amd64 (het doelplatform is
# Linux Mint 22.3, Ubuntu 24.04 op x86_64). De bron gaat met `tar` de container
# in en het .deb komt met `docker cp` terug, in build/deb/ (gitignored): geen
# bind-mounts, dus ook geen root-bestanden in de repo.
#
#   ./packaging/deb/build.sh              # bouwen + testen in de container
#   VERSION=1.4.0 ./packaging/deb/build.sh
#   SKIP_TEST=1 ./packaging/deb/build.sh  # alleen het pakket
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
OUT=${OUT:-$REPO/build/deb}
PLATFORM=${PLATFORM:-linux/amd64}
BASE=${BASE:-ubuntu:24.04}
IMAGE=${IMAGE:-dawscanner-deb-builder:ubuntu24.04-amd64}

VERSION=${VERSION:-$(sed -n 's/^DEFAULT_VERSION = "\(.*\)"/\1/p' "$REPO/mkapp.py" | head -1)}
VERSION=${VERSION:-1.4.0}
DEB="$OUT/dawscanner_${VERSION}_amd64.deb"

mkdir -p "$OUT"

# De container moet amd64 zijn: anders klopt Architecture niet met de inhoud.
if [ "$PLATFORM" != "linux/amd64" ]; then
    echo "PLATFORM moet linux/amd64 zijn (is: $PLATFORM)" >&2
    exit 1
fi

if ! docker info >/dev/null 2>&1; then
    echo "Docker draait niet. Start eerst de daemon (bijv. 'colima start')." >&2
    exit 1
fi

ensure_image() {
    if docker image inspect "$IMAGE" >/dev/null 2>&1; then
        return
    fi
    echo "== bouwomgeving $IMAGE"
    if docker buildx version >/dev/null 2>&1; then
        docker buildx build --platform "$PLATFORM" --load \
            -t "$IMAGE" -f "$HERE/Dockerfile" "$HERE"
    else
        # Geen buildx-plugin op deze host: dezelfde image opbouwen met run+commit.
        echo "   (docker buildx ontbreekt; image via run + commit)"
        local cid
        cid=$(docker run -d --platform "$PLATFORM" "$BASE" sh -c 'sleep 900')
        docker exec "$cid" sh -c \
            'apt-get update && apt-get install -y --no-install-recommends python3 systemd && rm -rf /var/lib/apt/lists/*'
        docker commit --change 'CMD ["/bin/sh"]' "$cid" "$IMAGE" >/dev/null
        docker rm -f "$cid" >/dev/null
    fi
}

# Een container die blijft leven zodat we er van alles in kunnen doen; alles
# wordt hier via stdin/docker cp in gezet, want de repo staat buiten de mappen
# die colima in de VM mount.
start_box() {
    docker run -d --platform "$PLATFORM" "$IMAGE" sh -c 'while :; do sleep 2; done'
}

# De repo in de container zetten. Alleen wat het pakket nodig heeft; er gaat
# geen ontwikkelrommel mee.
push_source() {
    local cid=$1
    # COPYFILE_DISABLE houdt de macOS-xattrs (en de bijbehorende tar-ruis) uit
    # het archief; op Linux negeert tar die variabele.
    COPYFILE_DISABLE=1 tar -C "$REPO" -cf - \
        --exclude='./.git' \
        --exclude='./build' \
        --exclude='./dist' \
        --exclude='./.logs' \
        --exclude='./.pytest_cache' \
        --exclude='./.ruff_cache' \
        --exclude='./packaging/.venv' \
        --exclude='__pycache__' \
        --exclude='*.pyc' \
        --exclude='*.zip' \
        --exclude='.DS_Store' \
        --exclude='./index.db' \
        --exclude='./.github' \
        . | docker exec -i "$cid" sh -c 'mkdir -p /src && tar -x -C /src'
}

ensure_image

echo "== pakket bouwen ($PLATFORM, versie $VERSION)"
cid=$(start_box)
cleanup() { docker rm -f "$cid" >/dev/null 2>&1 || true; }
trap cleanup EXIT

push_source "$cid"
docker exec "$cid" sh /src/packaging/deb/make-deb.sh "$VERSION"

# Het .deb staat in de container, niet in een bind-mount: docker cp maakt het
# bestand op de host eigendom van deze gebruiker, niet van root.
rm -f "$DEB"
docker cp "$cid:/out/dawscanner_${VERSION}_amd64.deb" "$DEB"
cleanup
trap - EXIT
chmod 0644 "$DEB"

echo "== resultaat"
ls -l "$DEB"

if [ "${SKIP_TEST:-0}" != "1" ]; then
    echo "== testen in een verse container: apt install, draaien, apt purge"
    box=$(mktemp -d)
    cp "$DEB" "$HERE/test-deb.sh" "$box/"
    tcid=$(start_box)
    tar -C "$box" -cf - . | docker exec -i "$tcid" sh -c 'mkdir -p /deb && tar -x -C /deb'
    rm -rf "$box"
    if docker exec "$tcid" sh /deb/test-deb.sh; then
        docker rm -f "$tcid" >/dev/null 2>&1 || true
    else
        status=$?
        docker rm -f "$tcid" >/dev/null 2>&1 || true
        echo "test in de container is mislukt (exit $status)" >&2
        exit "$status"
    fi
fi

echo
echo "Klaar: $DEB"
