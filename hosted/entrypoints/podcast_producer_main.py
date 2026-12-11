"""Foundry Hosted Agent entrypoint for the Weekly Podcast Producer workflow."""

from __future__ import annotations

import os

from outside_in_agents.helpers.hosted_entrypoint import serve_hosted_workflow

os.environ.setdefault("OUTSIDE_IN_WORKFLOW", "podcast_producer")
os.environ["OUTSIDE_IN_ALLOW_DIRECT_INTERNET"] = "false"


def main() -> None:
    serve_hosted_workflow("podcast_producer")


if __name__ == "__main__":
    main()
