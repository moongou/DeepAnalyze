#!/bin/bash

echo "Stopping AI Chat System"
echo "======================="

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

# Stop service by PID file
stop_service() {
    local service_name=$1
    local pid_file=$2
    
    if [ -f "$pid_file" ]; then
        local pid=$(cat "$pid_file")
        if kill -0 "$pid" 2>/dev/null; then
            echo "Stopping $service_name (PID: $pid)..."
            kill "$pid" 2>/dev/null || true
            sleep 1
            # Force kill if still running
            if kill -0 "$pid" 2>/dev/null; then
                echo "   Force stopping $service_name..."
                kill -9 "$pid" 2>/dev/null || true
            fi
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
pkill -f "python.*${SCRIPT_DIR}/backend\.py" 2>/dev/null && echo "   Cleaned up backend.py process." || true
pkill -f "mlx_lm.server" 2>/dev/null && echo "   Cleaned up mlx model server process." || true
pkill -f "vllm.entrypoints.openai.api_server" 2>/dev/null && echo "   Cleaned up vllm model server process." || true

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
        kill $pids 2>/dev/null || true
        sleep 1
        pids2=$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)
        if [ -n "$pids2" ]; then
            echo "   Force releasing port $port (PIDs: $pids2)..."
            kill -9 $pids2 2>/dev/null || true
        fi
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
