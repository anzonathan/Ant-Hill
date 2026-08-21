#!/bin/bash
# Run Svelte frontend
set -e

cd "$(dirname "$0")/../frontend-svelte"

if [ ! -d "node_modules" ]; then
    echo "Installing dependencies..."
    pnpm install
fi

echo "Starting Svelte dev server on port 3000..."
pnpm dev
