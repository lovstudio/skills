#!/usr/bin/env python3
"""Backwards-compatible entry point for existing local scripts."""

from agent_storage_butler import cli, folder, main, parse, size

if __name__ == "__main__":
    cli()
