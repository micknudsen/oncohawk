#!/usr/bin/env bash
# Install the pinned CI builder on Ubuntu 24.04 x86-64.
set -euo pipefail
test "$(uname -sm)" = 'Linux x86_64'
work=$(mktemp -d)
trap 'rm -f "$work/apptainer.deb"; rmdir "$work"' EXIT
curl -fsSL --retry 3 -o "$work/apptainer.deb" \
    https://github.com/apptainer/apptainer/releases/download/v1.5.4/apptainer_1.5.4_amd64.deb
echo "281cf9bd68f16b6f7c34a3a94d77668bc327b9c09db0412ce7890162734a97f7  $work/apptainer.deb" | sha256sum -c -
sudo apt-get update -qq
sudo apt-get install -y "$work/apptainer.deb"
