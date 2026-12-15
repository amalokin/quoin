#!/bin/bash
# The codex adversarial-review gate's standing invocation (docs/process.md, Adversarial
# review protocol; the recipe and the gotchas: docs/runbooks/codex-gate.md).
#
#   tools/codex_gate.sh FOCUS_FILE --base REF [--cwd DIR]
#   (a gate names its base: origin/main, or on a re-gate the previous round's commit. The
#   companion's own default, the local main, is behind wherever nothing moved it)
#
# This is a bash script: run it directly, as the usage line shows, never under the
# interpreter of the repository's Python tools.
#
# Runs the codex plugin's companion from the repository root in background mode with the
# focus text read from FOCUS_FILE (a relative path is the caller's, resolved before the
# move to the root); launch it with the harness's background mode and wait for its
# notification. The options and the focus text reach the companion as separate
# arguments, the focus text after --, so a path with a space stays one argument. The
# plugin's versioned path is resolved at run time: $CODEX_PLUGIN when set, else the
# newest ~/.claude/plugins/cache/openai-codex/codex/<version>/. A dash-led token in the
# focus text is refused (handed its arguments as one string, as the plugin's slash
# command hands them, the companion would read it as a flag): its tokenizer splits on
# any whitespace and drops quotes and backslashes, so a dash followed by a letter
# (quotes, backslashes and more dashes between) counts after a line start, any
# whitespace, a quote or a backslash.
#
# Before the launch tools/gate_package.py sizes what the focus text lists under its
# heading "Mandatory reads" and reads the tool's allowance: exit 2 for a package over the
# cap, 3 for an allowance that cannot carry the round, 1 where the check cannot run; in
# each nothing is launched.
set -u
USAGE="usage: tools/codex_gate.sh FOCUS_FILE --base REF [--cwd DIR]"
case "${1:-}" in
    "" | -*)
        echo "$USAGE" >&2
        exit 2
        ;;
    /*) FOCUS_FILE="$1" ;;
    *) FOCUS_FILE="$PWD/$1" ;;
esac
shift
BASE="" DIR=""
while [ $# -gt 0 ]; do
    case "$1" in
        --base) BASE="${2:-}" ;;
        --cwd) DIR="${2:-}" ;;
        *)
            echo "codex_gate: '$1' is no option of the launcher" >&2
            echo "$USAGE" >&2
            exit 2
            ;;
    esac
    if [ -z "${2:-}" ]; then
        echo "$USAGE" >&2
        exit 2
    fi
    shift 2
done
case "$BASE:$DIR" in
    -* | *:-*)
        echo "$USAGE" >&2
        exit 2
        ;;
esac
if [ -z "$BASE" ]; then
    echo "codex_gate: a gate names its base" >&2
    echo "$USAGE" >&2
    exit 2
fi
set -- --base "$BASE"
[ -z "$DIR" ] || set -- "$@" --cwd "$DIR"
if [ ! -f "$FOCUS_FILE" ]; then
    echo "codex_gate: no focus file at $FOCUS_FILE" >&2
    exit 2
fi
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
if ! git -C "${DIR:-.}" rev-parse --verify --quiet "$BASE^{commit}" >/dev/null; then
    echo "codex_gate: git knows no commit '$BASE' to take as the base" >&2
    exit 2
fi
# JavaScript's whitespace beyond ASCII (U+00A0, U+1680, U+2000-U+200A, U+2028, U+2029,
# U+202F, U+205F, U+3000, U+FEFF) as UTF-8, so that grep under LC_ALL=C matches it too
WIDE=$'\xc2\xa0|\xe1\x9a\x80|\xe2\x80\x80|\xe2\x80\x81|\xe2\x80\x82|\xe2\x80\x83'
WIDE+=$'|\xe2\x80\x84|\xe2\x80\x85|\xe2\x80\x86|\xe2\x80\x87|\xe2\x80\x88|\xe2\x80\x89'
WIDE+=$'|\xe2\x80\x8a|\xe2\x80\xa8|\xe2\x80\xa9|\xe2\x80\xaf|\xe2\x81\x9f|\xe3\x80\x80'
WIDE+=$'|\xef\xbb\xbf'
DASH_LED="(^|[[:space:]\"']|\\\\|$WIDE)-([-\"']|\\\\)*[A-Za-z]"
LC_ALL=C grep -n -o -E "$DASH_LED" "$FOCUS_FILE"
case $? in
    0)
        echo "codex_gate: dash-led tokens in the focus text (above); spell them out" >&2
        exit 2
        ;;
    1) ;;
    *)
        echo "codex_gate: cannot read the focus file $FOCUS_FILE" >&2
        exit 2
        ;;
esac
PLUGIN="${CODEX_PLUGIN:-}"
if [ -z "$PLUGIN" ]; then
    PLUGIN="$(ls -d "$HOME"/.claude/plugins/cache/openai-codex/codex/*/ 2>/dev/null | sort -V | tail -n 1)"
fi
if [ -z "$PLUGIN" ] || [ ! -f "$PLUGIN/scripts/codex-companion.mjs" ]; then
    echo "codex_gate: no codex plugin found; set CODEX_PLUGIN to its directory" >&2
    exit 2
fi
# The package's size and the tool's allowance, before anything is spent (tools/gate_package.py).
# Nothing is launched unmeasured but by GATE_UNMEASURED=1, for a host with no Python to run the check.
if [ "${GATE_UNMEASURED:-}" = 1 ]; then
    echo "codex_gate: GATE_UNMEASURED is set; the package is not measured" >&2
elif [ "$(python3 -I -c 'import sys; print(sys.version_info >= (3, 9))' 2>/dev/null)" != True ]; then
    echo "codex_gate: no python3 of 3.9 or later ran, so the package is not measured and nothing was" >&2
    echo "codex_gate: launched; GATE_UNMEASURED=1 launches without the check" >&2
    exit 1
else
    python3 -I "$ROOT/tools/gate_package.py" check "$FOCUS_FILE" "$@"
    case $? in
        0) ;;
        2)
            echo "codex_gate: the package is refused (above); nothing was launched" >&2
            exit 2
            ;;
        3)
            echo "codex_gate: the allowance cannot carry this round (above); nothing was launched," >&2
            echo "codex_gate: and the gate's stand-in runs it (docs/process.md, The gate transitions)" >&2
            exit 3
            ;;
        *)
            echo "codex_gate: the package check failed (above); nothing was launched" >&2
            exit 1
            ;;
    esac
fi
FOCUS="$(cat "$FOCUS_FILE")"
echo "codex_gate: $PLUGIN from $ROOT with: $*" >&2
exec node "$PLUGIN/scripts/codex-companion.mjs" adversarial-review --background "$@" -- "$FOCUS"
