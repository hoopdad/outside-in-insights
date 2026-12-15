"""Foundry Hosted Agent entrypoint for the Persona Action Agent workflow."""

from __future__ import annotations

import os

from outside_in_agents.helpers.hosted_entrypoint import serve_hosted_workflow

os.environ.setdefault("OUTSIDE_IN_WORKFLOW", "action_agent")
os.environ["OUTSIDE_IN_ALLOW_DIRECT_INTERNET"] = "false"


def main() -> None:
    serve_hosted_workflow("action_agent")


if __name__ == "__main__":
    main()
