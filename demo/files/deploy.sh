#!/bin/bash
# Copies the reports to the shared drive
set -euo pipefail

target="/mnt/shared/reports"
mkdir -p "$target"
cp reports/*.py "$target"
echo "Deployed to $target"
