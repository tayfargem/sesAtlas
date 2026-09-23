#!/bin/bash

# Check if a directory path was provided
if [ -z "$1" ]; then
    echo "Usage: $0 /path/to/folder"
    exit 1
fi

TARGET_DIR="$1"

# Verify the provided path is a valid directory
if [ ! -d "$TARGET_DIR" ]; then
    echo "Error: '$TARGET_DIR' is not a valid directory."
    exit 1
fi

echo "Searching and removing __pycache__ directories in: $TARGET_DIR"
echo "--------------------------------------------------------"

# Find, print, and delete all __pycache__ folders
find "$TARGET_DIR" -type d -name "__pycache__" -print -exec rm -rf {} +

echo "--------------------------------------------------------"
echo "Cleanup complete!"
