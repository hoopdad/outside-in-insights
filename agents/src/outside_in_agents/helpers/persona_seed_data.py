"""Seed profiles and rolling M365 workspace fixtures for the 3 fixed Insurance personas.

All addresses use RFC 2606 ``.example`` domains so public-repo secret hygiene
remains clean and zero real organizations or individuals are referenced.
Workspace content reads naturally as authentic day-to-day insurance carrier
operations at Crestline Specialty Insurance.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from outside_in_agents.helpers.models import (
    PersonaId,
    PersonaProfile,
    PersonaWorkspace,
    SimulatedCalendarEvent,
    SimulatedEmail,
    SimulatedSharePointItem,
    SimulatedTeamsChannel,
    SimulatedTeamsMessage,
)

COMPANY_NAME = "Crestline Specialty Insurance"


def _normalize_reference_now(reference_now: datetime | None) -> datetime:
    if reference_now is None:
        return datetime.now(UTC).replace(microsecond=0)
    if reference_now.tzinfo is None:
        return reference_now.replace(tzinfo=UTC, microsecond=0)
    return reference_now.astimezone(UTC).replace(microsecond=0)


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _past_iso(ref: datetime, *, days: int = 0, hours: int = 0, minutes: int = 0) -> str:
    return _iso_utc(ref - timedelta(days=days, hours=hours, minutes=minutes))


def _next_business_days(reference_now: datetime, count: int = 5) -> list[date]:
    """Return the next ``count`` weekdays (Mon-Fri) strictly after ``reference_now.date()``."""
    days: list[date] = []
    cursor = reference_now.date() + timedelta(days=1)
    while len(days) < count:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def _slot_iso(day: date, hour: int, minute: int = 0) -> str:
    return _iso_utc(datetime.combine(day, time(hour=hour, minute=minute, tzinfo=UTC)))


def build_seed_personas() -> list[PersonaProfile]:
    """Return the 3 fixed Crestline Specialty Insurance persona profiles."""
    return [
        PersonaProfile(
            id="commercial_ae",
            name="Elena Vance",
            role_title="Commercial Account Executive",
            department="Commercial Specialty Distribution",
            company_name=COMPANY_NAME,
            email="elena.vance@crestline-ins.example",
            avatar_initials="EV",
            job_description=(
                "Grow and retain mid-market commercial property, parametric catastrophe, excess cyber, "
                "and commercial fleet accounts across coastal and logistics corridors. Partner with "
                "retail and wholesale brokers alongside Crestline Specialty Underwriting to position "
                "timely coverage upgrades, close renewal gaps, and defend high-value accounts."
            ),
            priorities=[
                "Close the Harborline Logistics Q3 renewal by addressing their Gulf warehouse flood deductible gap with CrestGuard Parametric Wind & Flood.",
                "Partner with Alder & Birch Risk Partners to pitch severe convective storm deductible buy-downs across mid-market commercial property accounts.",
                "Protect retention on Bluewater Coastal Hospitality's 6-property coastal portfolio ahead of hurricane season.",
                "Expand CyberShield Excess Layer ($10M-$25M) and FleetTelemetry Commercial Auto adoption across Summit Manufacturing and logistics prospects.",
            ],
            products_or_policies=[
                "CrestGuard Parametric Wind & Flood — index-triggered commercial property protection filling NFIP and high-deductible catastrophe gaps.",
                "CyberShield Excess Layer — $10M-$25M excess cyber liability for mid-market logistics, hospitality, and manufacturing accounts.",
                "FleetTelemetry Commercial Auto — telematics-priced commercial fleet coverage with active loss-control analytics.",
            ],
            sharepoint_site_name="Commercial Sales & Product Hub",
        ),
        PersonaProfile(
            id="chief_risk_actuary",
            name="Marcus Thorne, FCAS",
            role_title="Chief Risk & Actuarial Lead",
            department="Enterprise Risk & Actuarial",
            company_name=COMPANY_NAME,
            email="marcus.thorne@crestline-ins.example",
            avatar_initials="MT",
            job_description=(
                "Monitor catastrophe loss severity, secondary perils (severe convective storm, inland "
                "flood, wildfire), reinsurance treaty pricing and attachment points, quarterly loss-reserve "
                "adequacy, and actuarial AI pricing model performance to protect Crestline's combined "
                "ratio and risk-based capital position."
            ),
            priorities=[
                "Assess severe convective storm and inland flood severity trends against Crestline's 2026 Property Catastrophe XOL Treaty attachment ($45M per-occurrence).",
                "Deliver Q2 Reserve Committee IBNR sensitivity exhibits and combined-ratio variance analysis with the CFO.",
                "Calibrate Cat Model v4.2 secondary-peril frequency uplifts across Midwest and Gulf commercial property exposures.",
                "Coordinate mid-year reinsurance renewal and aggregate protection structure with Northstar Re Advisory.",
                "Audit actuarial AI pricing and FleetTelemetry models for drift, loss-ratio lift, and documentation readiness.",
            ],
            products_or_policies=[
                "2026 Property Catastrophe XOL Treaty Program ($45M attachment, $160M exhaustion).",
                "Secondary Peril Loss Ratio & Pricing Framework (SCS, Inland Flood, Wildfire).",
                "Quarterly IBNR Reserve Sensitivity & Combined Ratio Playbook.",
                "Actuarial AI Pricing & Telemetry Model Inventory.",
            ],
            sharepoint_site_name="Actuarial & Enterprise Risk Library",
        ),
        PersonaProfile(
            id="regulatory_counsel",
            name="Priya Nair, JD",
            role_title="VP, Regulatory & Compliance Counsel",
            department="Legal, Regulatory & Compliance",
            company_name=COMPANY_NAME,
            email="priya.nair@crestline-ins.example",
            avatar_initials="PN",
            job_description=(
                "Track NAIC model bulletins, state Department of Insurance (DOI) rate-filing rulings, "
                "AI governance and third-party vendor model expectations, market conduct inquiries, and "
                "solvency legislation. Translate regulatory developments into Crestline policy updates, "
                "defensible filing packages, and auditable internal controls."
            ),
            priorities=[
                "Prepare a complete, auditable response to the State DOI market conduct inquiry on third-party AI vendor governance within the 30-day window.",
                "Update Crestline AI Governance Policy v2.1 to align with expanding state adoptions of the NAIC AI Model Bulletin.",
                "Advise the Chief Underwriting Officer and filing managers on multi-state catastrophe-model transparency requirements in commercial property rate filings.",
                "Deliver the Q2 AI governance control evidence package with Internal Audit ahead of the Audit Committee review.",
            ],
            products_or_policies=[
                "Crestline AI Governance Policy v2.1 (AIS Program & Third-Party Vendor Oversight).",
                "Multi-State Commercial Property Rate & Form Filing Compliance Program.",
                "NAIC AI Model Bulletin State Adoption & Control Mapping Matrix.",
                "Third-Party Model & Data Vendor Risk Assessment Standards.",
            ],
            sharepoint_site_name="Legal & Regulatory Compliance Portal",
        ),
    ]


def _build_commercial_ae_workspace(ref: datetime) -> PersonaWorkspace:
    days = _next_business_days(ref, 5)
    contacts = [
        {
            "name": "David Morales",
            "email": "david.morales@harborline-logistics.example",
            "role": "Chief Financial Officer",
            "org": "Harborline Logistics",
        },
        {
            "name": "Rachel Kim",
            "email": "rachel.kim@alderbirch-brokers.example",
            "role": "Senior Vice President, Commercial Brokerage",
            "org": "Alder & Birch Risk Partners",
        },
        {
            "name": "Owen Grant",
            "email": "owen.grant@crestline-ins.example",
            "role": "VP, Specialty Underwriting",
            "org": COMPANY_NAME,
        },
        {
            "name": "Clara Bennett",
            "email": "clara.bennett@bluewater-coastal.example",
            "role": "Director of Risk & Facilities",
            "org": "Bluewater Coastal Hospitality",
        },
        {
            "name": "Victor Alvarez",
            "email": "victor.alvarez@summit-mfg.example",
            "role": "VP, Operations & Risk",
            "org": "Summit Manufacturing Group",
        },
        {
            "name": "Hannah Park",
            "email": "hannah.park@crestline-ins.example",
            "role": "Commercial Underwriting Specialist",
            "org": COMPANY_NAME,
        },
        {
            "name": "Marcus Thorne, FCAS",
            "email": "marcus.thorne@crestline-ins.example",
            "role": "Chief Risk & Actuarial Lead",
            "org": COMPANY_NAME,
        },
    ]

    emails = [
        SimulatedEmail(
            id="mail-ae-01",
            folder="inbox",
            from_name="David Morales",
            from_email="david.morales@harborline-logistics.example",
            to=["elena.vance@crestline-ins.example"],
            cc=["rachel.kim@alderbirch-brokers.example"],
            subject="Q3 Property Renewal — Gulf Warehouse Flood Deductible Gap",
            body=(
                "Elena,\n\n"
                "Ahead of our Q3 property renewal committee next month, our board flagged the exposure "
                "at our Houston and Mobile port distribution hubs. Together those facilities hold $8.5M "
                "in client inventory, and our primary NFIP limit caps out at $500K with a 3% named-storm "
                "deductible on the excess property tower.\n\n"
                "Can you walk us through how CrestGuard Parametric Wind & Flood would layer over that "
                "deductible gap, including historical payout triggers and binding timelines? We also "
                "want to see whether bundling a $10M CyberShield Excess Layer makes sense while we "
                "review total risk spend.\n\n"
                "Best,\nDavid Morales\nCFO, Harborline Logistics"
            ),
            received_at=_past_iso(ref, days=1, hours=3),
            unread=True,
            attachments=[
                {
                    "filename": "Harborline-Gulf-Locations-SOV-2026.xlsx",
                    "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                }
            ],
        ),
        SimulatedEmail(
            id="mail-ae-02",
            folder="inbox",
            from_name="Rachel Kim",
            from_email="rachel.kim@alderbirch-brokers.example",
            to=["elena.vance@crestline-ins.example"],
            cc=["hannah.park@crestline-ins.example"],
            subject="Mid-Market Convective Storm Deductible Buy-Downs & Summit Mfg Cyber",
            body=(
                "Hi Elena,\n\n"
                "Three of our Midwest and Southeast commercial property accounts were just handed 5% "
                "wind/hail deductibles at renewal by incumbent carriers. Clients are actively asking "
                "for parametric or structured deductible buy-downs before Q3.\n\n"
                "Separately, Victor Alvarez at Summit Manufacturing asked for an indicative view on "
                "CyberShield Excess Layer ($15M xs $10M) alongside FleetTelemetry Commercial Auto "
                "for their 140-truck regional fleet. Let's align before Thursday's strategy call.\n\n"
                "Thanks,\nRachel Kim\nSVP, Alder & Birch Risk Partners"
            ),
            received_at=_past_iso(ref, days=2, hours=5),
            unread=True,
        ),
        SimulatedEmail(
            id="mail-ae-03",
            folder="inbox",
            from_name="Owen Grant",
            from_email="owen.grant@crestline-ins.example",
            to=["elena.vance@crestline-ins.example"],
            cc=["hannah.park@crestline-ins.example", "marcus.thorne@crestline-ins.example"],
            subject="Q2 CrestGuard Parametric Capacity Allocation & Fast-Track Pricing",
            body=(
                "Team,\n\n"
                "Specialty Underwriting secured an additional $15M in Q2/Q3 aggregate capacity for "
                "CrestGuard Parametric Wind & Flood in Tier-1 and Tier-2 coastal logistics and "
                "hospitality classes. For accounts with clean geocoded SOVs, we can turn around "
                "parametric trigger indications within 48 hours.\n\n"
                "Minimum attachment starts at $250K with payouts settling within 10 business days of "
                "verified NOAA wind speed or USGS/gauge flood thresholds. Please prioritize active "
                "Q3 renewals like Harborline Logistics and Bluewater Coastal.\n\n"
                "Regards,\nOwen Grant\nVP, Specialty Underwriting"
            ),
            received_at=_past_iso(ref, days=3, hours=2),
            unread=False,
        ),
        SimulatedEmail(
            id="mail-ae-04",
            folder="inbox",
            from_name="Clara Bennett",
            from_email="clara.bennett@bluewater-coastal.example",
            to=["elena.vance@crestline-ins.example"],
            cc=["rachel.kim@alderbirch-brokers.example"],
            subject="Bluewater Coastal Hospitality — Pre-Season Renewal Prep (6 Resort Properties)",
            body=(
                "Elena,\n\n"
                "Our executive committee is reviewing business interruption and wind-driven surge "
                "coverage across our 6 coastal resort properties before peak hurricane season. Last "
                "year's prolonged power outage created unrecovered operating expense even where "
                "physical damage stayed below our wind deductible.\n\n"
                "Please bring a concise executive summary and pricing scenarios showing how "
                "CrestGuard Parametric could cover immediate post-storm liquidity and payroll continuity.\n\n"
                "Warm regards,\nClara Bennett\nDirector of Risk & Facilities, Bluewater Coastal Hospitality"
            ),
            received_at=_past_iso(ref, days=4, hours=6),
            unread=False,
        ),
    ]

    teams_channels = [
        SimulatedTeamsChannel(
            id="ch-commercial-sales-desk",
            name="#commercial-sales-desk",
            description="Mid-market commercial account strategy, renewal defense, and competitive product positioning.",
            members=[
                {
                    "name": "Elena Vance",
                    "email": "elena.vance@crestline-ins.example",
                    "role": "Commercial Account Executive",
                },
                {
                    "name": "Owen Grant",
                    "email": "owen.grant@crestline-ins.example",
                    "role": "VP, Specialty Underwriting",
                },
                {
                    "name": "Hannah Park",
                    "email": "hannah.park@crestline-ins.example",
                    "role": "Commercial Underwriting Specialist",
                },
            ],
            messages=[
                SimulatedTeamsMessage(
                    id="tm-ae-01",
                    author_name="Hannah Park",
                    author_role="Commercial Underwriting Specialist",
                    posted_at=_past_iso(ref, days=2, hours=4),
                    headline="Harborline Logistics SOV Geocoding Complete",
                    body_markdown=(
                        "Completed geocoding on Harborline's Houston and Mobile warehouse schedules. "
                        "Both sites qualify for **CrestGuard Parametric Flood** gauge triggers with "
                        "clean historical data back to 2005. Ready to build pricing tiers whenever "
                        "@Elena Vance confirms target limits."
                    ),
                    mentions=["Elena Vance"],
                ),
                SimulatedTeamsMessage(
                    id="tm-ae-02",
                    author_name="Elena Vance",
                    author_role="Commercial Account Executive",
                    posted_at=_past_iso(ref, days=1, hours=7),
                    headline="Q3 Pipeline Priority: Deductible Gap & Cyber Excess Bundles",
                    body_markdown=(
                        "Alder & Birch flagged strong demand for wind/hail deductible buy-downs plus "
                        "**CyberShield Excess Layer** ($10M-$15M). Preparing tailored renewal pitches "
                        "for Harborline Logistics, Bluewater Coastal, and Summit Manufacturing this week."
                    ),
                    mentions=["Owen Grant", "Hannah Park"],
                ),
                SimulatedTeamsMessage(
                    id="tm-ae-03",
                    author_name="Owen Grant",
                    author_role="VP, Specialty Underwriting",
                    posted_at=_past_iso(ref, hours=18),
                    headline="CyberShield Excess Appetite Update",
                    body_markdown=(
                        "Reminder: **CyberShield Excess Layer** offers a 7% preferred credit for "
                        "accounts with verified EDR + immutable offline backups. Worth highlighting "
                        "in both Harborline and Summit Manufacturing proposals."
                    ),
                    mentions=["Elena Vance"],
                ),
            ],
        ),
        SimulatedTeamsChannel(
            id="ch-underwriting-broker-sync",
            name="#underwriting-broker-sync",
            description="Cross-functional desk aligning broker submissions, parametric trigger structures, and fleet telematics credits.",
            members=[
                {
                    "name": "Elena Vance",
                    "email": "elena.vance@crestline-ins.example",
                    "role": "Commercial Account Executive",
                },
                {
                    "name": "Owen Grant",
                    "email": "owen.grant@crestline-ins.example",
                    "role": "VP, Specialty Underwriting",
                },
                {
                    "name": "Hannah Park",
                    "email": "hannah.park@crestline-ins.example",
                    "role": "Commercial Underwriting Specialist",
                },
                {
                    "name": "Marcus Thorne, FCAS",
                    "email": "marcus.thorne@crestline-ins.example",
                    "role": "Chief Risk & Actuarial Lead",
                },
            ],
            messages=[
                SimulatedTeamsMessage(
                    id="tm-ae-04",
                    author_name="Owen Grant",
                    author_role="VP, Specialty Underwriting",
                    posted_at=_past_iso(ref, days=3, hours=1),
                    headline="FleetTelemetry Commercial Auto Loss-Control Credits",
                    body_markdown=(
                        "Actuarial approved up to **12% upfront FleetTelemetry credit** for regional "
                        "fleets over 100 power units deploying dashcam + harsh-braking telemetry. "
                        "Great hook for Summit Manufacturing's 140-truck fleet."
                    ),
                    mentions=["Elena Vance", "Marcus Thorne, FCAS"],
                ),
                SimulatedTeamsMessage(
                    id="tm-ae-05",
                    author_name="Marcus Thorne, FCAS",
                    author_role="Chief Risk & Actuarial Lead",
                    posted_at=_past_iso(ref, days=1, hours=2),
                    headline="Parametric Basis-Risk Guidance for Client Decks",
                    body_markdown=(
                        "When presenting **CrestGuard Parametric** to CFOs, include a clear visual "
                        "comparing gauge/wind-speed step payouts vs. traditional indemnity loss "
                        "adjustment timelines so basis-risk expectations are transparent upfront."
                    ),
                    mentions=["Elena Vance", "Owen Grant"],
                ),
            ],
        ),
    ]

    # Rolling 5 business days: guaranteed conflict-free 1-hour windows at 10:00-11:00Z and 14:00-15:00Z daily,
    # plus 15:00-16:00Z open on days[0], days[1], days[3], days[4].
    calendar_events = [
        SimulatedCalendarEvent(
            id="cal-ae-01",
            subject="Weekly Commercial Pipeline & Capacity Standup",
            start_iso=_slot_iso(days[0], 13, 0),
            end_iso=_slot_iso(days[0], 13, 45),
            organizer_name="Owen Grant",
            organizer_email="owen.grant@crestline-ins.example",
            attendees=[
                {"name": "Elena Vance", "email": "elena.vance@crestline-ins.example"},
                {"name": "Hannah Park", "email": "hannah.park@crestline-ins.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Review Q2/Q3 CrestGuard parametric capacity utilization",
                "Track Harborline Logistics and Bluewater Coastal quote turnaround",
            ],
            status="busy",
        ),
        SimulatedCalendarEvent(
            id="cal-ae-02",
            subject="Alder & Birch Mid-Market Renewal Strategy Call",
            start_iso=_slot_iso(days[0], 16, 0),
            end_iso=_slot_iso(days[0], 17, 0),
            organizer_name="Elena Vance",
            organizer_email="elena.vance@crestline-ins.example",
            attendees=[
                {"name": "Rachel Kim", "email": "rachel.kim@alderbirch-brokers.example"},
                {"name": "Hannah Park", "email": "hannah.park@crestline-ins.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Severe convective storm deductible buy-down structures",
                "Joint account plan for Harborline Logistics and Summit Manufacturing",
            ],
            status="confirmed",
        ),
        SimulatedCalendarEvent(
            id="cal-ae-03",
            subject="CrestGuard Parametric Trigger & Pricing Check-In",
            start_iso=_slot_iso(days[1], 13, 30),
            end_iso=_slot_iso(days[1], 14, 0),
            organizer_name="Elena Vance",
            organizer_email="elena.vance@crestline-ins.example",
            attendees=[
                {"name": "Owen Grant", "email": "owen.grant@crestline-ins.example"},
                {"name": "Marcus Thorne, FCAS", "email": "marcus.thorne@crestline-ins.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Validate Houston/Mobile gauge payout tiers for Harborline",
                "Confirm coastal wind-speed attachment options for Bluewater resorts",
            ],
            status="busy",
        ),
        SimulatedCalendarEvent(
            id="cal-ae-04",
            subject="Bluewater Coastal Hospitality Pre-Renewal Walk-Through",
            start_iso=_slot_iso(days[2], 15, 0),
            end_iso=_slot_iso(days[2], 16, 0),
            organizer_name="Clara Bennett",
            organizer_email="clara.bennett@bluewater-coastal.example",
            attendees=[
                {"name": "Elena Vance", "email": "elena.vance@crestline-ins.example"},
                {"name": "Rachel Kim", "email": "rachel.kim@alderbirch-brokers.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "6-property coastal SOV & wind/surge exposure review",
                "Business interruption liquidity options ahead of hurricane season",
            ],
            status="confirmed",
        ),
        SimulatedCalendarEvent(
            id="cal-ae-05",
            subject="Summit Manufacturing CyberShield & FleetTelemetry Discovery",
            start_iso=_slot_iso(days[3], 16, 30),
            end_iso=_slot_iso(days[3], 17, 30),
            organizer_name="Elena Vance",
            organizer_email="elena.vance@crestline-ins.example",
            attendees=[
                {"name": "Victor Alvarez", "email": "victor.alvarez@summit-mfg.example"},
                {"name": "Rachel Kim", "email": "rachel.kim@alderbirch-brokers.example"},
                {"name": "Hannah Park", "email": "hannah.park@crestline-ins.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Review 140-truck telematics readiness for FleetTelemetry Commercial Auto",
                "Scope $15M xs $10M CyberShield Excess Layer controls",
            ],
            status="tentative",
        ),
    ]

    sharepoint_libraries = [
        {"id": "lib-product-sheets", "name": "Product Sheets"},
        {"id": "lib-account-dossiers", "name": "Account Dossiers"},
        {"id": "lib-proposals", "name": "Proposal Templates & Briefs"},
    ]

    sharepoint_items = [
        SimulatedSharePointItem(
            id="sp-ae-01",
            library_id="lib-product-sheets",
            library_name="Product Sheets",
            item_type="document",
            title="CrestGuard Parametric Wind & Flood — 2026 Product Sheet",
            filename="CrestGuard-Parametric-Product-Sheet-2026.pdf",
            category="Product Collateral",
            summary=(
                "Index-triggered commercial wind and inland/coastal flood coverage ($250K-$10M "
                "limits) designed to fill NFIP caps and high named-storm deductibles with 10-day "
                "verified NOAA/USGS payout settlement."
            ),
            updated_at=_past_iso(ref, days=6),
            author="Owen Grant",
        ),
        SimulatedSharePointItem(
            id="sp-ae-02",
            library_id="lib-product-sheets",
            library_name="Product Sheets",
            item_type="document",
            title="CyberShield Excess & FleetTelemetry — Specialty Solutions Matrix",
            filename="CyberShield-FleetTelemetry-Solutions-Matrix.pdf",
            category="Product Collateral",
            summary=(
                "Underwriting appetite, limit tiers ($10M-$25M excess cyber; 50-500 unit fleets), "
                "preferred risk-control credits (7% EDR/backup credit; up to 12% telematics credit), "
                "and target mid-market SIC codes."
            ),
            updated_at=_past_iso(ref, days=9),
            author="Hannah Park",
        ),
        SimulatedSharePointItem(
            id="sp-ae-03",
            library_id="lib-account-dossiers",
            library_name="Account Dossiers",
            item_type="document",
            title="Harborline Logistics, Bluewater Coastal & Summit Mfg — 2026 Account Dossiers",
            filename="MidMarket-Key-Account-Dossiers-2026.docx",
            category="Account Intelligence",
            summary=(
                "Renewal dates, current limits/deductibles, broker contacts at Alder & Birch Risk "
                "Partners, coastal/flood/fleet loss histories, and cross-sell whitespace for Q2/Q3 "
                "priority accounts."
            ),
            updated_at=_past_iso(ref, days=2),
            author="Elena Vance",
        ),
        SimulatedSharePointItem(
            id="sp-ae-04",
            library_id="lib-proposals",
            library_name="Proposal Templates & Briefs",
            item_type="document",
            title="Crestline Executive Coverage Proposal & ROI Template",
            filename="Crestline-Coverage-Proposal-Template.docx",
            category="Sales Enablement",
            summary=(
                "Standardized executive proposal layout covering exposure diagnosis, limit/deductible "
                "gap quantification, recommended Crestline program options, claims settlement SLA, "
                "and binding checklist."
            ),
            updated_at=_past_iso(ref, days=12),
            author="Elena Vance",
        ),
    ]

    return PersonaWorkspace(
        persona_id="commercial_ae",
        company_name=COMPANY_NAME,
        sharepoint_site_name="Commercial Sales & Product Hub",
        sharepoint_libraries=sharepoint_libraries,
        contacts=contacts,
        outlook_emails=emails,
        teams_channels=teams_channels,
        calendar_events=calendar_events,
        sharepoint_items=sharepoint_items,
        updated_at=_iso_utc(ref),
    )


def _build_chief_risk_actuary_workspace(ref: datetime) -> PersonaWorkspace:
    days = _next_business_days(ref, 5)
    contacts = [
        {
            "name": "Jonathan Reid",
            "email": "jonathan.reid@northstar-re.example",
            "role": "Managing Director, Treaty Placement",
            "org": "Northstar Re Advisory",
        },
        {
            "name": "Katherine Wu",
            "email": "katherine.wu@crestline-ins.example",
            "role": "Chief Financial Officer",
            "org": COMPANY_NAME,
        },
        {
            "name": "Derek Lin",
            "email": "derek.lin@crestline-ins.example",
            "role": "Senior Catastrophe Modeling Actuary",
            "org": COMPANY_NAME,
        },
        {
            "name": "Sandra Ortiz",
            "email": "sandra.ortiz@crestline-ins.example",
            "role": "VP, Property & Catastrophe Claims",
            "org": COMPANY_NAME,
        },
        {
            "name": "Priya Nair, JD",
            "email": "priya.nair@crestline-ins.example",
            "role": "VP, Regulatory & Compliance Counsel",
            "org": COMPANY_NAME,
        },
        {
            "name": "Owen Grant",
            "email": "owen.grant@crestline-ins.example",
            "role": "VP, Specialty Underwriting",
            "org": COMPANY_NAME,
        },
    ]

    emails = [
        SimulatedEmail(
            id="mail-act-01",
            folder="inbox",
            from_name="Jonathan Reid",
            from_email="jonathan.reid@northstar-re.example",
            to=["marcus.thorne@crestline-ins.example"],
            cc=["katherine.wu@crestline-ins.example"],
            subject="Mid-Year Property Cat XOL Treaty Renewal — Attachment & Secondary Peril Options",
            body=(
                "Marcus,\n\n"
                "Reinsurer quotes for the 2026 mid-year renewal are tightening around secondary "
                "perils. Lead markets are comfortable holding our $45M per-occurrence attachment on "
                "named windstorm, but several are pushing to increase severe convective storm (SCS) "
                "retention or add a $12M annual aggregate corridor.\n\n"
                "Before our treaty dry run, could your team share updated loss-distribution exhibits "
                "and evaluate whether a parametric aggregate backup layer improves risk-adjusted "
                "capital efficiency?\n\n"
                "Best regards,\nJonathan Reid\nManaging Director, Northstar Re Advisory"
            ),
            received_at=_past_iso(ref, days=1, hours=4),
            unread=True,
            attachments=[
                {
                    "filename": "Northstar-Re-2026-Treaty-Structure-Options.pdf",
                    "content_type": "application/pdf",
                }
            ],
        ),
        SimulatedEmail(
            id="mail-act-02",
            folder="inbox",
            from_name="Katherine Wu",
            from_email="katherine.wu@crestline-ins.example",
            to=["marcus.thorne@crestline-ins.example"],
            cc=["sandra.ortiz@crestline-ins.example"],
            subject="Q2 Reserve Committee Agenda — IBNR Sensitivity & Combined Ratio Outlook",
            body=(
                "Marcus,\n\n"
                "For next week's Q2 Reserve Committee packet, the Audit Chair wants a clear bridge "
                "from our 94.8% planned combined ratio to current YTD actuals, isolating catastrophe "
                "loss-ratio variance, social inflation in commercial auto liability, and any IBNR "
                "strengthening triggered by Q1-Q2 hail events.\n\n"
                "Please prepare a sensitivity table showing +100 bps and +250 bps severity stress "
                "cases along with RBC ratio impact.\n\n"
                "Thanks,\nKatherine Wu\nCFO, Crestline Specialty Insurance"
            ),
            received_at=_past_iso(ref, days=2, hours=2),
            unread=True,
        ),
        SimulatedEmail(
            id="mail-act-03",
            folder="inbox",
            from_name="Derek Lin",
            from_email="derek.lin@crestline-ins.example",
            to=["marcus.thorne@crestline-ins.example"],
            cc=["owen.grant@crestline-ins.example"],
            subject="Cat Model v4.2 Release Note — SCS & Inland Flood Frequency Uplift",
            body=(
                "Marcus,\n\n"
                "We completed our parallel run of Cat Model v4.2 on Crestline's commercial property "
                "book. Modeled Average Annual Loss (AAL) rose +11.4% in Midwest/Gulf logistics "
                "corridors driven by revised severe convective storm clustering and urban flash "
                "flood curves. 1-in-100 year PML moved up 6.2%.\n\n"
                "We should align with Underwriting on technical rate adequacy adjustments and flag "
                "any model-change disclosures needed for Priya's state filing calendar.\n\n"
                "Derek Lin\nSenior Catastrophe Modeling Actuary"
            ),
            received_at=_past_iso(ref, days=3, hours=5),
            unread=False,
        ),
        SimulatedEmail(
            id="mail-act-04",
            folder="inbox",
            from_name="Sandra Ortiz",
            from_email="sandra.ortiz@crestline-ins.example",
            to=["marcus.thorne@crestline-ins.example"],
            cc=["katherine.wu@crestline-ins.example", "derek.lin@crestline-ins.example"],
            subject="Claims Severity Alert — Commercial Property Hail & Roof Inflation (+14% YTD)",
            body=(
                "Marcus,\n\n"
                "Through May, average paid severity on commercial property hail and convective wind "
                "claims is tracking +14.2% above our 2025 baseline. Commercial roofing material "
                "costs, crane/labor backlogs, and extended business interruption periods on older "
                "flat-roof warehouses are the primary drivers.\n\n"
                "Case reserves on 18 open Midwest claims have already been adjusted upward by $3.4M. "
                "Let's review IBNR tail assumptions during our severity sync.\n\n"
                "Sandra Ortiz\nVP, Property & Catastrophe Claims"
            ),
            received_at=_past_iso(ref, days=4, hours=3),
            unread=False,
        ),
    ]

    teams_channels = [
        SimulatedTeamsChannel(
            id="ch-actuarial-cat-modeling",
            name="#actuarial-cat-modeling",
            description="Catastrophe model calibration, secondary-peril loss ratio tracking, and actuarial AI model validation.",
            members=[
                {
                    "name": "Marcus Thorne, FCAS",
                    "email": "marcus.thorne@crestline-ins.example",
                    "role": "Chief Risk & Actuarial Lead",
                },
                {
                    "name": "Derek Lin",
                    "email": "derek.lin@crestline-ins.example",
                    "role": "Senior Catastrophe Modeling Actuary",
                },
                {
                    "name": "Sandra Ortiz",
                    "email": "sandra.ortiz@crestline-ins.example",
                    "role": "VP, Property & Catastrophe Claims",
                },
                {
                    "name": "Owen Grant",
                    "email": "owen.grant@crestline-ins.example",
                    "role": "VP, Specialty Underwriting",
                },
            ],
            messages=[
                SimulatedTeamsMessage(
                    id="tm-act-01",
                    author_name="Derek Lin",
                    author_role="Senior Catastrophe Modeling Actuary",
                    posted_at=_past_iso(ref, days=2, hours=6),
                    headline="v4.2 Secondary Peril Uplift Breakdown Ready",
                    body_markdown=(
                        "Uploaded the state-by-state v4.2 AAL delta table to SharePoint. Biggest "
                        "movers are **TX (+14.8%)**, **MO (+12.1%)**, and **LA (+9.6%)** due to "
                        "convective hail and urban drainage curves. @Marcus Thorne, FCAS ready for review."
                    ),
                    mentions=["Marcus Thorne, FCAS"],
                ),
                SimulatedTeamsMessage(
                    id="tm-act-02",
                    author_name="Sandra Ortiz",
                    author_role="VP, Property & Catastrophe Claims",
                    posted_at=_past_iso(ref, days=1, hours=5),
                    headline="Roof-Age Loss Ratio Split on Commercial Warehouses",
                    body_markdown=(
                        "Warehouses with roofs older than 15 years account for **63% of YTD hail "
                        "incurred dollars** despite representing only 29% of TIV. Tightening ACV "
                        "roof schedules or steering accounts to parametric deductible buy-downs "
                        "would meaningfully cut attritional cat volatility."
                    ),
                    mentions=["Marcus Thorne, FCAS", "Owen Grant"],
                ),
                SimulatedTeamsMessage(
                    id="tm-act-03",
                    author_name="Marcus Thorne, FCAS",
                    author_role="Chief Risk & Actuarial Lead",
                    posted_at=_past_iso(ref, hours=14),
                    headline="AI Pricing Model Q2 Lift & Drift Check",
                    body_markdown=(
                        "Quarterly validation on **FleetTelemetry GLM/GBM v3.1** shows stable "
                        "Gini lift (+4.1 pts vs. legacy tariff) with mild severity drift on "
                        "heavy-tractor repair costs. Scheduling governance review with @Priya Nair, JD."
                    ),
                    mentions=["Priya Nair, JD", "Derek Lin"],
                ),
            ],
        ),
        SimulatedTeamsChannel(
            id="ch-reinsurance-treaty-war-room",
            name="#reinsurance-treaty-war-room",
            description="2026 Property Cat XOL treaty negotiation, capital efficiency modeling, and Northstar Re coordination.",
            members=[
                {
                    "name": "Marcus Thorne, FCAS",
                    "email": "marcus.thorne@crestline-ins.example",
                    "role": "Chief Risk & Actuarial Lead",
                },
                {
                    "name": "Katherine Wu",
                    "email": "katherine.wu@crestline-ins.example",
                    "role": "Chief Financial Officer",
                },
                {
                    "name": "Owen Grant",
                    "email": "owen.grant@crestline-ins.example",
                    "role": "VP, Specialty Underwriting",
                },
                {
                    "name": "Derek Lin",
                    "email": "derek.lin@crestline-ins.example",
                    "role": "Senior Catastrophe Modeling Actuary",
                },
            ],
            messages=[
                SimulatedTeamsMessage(
                    id="tm-act-04",
                    author_name="Katherine Wu",
                    author_role="Chief Financial Officer",
                    posted_at=_past_iso(ref, days=3, hours=2),
                    headline="Target Reinsurance Spend Ceiling for Mid-Year Renewal",
                    body_markdown=(
                        "Board capital plan caps net property cat ceded spend growth at **+6% YoY** "
                        "while maintaining 1-in-250 net PML below 11% of policyholder surplus. Let's "
                        "benchmark Northstar Re's aggregate corridor vs. higher co-participation."
                    ),
                    mentions=["Marcus Thorne, FCAS"],
                ),
                SimulatedTeamsMessage(
                    id="tm-act-05",
                    author_name="Owen Grant",
                    author_role="VP, Specialty Underwriting",
                    posted_at=_past_iso(ref, days=1, hours=1),
                    headline="CrestGuard Parametric Book Accumulation Check",
                    body_markdown=(
                        "Confirmed our new Q2 CrestGuard parametric wind/flood allocation ($15M "
                        "aggregate) stays inside the current treaty sublimit with $4.2M headroom "
                        "remaining in Gulf Tier-1 counties."
                    ),
                    mentions=["Marcus Thorne, FCAS", "Derek Lin"],
                ),
            ],
        ),
    ]

    calendar_events = [
        SimulatedCalendarEvent(
            id="cal-act-01",
            subject="Q2 Reserve Committee Pre-Read & IBNR Walk",
            start_iso=_slot_iso(days[0], 13, 0),
            end_iso=_slot_iso(days[0], 13, 45),
            organizer_name="Marcus Thorne, FCAS",
            organizer_email="marcus.thorne@crestline-ins.example",
            attendees=[
                {"name": "Katherine Wu", "email": "katherine.wu@crestline-ins.example"},
                {"name": "Derek Lin", "email": "derek.lin@crestline-ins.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Walk YTD combined-ratio bridge and SCS IBNR strengthening",
                "Finalize +100 bps and +250 bps stress-test slides for Audit Chair",
            ],
            status="busy",
        ),
        SimulatedCalendarEvent(
            id="cal-act-02",
            subject="Northstar Re Treaty Renewal Dry Run",
            start_iso=_slot_iso(days[0], 16, 0),
            end_iso=_slot_iso(days[0], 17, 0),
            organizer_name="Jonathan Reid",
            organizer_email="jonathan.reid@northstar-re.example",
            attendees=[
                {"name": "Marcus Thorne, FCAS", "email": "marcus.thorne@crestline-ins.example"},
                {"name": "Katherine Wu", "email": "katherine.wu@crestline-ins.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Compare $45M per-occurrence vs. $12M SCS aggregate corridor pricing",
                "Review Cat Model v4.2 exposure pack for lead reinsurers",
            ],
            status="confirmed",
        ),
        SimulatedCalendarEvent(
            id="cal-act-03",
            subject="Severe Convective Storm Claims Severity Sync",
            start_iso=_slot_iso(days[1], 13, 30),
            end_iso=_slot_iso(days[1], 14, 0),
            organizer_name="Sandra Ortiz",
            organizer_email="sandra.ortiz@crestline-ins.example",
            attendees=[
                {"name": "Marcus Thorne, FCAS", "email": "marcus.thorne@crestline-ins.example"},
                {"name": "Derek Lin", "email": "derek.lin@crestline-ins.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Review 18 open Midwest commercial hail claims ($3.4M upward reserve move)",
                "Evaluate roof-age schedule impact on severity trend assumptions",
            ],
            status="busy",
        ),
        SimulatedCalendarEvent(
            id="cal-act-04",
            subject="Cat Model v4.2 Portfolio Calibration Review",
            start_iso=_slot_iso(days[2], 15, 0),
            end_iso=_slot_iso(days[2], 16, 0),
            organizer_name="Derek Lin",
            organizer_email="derek.lin@crestline-ins.example",
            attendees=[
                {"name": "Marcus Thorne, FCAS", "email": "marcus.thorne@crestline-ins.example"},
                {"name": "Owen Grant", "email": "owen.grant@crestline-ins.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Approve state-level technical rate indications for TX, MO, and LA",
                "Confirm CrestGuard parametric Gulf accumulation limits",
            ],
            status="confirmed",
        ),
        SimulatedCalendarEvent(
            id="cal-act-05",
            subject="Actuarial AI Pricing Model Governance Check-In",
            start_iso=_slot_iso(days[3], 16, 30),
            end_iso=_slot_iso(days[3], 17, 30),
            organizer_name="Marcus Thorne, FCAS",
            organizer_email="marcus.thorne@crestline-ins.example",
            attendees=[
                {"name": "Priya Nair, JD", "email": "priya.nair@crestline-ins.example"},
                {"name": "Derek Lin", "email": "derek.lin@crestline-ins.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Review FleetTelemetry v3.1 quarterly validation & bias testing results",
                "Prepare actuarial documentation artifacts for State DOI inquiry",
            ],
            status="busy",
        ),
    ]

    sharepoint_libraries = [
        {"id": "lib-treaty-risk", "name": "Reinsurance & Cat Treaties"},
        {"id": "lib-reserves-pricing", "name": "Reserves & Pricing Analytics"},
        {"id": "lib-model-inventory", "name": "Actuarial Model Inventory"},
    ]

    sharepoint_items = [
        SimulatedSharePointItem(
            id="sp-act-01",
            library_id="lib-treaty-risk",
            library_name="Reinsurance & Cat Treaties",
            item_type="document",
            title="2026 Property Catastrophe XOL Treaty Attachment Summary",
            filename="2026-Cat-Treaty-Attachment-Summary.pdf",
            category="Reinsurance",
            summary=(
                "Layer-by-layer treaty program ($45M attachment to $160M exhaustion), reinstatement "
                "terms, secondary-peril sublimits, and Northstar Re panel participation shares."
            ),
            updated_at=_past_iso(ref, days=7),
            author="Marcus Thorne, FCAS",
        ),
        SimulatedSharePointItem(
            id="sp-act-02",
            library_id="lib-reserves-pricing",
            library_name="Reserves & Pricing Analytics",
            item_type="document",
            title="Secondary Peril Loss Ratio Baseline — SCS, Wildfire & Inland Flood",
            filename="Secondary-Peril-Loss-Ratio-Baseline-2026.xlsx",
            category="Loss Analytics",
            summary=(
                "Five-year historical loss ratio, frequency/severity triangles, and Cat Model v4.2 "
                "state-level AAL uplift exhibits across commercial property and specialty classes."
            ),
            updated_at=_past_iso(ref, days=2),
            author="Derek Lin",
        ),
        SimulatedSharePointItem(
            id="sp-act-03",
            library_id="lib-reserves-pricing",
            library_name="Reserves & Pricing Analytics",
            item_type="document",
            title="Quarterly IBNR Reserve Sensitivity & Combined Ratio Playbook",
            filename="Reserve-Sensitivity-Playbook-Q2-2026.docx",
            category="Reserving",
            summary=(
                "Reserve Committee stress-testing methodology linking paid-severity inflation, "
                "catastrophe IBNR development factors, combined-ratio targets (94.8%), and RBC "
                "capital buffer thresholds."
            ),
            updated_at=_past_iso(ref, days=5),
            author="Marcus Thorne, FCAS",
        ),
        SimulatedSharePointItem(
            id="sp-act-04",
            library_id="lib-model-inventory",
            library_name="Actuarial Model Inventory",
            item_type="document",
            title="Crestline Actuarial AI Pricing & Telemetry Model Inventory",
            filename="AI-Pricing-Model-Inventory-v3.docx",
            category="Model Governance",
            summary=(
                "Catalog of production underwriting, pricing, and claims triage models (including "
                "FleetTelemetry v3.1 and Property Cat Scoring), detailing feature lineage, drift "
                "metrics, and validation owners."
            ),
            updated_at=_past_iso(ref, days=4),
            author="Derek Lin",
        ),
    ]

    return PersonaWorkspace(
        persona_id="chief_risk_actuary",
        company_name=COMPANY_NAME,
        sharepoint_site_name="Actuarial & Enterprise Risk Library",
        sharepoint_libraries=sharepoint_libraries,
        contacts=contacts,
        outlook_emails=emails,
        teams_channels=teams_channels,
        calendar_events=calendar_events,
        sharepoint_items=sharepoint_items,
        updated_at=_iso_utc(ref),
    )


def _build_regulatory_counsel_workspace(ref: datetime) -> PersonaWorkspace:
    days = _next_business_days(ref, 5)
    contacts = [
        {
            "name": "Gregory Shaw",
            "email": "gregory.shaw@crestline-ins.example",
            "role": "Chief Underwriting Officer",
            "org": COMPANY_NAME,
        },
        {
            "name": "Miriam Patel",
            "email": "miriam.patel@meridian-legal.example",
            "role": "Partner, Insurance Regulatory Practice",
            "org": "Meridian Legal LLP",
        },
        {
            "name": "Thomas Gallagher",
            "email": "thomas.gallagher@crestline-ins.example",
            "role": "Director of Internal Audit",
            "org": COMPANY_NAME,
        },
        {
            "name": "Lauren Brooks",
            "email": "lauren.brooks@crestline-ins.example",
            "role": "Senior Regulatory Filing Manager",
            "org": COMPANY_NAME,
        },
        {
            "name": "Marcus Thorne, FCAS",
            "email": "marcus.thorne@crestline-ins.example",
            "role": "Chief Risk & Actuarial Lead",
            "org": COMPANY_NAME,
        },
        {
            "name": "Katherine Wu",
            "email": "katherine.wu@crestline-ins.example",
            "role": "Chief Financial Officer",
            "org": COMPANY_NAME,
        },
    ]

    emails = [
        SimulatedEmail(
            id="mail-reg-01",
            folder="inbox",
            from_name="Lauren Brooks",
            from_email="lauren.brooks@crestline-ins.example",
            to=["priya.nair@crestline-ins.example"],
            cc=["gregory.shaw@crestline-ins.example"],
            subject="State DOI Market Conduct Inquiry — Third-Party AI Vendor Governance (30-Day Window)",
            body=(
                "Priya,\n\n"
                "We received a formal State DOI market conduct information request focused on "
                "third-party AI systems and external data vendors used in commercial property "
                "underwriting and claims triage. The examiner requested:\n"
                "1) Our written AIS governance program and board oversight minutes,\n"
                "2) Contractual audit-right clauses with third-party model vendors, and\n"
                "3) Pre-deployment unfair-discrimination testing logs.\n\n"
                "Response is due in 30 calendar days. Let's coordinate with Marcus on the actuarial "
                "model inventory exhibits during our prep session.\n\n"
                "Best,\nLauren Brooks\nSenior Regulatory Filing Manager"
            ),
            received_at=_past_iso(ref, days=1, hours=2),
            unread=True,
            attachments=[
                {"filename": "DOI-AI-Vendor-Governance-Request-2026.pdf", "content_type": "application/pdf"}
            ],
        ),
        SimulatedEmail(
            id="mail-reg-02",
            folder="inbox",
            from_name="Gregory Shaw",
            from_email="gregory.shaw@crestline-ins.example",
            to=["priya.nair@crestline-ins.example"],
            cc=["marcus.thorne@crestline-ins.example"],
            subject="NAIC AI Model Bulletin Documentation for Q3 Commercial Property Rate Filings",
            body=(
                "Priya,\n\n"
                "As we prepare Q3 commercial property rate updates reflecting Cat Model v4.2 and "
                "updated roof-age schedules, my regional underwriting leads are asking what "
                "additional NAIC AI Model Bulletin documentation needs to accompany SERFF filings "
                "in states that adopted the bulletin this year.\n\n"
                "Can you pull together a crisp compliance memo and checklist my team can follow "
                "before we lock filing packages next month?\n\n"
                "Regards,\nGregory Shaw\nChief Underwriting Officer"
            ),
            received_at=_past_iso(ref, days=2, hours=4),
            unread=True,
        ),
        SimulatedEmail(
            id="mail-reg-03",
            folder="inbox",
            from_name="Miriam Patel",
            from_email="miriam.patel@meridian-legal.example",
            to=["priya.nair@crestline-ins.example"],
            cc=["lauren.brooks@crestline-ins.example"],
            subject="Multi-State Rate-Filing Timeline & Catastrophe Model Transparency Advisory",
            body=(
                "Priya,\n\n"
                "Following our call, here is our updated regulatory timeline across TX, FL, CA, "
                "and IL for commercial property filings referencing updated catastrophe models and "
                "parametric endorsements. Expect 45-to-90 day review cycles where third-party "
                "secondary-peril models drive double-digit indicated rate changes, with examiners "
                "requesting plain-language factor disclosures.\n\n"
                "Happy to review your redline of Crestline AI Governance Policy v2.1 before the "
                "next AI Governance Council session.\n\n"
                "Best,\nMiriam Patel\nPartner, Meridian Legal LLP"
            ),
            received_at=_past_iso(ref, days=3, hours=3),
            unread=False,
        ),
        SimulatedEmail(
            id="mail-reg-04",
            folder="inbox",
            from_name="Thomas Gallagher",
            from_email="thomas.gallagher@crestline-ins.example",
            to=["priya.nair@crestline-ins.example"],
            cc=["katherine.wu@crestline-ins.example"],
            subject="Q2 AI Governance Control Checklist & Audit Committee Evidence Package",
            body=(
                "Priya,\n\n"
                "Internal Audit is initiating our Q2 testing of Crestline's AI Governance Policy "
                "v2.1 controls ahead of the quarterly Audit Committee briefing. We need updated "
                "sign-offs on vendor risk questionnaires, human-in-the-loop override logs for "
                "underwriting referrals, and state bulletin mapping gaps.\n\n"
                "Let's confirm scope and remediation owners at our walkthrough this week.\n\n"
                "Thomas Gallagher\nDirector of Internal Audit"
            ),
            received_at=_past_iso(ref, days=4, hours=1),
            unread=False,
        ),
    ]

    teams_channels = [
        SimulatedTeamsChannel(
            id="ch-regulatory-watch-legal",
            name="#regulatory-watch-legal",
            description="State DOI bulletins, NAIC working group developments, SERFF rate-filing status, and outside counsel updates.",
            members=[
                {
                    "name": "Priya Nair, JD",
                    "email": "priya.nair@crestline-ins.example",
                    "role": "VP, Regulatory & Compliance Counsel",
                },
                {
                    "name": "Lauren Brooks",
                    "email": "lauren.brooks@crestline-ins.example",
                    "role": "Senior Regulatory Filing Manager",
                },
                {
                    "name": "Gregory Shaw",
                    "email": "gregory.shaw@crestline-ins.example",
                    "role": "Chief Underwriting Officer",
                },
            ],
            messages=[
                SimulatedTeamsMessage(
                    id="tm-reg-01",
                    author_name="Lauren Brooks",
                    author_role="Senior Regulatory Filing Manager",
                    posted_at=_past_iso(ref, days=2, hours=5),
                    headline="SERFF Commercial Property Filing Queue Update",
                    body_markdown=(
                        "TX and IL property filings cleared initial completeness check; FL and CA "
                        "examiners requested supplemental documentation on **Cat Model v4.2** "
                        "secondary-peril validation and vendor oversight. Tracking in SharePoint."
                    ),
                    mentions=["Priya Nair, JD", "Gregory Shaw"],
                ),
                SimulatedTeamsMessage(
                    id="tm-reg-02",
                    author_name="Priya Nair, JD",
                    author_role="VP, Regulatory & Compliance Counsel",
                    posted_at=_past_iso(ref, days=1, hours=6),
                    headline="NAIC AI Model Bulletin State Adoption Count",
                    body_markdown=(
                        "Two additional Midwest states issued bulletins adopting the **NAIC Model "
                        "Bulletin on the Use of Artificial Intelligence Systems by Insurers**. "
                        "Updating our State Adoption Mapping Matrix and preparing a policy v2.2 "
                        "redline covering third-party vendor contract clauses."
                    ),
                    mentions=["Lauren Brooks", "Gregory Shaw"],
                ),
                SimulatedTeamsMessage(
                    id="tm-reg-03",
                    author_name="Gregory Shaw",
                    author_role="Chief Underwriting Officer",
                    posted_at=_past_iso(ref, hours=16),
                    headline="Parametric Endorsement Form Review Request",
                    body_markdown=(
                        "Underwriting wants to expand **CrestGuard Parametric Wind & Flood** "
                        "surplus-lines endorsements into two additional Gulf/Atlantic states in Q3. "
                        "@Priya Nair, JD please flag any state-specific notice wording requirements."
                    ),
                    mentions=["Priya Nair, JD"],
                ),
            ],
        ),
        SimulatedTeamsChannel(
            id="ch-ai-governance-council",
            name="#ai-governance-council",
            description="Cross-functional AI Governance Council coordinating Legal, Actuarial, Underwriting, and Internal Audit controls.",
            members=[
                {
                    "name": "Priya Nair, JD",
                    "email": "priya.nair@crestline-ins.example",
                    "role": "VP, Regulatory & Compliance Counsel",
                },
                {
                    "name": "Gregory Shaw",
                    "email": "gregory.shaw@crestline-ins.example",
                    "role": "Chief Underwriting Officer",
                },
                {
                    "name": "Marcus Thorne, FCAS",
                    "email": "marcus.thorne@crestline-ins.example",
                    "role": "Chief Risk & Actuarial Lead",
                },
                {
                    "name": "Thomas Gallagher",
                    "email": "thomas.gallagher@crestline-ins.example",
                    "role": "Director of Internal Audit",
                },
            ],
            messages=[
                SimulatedTeamsMessage(
                    id="tm-reg-04",
                    author_name="Thomas Gallagher",
                    author_role="Director of Internal Audit",
                    posted_at=_past_iso(ref, days=3, hours=4),
                    headline="Q2 Third-Party Vendor Audit Clause Gap Check",
                    body_markdown=(
                        "Initial review of 6 external data/scoring vendors shows 4 have explicit "
                        "regulatory-examination cooperation clauses and 2 need contract addenda "
                        "before Q3 renewal. Flagging for next Council session."
                    ),
                    mentions=["Priya Nair, JD"],
                ),
                SimulatedTeamsMessage(
                    id="tm-reg-05",
                    author_name="Marcus Thorne, FCAS",
                    author_role="Chief Risk & Actuarial Lead",
                    posted_at=_past_iso(ref, days=1, hours=3),
                    headline="Actuarial Model Inventory & Testing Logs Ready for DOI Packet",
                    body_markdown=(
                        "Actuarial uploaded updated model cards and disparate-impact testing logs "
                        "for **FleetTelemetry v3.1** and property scoring tools so Legal has clean "
                        "evidence for the 30-day DOI inquiry response."
                    ),
                    mentions=["Priya Nair, JD", "Thomas Gallagher"],
                ),
            ],
        ),
    ]

    calendar_events = [
        SimulatedCalendarEvent(
            id="cal-reg-01",
            subject="AI Governance Council Bi-Weekly Session",
            start_iso=_slot_iso(days[0], 13, 0),
            end_iso=_slot_iso(days[0], 13, 45),
            organizer_name="Priya Nair, JD",
            organizer_email="priya.nair@crestline-ins.example",
            attendees=[
                {"name": "Gregory Shaw", "email": "gregory.shaw@crestline-ins.example"},
                {"name": "Marcus Thorne, FCAS", "email": "marcus.thorne@crestline-ins.example"},
                {"name": "Thomas Gallagher", "email": "thomas.gallagher@crestline-ins.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Review Crestline AI Governance Policy v2.1 redlines",
                "Assign owners for 2 third-party vendor audit-clause addenda",
            ],
            status="busy",
        ),
        SimulatedCalendarEvent(
            id="cal-reg-02",
            subject="Multi-State Commercial Property Rate Filing Review",
            start_iso=_slot_iso(days[0], 16, 0),
            end_iso=_slot_iso(days[0], 17, 0),
            organizer_name="Lauren Brooks",
            organizer_email="lauren.brooks@crestline-ins.example",
            attendees=[
                {"name": "Priya Nair, JD", "email": "priya.nair@crestline-ins.example"},
                {"name": "Miriam Patel", "email": "miriam.patel@meridian-legal.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Address FL and CA Cat Model v4.2 transparency questions",
                "Confirm surplus-lines notice wording for CrestGuard Parametric",
            ],
            status="confirmed",
        ),
        SimulatedCalendarEvent(
            id="cal-reg-03",
            subject="State DOI Third-Party AI Inquiry Response Prep",
            start_iso=_slot_iso(days[1], 13, 30),
            end_iso=_slot_iso(days[1], 14, 0),
            organizer_name="Priya Nair, JD",
            organizer_email="priya.nair@crestline-ins.example",
            attendees=[
                {"name": "Lauren Brooks", "email": "lauren.brooks@crestline-ins.example"},
                {"name": "Marcus Thorne, FCAS", "email": "marcus.thorne@crestline-ins.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Assemble AIS program charter, board minutes, and vendor audit clauses",
                "Verify pre-deployment testing logs against 30-day examiner checklist",
            ],
            status="busy",
        ),
        SimulatedCalendarEvent(
            id="cal-reg-04",
            subject="Internal Audit AI Control Testing Walkthrough",
            start_iso=_slot_iso(days[2], 15, 0),
            end_iso=_slot_iso(days[2], 16, 0),
            organizer_name="Thomas Gallagher",
            organizer_email="thomas.gallagher@crestline-ins.example",
            attendees=[
                {"name": "Priya Nair, JD", "email": "priya.nair@crestline-ins.example"},
                {"name": "Gregory Shaw", "email": "gregory.shaw@crestline-ins.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Inspect human-in-the-loop underwriting referral override logs",
                "Confirm Q2 Audit Committee evidence submission timeline",
            ],
            status="confirmed",
        ),
        SimulatedCalendarEvent(
            id="cal-reg-05",
            subject="Executive Regulatory Risk & Solvency Briefing",
            start_iso=_slot_iso(days[3], 16, 30),
            end_iso=_slot_iso(days[3], 17, 30),
            organizer_name="Katherine Wu",
            organizer_email="katherine.wu@crestline-ins.example",
            attendees=[
                {"name": "Priya Nair, JD", "email": "priya.nair@crestline-ins.example"},
                {"name": "Gregory Shaw", "email": "gregory.shaw@crestline-ins.example"},
            ],
            location="Microsoft Teams",
            agenda=[
                "Brief CFO and CUO on NAIC solvency and AI bulletin developments",
                "Review outside-counsel budget and Q3 rate-filing approvals",
            ],
            status="busy",
        ),
    ]

    sharepoint_libraries = [
        {"id": "lib-governance-policies", "name": "AI & Compliance Policies"},
        {"id": "lib-rate-filings", "name": "Rate & Form Filings"},
        {"id": "lib-regulatory-advisories", "name": "Regulatory Advisories & Checklists"},
    ]

    sharepoint_items = [
        SimulatedSharePointItem(
            id="sp-reg-01",
            library_id="lib-governance-policies",
            library_name="AI & Compliance Policies",
            item_type="document",
            title="Crestline AI Governance Policy v2.1",
            filename="Crestline-AI-Governance-Policy-v2.1.docx",
            category="Corporate Policy",
            summary=(
                "Enterprise Artificial Intelligence Systems (AIS) governance charter detailing "
                "risk tiering, human-in-the-loop accountability, bias testing cadence, and third-"
                "party vendor oversight standards."
            ),
            updated_at=_past_iso(ref, days=10),
            author="Priya Nair, JD",
        ),
        SimulatedSharePointItem(
            id="sp-reg-02",
            library_id="lib-rate-filings",
            library_name="Rate & Form Filings",
            item_type="document",
            title="Multi-State Commercial Property Rate Filing Tracker (2026)",
            filename="Multi-State-Rate-Filing-Tracker-2026.xlsx",
            category="SERFF Filings",
            summary=(
                "Active SERFF tracking register across TX, FL, CA, IL, and 14 additional states "
                "capturing filing dates, examiner objections, catastrophe-model disclosures, and "
                "target effective dates."
            ),
            updated_at=_past_iso(ref, days=2),
            author="Lauren Brooks",
        ),
        SimulatedSharePointItem(
            id="sp-reg-03",
            library_id="lib-regulatory-advisories",
            library_name="Regulatory Advisories & Checklists",
            item_type="document",
            title="NAIC AI Model Bulletin — State Adoption & Control Mapping Matrix",
            filename="NAIC-AI-Model-Bulletin-Mapping-Matrix.docx",
            category="Regulatory Mapping",
            summary=(
                "State-by-state adoption tracker mapping NAIC AI Model Bulletin sections to "
                "Crestline policy controls, Actuarial validation artifacts, and market conduct "
                "examination evidence."
            ),
            updated_at=_past_iso(ref, days=3),
            author="Priya Nair, JD",
        ),
        SimulatedSharePointItem(
            id="sp-reg-04",
            library_id="lib-regulatory-advisories",
            library_name="Regulatory Advisories & Checklists",
            item_type="document",
            title="Third-Party Vendor Model Risk & Audit Evidence Checklist",
            filename="Vendor-Model-Risk-Checklist-v2.docx",
            category="Audit Readiness",
            summary=(
                "Due-diligence questionnaire, regulatory-examination cooperation clauses, data "
                "provenance attestations, and annual audit sign-off workflow for external model "
                "and telemetry providers."
            ),
            updated_at=_past_iso(ref, days=5),
            author="Thomas Gallagher",
        ),
    ]

    return PersonaWorkspace(
        persona_id="regulatory_counsel",
        company_name=COMPANY_NAME,
        sharepoint_site_name="Legal & Regulatory Compliance Portal",
        sharepoint_libraries=sharepoint_libraries,
        contacts=contacts,
        outlook_emails=emails,
        teams_channels=teams_channels,
        calendar_events=calendar_events,
        sharepoint_items=sharepoint_items,
        updated_at=_iso_utc(ref),
    )


def build_seed_workspace(
    persona_id: PersonaId,
    *,
    reference_now: datetime | None = None,
) -> PersonaWorkspace:
    """Build a fresh M365 workspace fixture with rolling 5-business-day calendar events."""
    ref = _normalize_reference_now(reference_now)
    if persona_id == "commercial_ae":
        return _build_commercial_ae_workspace(ref)
    if persona_id == "chief_risk_actuary":
        return _build_chief_risk_actuary_workspace(ref)
    if persona_id == "regulatory_counsel":
        return _build_regulatory_counsel_workspace(ref)
    raise ValueError(f"Unknown persona_id: {persona_id!r}")
