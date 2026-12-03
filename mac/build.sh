#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
case "$(uname -m)" in
  arm64) arch=aarch64; sha=268742d897c489ab565f7d6d00079ddf27cf5960abae4901dfb9abe51a774474 ;;
  x86_64) arch=x86_64; sha=da5273ffab2c8ea9dcade58c3f9fbf9df8cc43c7838b7d1e65b0a00b8c2e4e06 ;;
  *) exit 1 ;;
esac
mkdir -p build
stage="$(mktemp -d build/package.XXXXXXXX)"
trap 'rm -rf "$stage"' EXIT
out="$stage/bunny hop.app/Contents"
cache="build/cpython-3.13.18-$arch.tar.gz"
mkdir -p "$out/MacOS" "$out/Resources/bridge" "$out/Resources/runtime"
if [[ ! -f "$cache" ]]; then
  curl -fL --retry 3 "https://github.com/astral-sh/python-build-standalone/releases/download/20261201/cpython-3.13.18%2B20261201-$arch-apple-darwin-install_only_stripped.tar.gz" -o "$cache.tmp"
  mv "$cache.tmp" "$cache"
fi
echo "$sha  $cache" | shasum -a 256 -c -
tar -xzf "$cache" --strip-components=1 -C "$out/Resources/runtime"
cp app/Info.plist "$out/"
cp app/Assets/BunnyHop.icns app/Assets/BunnyHopMenuTemplate*.png "$out/Resources/"
cp ./*.py ./*.js "$out/Resources/bridge/"
xcrun swiftc -O -target "$(uname -m)-apple-macos13.0" app/*.swift -o "$out/MacOS/BunnyHop"
codesign --force --sign - "$stage/bunny hop.app"
codesign --verify "$stage/bunny hop.app"
"$out/Resources/runtime/bin/python3" -I -B -c 'import ssl, hashlib'
if [[ -d "build/bunny hop.app" ]]; then mv "build/bunny hop.app" "$stage/previous.app"; fi
mv "$stage/bunny hop.app" "build/bunny hop.app"
