#!/usr/bin/env python3
"""Structural validation for infra/azure Bicep (no Azure CLI required).

`az bicep build` is the real compiler check and must be run where the Azure
CLI is installed (see infra/azure/README.md). This script is the offline
substitute: it catches the classes of error that are checkable without the
compiler — unbalanced delimiters, missing module files, missing required
parameters, hardcoded secrets / subscription IDs, and missing per-module
tags / diagnostics / identity.

Exit 0 = all checks pass, 1 = any check fails. Prints one line per check.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

AZURE_DIR = Path(__file__).resolve().parent
MODULES_DIR = AZURE_DIR / "modules"

# Role definition GUIDs used by the modules (least-privilege assignments).
# Any other GUID in the tree is suspicious — it may be a subscription ID.
KNOWN_ROLE_GUIDS = {
    "ba92f5b4-2d11-453d-a403-e96b0029c9fe",  # Storage Blob Data Contributor
    "2a2b9908-6ea1-4ae2-8e65-a410df84e7d1",  # Storage Blob Data Reader
    "4633458b-17de-408a-b874-0445c86b69e6",  # Key Vault Secrets User
    "a001fd3d-188f-4b5d-8217-442878e5d3e7",  # Cognitive Services OpenAI User
    "8ebe5a00-799e-43f5-93ac-243d3dce5fc7",  # Search Index Data Contributor
    "1407120a-92aa-4202-b7e9-c0e197c71c8f",  # Search Index Data Reader
    "00000000-0000-0000-0000-000000000002",  # Cosmos DB Built-in Data Contributor
    "69a216fc-b8fb-44d8-bc22-1f3c2cd27a39",  # Azure Service Bus Data Sender
    "7f951dda-4ed3-4680-a7ca-43fe172d538d",  # AcrPull
}

# Modules that must carry a managed identity (system-assigned at minimum).
MODULES_REQUIRING_IDENTITY = {
    "app-service", "functions", "aks", "ai-search", "azure-openai",
    "document-intelligence", "machine-learning", "service-bus", "cosmos-db",
}

# Modules exempt from the diagnostics requirement (a workspace cannot
# diagnose to itself; the registry of checks below lists the reason).
DIAGNOSTICS_EXEMPT = {"log-analytics": "workspace is the diagnostics sink itself"}

REQUIRED_MAIN_PARAMS = [
    "environmentName", "location",
    "deployAppService", "deployFunctions", "deployAks", "deployMl",
    "deployEventDriven", "deployCosmos", "deployAzureSql",
    "postgresAdminPassword", "sqlAdminPassword",
]

GUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
SUBSCRIPTION_ID_RE = re.compile(r"/subscriptions/[0-9a-fA-F-]{36}", re.IGNORECASE)
# A literal password/key value (not a parameter reference, not empty).
HARDCODED_SECRET_RE = re.compile(
    r"(?i)(password|passwd|pwd|api[_-]?key|secret)\s*[:=]\s*['\"][^'\"$\s]{8,}['\"]"
)
LISTKEYS_RE = re.compile(r"listKeys\s*\(", re.IGNORECASE)


def strip_comments_and_strings(text: str) -> str:
    """Remove // comments and '...' string literals (Bicep uses single quotes;
    '' is an escaped quote). Keeps newlines so line numbers survive."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        if text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
        elif text[i] == "'":
            out.append(" ")
            i += 1
            while i < n:
                if text.startswith("''", i):
                    i += 2
                elif text[i] == "'":
                    i += 1
                    break
                else:
                    if text[i] == "\n":
                        out.append("\n")
                    i += 1
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def check_balanced(path: Path, text: str, failures: list[str]) -> None:
    stripped = strip_comments_and_strings(text)
    pairs = {"{": "}", "(": ")", "[": "]"}
    stack: list[tuple[str, int]] = []
    for line_no, line in enumerate(stripped.splitlines(), start=1):
        for ch in line:
            if ch in pairs:
                stack.append((ch, line_no))
            elif ch in pairs.values():
                if not stack or pairs[stack[-1][0]] != ch:
                    failures.append(f"{path.name}: unbalanced {ch!r} at line {line_no}")
                    return
                stack.pop()
    if stack:
        opener, line_no = stack[-1]
        failures.append(f"{path.name}: unclosed {opener!r} opened at line {line_no}")


def check_module_refs(main_text: str, failures: list[str]) -> None:
    for m in re.finditer(r"module\s+\w+\s+'([^']+)'", main_text):
        rel = m.group(1)
        target = (AZURE_DIR / rel).resolve()
        if not target.is_file():
            failures.append(f"main.bicep: module reference {rel!r} does not exist")


