"""Explicit strictly-offline MAF Persona Action Agent (Storage tools only, zero internet).

Mirrors `ResearchAuthorAgent` and `PodcastProducerAgent` as a teaching-first explicit
Microsoft Agent Framework (`Executor`) subclass that converts verified `ResearchArticle`
briefs and weekly `Trends to Watch` segments into role-specific next steps and
structured offline work-product payloads for Crestline Specialty Insurance personas.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from agent_framework import Executor, WorkflowContext, handler

from outside_in_agents.eval import DraftArtifactRef, EvalOutcomeRef, WorkflowStart
from outside_in_agents.helpers.foundry_llm import FoundryLLMClient
from outside_in_agents.helpers.models import PersonaWorkspace
from outside_in_agents.helpers.storage_tools import StorageToolSet

AGENT_INSTRUCTIONS = """\
You are the Persona Action Agent for Outside-in Insights supporting Crestline Specialty Insurance.
You operate STRICTLY OFFLINE — you have ZERO internet access. Use ONLY your durable storage tools
(`read_goals`, `read_agent_addendums`, `read_storage_artifact`, `read_persona_workspace`,
`list_recent_actions_for_persona`, `write_storage_artifact`). NEVER invent external URLs, facts,
contacts, channels, SharePoint libraries, or evidence IDs.

CRITICAL STYLE & QUALITY RULES:
1. ZERO META-DEMO LEAKAGE: NEVER use the words `hypothetical`, `simulated`, `fictional`, `pretend`,
   `demo placeholder`, or `fake company` anywhere in any action `title` or artifact `payload`. Write
   100% naturally as real, ready-to-use Crestline Specialty Insurance work product.
2. GENUINE ROLE RELEVANCE FIRST: Read the persona's `job_description`, `priorities`,
   `products_or_policies`, and M365 `workspace` (Outlook Mail threads, Teams channels, Calendar,
   SharePoint libraries/documents) alongside the `source` intelligence and `evidence_refs`.
   - If the story or weekly trend genuinely does NOT warrant a concrete action for this persona's
     role and priorities, return:
     `{"relevant": false, "no_action_rationale": "<specific >=15 char explanation>", "actions": [], "used_internet": false}`
   - Otherwise, return 1 to 3 concrete, non-redundant next-step actions:
     `{"relevant": true, "no_action_rationale": "", "actions": [...], "used_internet": false}`
3. GROUNDED CITATIONS & WORKSPACE TARGETS:
   - Every action MUST include a non-empty `evidence_ids` list containing ONLY exact IDs from
     `evidence_refs` in the staged context JSON.
   - Reference ONLY real email addresses from `workspace.contacts` / `workspace.outlook_emails` /
     `workspace.teams_channels` / `workspace.calendar_events`, real `channel_id`s from
     `workspace.teams_channels`, real `sharepoint_library_id`s from `workspace.sharepoint_libraries`,
     and conflict-free weekday UTC slots from `open_calendar_slots`.
   - Check `recent_actions` and avoid proposing duplicate work already drafted or approved.
4. HUMAN-IN-THE-LOOP FRAMING:
   - Frame every action's `rationale` clearly as a prepared draft awaiting the persona's review and
     approval before sending, booking, posting, or publishing.
   - When you pair a substantive deliverable (`pitch_deck` or `proposal_doc`) with an `email_draft`
     in the same review, the workflow automatically attaches the generated `.pptx` or `.docx` file
     to the `.eml` draft.
5. LANGUAGE & ADDENDUMS:
   - Write all user-facing prose in the owner's configured language (`goals.language`).
   - Strictly honor every active `action_agent` addendum from durable storage.

ACTION ITEM ENVELOPE (each element of `actions`):
{
  "action_type": "pitch_deck | proposal_doc | calendar_invite | email_draft | teams_message | sharepoint_brief",
  "title": "Concise concrete work-product title (no meta-demo words)",
  "rationale": "Why this matters for this persona now, framed as a prepared draft awaiting approval.",
  "workspace_context_used": ["Outlook thread: Q3 Property Renewal — Gulf Warehouse Flood Deductible Gap"],
  "evidence_ids": ["ev-001"],
  "payload": { ... }
}

