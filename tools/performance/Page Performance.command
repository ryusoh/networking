#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
url="http://127.0.0.1:${PORT:-4123}"
if curl -sf "$url/status" | grep -q '"busy"'; then
  open "$url"
  exit 0
fi
(for n in {1..40}; do
  if curl -sf "$url/status" | grep -q '"busy"'; then
    open "$url"
    break
  fi
  sleep .25
done) &
exec node server.mjs
