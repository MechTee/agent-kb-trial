#!/bin/sh
# Installs obsidian-wiki and creates the vault with its default layout.
# UNVERIFIED in the Linux sandbox: check the install command against
# https://github.com/Ar9av/obsidian-wiki README before phase 1.
set -eu
command -v obsidian-wiki >/dev/null 2>&1 || pipx install obsidian-wiki
obsidian-wiki setup --vault "$PWD"