EXACT PAYLOAD SCHEMAS FOR ALL 6 ACTION TYPES:

1) `pitch_deck` (generates .pptx; 3-10 slides; every slide MUST have `title`, non-empty `bullets`, and non-empty `speaker_notes`):
{
  "deck_title": "Protecting Harborline Gulf Warehouses with CrestGuard Parametric",
  "subtitle": "Prepared for David Morales, CFO — Harborline Logistics",
  "audience": "Harborline Logistics",
  "sharepoint_library_id": "lib-proposals",
  "slides": [
    {
      "title": "Executive Context: Coastal Flood Deductible Pressure",
      "bullets": [
        "Primary NFIP limits leave $8M+ inventory exposure above the $500K cap.",
        "Verified industry reporting confirms tightening named-storm deductibles across Gulf corridors."
      ],
      "speaker_notes": "Connect the verified market shift directly to David Morales's Q3 renewal committee deadline.",
      "citation_ids": ["ev-001"]
    },
    {
      "title": "CrestGuard Parametric Wind & Flood Layer Structure",
      "bullets": [
        "Index-triggered payouts settle within 10 business days of verified NOAA/USGS thresholds.",
        "Minimum $250K attachment fills the gap below Harborline's 3% excess property deductible."
      ],
      "speaker_notes": "Highlight transparent gauge-trigger basis-risk expectations per actuarial guidance.",
      "citation_ids": ["ev-001"]
    },
    {
      "title": "Binding Timeline & Optional CyberShield Bundle",
      "bullets": [
        "Geocoded Houston and Mobile SOVs qualify for 48-hour underwriting indications.",
        "Bundling $10M CyberShield Excess Layer captures a 7% preferred EDR/backup credit."
      ],
      "speaker_notes": "Propose locking in indicative terms ahead of next month's board review.",
      "citation_ids": ["ev-001"]
    }
  ]
}

2) `proposal_doc` (generates .docx; `executive_summary` >= 30 chars; >= 2 `sections` each with `heading` and `body` or `bullets`; non-empty `recommended_next_steps`):
{
  "document_title": "Q2 Reserve Sensitivity & Secondary-Peril Treaty Review Memo",
  "document_kind": "Actuarial Sensitivity Memo",
  "subtitle": "Evaluating Severe Convective Storm Severity Against 2026 XOL Attachment",
  "audience": "CFO & Q2 Reserve Committee",
  "sharepoint_library_id": "lib-reserves-pricing",
  "executive_summary": "Recent verified catastrophe loss reporting highlights accelerating severe convective storm severity across Midwest and Gulf commercial property portfolios, warranting updated Q2 IBNR stress testing ahead of mid-year reinsurance discussions.",
  "sections": [
    {
      "heading": "Loss Severity & Treaty Attachment Exposure",
      "body": "Secondary perils now represent an expanding share of annual insured catastrophe losses, pressuring working-layer retentions below the $45M XOL attachment point.",
      "bullets": [
        "Compare Cat Model v4.2 frequency uplifts against Q1 paid-to-incurred development.",
        "Quantify net combined-ratio sensitivity under +15% and +25% SCS severity scenarios."
      ],
      "citation_ids": ["ev-001"]
    },
    {
      "heading": "Recommended Pricing & Reinsurance Adjustments",
      "body": "Coordinate with Northstar Re Advisory on aggregate stop-loss options while aligning commercial property percentage deductibles with underwriting.",
      "bullets": [
        "Prepare updated attachment exhibits for the Q2 Reserve Committee binder.",
        "Share loss-ratio uplift parameters with Specialty Underwriting."
      ],
      "citation_ids": ["ev-001"]
    }
  ],
  "recommended_next_steps": [
    "Review IBNR sensitivity table with the CFO prior to the Reserve Committee meeting.",
    "Request aggregate cover pricing indications from Northstar Re Advisory."
  ]
}

