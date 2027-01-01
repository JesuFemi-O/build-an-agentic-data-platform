#!/bin/sh
# Start the motherduck-reader MCP server as svc_reader (ADR 0011, ADR 0034).
#
# The token comes from MOTHERDUCK_READ_SCALING_TOKEN if it is set. Otherwise it
# comes from ADP_READER_ENV (default ~/.config/adp/reader.env). The script never
# prints the token. It never starts with the write token (ADR 0033).
# On the MotherDuck free plan, svc_reader has a read/write token, because the
# plan has no read scaling. Grants, not the token type, keep the agent to the
# marts: svc_reader gets only marts_share, and a share is read-only.
# ADP_READER_SERVER replaces the server command. Only the tests set it.
set -eu

SERVER=${ADP_READER_SERVER:-uvx mcp-server-motherduck@1.1.1}
READER_ENV=${ADP_READER_ENV:-$HOME/.config/adp/reader.env}

fail() {
  echo "mcp-reader: $1" >&2
  exit 1
}

# A shell that holds the write token must not start an agent or its servers.
# The server reads motherduck_token too, so check the name in any case.
if env | grep -qi '^motherduck_token='; then
  fail "MOTHERDUCK_TOKEN or motherduck_token is set. Start Claude from a shell without it."
fi

# Resolve links, so a reader.env link to prod.env is refused too.
resolved=$READER_ENV
if [ -e "$READER_ENV" ] && command -v realpath >/dev/null 2>&1; then
  resolved=$(realpath "$READER_ENV")
fi
names=$(basename "$READER_ENV")" "$(basename "$resolved")
case "$(printf '%s' "$names" | tr '[:upper:]' '[:lower:]')" in
  *prod*) fail "refusing $READER_ENV: it names a prod file, not the reader file." ;;
esac

token=${MOTHERDUCK_READ_SCALING_TOKEN:-}
if [ -z "$token" ] && [ -f "$READER_ENV" ]; then
  # Read the file in an empty environment. Only the reader token comes back.
  token=$(env -i HOME="$HOME" PATH="$PATH" /bin/sh -c '
    set -a
    . "$1" >/dev/null 2>&1 || exit 3
    ! env | grep -qi "^motherduck_token=" || exit 4
    printf "%s" "${MOTHERDUCK_READ_SCALING_TOKEN:-}"
  ' mcp-reader "$READER_ENV") || case $? in
    4) fail "$READER_ENV sets MOTHERDUCK_TOKEN. Keep the write token out of it." ;;
    *) fail "cannot read $READER_ENV." ;;
  esac
fi
if [ -z "$token" ]; then
  fail "set MOTHERDUCK_READ_SCALING_TOKEN, or put it in $READER_ENV."
fi

# The server takes every flag from an MCP_* variable too, MCP_READ_WRITE
# included. So the server gets only the variables below. The subshell skips
# a variable that the shell cannot unset.
for name in $(env | sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p'); do
  case $name in
    HOME | PATH | TMPDIR | USER | LOGNAME | LANG | LC_*) ;;
    *) { (unset "$name") 2>/dev/null && unset "$name"; } || true ;;
  esac
done

# An export keeps the token out of the process list.
motherduck_token=$token
export motherduck_token
# In read-only mode, 1.1.1 refuses any token that is not a read scaling token.
# So the server runs with --read-write. It can then write only to databases
# that svc_reader owns. A later `make prod-check` fails if one of them still
# holds data. The launcher checks names, not whose token it is. So a write
# token put under the reader's name also starts, read/write (see README.md).
# SaaS mode stops it from reading or writing local files.
# shellcheck disable=SC2086 # SERVER is a command and its arguments.
exec $SERVER --db-path md: --motherduck-saas-mode --read-write
