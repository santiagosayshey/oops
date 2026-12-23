#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT="$SCRIPT_DIR/OOPS_SnacksFix.csproj"
DEPLOY_ARG=""
RUN_TESTS=false

for arg in "$@"; do
    case "$arg" in
        --deploy) DEPLOY_ARG="-p:DeployToKsp=true" ;;
        --test)   RUN_TESTS=true ;;
        *)        echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done

# Prefer system dotnet if it can resolve Microsoft.NETCore.App; otherwise merge
# Ubuntu's split /usr/share/dotnet (SDK) + /usr/lib/dotnet (shared runtime/packs).
DOTNET_BIN="/usr/bin/dotnet"
if ! "$DOTNET_BIN" --list-runtimes 2>/dev/null | grep -q "Microsoft.NETCore.App"; then
    MERGED="/tmp/oops_dotnet_root"
    mkdir -p "$MERGED"
    if [[ ! -x "$MERGED/dotnet" ]]; then
        cp /usr/share/dotnet/dotnet "$MERGED/dotnet"
    fi
    ln -sfn /usr/share/dotnet/host "$MERGED/host"
    ln -sfn /usr/share/dotnet/sdk "$MERGED/sdk"
    ln -sfn /usr/share/dotnet/sdk-manifests "$MERGED/sdk-manifests"
    ln -sfn /usr/share/dotnet/templates "$MERGED/templates"
    ln -sfn /usr/lib/dotnet/shared "$MERGED/shared"
    ln -sfn /usr/lib/dotnet/packs "$MERGED/packs"
    DOTNET_BIN="$MERGED/dotnet"
    export PATH="$MERGED:$PATH"
fi

export DOTNET_HOST_PATH="$DOTNET_BIN"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
export DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1
export DOTNET_NOLOGO=1

# Ensure MSBuild works even when $HOME/.nuget is read-only
if [[ ! -w "${HOME:-/nonexistent}" ]]; then
    export HOME="/tmp/oops_dotnet_home"
    export DOTNET_CLI_HOME="$HOME"
    mkdir -p "$HOME/.dotnet"
    touch "$HOME/.dotnet/8.0.423.dotnetFirstUseSentinel" \
          "$HOME/.dotnet/8.0.423.aspNetCertificateSentinel" \
          "$HOME/.dotnet/8.0.423.toolPathSentinel"
fi

# Invoke MSBuild directly (100% offline, zero NuGet restore/mutex overhead)
MSBUILD_DLL="$(ls -1 /usr/share/dotnet/sdk/*/MSBuild.dll | tail -n 1)"
"$DOTNET_BIN" "$MSBUILD_DLL" "$PROJECT" -nologo -p:Configuration=Release -p:UseSharedCompilation=false $DEPLOY_ARG

if [[ "$RUN_TESTS" == "true" ]]; then
    CSC_DLL="$(ls -1 /usr/share/dotnet/sdk/*/Roslyn/bincore/csc.dll | tail -n 1)"
    NET_VER="$(ls -1 /usr/lib/dotnet/shared/Microsoft.NETCore.App/ | sort -V | tail -n 1)"
    REF_DIR="/usr/lib/dotnet/packs/Microsoft.NETCore.App.Ref/$NET_VER/ref/net8.0"
    TEST_OUT="$SCRIPT_DIR/obj/tests"
    mkdir -p "$TEST_OUT"
    "$DOTNET_BIN" "$CSC_DLL" -nologo -langversion:7.3 -target:exe -out:"$TEST_OUT/BatchWarpTests.dll" \
        -r:"$REF_DIR/System.Runtime.dll" \
        -r:"$REF_DIR/System.Console.dll" \
        -r:"$REF_DIR/System.Collections.dll" \
        -r:"$REF_DIR/System.Diagnostics.Process.dll" \
        -r:"$REF_DIR/System.Runtime.Extensions.dll" \
        "$SCRIPT_DIR/BatchWarpEngine.cs" \
        "$SCRIPT_DIR/tests/BatchWarpTests.cs"
    cat << EOF > "$TEST_OUT/BatchWarpTests.runtimeconfig.json"
{
  "runtimeOptions": {
    "tfm": "net8.0",
    "framework": {
      "name": "Microsoft.NETCore.App",
      "version": "$NET_VER"
    }
  }
}
EOF
    "$DOTNET_BIN" "$TEST_OUT/BatchWarpTests.dll"
fi
