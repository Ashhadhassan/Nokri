#!/bin/sh
# Runs from the nginx image's /docker-entrypoint.d/ before nginx starts.
#
# Writes /etc/nginx/nokri/api-key.conf, included by `location /api/`:
#   API_KEY_FOR_PROXY set   -> nginx adds X-API-Key to every proxied request, so the
#                              browser never needs (or sees) the key.
#   API_KEY_FOR_PROXY empty -> the file holds only a comment: no empty header is sent and a
#                              key the user saved in Settings passes through unchanged.
set -eu

out=/etc/nginx/nokri/api-key.conf
key="${API_KEY_FOR_PROXY:-}"

if [ -z "$key" ]; then
    echo "# API_KEY_FOR_PROXY is empty: the client's own X-API-Key (if any) is passed through." > "$out"
    echo "$0: no server-side API key; requests are proxied as sent"
    exit 0
fi

# The key is written into nginx config, so allow only characters that need no quoting.
case "$key" in
    *[!A-Za-z0-9._~+/=-]*)
        echo "$0: API_KEY_FOR_PROXY may only contain A-Z a-z 0-9 . _ ~ + / = -" >&2
        exit 1
        ;;
esac

printf 'proxy_set_header X-API-Key "%s";\n' "$key" > "$out"
chmod 600 "$out" 2>/dev/null || true
echo "$0: injecting the server-side API key into proxied /api requests"
