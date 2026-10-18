#!/bin/bash

echo "Stopping AI Chat System"
echo "======================="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
OWNERSHIP_HELPER="$SCRIPT_DIR/scripts/dashboard_ownership.py"
STOP_FAILED=0

run_ownership() {
    if ! python3 "$OWNERSHIP_HELPER" --root "$PROJECT_ROOT" "$@"; then
        STOP_FAILED=1
        return 1
    fi
    return 0
}

# Stop service by PID file
stop_service() {
    local service_name=$1
    local pid_file=$2
    
    if [ -f "$pid_file" ]; then
        local pid=$(cat "$pid_file")
        if kill -0 "$pid" 2>/dev/null; then
            echo "Stopping $service_name (PID: $pid)..."
            run_ownership pid "$pid" || true
            echo "   $service_name stopped."
        else
            echo "   $service_name process not found."
        fi
        rm -f "$pid_file"
    else
        echo "   PID file for $service_name not found."
    fi
}

# Stop services
stop_service "Model Server" "logs/model.pid"
stop_service "Backend API" "logs/backend.pid"
stop_service "React Frontend" "logs/frontend.pid"

echo ""
echo "Cleaning up remaining processes..."

# Kill by process name (scoped: NEVER touch other projects' dev servers).
# - backend.py is launched with its absolute path, so matching $SCRIPT_DIR is precise.
# - mlx_lm.server / vllm are model servers not used by any other project on this host.
# - npm/next frontend processes don't carry the project path in their command lines;
#   they are terminated via PID files above and the FRONTEND_PORT release below.
run_ownership fragment "${SCRIPT_DIR}/backend.py" || true
run_ownership fragment "mlx_lm.server" || true
run_ownership fragment "vllm.entrypoints.openai.api_server" || true

echo ""
echo "Releasing ports..."

# Release ports (sync with start.sh)
FRONTEND_PORT=${FRONTEND_PORT:-4000}
MODEL_PORT=""
if [ -f "logs/model.port" ]; then
    MODEL_PORT=$(cat "logs/model.port" 2>/dev/null || true)
fi
if [ -n "$MODEL_PORT" ]; then
    PORTS_TO_RELEASE="8100 8200 $FRONTEND_PORT $MODEL_PORT"
else
    PORTS_TO_RELEASE="8100 8200 $FRONTEND_PORT"
fi
for port in $PORTS_TO_RELEASE; do
    # Only kill TCP LISTENers
    pids=$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)
    if [ -n "$pids" ]; then
        echo "   Releasing port $port (PIDs: $pids)..."
        run_ownership port "$port" || true
    fi
done
rm -f "logs/model.port"

echo ""
echo "Checking for remaining processes..."
remaining=$(ps aux | grep -E "(${SCRIPT_DIR}/backend\.py|mlx_lm\.server|vllm\.entrypoints\.openai\.api_server)" | grep -v grep | wc -l)
if [ "$remaining" -eq 0 ]; then
    echo "   All processes have been stopped."
else
    echo "   Warning: $remaining related processes are still running:"
    ps aux | grep -E "(${SCRIPT_DIR}/backend\.py|mlx_lm\.server|vllm\.entrypoints\.openai\.api_server)" | grep -v grep
fi

echo ""
echo "System stopped successfully."
echo ""
echo "Log files are kept in the logs/ directory."
echo "To restart the system: ./start.sh"

if [ "$STOP_FAILED" -ne 0 ]; then
    echo "One or more project-owned processes could not be stopped." >&2
    exit 1
fi
