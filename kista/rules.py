"""Loads configs/nepal/nrb_rules.yaml: rule versions by effective date. Each value keeps its source,
source date and verified flag, so every result can say which rule (and version) it used."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

RULES_FILE = Path(__file__).resolve().parents[1] / "configs" / "nepal" / "nrb_rules.yaml"


@dataclass
class RuleSet:
    version: str
    effective_from: date
    tree: dict[str, Any]
    note: str = ""
    overrides: dict[str, Any] = field(default_factory=dict)

    def entry(self, path: str) -> dict[str, Any]:
        node: Any = self.tree
        for part in path.split("."):
            node = node[part]
        if not isinstance(node, dict) or "value" not in node:
            raise KeyError(f"{path} is not a rule value")
        return node

    def v(self, path: str) -> Any:
        return self.entry(path)["value"]

    def cite(self, path: str) -> dict[str, Any]:
        e = self.entry(path)
        return {"rule": path, "version": self.version, "effective_from": self.effective_from.isoformat(),
                "value": e["value"], "label": e.get("label", path), "source": e["source"],
                "source_date": str(e["source_date"]), "verified": bool(e.get("verified", False)),
                "kind": "nrb" if path.startswith("nrb.") else "bank_policy",
                "draft_change": path in self.overrides}

    def with_changes(self, changes: dict[str, Any], version: str = "draft") -> "RuleSet":
        """A candidate version (for the rule-change impact check); the file is not touched."""
        t = copy.deepcopy(self.tree)
        out = RuleSet(version, self.effective_from, t, "draft change, not in effect", dict(changes))
        for path, value in changes.items():
            out.entry(path)                          # raises KeyError for an unknown rule
            node = t
            parts = path.split(".")
            for p in parts[:-1]:
                node = node[p]
            node[parts[-1]] = {**node[parts[-1]], "value": value}
        return out

    def all_entries(self) -> list[dict[str, Any]]:
        out = []

        def walk(node: Any, prefix: str) -> None:
            if isinstance(node, dict) and "value" in node and "source" in node:
                out.append(self.cite(prefix))
            elif isinstance(node, dict):
                for k, v in node.items():
                    walk(v, f"{prefix}.{k}" if prefix else k)
        walk(self.tree, "")
        return out


@dataclass
class Rulebook:
    versions: list[RuleSet]
    compliance_claim: str

    @classmethod
    def load(cls, path: Path = RULES_FILE) -> "Rulebook":
        raw = yaml.safe_load(path.read_text())
        if raw.get("compliance_claim") != "none":
            raise ValueError("compliance_claim must stay 'none'")
        vs = []
        for v in raw["versions"]:
            eff = v["effective_from"] if isinstance(v["effective_from"], date) else date.fromisoformat(str(v["effective_from"]))
            vs.append(RuleSet(str(v["version"]), eff, {"nrb": v["nrb"], "policy": v["policy"]}, v.get("effective_from_note", "")))
        vs.sort(key=lambda r: r.effective_from)
        if len({v.version for v in vs}) != len(vs):
            raise ValueError("duplicate rule version name")
        return cls(vs, raw["compliance_claim"])

    def for_date(self, d: date) -> RuleSet:
        live = [v for v in self.versions if v.effective_from <= d]
        if not live:                                 # before the first version: use the first, and say so
            return self.versions[0]
        return live[-1]

    def by_name(self, name: str) -> RuleSet:
        for v in self.versions:
            if v.version == name:
                return v
        raise KeyError(name)
