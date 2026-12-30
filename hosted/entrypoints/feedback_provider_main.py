"""Foundry Hosted Agent entrypoint for the Feedback Provider workflow."""

from __future__ import annotations

import os

from outside_in_agents.helpers.hosted_entrypoint import serve_hosted_workflow

os.environ.setdefault("OUTSIDE_IN_WORKFLOW", "feedback_provider")


def main() -> None:
    serve_hosted_workflow("feedback_provider")


if __name__ == "__main__":
    main()
