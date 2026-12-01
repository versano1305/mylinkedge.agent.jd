#!/usr/bin/env bash
# Create repo-root shared.env -> ../mylinkedge.shared/shared-envs/shared.env
# Usage: ./scripts/link-shared-env.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LINK_PATH="${ROOT}/shared.env"
TARGET_REL="../mylinkedge.shared/shared-envs/shared.env"
TARGET_ABS="$(cd "${ROOT}" && cd "$(dirname "${TARGET_REL}")" && pwd)/$(basename "${TARGET_REL}")"

if [[ ! -f "${TARGET_ABS}" ]]; then
  echo "error: shared env not found at ${TARGET_ABS}" >&2
  echo "expected sibling folder: mylinkedge.shared/shared-envs/shared.env" >&2
  exit 1
fi

if [[ -L "${LINK_PATH}" ]]; then
  current="$(readlink "${LINK_PATH}")"
  if [[ "${current}" == "${TARGET_REL}" ]]; then
    echo "ok: ${LINK_PATH} already links to ${TARGET_REL}"
    exit 0
  fi
  rm -f "${LINK_PATH}"
elif [[ -e "${LINK_PATH}" ]]; then
  echo "error: ${LINK_PATH} exists and is not a symlink; remove it first" >&2
  exit 1
fi

ln -s "${TARGET_REL}" "${LINK_PATH}"
echo "linked ${LINK_PATH} -> ${TARGET_REL}"