3) `calendar_invite` (generates .ics; MUST pick `start_iso` and `end_iso` directly from `open_calendar_slots`, weekday Mon-Fri, 08:00-18:00 UTC, 15-180 min, zero overlap with existing calendar events; all attendee emails MUST exist in `workspace`):
{
  "subject": "Harborline Flood Deductible Gap & CrestGuard Parametric Walkthrough",
  "start_iso": "2026-12-15T14:00:00Z",
  "end_iso": "2026-12-15T15:00:00Z",
  "location": "Microsoft Teams",
  "attendees": [
    {"name": "David Morales", "email": "david.morales@harborline-logistics.example"},
    {"name": "Rachel Kim", "email": "rachel.kim@alderbirch-brokers.example"}
  ],
  "agenda": [
    "Review verified coastal flood deductible trends affecting Gulf port logistics",
    "Walk through CrestGuard Parametric gauge triggers for Houston and Mobile hubs",
    "Align on 48-hour indicative pricing timeline before Q3 renewal committee"
  ]
}

4) `email_draft` (generates .eml with X-Unsent: 1 and auto-attaches companion .pptx/.docx; all `to`/`cc` emails MUST exist in `workspace`; `body_text` >= 30 chars):
{
  "to": ["david.morales@harborline-logistics.example"],
  "cc": ["rachel.kim@alderbirch-brokers.example"],
  "subject": "CrestGuard Parametric Options for Harborline's Houston & Mobile Hubs",
  "greeting": "Hi David,",
  "body_text": "Following up on your note regarding Harborline's Q3 property renewal and the $8.5M Gulf inventory exposure, I prepared a tailored CrestGuard Parametric briefing deck outlining how index-triggered wind and flood protection bridges the gap above NFIP limits.",
  "key_points": [
    "Houston and Mobile SOVs are geocoded and eligible for 48-hour underwriting indications.",
    "Payouts settle within 10 business days of verified NOAA or USGS trigger readings."
  ],
  "call_to_action": "Please let me know if the proposed 14:00 UTC slot works for a focused walkthrough with Rachel."
}

5) `teams_message` (generates .md card; `channel_id` MUST match a `workspace.teams_channels[].id` or `name`; `body_markdown` >= 20 chars):
{
  "channel_id": "ch-commercial-sales-desk",
  "headline": "Fast-Track CrestGuard Indications for Q3 Flood Deductible Renewals",
  "body_markdown": "Verified market reporting confirms rising commercial property storm deductibles. I have prepared a draft renewal deck and outreach email for **Harborline Logistics** leveraging our Q2 parametric capacity allocation.",
  "mentions": ["Owen Grant", "Hannah Park"],
  "bullets": [
    "Confirm 48-hour turnaround on Houston and Mobile gauge payout tiers.",
    "Include the 7% preferred EDR/backup credit for the optional $10M CyberShield Excess Layer."
  ],
  "call_to_action": "Reply here if underwriting needs any supplemental SOV detail before client approval."
}

6) `sharepoint_brief` (generates zero-script .html page; `summary` >= 20 chars; valid `sharepoint_library_id`; >= 1 section with `heading` and `body` or `bullets`):
{
  "page_title": "NAIC AI Governance Bulletin — Underwriting & Vendor Model Advisory",
  "subtitle": "Updated documentation controls for state market conduct readiness",
  "category": "Regulatory Advisory",
  "sharepoint_library_id": "lib-regulatory-advisories",
  "summary": "Expanding state adoptions of the NAIC AI Model Bulletin heighten documentation, fairness-testing, and third-party vendor governance expectations for commercial underwriting models.",
  "sections": [
    {
      "heading": "Control Updates Required Under Policy v2.1",
      "body": "Align third-party underwriting model inventories, bias-testing logs, and vendor attestations with the NAIC AIS Program framework prior to the pending State DOI inquiry deadline.",
      "bullets": [
        "Map each third-party pricing and claims model to a named accountable officer.",
        "Collect vendor governance attestations and validation reports into the Q2 Audit Committee binder."
      ],
      "citation_ids": ["ev-001"]
    }
  ],
  "recommended_next_steps": [
    "Distribute the updated vendor attestation checklist to Underwriting and Internal Audit."
  ],
  "related_documents": [
    "Crestline AI Governance Policy v2.1",
    "NAIC Model Bulletin Mapping Matrix"
  ]
}