def check_no_hardcoded_secrets(path: Path, text: str, failures: list[str]) -> None:
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("//"):
            continue
        if HARDCODED_SECRET_RE.search(line):
            failures.append(f"{path.name}:{line_no}: possible hardcoded secret value")
        if LISTKEYS_RE.search(line):
            failures.append(f"{path.name}:{line_no}: listKeys() used — keys must come from Key Vault / managed identity")
        for m in SUBSCRIPTION_ID_RE.finditer(line):
            failures.append(f"{path.name}:{line_no}: hardcoded subscription ID in path")
        for m in GUID_RE.finditer(line):
            if m.group(0).lower() not in KNOWN_ROLE_GUIDS:
                failures.append(f"{path.name}:{line_no}: unknown GUID {m.group(0)} "
                                f"(only known RBAC role GUIDs are allowed)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Structural validation for infra/azure Bicep.")
    parser.add_argument("--path", default=str(AZURE_DIR), help="infra/azure directory")
    args = parser.parse_args(argv)
    azure_dir = Path(args.path)
    modules_dir = azure_dir / "modules"

    failures: list[str] = []
    passed: list[str] = []

    bicep_files = sorted(azure_dir.glob("*.bicep")) + sorted(modules_dir.glob("*.bicep"))
    if not bicep_files:
        print("FAIL: no .bicep files found")
        return 1

    # 1. Balanced delimiters in every file.
    for path in bicep_files:
        before = len(failures)
        check_balanced(path, path.read_text(encoding="utf-8"), failures)
        if len(failures) == before:
            passed.append(f"{path.name}: balanced braces/parens/brackets")

    # 2. main.bicep: required params + toggles + module refs exist.
    main_path = azure_dir / "main.bicep"
    main_text = main_path.read_text(encoding="utf-8")
    for param in REQUIRED_MAIN_PARAMS:
        if re.search(rf"param\s+{re.escape(param)}\b", main_text):
            passed.append(f"main.bicep: required param {param}")
        else:
            failures.append(f"main.bicep: missing required param {param}")
    check_module_refs(main_text, failures)
    if not any("module reference" in f for f in failures):
        passed.append("main.bicep: all module references resolve to files")

    # 3. Every module: tags param, diagnostics, identity where required.
    for path in sorted(modules_dir.glob("*.bicep")):
        text = path.read_text(encoding="utf-8")
        stem = path.stem
        if re.search(r"param\s+tags\b", text):
            passed.append(f"{stem}: tags param present")
        else:
            failures.append(f"{stem}: missing `param tags`")
        if "diagnosticSettings" in text:
            passed.append(f"{stem}: diagnosticSettings present")
        elif stem in DIAGNOSTICS_EXEMPT:
            passed.append(f"{stem}: diagnostics exempt ({DIAGNOSTICS_EXEMPT[stem]})")
        else:
            failures.append(f"{stem}: missing diagnosticSettings to Log Analytics")
        if stem in MODULES_REQUIRING_IDENTITY:
            if re.search(r"identity\s*:\s*\{", text) and "SystemAssigned" in text:
                passed.append(f"{stem}: managed identity (SystemAssigned) present")
            else:
                failures.append(f"{stem}: missing system-assigned managed identity")
        # RBAC: every roleAssignments block must use a named role (no raw Contributor).
        if "roleAssignments" in text and "Contributor" in text and "Data Contributor" not in text and "Built-in Data Contributor" not in text:
            failures.append(f"{stem}: role assignment uses a broad Contributor role")

    # 4. No hardcoded secrets / subscription IDs / unknown GUIDs anywhere.
    for path in bicep_files:
        before = len(failures)
        check_no_hardcoded_secrets(path, path.read_text(encoding="utf-8"), failures)
        if len(failures) == before:
            passed.append(f"{path.name}: no hardcoded secrets/subscription IDs")

    # 5. Param files reference ./main.bicep and only set declared params.
    declared = set(re.findall(r"param\s+(\w+)\b", main_text))
    for param_file in sorted(azure_dir.glob("*.bicepparam*")):
        text = param_file.read_text(encoding="utf-8")
        if "using './main.bicep'" not in text:
            failures.append(f"{param_file.name}: does not declare using './main.bicep'")
            continue
        passed.append(f"{param_file.name}: uses ./main.bicep")
        for param in re.findall(r"param\s+(\w+)\s*=", text):
            if param in declared:
                passed.append(f"{param_file.name}: param {param} is declared in main.bicep")
            else:
                failures.append(f"{param_file.name}: param {param} is NOT declared in main.bicep")

    for line in passed:
        print(f"  PASS {line}")
    for line in failures:
        print(f"  FAIL {line}")
    print(f"\n{len(passed)} checks passed, {len(failures)} failed "
          f"({len(bicep_files)} .bicep files, "
          f"{len(list(azure_dir.glob('*.bicepparam*')))} param files)")
    if failures:
        print("NOTE: this is structural validation only — run `az bicep build` "
              "where the Azure CLI is installed for the real compiler check.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
