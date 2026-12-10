#!/usr/bin/env bash
# Print the prebuilt Linux builder image for the checked-out commit:
#   ghcr.io/<owner>/lt-linux-builder:<tag>
# The tag hashes packaging/linux/builder.Dockerfile and every repository
# file it COPYs, so an image is reused exactly as long as nothing that goes
# into it changed. .github/workflows/builder.yml builds and pushes it on
# main; release.yml pulls it instead of building the image on every tag
# (that build fetched ~150 packages from snapshot.ubuntu.com each release
# and failed whenever the snapshot service had an outage).
set -euo pipefail
owner="${GITHUB_REPOSITORY_OWNER:-CYHooo}"
files=(packaging/linux/builder.Dockerfile packaging/deb.py packaging/layers.py)
tag=$(cat "${files[@]}" | sha256sum | cut -c1-16)
echo "ghcr.io/${owner,,}/lt-linux-builder:${tag}"
