"""Foundry Hosted Agent entrypoint for the Trusted Site Scout workflow."""

from __future__ import annotations

import os

from outside_in_agents.helpers.hosted_entrypoint import serve_hosted_workflow

os.environ.setdefault("OUTSIDE_IN_WORKFLOW", "trusted_site_scout")


def main() -> None:
    serve_hosted_workflow("trusted_site_scout")


if __name__ == "__main__":
    main()
