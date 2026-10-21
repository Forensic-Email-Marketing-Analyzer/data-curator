#!/usr/bin/env bash
# ==============================================================================
# Email-Trust: Asistente Interactivo de Extracción y Curación Forense
# Permite descargar, filtrar y anonimizar correos vía IMAP con un solo comando.
# ==============================================================================

set -e

# Cambiar al directorio del script
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -d "$ROOT_DIR/data-curator" ]; then
    cd "$ROOT_DIR/data-curator"
elif [ -f "$ROOT_DIR/pyproject.toml" ]; then
    cd "$ROOT_DIR"
fi

# 1. Si uv está instalado, ejecutar directamente
if command -v uv &> /dev/null; then
    exec uv run curate fetch-imap "$@"
fi

# 2. Si uv está en ~/.local/bin pero no en el PATH de la sesión actual
if [ -f "$HOME/.local/bin/uv" ]; then
    export PATH="$HOME/.local/bin:$PATH"
    exec uv run curate fetch-imap "$@"
fi

# 3. Si no está instalado, ofrecer instalación automática en 2 segundos
echo -e "\033[1;36m======================================================\033[0m"
echo -e "\033[1;33mℹ️  Para ejecutar Email-Trust Curator se recomienda 'uv'.\033[0m"
echo -e "\033[1;36m======================================================\033[0m"
read -p "¿Deseas instalar 'uv' automáticamente ahora? (s/N): " resp
if [[ "$resp" =~ ^([sS][iI]|[sS])$ ]]; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
    exec uv run curate fetch-imap "$@"
else
    echo -e "\033[0;33mIntentando ejecutar con python3 del sistema...\033[0m"
    exec python3 -m curator.cli fetch-imap "$@"
fi