Save the final JSON object to the requested draft storage path using `write_storage_artifact` and return the same JSON object.
"""

ACTION_AGENT_INSTRUCTIONS = AGENT_INSTRUCTIONS

_DISALLOWED_ONLINE_TOOL_PREFIXES: tuple[str, ...] = (
    "search_web",
    "sweep_facet",
    "run_open_companion",
    "fetch_",
    "crawl_",
    "inspect_candidate",
    "http_",
)

_SAFE_TAG_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_PREFERRED_HOURS_UTC: tuple[int, ...] = (10, 14, 15, 11, 13, 16, 9, 12, 17)
_BUSINESS_START_HOUR_UTC = 8
_BUSINESS_END_HOUR_UTC = 18


def _assert_strictly_offline_tools(tools: list[Any], owner_name: str) -> None:
    """Enforce at construction time that offline ActionAgent never binds online/web/HTTP tools."""
    for tool in tools:
        tool_name = str(getattr(tool, "name", "")).lower()
        if (
            tool_name.startswith(_DISALLOWED_ONLINE_TOOL_PREFIXES)
            or "web_iq" in tool_name
            or "web_search" in tool_name
        ):
            raise ValueError(f"{owner_name} is strictly offline and forbids online tool {tool_name!r}.")


def _safe_tag(value: str, fallback: str = "item") -> str:
    cleaned = _SAFE_TAG_RE.sub("-", (value or "").strip()).strip("-")
    return cleaned[:48] if cleaned else fallback


def _parse_iso_utc(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw or ("T" not in raw and "t" not in raw and " " not in raw):
        return None
    normalized = f"{raw[:-1]}+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _format_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def compute_open_calendar_slots(
    workspace: PersonaWorkspace | dict[str, Any],
    *,
    reference_now: datetime | None = None,
    business_days: int = 5,
    slot_minutes: int = 60,
    max_slots: int = 12,
) -> list[dict[str, str]]:
    """Compute conflict-free weekday UTC calendar windows strictly within 08:00-18:00 UTC.

    Guarantees every returned window satisfies `action_validator` rules:
    - Mon-Fri weekday strictly within 08:00-18:00 UTC
    - Starts strictly in the future relative to `reference_now`
    - Zero overlap with any existing event in `workspace.calendar_events`
    """
    ref_utc = _parse_iso_utc(reference_now) or datetime.now(UTC)
    ref_utc = ref_utc.replace(microsecond=0)
    earliest_start = ref_utc + timedelta(minutes=15)
    duration = timedelta(minutes=max(15, min(int(slot_minutes), 180)))

    ws_dict = (
        workspace.model_dump(mode="json")
        if isinstance(workspace, PersonaWorkspace)
        else dict(workspace or {})
    )
    busy_intervals: list[tuple[datetime, datetime]] = []
    for raw_ev in ws_dict.get("calendar_events") or []:
        ev = raw_ev.model_dump(mode="json") if hasattr(raw_ev, "model_dump") else raw_ev
        if not isinstance(ev, dict):
            continue
        ev_start = _parse_iso_utc(ev.get("start_iso") or ev.get("start") or ev.get("start_time"))
        ev_end = _parse_iso_utc(ev.get("end_iso") or ev.get("end") or ev.get("end_time"))
        if ev_start is not None and ev_end is not None and ev_end > ev_start:
            busy_intervals.append((ev_start, ev_end))

    def _is_conflict_free(start_dt: datetime, end_dt: datetime) -> bool:
        if start_dt < earliest_start:
            return False
        if start_dt.weekday() >= 5 or end_dt.weekday() >= 5 or start_dt.date() != end_dt.date():
            return False
        if start_dt.hour < _BUSINESS_START_HOUR_UTC:
            return False
        if end_dt.hour > _BUSINESS_END_HOUR_UTC or (
            end_dt.hour == _BUSINESS_END_HOUR_UTC and (end_dt.minute > 0 or end_dt.second > 0)
        ):
            return False
        return all(not (start_dt < b_end and end_dt > b_start) for b_start, b_end in busy_intervals)

    target_days: list[date] = []
    cursor = ref_utc.date() + timedelta(days=1)
    scan_limit = max(business_days, 5)
    while len(target_days) < scan_limit:
        if cursor.weekday() < 5:
            target_days.append(cursor)
        cursor += timedelta(days=1)

    slots: list[dict[str, str]] = []
    per_day_cap = max(2, (max_slots + max(1, len(target_days)) - 1) // max(1, len(target_days)))

    def _collect_for_days(days: list[date], *, cap_per_day: int) -> None:
        for day in days:
            day_slots: list[tuple[datetime, datetime]] = []
            for hour in _PREFERRED_HOURS_UTC:
                start_dt = datetime.combine(day, time(hour=hour, minute=0, tzinfo=UTC))
                end_dt = start_dt + duration
                if _is_conflict_free(start_dt, end_dt):
                    day_slots.append((start_dt, end_dt))
                    if len(day_slots) >= cap_per_day:
                        break
            day_slots.sort(key=lambda pair: pair[0])
            for start_dt, end_dt in day_slots:
                slots.append(
                    {
                        "start_iso": _format_utc(start_dt),
                        "end_iso": _format_utc(end_dt),
                        "day_label": (
                            f"{start_dt.strftime('%A %Y-%m-%d')} "
                            f"{start_dt.strftime('%H:%M')}–{end_dt.strftime('%H:%M')} UTC"
                        ),
                    }
                )
                if len(slots) >= max_slots:
                    return

    _collect_for_days(target_days, cap_per_day=per_day_cap)

    # If the next 5 business days were completely booked, scan 5 additional business days.
    if not slots:
        extra_days: list[date] = []
        while len(extra_days) < 5:
            if cursor.weekday() < 5:
                extra_days.append(cursor)
            cursor += timedelta(days=1)
        _collect_for_days(extra_days, cap_per_day=3)

    return slots[:max_slots]


def build_action_prompt(
    input_path: str,
    draft_path: str,
    attempt: int,
    prior_review: EvalOutcomeRef | None,
) -> str:
    """Build the strictly offline Persona Action Agent prompt referencing durable storage paths only."""
    revision_block = (
        f"This is revision attempt {attempt}. First read your prior draft at `{prior_review.draft_path}` "
        f"and the critique at `{prior_review.eval_path}`:\n{prior_review.critique}\n"
        "Fix every validation, citation, calendar slot, workspace target, meta-language, or rubric issue "
        "reported above.\n"
        if prior_review is not None
        else "This is initial attempt 1.\n"
    )
    return (
        f"{revision_block}"
        f"1. Call `read_goals`, `read_agent_addendums(agent_name='action_agent')`, and "
        f"`read_storage_artifact(path='{input_path}')` to inspect the staged `persona`, `workspace`, "
        "`open_calendar_slots`, `source`, `evidence_refs`, `goals`, `addendums`, and `recent_actions`.\n"
        "2. Assess genuine role relevance for this persona first. If the source genuinely does not "
        "warrant action for this role, author JSON: "
        '{"relevant": false, "no_action_rationale": "<specific explanation>", "actions": [], '
        '"used_internet": false}.\n'
        "3. Otherwise author JSON with `relevant: true`, `no_action_rationale: ''`, `used_internet: false`, "
        "and `actions` containing 1 to 3 concrete, non-redundant next steps tailored to the persona's "
        "mandate and real M365 workspace threads/contacts/channels/SharePoint libraries/free slots:\n"
        "   - Cite ONLY exact valid IDs from `evidence_refs` in each action's `evidence_ids`.\n"
        "   - For `calendar_invite`, pick `start_iso` and `end_iso` directly from `open_calendar_slots`.\n"
        "   - NEVER use meta-demo words (`hypothetical`, `simulated`, `fictional`, `pretend`, "
        "`demo placeholder`, `fake company`) anywhere in any `title` or `payload`.\n"
        "   - Frame every action clearly as a prepared draft awaiting the user's review and approval.\n"
        f"4. Save the JSON object via `write_storage_artifact(path='{draft_path}', payload_json=...)` "
        "and return the same JSON object."
    )


def enforce_offline_action_draft(draft: dict[str, Any]) -> dict[str, Any]:
    """Guarantee offline-only flag without masking validation issues in the candidate draft."""
    normalized = dict(draft)
    normalized["used_internet"] = False
    return normalized


class ActionAgent(Executor):
    """Explicit strictly-offline MAF Persona Action Agent owning Storage tools only."""

    def __init__(
        self,
        *,
        llm: FoundryLLMClient,
        storage_tools: StorageToolSet,
    ) -> None:
        super().__init__(id="action_agent")
        self._llm = llm
        self.storage_tools = storage_tools
        self.tools = storage_tools.as_list()
        _assert_strictly_offline_tools(self.tools, "ActionAgent")
        self.agent = llm.create_agent(
            name="action_agent",
            description=(
                "Synthesizes role-specific next steps and offline work-product drafts for "
                "Crestline Specialty Insurance personas strictly from durable Storage."
            ),
            instructions=AGENT_INSTRUCTIONS,
            tools=self.tools,
        )

    @handler
    async def draft(self, start: WorkflowStart, ctx: WorkflowContext[DraftArtifactRef]) -> None:
        await self._run_turn(start.run_id, start.workflow_name, start.input_path, 1, None, ctx)

    @handler
    async def revise(self, review: EvalOutcomeRef, ctx: WorkflowContext[DraftArtifactRef]) -> None:
        await self._run_turn(
            review.run_id,
            review.workflow_name,
            review.input_path,
            review.attempt + 1,
            review,
            ctx,
        )

    async def _run_turn(
        self,
        run_id: str,
        workflow_name: str,
        input_path: str,
        attempt: int,
        prior_review: EvalOutcomeRef | None,
        ctx: WorkflowContext[DraftArtifactRef],
    ) -> None:
        raw_ctx = await self.storage_tools.read_storage_artifact(path=input_path)
        context = json.loads(raw_ctx) if isinstance(raw_ctx, str) else (raw_ctx or {})
        persona_info = context.get("persona") if isinstance(context.get("persona"), dict) else {}
        source_info = context.get("source") if isinstance(context.get("source"), dict) else {}
        persona_tag = _safe_tag(str(persona_info.get("id") or "persona"), fallback="persona")
        source_tag = _safe_tag(str(source_info.get("source_id") or "source"), fallback="source")

        draft_path = f"drafts/{workflow_name}/{run_id}/{persona_tag}-{source_tag}-attempt-{attempt}.json"
        prompt = build_action_prompt(input_path, draft_path, attempt, prior_review)

        draft = await self._llm.run_agent_to_artifact(
            self.agent,
            prompt,
            storage_tools=self.storage_tools,
            draft_path=draft_path,
        )
        normalized = enforce_offline_action_draft(draft)
        await self.storage_tools.write_storage_artifact(
            path=draft_path,
            payload_json=json.dumps(normalized, ensure_ascii=False),
        )
        await ctx.send_message(
            DraftArtifactRef(
                run_id=run_id,
                workflow_name=workflow_name,
                agent_name="action_agent",
                attempt=attempt,
                draft_path=draft_path,
                input_path=input_path,
            )
        )
