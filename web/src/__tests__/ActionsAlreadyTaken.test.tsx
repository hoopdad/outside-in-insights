import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import calendarIconUrl from "../assets/microsoft-icons/calendar.svg";
import outlookIconUrl from "../assets/microsoft-icons/outlook.svg";
import powerpointIconUrl from "../assets/microsoft-icons/powerpoint.svg";
import sharepointIconUrl from "../assets/microsoft-icons/sharepoint.svg";
import teamsIconUrl from "../assets/microsoft-icons/teams.svg";
import wordIconUrl from "../assets/microsoft-icons/word.svg";
import type { MicrosoftServiceId } from "../components/MicrosoftServiceIcon";
import type {
  ActionApproveResponse,
  ActionItem,
  ActionMutationResponse,
  ActionReviewRecord,
  ActionReviewRequeueResponse,
  ActionsListResponse,
  ArticlesResponse,
  EvidenceSummaryRef,
  NotificationsResponse,
  PersonaId,
  PersonaProfile,
  PersonasResponse,
  PersonaWorkspace,
  PersonaWorkspaceResetResponse,
  ResearchArticle,
  SimulatedEmail,
  SystemStatusResponse,
  WorkflowRun,
} from "../types/api";

const BASE_EVAL = {
  passed: true,
  revisions: 0,
  model: "Microsoft-Decision-1.1",
  checks: {
    format_match: {
      passed: true,
      confidence: 0.98,
      rationale: "Matches structured schema for persona work-product artifact.",
    },
    goal_alignment: {
      passed: true,
      confidence: 0.96,
      rationale: "Directly supports Crestline Specialty Insurance role priorities.",
    },
    language_match: {
      passed: true,
      confidence: 0.99,
      rationale: "Written naturally in English.",
    },
    instruction_compliance: {
      passed: true,
      confidence: 0.97,
      rationale: "Grounded strictly in verified evidence and workspace targets.",
    },
  },
  revision_feedback: "",
};

const EV_PARAMETRIC: EvidenceSummaryRef = {
  id: "ev-001",
  claim: "Parametric wildfire and flood layers expanded by 34% in Q4 commercial renewals.",
  quote: "Western property reinsurers expanded parametric wildfire and flood layers by 34% in Q4 renewals.",
  quote_source_label: "quoted by agent from source",
  url: "https://www.insurancejournal.com/news/national/2026/12/10/parametric-wildfire.htm",
  title: "Insurance Journal Catastrophe Desk",
  domain: "insurancejournal.com",
  reported_published_at: "2026-12-10T07:30:00Z",
};

const EV_NAIC: EvidenceSummaryRef = {
  id: "ev-002",
  claim: "Fourteen state insurance departments adopted the NAIC AI Model Bulletin.",
  quote: "State regulators now require documented third-party vendor model governance and bias testing logs.",
  quote_source_label: "quoted by agent from source",
  url: "https://www.carriermanagement.com/news/2026/12/09/naic-ai-governance-bulletin/",
  title: "Carrier Management Regulatory Desk",
  domain: "carriermanagement.com",
  reported_published_at: "2026-12-09T11:00:00Z",
};

const TOP_STORY: ResearchArticle = {
  id: "art-top-1",
  title: "Parametric Wildfire Reinsurance Accelerates Payout Cycles",
  published_at: "2026-12-10T10:00:00Z",
  two_sentences:
    "Parametric wildfire and coastal flood covers are shrinking settlement timelines from months to days. Reinsurers pair verified orbital and gauge telemetry with pre-agreed triggers.",
  two_paragraphs:
    "Leading property reinsurers reported a sharp increase in parametric placements across commercial capacity renewals.\n\nActuarial teams are integrating telemetry with catastrophe models to reduce basis risk.",
  two_pages:
    "## Executive Synthesis\n\nParametric catastrophe capacity moved into mainstream commercial programs during Q4 renewals.",
  breadth_of_impact_score: 0.94,
  novelty_score: 0.89,
  importance_score: 0.92,
  is_top_story_of_day: true,
  is_new_highlight: true,
  topics: ["Reinsurance", "Parametric", "Catastrophe Modeling"],
  source_site_ids: ["site-1"],
  source_urls: [
    {
      title: "Insurance Journal Catastrophe Desk",
      url: EV_PARAMETRIC.url,
      site_name: "Insurance Journal",
      published_at: "2026-12-10T07:30:00Z",
    },
  ],
  related_articles: [],
  evaluation: BASE_EVAL,
  evidence_refs: [EV_PARAMETRIC],
};

const SECOND_STORY: ResearchArticle = {
  id: "art-2",
  title: "AI Claims Triage Cuts Auto Severity Leakage",
  published_at: "2026-12-09T14:00:00Z",
  two_sentences:
    "Personal lines carriers adopting multimodal claims triage reduced severity leakage while facing tighter NAIC AI governance expectations.",
  two_paragraphs:
    "Auto insurers deploying photo-assisted triage workflows cut initial estimate turnaround times.\n\nRegulatory committees emphasize auditable vendor governance controls.",
  two_pages: "## Operational Findings\n\nGovernance committees require full model audit trails.",
  breadth_of_impact_score: 0.84,
  novelty_score: 0.78,
  importance_score: 0.81,
  is_top_story_of_day: false,
  is_new_highlight: false,
  topics: ["Claims", "AI Governance"],
  source_site_ids: ["site-1"],
  source_urls: [
    {
      title: "Carrier Management Regulatory Desk",
      url: EV_NAIC.url,
      site_name: "Carrier Management",
      published_at: "2026-12-09T11:00:00Z",
    },
  ],
  related_articles: [],
  evaluation: BASE_EVAL,
  evidence_refs: [EV_NAIC],
};

const PERSONA_PROFILES: Record<PersonaId, PersonaProfile> = {
  commercial_ae: {
    id: "commercial_ae",
    name: "Elena Vance",
    role_title: "Commercial Account Executive",
    department: "Commercial Specialty Distribution",
    company_name: "Crestline Specialty Insurance",
    email: "elena.vance@crestline-ins.example",
    avatar_initials: "EV",
    job_description:
      "Grow and retain mid-market commercial property, parametric catastrophe, excess cyber, and commercial fleet accounts across coastal and logistics corridors.",
    priorities: [
      "Close the Harborline Logistics Q3 renewal by addressing their Gulf warehouse flood deductible gap with CrestGuard Parametric Wind & Flood.",
      "Partner with Alder & Birch Risk Partners on severe convective storm deductible buy-downs.",
    ],
    products_or_policies: [
      "CrestGuard Parametric Wind & Flood — index-triggered commercial property protection.",
      "CyberShield Excess Layer — $10M-$25M excess cyber liability for mid-market accounts.",
    ],
    sharepoint_site_name: "Commercial Sales & Product Hub",
  },
  chief_risk_actuary: {
    id: "chief_risk_actuary",
    name: "Marcus Thorne, FCAS",
    role_title: "Chief Risk & Actuarial Lead",
    department: "Enterprise Risk & Actuarial",
    company_name: "Crestline Specialty Insurance",
    email: "marcus.thorne@crestline-ins.example",
    avatar_initials: "MT",
    job_description:
      "Monitor catastrophe loss severity, secondary perils, reinsurance treaty attachment points, and quarterly loss-reserve adequacy to protect Crestline's combined ratio.",
    priorities: [
      "Assess severe convective storm and flood severity trends against the 2026 Property Catastrophe XOL Treaty attachment ($45M per-occurrence).",
      "Deliver Q2 Reserve Committee IBNR sensitivity exhibits with the CFO.",
    ],
    products_or_policies: [
      "2026 Property Catastrophe XOL Treaty Program ($45M attachment, $160M exhaustion).",
      "Secondary Peril Loss Ratio & Pricing Framework (SCS, Inland Flood, Wildfire).",
    ],
    sharepoint_site_name: "Actuarial & Enterprise Risk Library",
  },
  regulatory_counsel: {
    id: "regulatory_counsel",
    name: "Priya Nair, JD",
    role_title: "VP, Regulatory & Compliance Counsel",
    department: "Legal, Regulatory & Compliance",
    company_name: "Crestline Specialty Insurance",
    email: "priya.nair@crestline-ins.example",
    avatar_initials: "PN",
    job_description:
      "Track NAIC model bulletins, state Department of Insurance rate-filing rulings, AI governance expectations, and market conduct inquiries.",
    priorities: [
      "Prepare an auditable response to the State DOI market conduct inquiry on third-party AI vendor governance.",
      "Update Crestline AI Governance Policy v2.1 to align with expanding state adoptions of the NAIC AI Model Bulletin.",
    ],
    products_or_policies: [
      "Crestline AI Governance Policy v2.1 (AIS Program & Third-Party Vendor Oversight).",
      "NAIC AI Model Bulletin State Adoption & Control Mapping Matrix.",
    ],
    sharepoint_site_name: "Legal & Regulatory Compliance Portal",
  },
};

function makeInitialWorkspaces(): Record<PersonaId, PersonaWorkspace> {
  // Exact models.py JSON schema: outlook_emails, received_at, body_markdown,
  // subject, start_iso, end_iso, author, source_action_id.
  return {
    commercial_ae: {
      persona_id: "commercial_ae",
      company_name: "Crestline Specialty Insurance",
      sharepoint_site_name: "Commercial Sales & Product Hub",
      sharepoint_libraries: [
        { id: "lib-proposals", name: "Client Proposals & Decks" },
        { id: "lib-product-sheets", name: "Product Battlecards" },
      ],
      contacts: [
        {
          name: "David Morales",
          email: "david.morales@harborline-logistics.example",
          role: "Chief Financial Officer",
          org: "Harborline Logistics",
        },
        {
          name: "Rachel Kim",
          email: "rachel.kim@alderbirch-brokers.example",
          role: "Senior Vice President",
          org: "Alder & Birch Risk Partners",
        },
        {
          name: "Owen Grant",
          email: "owen.grant@crestline-ins.example",
          role: "VP, Specialty Underwriting",
          org: "Crestline Specialty Insurance",
        },
      ],
      outlook_emails: [
        {
          id: "mail-ae-01",
          folder: "inbox",
          from_name: "David Morales",
          from_email: "david.morales@harborline-logistics.example",
          to: ["elena.vance@crestline-ins.example"],
          cc: ["rachel.kim@alderbirch-brokers.example"],
          subject: "Q3 Property Renewal — Gulf Warehouse Flood Deductible Gap",
          body: "Elena,\n\nAhead of our Q3 property renewal committee, can you walk us through how CrestGuard Parametric Wind & Flood layers over our $500K NFIP cap?\n\nBest,\nDavid Morales",
          received_at: "2026-12-09T15:00:00Z",
          unread: true,
          attachments: [
            {
              filename: "Harborline-Gulf-Locations-SOV-2026.xlsx",
              content_type:
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            },
          ],
          source_action_id: null,
        },
      ],
      teams_channels: [
        {
          id: "ch-commercial-sales-desk",
          name: "#commercial-sales-desk",
          description: "Mid-market commercial property, parametric, and cyber deal coordination.",
          members: [
            { name: "Elena Vance", email: "elena.vance@crestline-ins.example" },
            { name: "Owen Grant", email: "owen.grant@crestline-ins.example" },
          ],
          messages: [
            {
              id: "tm-ae-01",
              author_name: "Owen Grant",
              author_role: "VP, Specialty Underwriting",
              posted_at: "2026-12-09T18:00:00Z",
              headline: "Q2 CrestGuard Parametric Capacity Allocation",
              body_markdown:
                "We secured **$15M** in additional CrestGuard aggregate capacity for Tier-1 logistics hubs.",
              mentions: ["Elena Vance"],
              source_action_id: null,
            },
          ],
        },
      ],
      calendar_events: [
        {
          id: "cal-ae-01",
          subject: "Weekly Commercial Pipeline Sync",
          start_iso: "2026-12-15T10:00:00Z",
          end_iso: "2026-12-15T10:45:00Z",
          organizer_name: "Elena Vance",
          organizer_email: "elena.vance@crestline-ins.example",
          attendees: [
            { name: "Owen Grant", email: "owen.grant@crestline-ins.example" },
          ],
          location: "Microsoft Teams",
          agenda: ["Review Q3 coastal renewals"],
          status: "busy",
          source_action_id: null,
        },
      ],
      sharepoint_items: [
        {
          id: "sp-ae-01",
          library_id: "lib-product-sheets",
          library_name: "Product Battlecards",
          item_type: "document",
          title: "CrestGuard Parametric Wind & Flood Product Sheet",
          filename: "CrestGuard-Parametric-Sheet-2026.pdf",
          category: "Product Sheet",
          summary: "Trigger tiers, gauge sources, and 10-business-day settlement SLAs.",
          updated_at: "2026-12-05T12:00:00Z",
          author: "Owen Grant",
          download_url: null,
          source_action_id: null,
        },
      ],
      updated_at: "2026-12-10T09:00:00Z",
    },
    chief_risk_actuary: {
      persona_id: "chief_risk_actuary",
      company_name: "Crestline Specialty Insurance",
      sharepoint_site_name: "Actuarial & Enterprise Risk Library",
      sharepoint_libraries: [
        { id: "lib-reserves-pricing", name: "Reserves & Pricing Exhibits" },
      ],
      contacts: [
        {
          name: "Nadia Patel",
          email: "nadia.patel@crestline-ins.example",
          role: "Chief Financial Officer",
          org: "Crestline Specialty Insurance",
        },
      ],
      outlook_emails: [
        {
          id: "mail-risk-01",
          folder: "inbox",
          from_name: "Nadia Patel",
          from_email: "nadia.patel@crestline-ins.example",
          to: ["marcus.thorne@crestline-ins.example"],
          cc: [],
          subject: "Q2 Reserve Committee — Secondary Peril IBNR Sensitivity Request",
          body: "Marcus,\n\nPlease bring an updated secondary-peril stress test against our $45M XOL attachment to next week's Reserve Committee.\n\nThanks,\nNadia",
          received_at: "2026-12-09T16:30:00Z",
          unread: true,
          attachments: [],
          source_action_id: null,
        },
      ],
      teams_channels: [
        {
          id: "ch-actuarial-cat-risk",
          name: "#actuarial-cat-risk",
          description: "Catastrophe modeling and reinsurance treaty analytics.",
          members: [
            { name: "Marcus Thorne, FCAS", email: "marcus.thorne@crestline-ins.example" },
          ],
          messages: [
            {
              id: "tm-risk-01",
              author_name: "Marcus Thorne, FCAS",
              author_role: "Chief Risk & Actuarial Lead",
              posted_at: "2026-12-09T14:00:00Z",
              headline: "Cat Model v4.2 Secondary Peril Uplift Check",
              body_markdown:
                "Comparing Midwest and Gulf **SCS frequency curves** against Q1 paid-to-incurred development.",
              mentions: [],
              source_action_id: null,
            },
          ],
        },
      ],
      calendar_events: [
        {
          id: "cal-risk-01",
          subject: "Q2 Reserve Committee Prep",
          start_iso: "2026-12-16T15:00:00Z",
          end_iso: "2026-12-16T16:00:00Z",
          organizer_name: "Marcus Thorne, FCAS",
          organizer_email: "marcus.thorne@crestline-ins.example",
          attendees: [
            { name: "Nadia Patel", email: "nadia.patel@crestline-ins.example" },
          ],
          location: "Boardroom B / Teams",
          agenda: ["Review XOL treaty retention sensitivity"],
          status: "busy",
          source_action_id: null,
        },
      ],
      sharepoint_items: [
        {
          id: "sp-risk-01",
          library_id: "lib-reserves-pricing",
          library_name: "Reserves & Pricing Exhibits",
          item_type: "document",
          title: "2026 Property Catastrophe XOL Treaty Summary",
          filename: "2026-Cat-XOL-Treaty-Summary.xlsx",
          category: "Treaty Exhibit",
          summary: "$45M per-occurrence attachment and $160M exhaustion layer parameters.",
          updated_at: "2026-12-04T11:00:00Z",
          author: "Marcus Thorne, FCAS",
          download_url: null,
          source_action_id: null,
        },
      ],
      updated_at: "2026-12-10T09:00:00Z",
    },
    regulatory_counsel: {
      persona_id: "regulatory_counsel",
      company_name: "Crestline Specialty Insurance",
      sharepoint_site_name: "Legal & Regulatory Compliance Portal",
      sharepoint_libraries: [
        { id: "lib-regulatory-advisories", name: "Regulatory Advisories" },
      ],
      contacts: [
        {
          name: "Grace Lin",
          email: "grace.lin@crestline-ins.example",
          role: "VP, Internal Audit",
          org: "Crestline Specialty Insurance",
        },
      ],
      outlook_emails: [
        {
          id: "mail-reg-01",
          folder: "inbox",
          from_name: "Grace Lin",
          from_email: "grace.lin@crestline-ins.example",
          to: ["priya.nair@crestline-ins.example"],
          cc: [],
          subject: "State DOI Market Conduct Inquiry — AI Vendor Controls Evidence",
          body: "Priya,\n\nAudit Committee needs our updated NAIC AI Model Bulletin mapping before the 30-day DOI response window closes.\n\nBest,\nGrace",
          received_at: "2026-12-09T17:15:00Z",
          unread: false,
          attachments: [],
          source_action_id: null,
        },
      ],
      teams_channels: [
        {
          id: "ch-regulatory-filings",
          name: "#regulatory-filings",
          description: "NAIC bulletins, state DOI inquiries, and policy governance updates.",
          members: [
            { name: "Priya Nair, JD", email: "priya.nair@crestline-ins.example" },
          ],
          messages: [
            {
              id: "tm-reg-01",
              author_name: "Priya Nair, JD",
              author_role: "VP, Regulatory & Compliance Counsel",
              posted_at: "2026-12-09T13:00:00Z",
              headline: "NAIC AI Bulletin Tracking Matrix Updated",
              body_markdown:
                "Logged **14 adopting states** and updated third-party vendor attestation owners.",
              mentions: ["Grace Lin"],
              source_action_id: null,
            },
          ],
        },
      ],
      calendar_events: [
        {
          id: "cal-reg-01",
          subject: "Audit Committee AI Governance Check-In",
          start_iso: "2026-12-17T13:00:00Z",
          end_iso: "2026-12-17T13:45:00Z",
          organizer_name: "Priya Nair, JD",
          organizer_email: "priya.nair@crestline-ins.example",
          attendees: [
            { name: "Grace Lin", email: "grace.lin@crestline-ins.example" },
          ],
          location: "Microsoft Teams",
          agenda: ["Verify Policy v2.1 control evidence"],
          status: "busy",
          source_action_id: null,
        },
      ],
      sharepoint_items: [
        {
          id: "sp-reg-01",
          library_id: "lib-regulatory-advisories",
          library_name: "Regulatory Advisories",
          item_type: "page",
          title: "Crestline AI Governance Policy v2.1",
          filename: "Crestline-AI-Governance-Policy-v2.1.html",
          category: "Governance Policy",
          summary: "AIS Program controls and third-party vendor model risk standards.",
          updated_at: "2026-12-01T10:00:00Z",
          author: "Priya Nair, JD",
          download_url: null,
          source_action_id: null,
        },
      ],
      updated_at: "2026-12-10T09:00:00Z",
    },
  };
}

function makeInitialActions(): ActionItem[] {
  return [
    {
      id: "act-ae-deck",
      review_id: "rev-ae-1",
      persona_id: "commercial_ae",
      persona_name: "Elena Vance",
      persona_role: "Commercial Account Executive",
      source_type: "article",
      source_id: "art-top-1",
      source_title: TOP_STORY.title,
      source_published_at: TOP_STORY.published_at,
      source_importance_score: 0.92,
      source_novelty_score: 89,
      source_breadth_score: 94,
      action_type: "pitch_deck",
      title: "Harborline Logistics — CrestGuard Parametric Flood Renewal Deck",
      rationale:
        "Prepared a client-ready renewal briefing deck addressing David Morales's $8.5M Gulf warehouse flood deductible gap ahead of the Q3 committee review.",
      workspace_context_used: [
        "Outlook: Q3 Property Renewal — Gulf Warehouse Flood Deductible Gap",
        "SharePoint: CrestGuard Parametric Wind & Flood Product Sheet",
      ],
      status: "draft_ready",
      created_at: "2026-12-10T11:00:00Z",
      updated_at: "2026-12-10T11:00:00Z",
      approved_at: null,
      dismissed_at: null,
      dismiss_reason: null,
      payload: {
        deck_title: "Protecting Harborline Gulf Warehouses with CrestGuard Parametric",
        subtitle: "Prepared for David Morales, CFO — Harborline Logistics",
        audience: "Harborline Logistics",
        sharepoint_library_id: "lib-proposals",
        slides: [
          {
            title: "Executive Context: Coastal Flood Deductible Pressure",
            bullets: [
              "Primary NFIP limits cap out at $500K against $8.5M Gulf warehouse inventory.",
              "Q4 reinsurance renewals saw 34% expansion in parametric catastrophe layers.",
            ],
            speaker_notes:
              "Connect Q4 parametric market growth directly to Harborline's Q3 renewal committee timeline.",
            citation_ids: ["ev-001"],
          },
          {
            title: "CrestGuard Parametric Wind & Flood Layer Structure",
            bullets: [
              "Index-triggered payouts settle within 10 business days of verified USGS/NOAA gauges.",
              "Minimum $250K attachment closes the gap below the 3% named-storm deductible.",
            ],
            speaker_notes:
              "Walk through transparent gauge trigger mechanics and basis-risk expectations.",
            citation_ids: ["ev-001"],
          },
          {
            title: "48-Hour Indication & Optional CyberShield Bundle",
            bullets: [
              "Geocoded Houston and Mobile SOVs qualify for fast-track underwriting.",
              "Optional $10M CyberShield Excess Layer captures a 7% preferred EDR credit.",
            ],
            speaker_notes:
              "Confirm next steps with David Morales and Rachel Kim to lock indicative terms.",
            citation_ids: ["ev-001"],
          },
        ],
      },
      evidence_ids: ["ev-001"],
      evidence_refs: [EV_PARAMETRIC],
      artifact: {
        filename: "Harborline-CrestGuard-Briefing.pptx",
        content_type:
          "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        size_bytes: 58_368,
        storage_key: "actions/artifacts/act-ae-deck/Harborline-CrestGuard-Briefing.pptx",
        sha256: "abc123deck",
        download_url: "/api/actions/act-ae-deck/artifact",
        attached_artifact_ids: [],
      },
      committed_workspace_ref: null,
      evaluation: BASE_EVAL,
    },
    {
      id: "act-ae-email",
      review_id: "rev-ae-1",
      persona_id: "commercial_ae",
      persona_name: "Elena Vance",
      persona_role: "Commercial Account Executive",
      source_type: "article",
      source_id: "art-top-1",
      source_title: TOP_STORY.title,
      source_published_at: TOP_STORY.published_at,
      source_importance_score: 0.92,
      source_novelty_score: 89,
      source_breadth_score: 94,
      action_type: "email_draft",
      title: "Outreach to David Morales — CrestGuard Parametric Renewal Options",
      rationale:
        "Drafted a direct reply to Harborline's CFO attaching the prepared CrestGuard briefing deck and proposing a walkthrough slot with Rachel Kim.",
      workspace_context_used: [
        "Outlook: Q3 Property Renewal — Gulf Warehouse Flood Deductible Gap",
      ],
      status: "draft_ready",
      created_at: "2026-12-10T11:05:00Z",
      updated_at: "2026-12-10T11:05:00Z",
      approved_at: null,
      dismissed_at: null,
      dismiss_reason: null,
      payload: {
        to: ["david.morales@harborline-logistics.example"],
        cc: ["rachel.kim@alderbirch-brokers.example"],
        subject: "CrestGuard Parametric Options for Harborline's Houston & Mobile Hubs",
        greeting: "Hi David,",
        body_text:
          "Following up on your Q3 property renewal inquiry regarding the $8.5M Gulf inventory exposure, I prepared a tailored CrestGuard Parametric deck outlining how index-triggered flood protection closes your NFIP gap.",
        attachments: ["Harborline-CrestGuard-Briefing.pptx"],
      },
      evidence_ids: ["ev-001"],
      evidence_refs: [EV_PARAMETRIC],
      artifact: {
        filename: "Harborline-CrestGuard-Outreach.eml",
        content_type: "message/rfc822",
        size_bytes: 64_200,
        storage_key: "actions/artifacts/act-ae-email/Harborline-CrestGuard-Outreach.eml",
        sha256: "abc123email",
        download_url: "/api/actions/act-ae-email/artifact",
        attached_artifact_ids: ["act-ae-deck"],
      },
      committed_workspace_ref: null,
      evaluation: BASE_EVAL,
    },
    {
      id: "act-ae-cal",
      review_id: "rev-ae-1",
      persona_id: "commercial_ae",
      persona_name: "Elena Vance",
      persona_role: "Commercial Account Executive",
      source_type: "article",
      source_id: "art-top-1",
      source_title: TOP_STORY.title,
      source_published_at: TOP_STORY.published_at,
      source_importance_score: 0.92,
      source_novelty_score: 89,
      source_breadth_score: 94,
      action_type: "calendar_invite",
      title: "Book Harborline CrestGuard Parametric Walkthrough",
      rationale:
        "Selected a conflict-free weekday UTC slot on Elena's calendar to walk Harborline's CFO and broker through parametric trigger pricing.",
      workspace_context_used: ["Calendar: Open 14:00-15:00 UTC slot on Dec 15"],
      status: "draft_ready",
      created_at: "2026-12-10T11:10:00Z",
      updated_at: "2026-12-10T11:10:00Z",
      approved_at: null,
      dismissed_at: null,
      dismiss_reason: null,
      payload: {
        subject: "Harborline Flood Deductible Gap & CrestGuard Walkthrough",
        start_iso: "2026-12-15T14:00:00Z",
        end_iso: "2026-12-15T15:00:00Z",
        location: "Microsoft Teams",
        attendees: [
          {
            name: "David Morales",
            email: "david.morales@harborline-logistics.example",
          },
          {
            name: "Rachel Kim",
            email: "rachel.kim@alderbirch-brokers.example",
          },
        ],
        agenda: [
          "Review Q4 parametric flood capacity trends across Gulf logistics corridors",
          "Walk through CrestGuard gauge triggers for Houston and Mobile hubs",
          "Confirm 48-hour indicative pricing timeline before Q3 renewal committee",
        ],
      },
      evidence_ids: ["ev-001"],
      evidence_refs: [EV_PARAMETRIC],
      artifact: {
        filename: "Harborline-CrestGuard-Walkthrough.ics",
        content_type: "text/calendar; charset=utf-8",
        size_bytes: 2_048,
        storage_key: "actions/artifacts/act-ae-cal/Harborline-CrestGuard-Walkthrough.ics",
        sha256: "abc123ics",
        download_url: "/api/actions/act-ae-cal/artifact",
        attached_artifact_ids: [],
      },
      committed_workspace_ref: null,
      evaluation: BASE_EVAL,
    },
    {
      id: "act-ae-teams",
      review_id: "rev-ae-trend",
      persona_id: "commercial_ae",
      persona_name: "Elena Vance",
      persona_role: "Commercial Account Executive",
      source_type: "weekly_trend",
      source_id: "trend-week-50",
      source_title: "Weekly Trends to Watch — Parametric Capacity Acceleration",
      source_published_at: "2026-12-10T08:00:00Z",
      source_importance_score: 0.9,
      source_novelty_score: 86,
      source_breadth_score: 91,
      action_type: "teams_message",
      title: "Teams Alert to Specialty Underwriting — Fast-Track Q3 Parametric Quotes",
      rationale:
        "Prepared an internal Teams update for #commercial-sales-desk to coordinate 48-hour CrestGuard turnaround on coastal logistics accounts.",
      workspace_context_used: ["Teams: #commercial-sales-desk capacity allocation thread"],
      status: "draft_ready",
      created_at: "2026-12-10T11:15:00Z",
      updated_at: "2026-12-10T11:15:00Z",
      approved_at: null,
      dismissed_at: null,
      dismiss_reason: null,
      payload: {
        channel_id: "ch-commercial-sales-desk",
        channel_name: "#commercial-sales-desk",
        headline: "Fast-Track CrestGuard Indications for Q3 Flood Deductible Renewals",
        body_markdown:
          "Verified Q4 reporting confirms tightening commercial storm deductibles. Draft renewal deck and outreach email for **Harborline Logistics** are ready for approval.",
        mentions: ["Owen Grant", "Hannah Park"],
        bullets: [
          "Confirm 48-hour turnaround on Houston and Mobile gauge payout tiers.",
          "Include the 7% preferred EDR credit on the optional CyberShield Excess Layer.",
        ],
      },
      evidence_ids: ["ev-001"],
      evidence_refs: [EV_PARAMETRIC],
      artifact: {
        filename: "Teams-Commercial-Sales-Desk-Brief.md",
        content_type: "text/markdown; charset=utf-8",
        size_bytes: 1_640,
        storage_key: "actions/artifacts/act-ae-teams/Teams-Commercial-Sales-Desk-Brief.md",
        sha256: "abc123md",
        download_url: "/api/actions/act-ae-teams/artifact",
        attached_artifact_ids: [],
      },
      committed_workspace_ref: null,
      evaluation: BASE_EVAL,
    },
    {
      id: "act-risk-doc",
      review_id: "rev-risk-1",
      persona_id: "chief_risk_actuary",
      persona_name: "Marcus Thorne, FCAS",
      persona_role: "Chief Risk & Actuarial Lead",
      source_type: "article",
      source_id: "art-top-1",
      source_title: TOP_STORY.title,
      source_published_at: TOP_STORY.published_at,
      source_importance_score: 0.92,
      source_novelty_score: 89,
      source_breadth_score: 94,
      action_type: "proposal_doc",
      title: "Q2 Reserve Sensitivity & Secondary-Peril Treaty Review Memo",
      rationale:
        "Drafted an actuarial sensitivity memo for the CFO and Q2 Reserve Committee evaluating parametric and secondary-peril severity against Crestline's $45M XOL attachment.",
      workspace_context_used: [
        "Outlook: Q2 Reserve Committee — Secondary Peril IBNR Sensitivity Request",
        "SharePoint: 2026 Property Catastrophe XOL Treaty Summary",
      ],
      status: "draft_ready",
      created_at: "2026-12-10T11:20:00Z",
      updated_at: "2026-12-10T11:20:00Z",
      approved_at: null,
      dismissed_at: null,
      dismiss_reason: null,
      payload: {
        document_title: "Q2 Reserve Sensitivity & Secondary-Peril Treaty Review Memo",
        document_kind: "Actuarial Sensitivity Memo",
        subtitle: "Evaluating Secondary-Peril Severity Against 2026 XOL Attachment",
        audience: "CFO & Q2 Reserve Committee",
        sharepoint_library_id: "lib-reserves-pricing",
        executive_summary:
          "Verified Q4 reinsurance reporting highlights rapid parametric layer expansion and tightening catastrophe retentions, warranting updated Q2 IBNR stress testing below our $45M XOL attachment point.",
        sections: [
          {
            heading: "Loss Severity & Treaty Attachment Exposure",
            body: "Secondary perils continue to pressure working-layer retentions below the $45M per-occurrence attachment point.",
            bullets: [
              "Benchmark Cat Model v4.2 frequency uplifts against Q1 paid-to-incurred trends.",
            ],
            citation_ids: ["ev-001"],
          },
          {
            heading: "Recommended Pricing & Reinsurance Adjustments",
            body: "Coordinate aggregate stop-loss pricing indications with Northstar Re Advisory ahead of mid-year renewals.",
            bullets: [
              "Finalize attachment sensitivity exhibits for the Reserve Committee binder.",
            ],
            citation_ids: ["ev-001"],
          },
        ],
        recommended_next_steps: [
          "Review IBNR sensitivity table with Nadia Patel before the Reserve Committee meeting.",
          "Request aggregate protection quotes from Northstar Re Advisory.",
        ],
      },
      evidence_ids: ["ev-001"],
      evidence_refs: [EV_PARAMETRIC],
      artifact: {
        filename: "Q2-Reserve-Sensitivity-Treaty-Memo.docx",
        content_type:
          "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        size_bytes: 42_100,
        storage_key: "actions/artifacts/act-risk-doc/Q2-Reserve-Sensitivity-Treaty-Memo.docx",
        sha256: "abc123docx",
        download_url: "/api/actions/act-risk-doc/artifact",
        attached_artifact_ids: [],
      },
      committed_workspace_ref: null,
      evaluation: BASE_EVAL,
    },
    {
      id: "act-reg-brief",
      review_id: "rev-reg-1",
      persona_id: "regulatory_counsel",
      persona_name: "Priya Nair, JD",
      persona_role: "VP, Regulatory & Compliance Counsel",
      source_type: "article",
      source_id: "art-2",
      source_title: SECOND_STORY.title,
      source_published_at: SECOND_STORY.published_at,
      source_importance_score: 0.81,
      source_novelty_score: 78,
      source_breadth_score: 84,
      action_type: "sharepoint_brief",
      title: "NAIC AI Governance Bulletin — Underwriting & Vendor Model Advisory",
      rationale:
        "Prepared a SharePoint compliance advisory translating expanding NAIC AI Model Bulletin state adoptions into actionable Policy v2.1 control checklists for the DOI inquiry.",
      workspace_context_used: [
        "Outlook: State DOI Market Conduct Inquiry — AI Vendor Controls Evidence",
        "SharePoint: Crestline AI Governance Policy v2.1",
      ],
      status: "draft_ready",
      created_at: "2026-12-10T11:25:00Z",
      updated_at: "2026-12-10T11:25:00Z",
      approved_at: null,
      dismissed_at: null,
      dismiss_reason: null,
      payload: {
        page_title: "NAIC AI Governance Bulletin — Underwriting & Vendor Model Advisory",
        subtitle: "Updated documentation controls for state market conduct readiness",
        category: "Regulatory Advisory",
        sharepoint_library_id: "lib-regulatory-advisories",
        site_name: "Legal & Regulatory Compliance Portal",
        summary:
          "Expanding state adoptions of the NAIC AI Model Bulletin heighten documentation, fairness-testing, and third-party vendor governance expectations for commercial underwriting and claims models.",
        sections: [
          {
            heading: "Control Updates Required Under Policy v2.1",
            body: "Align third-party underwriting and triage model inventories with the NAIC AIS Program framework prior to the pending State DOI inquiry deadline.",
            bullets: [
              "Map each third-party pricing and claims model to a named accountable officer.",
              "Archive vendor governance attestations in the Q2 Audit Committee binder.",
            ],
            citation_ids: ["ev-002"],
          },
        ],
        recommended_next_steps: [
          "Distribute the updated vendor attestation checklist to Underwriting and Internal Audit.",
        ],
        related_documents: ["Crestline AI Governance Policy v2.1"],
      },
      evidence_ids: ["ev-002"],
      evidence_refs: [EV_NAIC],
      artifact: {
        filename: "NAIC-AI-Governance-Advisory.html",
        content_type: "text/html; charset=utf-8",
        size_bytes: 12_450,
        storage_key: "actions/artifacts/act-reg-brief/NAIC-AI-Governance-Advisory.html",
        sha256: "abc123html",
        download_url: "/api/actions/act-reg-brief/artifact",
        attached_artifact_ids: [],
      },
      committed_workspace_ref: null,
      evaluation: BASE_EVAL,
    },
  ];
}

function makeInitialReviews(): ActionReviewRecord[] {
  return [
    {
      id: "rev-ae-1",
      persona_id: "commercial_ae",
      source_type: "article",
      source_id: "art-top-1",
      source_title: TOP_STORY.title,
      status: "completed",
      no_action_rationale: "",
      action_ids: ["act-ae-deck", "act-ae-email", "act-ae-cal"],
      attempt_count: 1,
      last_error: null,
      next_retry_after: null,
      quarantined_at: null,
      quarantine_reason: null,
      evaluation: BASE_EVAL,
      created_at: "2026-12-10T11:00:00Z",
      updated_at: "2026-12-10T11:10:00Z",
    },
    {
      id: "rev-ae-no-action",
      persona_id: "commercial_ae",
      source_type: "article",
      source_id: "art-2",
      source_title: SECOND_STORY.title,
      status: "no_action_needed",
      no_action_rationale:
        "Personal lines auto claims triage does not directly affect Elena's commercial property and coastal logistics portfolio.",
      action_ids: [],
      attempt_count: 1,
      last_error: null,
      next_retry_after: null,
      quarantined_at: null,
      quarantine_reason: null,
      evaluation: BASE_EVAL,
      created_at: "2026-12-10T10:30:00Z",
      updated_at: "2026-12-10T10:30:00Z",
    },
    {
      id: "rev-ae-quarantined",
      persona_id: "commercial_ae",
      source_type: "article",
      source_id: "art-3",
      source_title: "Cyber Insurance War-Exclusion Clauses Standardize",
      status: "quarantined",
      no_action_rationale: "",
      action_ids: [],
      attempt_count: 3,
      last_error: "Action validator rejected ungrounded recipient address.",
      next_retry_after: null,
      quarantined_at: "2026-12-10T12:15:00Z",
      quarantine_reason:
        "Exceeded 3 validation retries due to missing workspace contact grounding.",
      evaluation: null,
      created_at: "2026-12-10T11:45:00Z",
      updated_at: "2026-12-10T12:15:00Z",
    },
  ];
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Actions Already Taken — Persona Action Agent & Simulated M365 Workspace", () => {
  let articlesState: ResearchArticle[];
  let workspacesState: Record<PersonaId, PersonaWorkspace>;
  let actionsState: ActionItem[];
  let reviewsState: ActionReviewRecord[];
  let patchErrorDetail: string | null;
  let dismissErrorDetail: string | null;
  let fetchMock: ReturnType<typeof vi.fn>;

  function computeCountsByPersona(): Record<string, Record<string, number>> {
    const out: Record<string, Record<string, number>> = {
      commercial_ae: { draft_ready: 0, approved: 0, dismissed: 0 },
      chief_risk_actuary: { draft_ready: 0, approved: 0, dismissed: 0 },
      regulatory_counsel: { draft_ready: 0, approved: 0, dismissed: 0 },
    };
    for (const item of actionsState) {
      out[item.persona_id] = out[item.persona_id] ?? {
        draft_ready: 0,
        approved: 0,
        dismissed: 0,
      };
      out[item.persona_id][item.status] = (out[item.persona_id][item.status] ?? 0) + 1;
    }
    return out;
  }

  function computeCountsBySource(): Record<string, number> {
    const out: Record<string, number> = {};
    for (const item of actionsState) {
      if (item.status === "draft_ready" || item.status === "approved") {
        out[item.source_id] = (out[item.source_id] ?? 0) + 1;
      }
    }
    return out;
  }

  beforeEach(() => {
    window.localStorage.clear();
    document.documentElement.dataset.theme = "light";
    document.documentElement.dataset.textSize = "standard";
    document.documentElement.dataset.motion = "standard";
    document.documentElement.dataset.headlineFont = "editorial";

    articlesState = [TOP_STORY, SECOND_STORY];
    workspacesState = makeInitialWorkspaces();
    actionsState = makeInitialActions();
    reviewsState = makeInitialReviews();
    patchErrorDetail = null;
    dismissErrorDetail = null;

    fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();
      const parsedUrl = new URL(url, "http://localhost");
      const pathname = parsedUrl.pathname;

      if (pathname === "/api/status" && method === "GET") {
        const draftReady = actionsState.filter((a) => a.status === "draft_ready").length;
        const approved = actionsState.filter((a) => a.status === "approved").length;
        const quarantined = reviewsState.filter((r) => r.status === "quarantined").length;
        const statusBody: SystemStatusResponse = {
          status: "ok",
          service: "outside-in-api",
          version: "0.1.0",
          agent_mode: "stub",
          storage_mode: "local",
          workflow_backend: "local",
          auth_mode: "local-cli",
          models: {
            gpt_deployment: "gpt-6.2-sol",
            decision_deployment: "Decision-1.1",
            decision_model_name: "Microsoft-Decision-1.1",
            embedding_deployment: "text-embedding-3-large",
          },
          integrations: {
            foundry_configured: false,
            storage_configured: false,
            foundry_iq_configured: false,
            research_knowledge_base: "outside-in-research-kb",
            hosted_agents: {},
          },
          foundry_iq_health: {
            status: "ready",
            healthy: true,
            configured: false,
            detail: "Offline Research Author KB ready.",
          },
          system_health: {
            active_trusted_sites: 2,
            paused_sites: 0,
            unprocessed_crawl_items: 0,
            quarantined_crawl_items: 0,
            top_story_stock_count: 2,
            top_story_stock_capacity: 7,
            podcast_episodes_retained: 1,
            active_addendums_by_agent: { action_agent: 0 },
            unacknowledged_notifications: 0,
            active_leases: [],
            eval_trends: [],
            actions_draft_ready: draftReady,
            actions_approved: approved,
            action_reviews_quarantined: quarantined,
          },
          unacknowledged_notifications: 0,
          counts: {
            articles: 2,
            trusted_sites: 2,
            suggested_sites: 0,
            excluded_sites: 0,
            unreachable_alerts: 0,
            feedback_items: 0,
            workflow_runs: 1,
            podcasts: 1,
            actions_draft_ready: draftReady,
            actions_approved: approved,
            action_reviews_quarantined: quarantined,
          },
        };
        return jsonResponse(statusBody);
      }

      if (pathname === "/api/notifications" && method === "GET") {
        const res: NotificationsResponse = {
          notifications: [],
          unacknowledged_count: 0,
          eval_trends: [],
        };
        return jsonResponse(res);
      }

      if (pathname === "/api/articles" && method === "GET") {
        const res: ArticlesResponse = {
          items: articlesState,
          top_story: articlesState.find((a) => a.is_top_story_of_day) ?? articlesState[0] ?? null,
          page: 1,
          page_size: 5,
          total_items: articlesState.length,
          total_pages: 1,
          has_next: false,
          has_prev: false,
          search: "",
          unreachable_alerts: [],
        };
        return jsonResponse(res);
      }

      if (pathname === "/api/personas" && method === "GET") {
        const counts = computeCountsByPersona();
        const ordered: PersonaId[] = [
          "commercial_ae",
          "chief_risk_actuary",
          "regulatory_counsel",
        ];
        const res: PersonasResponse = {
          items: ordered.map((pid) => {
            const profile = PERSONA_PROFILES[pid];
            const ws = workspacesState[pid];
            return {
              ...profile,
              profile,
              draft_ready_count: counts[pid]?.draft_ready ?? 0,
              approved_count: counts[pid]?.approved ?? 0,
              dismissed_count: counts[pid]?.dismissed ?? 0,
              workspace_counts: {
                emails: (ws.outlook_emails ?? []).length,
                teams_messages: ws.teams_channels.reduce(
                  (sum, ch) => sum + ch.messages.length,
                  0,
                ),
                calendar_events: ws.calendar_events.length,
                sharepoint_items: ws.sharepoint_items.length,
              },
            };
          }),
          total: ordered.length,
        };
        return jsonResponse(res);
      }

      const workspaceMatch = pathname.match(/^\/api\/personas\/([^/]+)\/workspace$/);
      if (workspaceMatch && method === "GET") {
        const pid = decodeURIComponent(workspaceMatch[1]) as PersonaId;
        const ws = workspacesState[pid];
        if (!ws) return jsonResponse({ detail: "Persona not found" }, 404);
        return jsonResponse(ws);
      }

      const resetMatch = pathname.match(/^\/api\/personas\/([^/]+)\/workspace\/reset$/);
      if (resetMatch && method === "POST") {
        const pid = decodeURIComponent(resetMatch[1]) as PersonaId;
        const fresh = makeInitialWorkspaces()[pid];
        if (!fresh) return jsonResponse({ detail: "Persona not found" }, 404);
        workspacesState[pid] = fresh;
        const res: PersonaWorkspaceResetResponse = {
          persona_id: pid,
          workspace: fresh,
          message: `Reset ${PERSONA_PROFILES[pid].name}'s M365 workspace to clean seeded state.`,
        };
        return jsonResponse(res);
      }

      if (pathname === "/api/actions" && method === "GET") {
        const personaId = parsedUrl.searchParams.get("persona_id");
        const sourceType = parsedUrl.searchParams.get("source_type");
        const sourceId = parsedUrl.searchParams.get("source_id");
        const status = parsedUrl.searchParams.get("status");
        const actionType = parsedUrl.searchParams.get("action_type");

        const filteredItems = actionsState.filter((item) => {
          if (personaId && item.persona_id !== personaId) return false;
          if (sourceType && item.source_type !== sourceType) return false;
          if (sourceId && item.source_id !== sourceId) return false;
          if (status && item.status !== status) return false;
          if (actionType && item.action_type !== actionType) return false;
          return true;
        });

        const filteredReviews = reviewsState.filter((rev) => {
          if (personaId && rev.persona_id !== personaId) return false;
          if (sourceType && rev.source_type !== sourceType) return false;
          if (sourceId && rev.source_id !== sourceId) return false;
          return true;
        });

        const res: ActionsListResponse = {
          items: filteredItems,
          total: filteredItems.length,
          reviews: filteredReviews,
          counts_by_source: computeCountsBySource(),
          counts_by_persona: computeCountsByPersona(),
        };
        return jsonResponse(res);
      }

      if (pathname === "/api/actions/review" && method === "POST") {
        const reqBody = JSON.parse(String(init?.body ?? "{}")) as {
          persona_id?: PersonaId | "all";
        };
        const targetPersona: PersonaId =
          reqBody.persona_id && reqBody.persona_id !== "all"
            ? reqBody.persona_id
            : "commercial_ae";
        const newActionId = "act-ae-fresh-review";
        if (!actionsState.some((a) => a.id === newActionId)) {
          const profile = PERSONA_PROFILES[targetPersona];
          actionsState = [
            {
              id: newActionId,
              review_id: "rev-fresh-1",
              persona_id: targetPersona,
              persona_name: profile.name,
              persona_role: profile.role_title,
              source_type: "article",
              source_id: "art-top-1",
              source_title: TOP_STORY.title,
              source_published_at: TOP_STORY.published_at,
              source_importance_score: 0.92,
              source_novelty_score: 89,
              source_breadth_score: 94,
              action_type: "teams_message",
              title: "Fresh Review Update — Coastal Renewal Capacity Alert",
              rationale:
                "Prepared following on-demand persona review to alert underwriting on Q4 parametric pricing.",
              workspace_context_used: ["Teams: #commercial-sales-desk"],
              status: "draft_ready",
              created_at: "2026-12-10T15:00:00Z",
              updated_at: "2026-12-10T15:00:00Z",
              approved_at: null,
              dismissed_at: null,
              dismiss_reason: null,
              payload: {
                channel_id: "ch-commercial-sales-desk",
                channel_name: "#commercial-sales-desk",
                headline: "Fresh Review Update — Coastal Renewal Capacity Alert",
                body_markdown:
                  "Newly prepared underwriting alert confirming Q4 parametric capacity availability.",
                mentions: ["Owen Grant"],
              },
              evidence_ids: ["ev-001"],
              evidence_refs: [EV_PARAMETRIC],
              artifact: {
                filename: "Fresh-Review-Coastal-Alert.md",
                content_type: "text/markdown; charset=utf-8",
                size_bytes: 1_280,
                storage_key: "actions/artifacts/act-ae-fresh-review/Fresh-Review-Coastal-Alert.md",
                sha256: "fresh123",
                download_url: "/api/actions/act-ae-fresh-review/artifact",
                attached_artifact_ids: [],
              },
              committed_workspace_ref: null,
              evaluation: BASE_EVAL,
            },
            ...actionsState,
          ];
        }
        const run: WorkflowRun = {
          id: "run-action-review-1",
          workflow: "action_agent",
          status: "succeeded",
          started_at: "2026-12-10T15:00:00Z",
          completed_at: "2026-12-10T15:00:04Z",
          revisions: 0,
          evaluation: BASE_EVAL,
          summary: "Prepared 1 new persona action artifact.",
          artifacts_created: 1,
          details: {},
        };
        return jsonResponse(run);
      }

      const requeueMatch = pathname.match(/^\/api\/actions\/reviews\/([^/]+)\/requeue$/);
      if (requeueMatch && method === "POST") {
        const reviewId = decodeURIComponent(requeueMatch[1]);
        const target = reviewsState.find((r) => r.id === reviewId);
        if (!target) return jsonResponse({ detail: "Review not found" }, 404);
        const updatedReview: ActionReviewRecord = {
          ...target,
          status: "completed",
          attempt_count: 0,
          last_error: null,
          quarantined_at: null,
          quarantine_reason: null,
          updated_at: "2026-12-10T15:10:00Z",
        };
        reviewsState = reviewsState.map((r) => (r.id === reviewId ? updatedReview : r));
        const res: ActionReviewRequeueResponse = {
          review: updatedReview,
          message: "Action review requeued for persona action drafting.",
        };
        return jsonResponse(res);
      }

      const approveMatch = pathname.match(/^\/api\/actions\/([^/]+)\/approve$/);
      if (approveMatch && method === "POST") {
        const actionId = decodeURIComponent(approveMatch[1]);
        const existing = actionsState.find((a) => a.id === actionId);
        if (!existing) return jsonResponse({ detail: "Action not found" }, 404);

        const persona = PERSONA_PROFILES[existing.persona_id];
        const ws = workspacesState[existing.persona_id];
        const nowIso = "2026-12-10T14:30:00Z";

        let nextWs = ws;
        let committedRef = "ref-committed-1";

        if (existing.action_type === "email_draft") {
          const payload = existing.payload;
          const committedEmail: SimulatedEmail = {
            id: "mail-act-committed-1",
            folder: "sent",
            from_name: persona.name,
            from_email: persona.email,
            to: Array.isArray(payload.to) ? (payload.to as string[]) : [],
            cc: Array.isArray(payload.cc) ? (payload.cc as string[]) : [],
            subject:
              typeof payload.subject === "string" ? payload.subject : existing.title,
            body:
              typeof payload.body_text === "string"
                ? payload.body_text
                : typeof payload.body === "string"
                  ? payload.body
                  : "",
            received_at: nowIso,
            unread: false,
            attachments: [
              {
                filename: "Harborline-CrestGuard-Briefing.pptx",
                content_type:
                  "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                download_url: "/api/actions/act-ae-deck/artifact",
              },
            ],
            source_action_id: existing.id,
          };
          committedRef = committedEmail.id;
          nextWs = {
            ...ws,
            outlook_emails: [...(ws.outlook_emails ?? []), committedEmail],
            updated_at: nowIso,
          };
          workspacesState[existing.persona_id] = nextWs;
        }

        const updatedAction: ActionItem = {
          ...existing,
          status: "approved",
          approved_at: nowIso,
          updated_at: nowIso,
          committed_workspace_ref: committedRef,
        };
        actionsState = actionsState.map((a) => (a.id === actionId ? updatedAction : a));

        const res: ActionApproveResponse = {
          action: updatedAction,
          workspace: nextWs,
          message: `Approved "${updatedAction.title}" and committed to Outlook Mail.`,
        };
        return jsonResponse(res);
      }

      const dismissMatch = pathname.match(/^\/api\/actions\/([^/]+)\/dismiss$/);
      if (dismissMatch && method === "POST") {
        if (dismissErrorDetail) {
          return jsonResponse({ detail: dismissErrorDetail }, 500);
        }
        const actionId = decodeURIComponent(dismissMatch[1]);
        const existing = actionsState.find((a) => a.id === actionId);
        if (!existing) return jsonResponse({ detail: "Action not found" }, 404);
        const body = JSON.parse(String(init?.body ?? "{}")) as { reason?: string };
        const updatedAction: ActionItem = {
          ...existing,
          status: "dismissed",
          dismissed_at: "2026-12-10T14:45:00Z",
          dismiss_reason: body.reason ?? null,
          updated_at: "2026-12-10T14:45:00Z",
        };
        actionsState = actionsState.map((a) => (a.id === actionId ? updatedAction : a));
        const res: ActionMutationResponse = {
          action: updatedAction,
          message: `Dismissed "${updatedAction.title}".`,
        };
        return jsonResponse(res);
      }

      const patchMatch = pathname.match(/^\/api\/actions\/([^/]+)$/);
      if (patchMatch && method === "PATCH") {
        if (patchErrorDetail) {
          return jsonResponse({ detail: patchErrorDetail }, 500);
        }
        const actionId = decodeURIComponent(patchMatch[1]);
        const existing = actionsState.find((a) => a.id === actionId);
        if (!existing) return jsonResponse({ detail: "Action not found" }, 404);
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          title?: string;
          payload: Record<string, unknown>;
        };
        const updatedTitle = body.title?.trim() || existing.title;
        const regeneratedFilename = "Harborline-CrestGuard-Outreach-v2.eml";
        const updatedAction: ActionItem = {
          ...existing,
          title: updatedTitle,
          payload: { ...body.payload },
          updated_at: "2026-12-10T14:20:00Z",
          artifact: existing.artifact
            ? {
                ...existing.artifact,
                filename: regeneratedFilename,
                size_bytes: 67_584,
                sha256: "regen456email",
              }
            : null,
        };
        actionsState = actionsState.map((a) => (a.id === actionId ? updatedAction : a));
        const res: ActionMutationResponse = {
          action: updatedAction,
          message: `Updated draft '${updatedAction.title}' and regenerated ${regeneratedFilename}.`,
        };
        return jsonResponse(res);
      }

      return jsonResponse({ detail: `Unhandled mock route: ${method} ${url}` }, 404);
    });

    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("navigates seamlessly from Today's News per-story badge to Actions Already Taken filtered to that story and clears the filter", async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(
      await screen.findByText("Parametric Wildfire Reinsurance Accelerates Payout Cycles"),
    ).toBeInTheDocument();

    // Header nav tab shows "Actions Already Taken" with pending count badge (6 across 3 personas)
    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    const actionsNavTab = within(nav).getByRole("button", { name: /Actions Already Taken/i });
    expect(within(actionsNavTab).getByText("6")).toBeInTheDocument();

    // Top Story card on Today's News shows "Actions Already Taken" with count (4 for art-top-1)
    const topStoryCard = document.getElementById("article-art-top-1") as HTMLElement;
    expect(topStoryCard).toBeTruthy();
    const storyActionsBtn = await within(topStoryCard).findByRole("button", {
      name: /Actions Already Taken/i,
    });
    expect(within(storyActionsBtn).getByText("4")).toBeInTheDocument();

    // Clicking the per-story badge navigates seamlessly to Actions Already Taken filtered to art-top-1
    await user.click(storyActionsBtn);

    expect(actionsNavTab).toHaveAttribute("aria-current", "page");

    const filterRegion = await screen.findByRole("region", { name: "Active source filter" });
    expect(
      within(filterRegion).getByText(/Parametric Wildfire Reinsurance Accelerates Payout Cycles/),
    ).toBeInTheDocument();

    // Filtered queue includes art-top-1 actions for Elena, excludes the weekly trend action
    expect(
      await screen.findByText("Harborline Logistics — CrestGuard Parametric Flood Renewal Deck"),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(
        "Teams Alert to Specialty Underwriting — Fast-Track Q3 Parametric Quotes",
      ),
    ).not.toBeInTheDocument();

    // Verify backend query included source_type=article & source_id=art-top-1
    expect(
      fetchMock.mock.calls.some(([reqUrl]) => {
        const s = String(reqUrl);
        return (
          s.includes("/api/actions?") &&
          s.includes("persona_id=commercial_ae") &&
          s.includes("source_type=article") &&
          s.includes("source_id=art-top-1")
        );
      }),
    ).toBe(true);

    // Clear filter control restores all stories & weekly trends
    await user.click(
      within(filterRegion).getByRole("button", { name: /Show All Stories & Trends/i }),
    );

    await waitFor(() => {
      expect(
        screen.queryByRole("region", { name: "Active source filter" }),
      ).not.toBeInTheDocument();
    });
    expect(
      await screen.findByText(
        "Teams Alert to Specialty Underwriting — Fast-Track Q3 Parametric Quotes",
      ),
    ).toBeInTheDocument();
  });

  it("switches across all 3 personas, expands Demo Workspace Context, and verifies zero 'hypothetical' leakage inside drafted previews", async () => {
    const user = userEvent.setup();
    render(<App />);

    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    await user.click(within(nav).getByRole("button", { name: /Actions Already Taken/i }));

    // All 3 persona tabs render
    const elenaTab = await screen.findByRole("tab", { name: /Elena Vance/i });
    const marcusTab = screen.getByRole("tab", { name: /Marcus Thorne, FCAS/i });
    const priyaTab = screen.getByRole("tab", { name: /Priya Nair, JD/i });
    expect(elenaTab).toHaveAttribute("aria-selected", "true");

    // Expand Demo Workspace Context for Elena Vance
    const contextToggle = screen.getByRole("button", {
      name: /Demo Workspace Context — Crestline Specialty Insurance/i,
    });
    expect(contextToggle).toHaveAttribute("aria-expanded", "false");
    await user.click(contextToggle);
    expect(contextToggle).toHaveAttribute("aria-expanded", "true");

    expect(
      screen.getByText(/Grow and retain mid-market commercial property, parametric catastrophe/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/CrestGuard Parametric Wind & Flood — index-triggered commercial property/i),
    ).toBeInTheDocument();

    // Assert zero "hypothetical" text leaks inside Elena's drafted previews
    await screen.findByText("Harborline Logistics — CrestGuard Parametric Flood Renewal Deck");
    const elenaPreviews = Array.from(document.querySelectorAll(".preview-frame"));
    expect(elenaPreviews.length).toBeGreaterThanOrEqual(4);
    for (const preview of elenaPreviews) {
      expect(preview.textContent ?? "").not.toMatch(/hypothetical/i);
    }

    // Switch to Marcus Thorne (Chief Risk & Actuarial Lead)
    await user.click(marcusTab);
    expect(marcusTab).toHaveAttribute("aria-selected", "true");
    expect(
      await screen.findByRole("heading", {
        level: 3,
        name: "Q2 Reserve Sensitivity & Secondary-Peril Treaty Review Memo",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Monitor catastrophe loss severity, secondary perils/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/2026 Property Catastrophe XOL Treaty Program/i),
    ).toBeInTheDocument();

    for (const preview of Array.from(document.querySelectorAll(".preview-frame"))) {
      expect(preview.textContent ?? "").not.toMatch(/hypothetical/i);
    }

    // Open Simulated M365 Apps to confirm Marcus's models.py workspace (outlook_emails, received_at,
    // body_markdown, subject/start_iso/end_iso, author) renders cleanly
    await user.click(screen.getByRole("tab", { name: /Simulated M365 Apps/i }));
    expect(
      await screen.findByRole("heading", {
        level: 4,
        name: "Q2 Reserve Committee — Secondary Peril IBNR Sensitivity Request",
      }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /Teams Chat/i }));
    expect(await screen.findByText(/SCS frequency curves/i)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /Outlook Calendar/i }));
    expect(await screen.findByText("Q2 Reserve Committee Prep")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /SharePoint/i }));
    const sharePointPanel = screen.getByRole("tabpanel", { name: /SharePoint/i });
    expect(
      await within(sharePointPanel).findByText("2026 Property Catastrophe XOL Treaty Summary"),
    ).toBeInTheDocument();
    expect(within(sharePointPanel).getByText("Marcus Thorne, FCAS")).toBeInTheDocument();

    // Switch back to Action Queue and select Priya Nair (Regulatory & Compliance Counsel)
    await user.click(screen.getByRole("tab", { name: /Action Queue & Artifacts/i }));
    await user.click(priyaTab);
    expect(priyaTab).toHaveAttribute("aria-selected", "true");

    expect(
      await screen.findByRole("heading", {
        level: 3,
        name: "NAIC AI Governance Bulletin — Underwriting & Vendor Model Advisory",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Track NAIC model bulletins, state Department of Insurance/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Crestline AI Governance Policy v2\.1 \(AIS Program/i),
    ).toBeInTheDocument();

    for (const preview of Array.from(document.querySelectorAll(".preview-frame"))) {
      expect(preview.textContent ?? "").not.toMatch(/hypothetical/i);
    }

    // Confirm persona-scoped API calls fired for all 3 personas
    for (const pid of ["commercial_ae", "chief_risk_actuary", "regulatory_counsel"]) {
      expect(
        fetchMock.mock.calls.some(([reqUrl]) => String(reqUrl) === `/api/personas/${pid}/workspace`),
      ).toBe(true);
      expect(
        fetchMock.mock.calls.some(([reqUrl]) => String(reqUrl).includes(`persona_id=${pid}`)),
      ).toBe(true);
    }
  });

  it("renders rich inline previews, download links for all 6 action types, and expands C1 verified source citation quote", async () => {
    const user = userEvent.setup();
    const writeTextSpy = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: writeTextSpy },
      configurable: true,
    });

    render(<App />);
    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    await user.click(within(nav).getByRole("button", { name: /Actions Already Taken/i }));

    await screen.findByText("Harborline Logistics — CrestGuard Parametric Flood Renewal Deck");

    // 1. pitch_deck: carousel (Slide 1 of 3, Next/Prev, Speaker Notes), .pptx download, C1 citation
    const deckCard = document.getElementById("action-act-ae-deck") as HTMLElement;
    expect(deckCard).toBeTruthy();
    expect(
      within(deckCard).getByRole("region", {
        name: /Slide 1 of 3: Executive Context: Coastal Flood Deductible Pressure/i,
      }),
    ).toBeInTheDocument();
    const prevBtn = within(deckCard).getByRole("button", { name: "Previous slide" });
    const nextBtn = within(deckCard).getByRole("button", { name: "Next slide" });
    expect(prevBtn).toBeDisabled();
    expect(nextBtn).toBeEnabled();

    await user.click(nextBtn);
    expect(
      within(deckCard).getByRole("region", {
        name: /Slide 2 of 3: CrestGuard Parametric Wind & Flood Layer Structure/i,
      }),
    ).toBeInTheDocument();
    expect(prevBtn).toBeEnabled();

    await user.click(prevBtn);
    expect(
      within(deckCard).getByRole("region", {
        name: /Slide 1 of 3: Executive Context: Coastal Flood Deductible Pressure/i,
      }),
    ).toBeInTheDocument();

    await user.click(within(deckCard).getByRole("button", { name: /Speaker Notes/i }));
    expect(
      within(deckCard).getByText(
        /Connect Q4 parametric market growth directly to Harborline's Q3 renewal committee timeline\./,
      ),
    ).toBeInTheDocument();

    const pptxLink = within(deckCard).getByRole("link", { name: /Download \.pptx/i });
    expect(pptxLink).toHaveAttribute("href", "/api/actions/act-ae-deck/artifact");
    expect(pptxLink).toHaveAttribute("download", "Harborline-CrestGuard-Briefing.pptx");

    // Citation chip (C1) expands verified source quote + provenance label
    const citationsBar = within(deckCard).getByLabelText("Verified evidence citations");
    await user.click(within(citationsBar).getByRole("button", { name: /C1/ }));
    const citationRegion = within(deckCard).getByRole("region", {
      name: "Citation provenance details",
    });
    expect(
      within(citationRegion).getByText(
        /Western property reinsurers expanded parametric wildfire and flood layers by 34% in Q4 renewals\./,
      ),
    ).toBeInTheDocument();
    expect(within(citationRegion).getByText("quoted by agent from source")).toBeInTheDocument();

    // 2. calendar_invite: conflict-free slot badge, attendees, agenda, .ics download
    const calCard = document.getElementById("action-act-ae-cal") as HTMLElement;
    expect(calCard).toBeTruthy();
    expect(within(calCard).getByText("Conflict-Free Slot Verified")).toBeInTheDocument();
    const attendeesRow = within(calCard).getByLabelText("Invited attendees");
    expect(
      within(attendeesRow).getByText(/David Morales <david\.morales@harborline-logistics\.example>/),
    ).toBeInTheDocument();
    expect(
      within(attendeesRow).getByText(/Rachel Kim <rachel\.kim@alderbirch-brokers\.example>/),
    ).toBeInTheDocument();
    expect(
      within(calCard).getByText(/Walk through CrestGuard gauge triggers for Houston and Mobile hubs/),
    ).toBeInTheDocument();
    const icsLink = within(calCard).getByRole("link", { name: /Download \.ics/i });
    expect(icsLink).toHaveAttribute("href", "/api/actions/act-ae-cal/artifact");

    // 3. email_draft: Outlook headers (To, Subject), body_text, companion attachment chip, .eml download
    const emailCard = document.getElementById("action-act-ae-email") as HTMLElement;
    expect(emailCard).toBeTruthy();
    expect(within(emailCard).getByText("To")).toBeInTheDocument();
    expect(
      within(emailCard).getByText("david.morales@harborline-logistics.example"),
    ).toBeInTheDocument();
    expect(within(emailCard).getByText("Subject")).toBeInTheDocument();
    expect(
      within(emailCard).getByText(
        "CrestGuard Parametric Options for Harborline's Houston & Mobile Hubs",
      ),
    ).toBeInTheDocument();
    expect(
      within(emailCard).getByText(/outlining how index-triggered flood protection closes your NFIP gap\./),
    ).toBeInTheDocument();
    const emailAttachments = within(emailCard).getByLabelText("Email attachments");
    expect(
      within(emailAttachments).getByText("Harborline-CrestGuard-Briefing.pptx"),
    ).toBeInTheDocument();
    const emlLink = within(emailCard).getByRole("link", { name: /Download \.eml/i });
    expect(emlLink).toHaveAttribute("href", "/api/actions/act-ae-email/artifact");

    // 4. teams_message: #channel, @mentions, headline, Copy Markdown button
    const teamsCard = document.getElementById("action-act-ae-teams") as HTMLElement;
    expect(teamsCard).toBeTruthy();
    expect(within(teamsCard).getByText("commercial-sales-desk")).toBeInTheDocument();
    const mentionsRow = within(teamsCard).getByLabelText("Mentioned colleagues");
    expect(within(mentionsRow).getByText("@Owen Grant")).toBeInTheDocument();
    expect(within(mentionsRow).getByText("@Hannah Park")).toBeInTheDocument();
    expect(
      within(teamsCard).getByRole("heading", {
        level: 4,
        name: "Fast-Track CrestGuard Indications for Q3 Flood Deductible Renewals",
      }),
    ).toBeInTheDocument();

    const copyBtn = within(teamsCard).getByRole("button", {
      name: "Copy Teams message as Markdown",
    });
    await user.click(copyBtn);
    expect(writeTextSpy).toHaveBeenCalledTimes(1);
    expect(writeTextSpy.mock.calls[0][0]).toContain("#commercial-sales-desk");
    expect(writeTextSpy.mock.calls[0][0]).toContain("@Owen Grant");
    expect(within(teamsCard).getByText("Copied")).toBeInTheDocument();

    // 5. proposal_doc (Marcus Thorne): executive summary callout, sections, next steps, .docx download
    await user.click(screen.getByRole("tab", { name: /Marcus Thorne, FCAS/i }));
    const docCard = (await waitFor(() => {
      const el = document.getElementById("action-act-risk-doc");
      expect(el).toBeTruthy();
      return el!;
    })) as HTMLElement;
    expect(within(docCard).getByText("Executive Summary")).toBeInTheDocument();
    expect(
      within(docCard).getByText(/warranting updated Q2 IBNR stress testing below our \$45M XOL attachment/),
    ).toBeInTheDocument();
    expect(
      within(docCard).getByRole("heading", {
        level: 5,
        name: "Loss Severity & Treaty Attachment Exposure",
      }),
    ).toBeInTheDocument();
    expect(
      within(docCard).getByRole("heading", {
        level: 5,
        name: "Recommended Pricing & Reinsurance Adjustments",
      }),
    ).toBeInTheDocument();
    expect(within(docCard).getByText("Recommended Next Steps")).toBeInTheDocument();
    expect(
      within(docCard).getByText(/Review IBNR sensitivity table with Nadia Patel/),
    ).toBeInTheDocument();
    const docxLink = within(docCard).getByRole("link", { name: /Download \.docx/i });
    expect(docxLink).toHaveAttribute("href", "/api/actions/act-risk-doc/artifact");

    // 6. sharepoint_brief (Priya Nair): SharePoint site metadata, summary, sections, .html download
    await user.click(screen.getByRole("tab", { name: /Priya Nair, JD/i }));
    const spCard = (await waitFor(() => {
      const el = document.getElementById("action-act-reg-brief");
      expect(el).toBeTruthy();
      return el!;
    })) as HTMLElement;
    expect(within(spCard).getByText("Legal & Regulatory Compliance Portal")).toBeInTheDocument();
    expect(within(spCard).getAllByText("Regulatory Advisory").length).toBeGreaterThanOrEqual(1);
    expect(
      within(spCard).getByText(/heighten documentation, fairness-testing, and third-party vendor governance/),
    ).toBeInTheDocument();
    expect(
      within(spCard).getByRole("heading", {
        level: 5,
        name: "Control Updates Required Under Policy v2.1",
      }),
    ).toBeInTheDocument();
    const htmlLink = within(spCard).getByRole("link", { name: /Download \.html/i });
    expect(htmlLink).toHaveAttribute("href", "/api/actions/act-reg-brief/artifact");
  });

  it("supports human-in-the-loop edit, approve -> M365 Outlook Sent commit, reset workspace, dismiss, and Run Persona Review Now", async () => {
    const user = userEvent.setup();
    render(<App />);

    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    await user.click(within(nav).getByRole("button", { name: /Actions Already Taken/i }));

    await screen.findByText("Outreach to David Morales — CrestGuard Parametric Renewal Options");
    const emailCard = document.getElementById("action-act-ae-email") as HTMLElement;
    expect(emailCard).toBeTruthy();

    // 1. Inline Edit Draft -> PATCH /api/actions/act-ae-email -> renders updated text & regenerated artifact info
    await user.click(within(emailCard).getByRole("button", { name: /Edit Draft/i }));
    const titleInput = within(emailCard).getByLabelText("Action Title");
    const bodyInput = within(emailCard).getByLabelText("Email Body");

    await user.clear(titleInput);
    await user.type(titleInput, "Updated Outreach — Harborline Gulf Flood Renewal");
    await user.clear(bodyInput);
    await user.type(
      bodyInput,
      "Updated outreach note with revised Houston and Mobile gauge payout tiers ready for your Q3 board review.",
    );
    await user.click(within(emailCard).getByRole("button", { name: /Save & Regenerate File/i }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([reqUrl, init]) =>
            String(reqUrl) === "/api/actions/act-ae-email" &&
            (init?.method ?? "GET").toUpperCase() === "PATCH",
        ),
      ).toBe(true);
    });

    const patchCall = fetchMock.mock.calls.find(
      ([reqUrl, init]) =>
        String(reqUrl) === "/api/actions/act-ae-email" &&
        (init?.method ?? "GET").toUpperCase() === "PATCH",
    );
    const patchPayload = JSON.parse(String(patchCall?.[1]?.body ?? "{}")) as {
      title?: string;
      payload?: { body_text?: string };
    };
    expect(patchPayload.title).toBe("Updated Outreach — Harborline Gulf Flood Renewal");
    expect(patchPayload.payload?.body_text).toContain("revised Houston and Mobile gauge payout tiers");

    expect(
      await within(emailCard).findByRole("heading", {
        level: 3,
        name: "Updated Outreach — Harborline Gulf Flood Renewal",
      }),
    ).toBeInTheDocument();
    expect(
      within(emailCard).getByText(/revised Houston and Mobile gauge payout tiers/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Harborline-CrestGuard-Outreach-v2\.eml/),
    ).toBeInTheDocument();
    expect(
      within(emailCard).getByRole("link", { name: /Download \.eml/i }),
    ).toHaveAttribute("download", "Harborline-CrestGuard-Outreach-v2.eml");

    // 2. Approve & Send -> POST /api/actions/act-ae-email/approve -> View in Simulated M365 Workspace
    await user.click(within(emailCard).getByRole("button", { name: /Approve & Send/i }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([reqUrl, init]) =>
            String(reqUrl) === "/api/actions/act-ae-email/approve" &&
            (init?.method ?? "GET").toUpperCase() === "POST",
        ),
      ).toBe(true);
    });

    expect(await within(emailCard).findByText("Approved & Committed")).toBeInTheDocument();

    const viewWorkspaceBtn = within(emailCard).getByRole("button", {
      name: /View in Simulated M365 Workspace/i,
    });
    await user.click(viewWorkspaceBtn);

    // Simulated M365 Apps sub-tab is active, Outlook Sent folder auto-selected with committed email
    const workspaceSubTab = screen.getByRole("tab", { name: /Simulated M365 Apps/i });
    expect(workspaceSubTab).toHaveAttribute("aria-selected", "true");
    const sentTab = await screen.findByRole("tab", { name: /Sent/i });
    expect(sentTab).toHaveAttribute("aria-selected", "true");

    const selectedReader = screen.getByRole("region", { name: "Selected email message" });
    expect(within(selectedReader).getByText("Sent via Outside-in")).toBeInTheDocument();
    expect(
      within(selectedReader).getByText(/revised Houston and Mobile gauge payout tiers/),
    ).toBeInTheDocument();

    // 3. Reset Demo Workspace -> POST /api/personas/commercial_ae/workspace/reset
    await user.click(screen.getByRole("button", { name: /Reset Demo Workspace/i }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([reqUrl, init]) =>
            String(reqUrl) === "/api/personas/commercial_ae/workspace/reset" &&
            (init?.method ?? "GET").toUpperCase() === "POST",
        ),
      ).toBe(true);
    });
    expect(
      await screen.findByText(/Reset Elena Vance's M365 workspace to clean seeded state\./i),
    ).toBeInTheDocument();
    expect(await screen.findByText("No sent emails yet")).toBeInTheDocument();

    // 4. Dismiss -> POST /api/actions/act-ae-cal/dismiss
    await user.click(screen.getByRole("tab", { name: /Action Queue & Artifacts/i }));
    const calCard = document.getElementById("action-act-ae-cal") as HTMLElement;
    expect(calCard).toBeTruthy();

    await user.click(within(calCard).getByRole("button", { name: /^Dismiss$/i }));
    await user.type(
      within(calCard).getByLabelText("Dismiss Reason (optional)"),
      "Already scheduled via broker call",
    );
    await user.click(within(calCard).getByRole("button", { name: /Confirm Dismiss/i }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([reqUrl, init]) =>
            String(reqUrl) === "/api/actions/act-ae-cal/dismiss" &&
            (init?.method ?? "GET").toUpperCase() === "POST",
        ),
      ).toBe(true);
    });
    expect(await within(calCard).findByText("Dismissed")).toBeInTheDocument();
    expect(
      within(calCard).getByText(/Already scheduled via broker call/),
    ).toBeInTheDocument();

    // 5. Run Persona Review Now -> POST /api/actions/review and refreshes with new artifact
    await user.click(screen.getByRole("button", { name: /Run Persona Review Now/i }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([reqUrl, init]) =>
            String(reqUrl) === "/api/actions/review" &&
            (init?.method ?? "GET").toUpperCase() === "POST",
        ),
      ).toBe(true);
    });

    expect(
      await screen.findByRole("heading", {
        level: 3,
        name: "Fresh Review Update — Coastal Renewal Capacity Alert",
      }),
    ).toBeInTheDocument();
  });

  it("reveals no_action_needed review in collapsible disclosure and requeues quarantined reviews", async () => {
    const user = userEvent.setup();
    render(<App />);

    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    await user.click(within(nav).getByRole("button", { name: /Actions Already Taken/i }));

    // 1. no_action_needed review appears inside collapsible disclosure
    const noActionToggle = await screen.findByRole("button", {
      name: /Stories Reviewed — No Action Needed \(1\)/i,
    });
    expect(noActionToggle).toHaveAttribute("aria-expanded", "false");
    expect(
      screen.queryByText(/Personal lines auto claims triage does not directly affect Elena's/),
    ).not.toBeInTheDocument();

    await user.click(noActionToggle);
    expect(noActionToggle).toHaveAttribute("aria-expanded", "true");
    expect(
      screen.getByText("AI Claims Triage Cuts Auto Severity Leakage"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Personal lines auto claims triage does not directly affect Elena's/),
    ).toBeInTheDocument();

    // 2. Quarantined review exposes working Requeue button -> POST /api/actions/reviews/{id}/requeue
    const quarantinedBanner = screen.getByRole("region", {
      name: "Quarantined Action Agent reviews",
    });
    expect(
      within(quarantinedBanner).getByText("Cyber Insurance War-Exclusion Clauses Standardize"),
    ).toBeInTheDocument();
    expect(
      within(quarantinedBanner).getByText(/Exceeded 3 validation retries/),
    ).toBeInTheDocument();

    await user.click(within(quarantinedBanner).getByRole("button", { name: /Requeue/i }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([reqUrl, init]) =>
            String(reqUrl) === "/api/actions/reviews/rev-ae-quarantined/requeue" &&
            (init?.method ?? "GET").toUpperCase() === "POST",
        ),
      ).toBe(true);
    });

    expect(
      await screen.findByText(/Action review requeued for persona action drafting\./i),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(
        screen.queryByRole("region", { name: "Quarantined Action Agent reviews" }),
      ).not.toBeInTheDocument();
    });
  });

  it("preserves leading numbers, years, percentages, and hyphenated durations when saving inline bullet edits", async () => {
    const user = userEvent.setup();
    render(<App />);

    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    await user.click(within(nav).getByRole("button", { name: /Actions Already Taken/i }));

    await screen.findByText("Harborline Logistics — CrestGuard Parametric Flood Renewal Deck");
    const deckCard = document.getElementById("action-act-ae-deck") as HTMLElement;
    expect(deckCard).toBeTruthy();

    await user.click(within(deckCard).getByRole("button", { name: /Edit Draft/i }));
    const bulletsInput = within(deckCard).getByLabelText("Slide 1 Bullets (one per line)");

    await user.clear(bulletsInput);
    await user.type(
      bulletsInput,
      [
        "48-hour turnaround on geocoded Houston and Mobile SOVs",
        "2026 Treaty attachment stays at $45M per occurrence",
        "2.5% uplift on coastal wind deductible buy-downs",
        "3% to 5% named-storm deductibles across Gulf properties",
        "- Strip only explicit dash bullet prefix",
        "1. Strip only explicit numbered list prefix",
      ].join("\n"),
    );

    await user.click(within(deckCard).getByRole("button", { name: /Save & Regenerate File/i }));

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([reqUrl, init]) =>
            String(reqUrl) === "/api/actions/act-ae-deck" &&
            (init?.method ?? "GET").toUpperCase() === "PATCH",
        ),
      ).toBe(true);
    });

    const patchCall = fetchMock.mock.calls.find(
      ([reqUrl, init]) =>
        String(reqUrl) === "/api/actions/act-ae-deck" &&
        (init?.method ?? "GET").toUpperCase() === "PATCH",
    );
    const patchBody = JSON.parse(String(patchCall?.[1]?.body ?? "{}")) as {
      payload?: { slides?: Array<{ bullets?: string[] }> };
    };

    expect(patchBody.payload?.slides?.[0]?.bullets).toEqual([
      "48-hour turnaround on geocoded Houston and Mobile SOVs",
      "2026 Treaty attachment stays at $45M per occurrence",
      "2.5% uplift on coastal wind deductible buy-downs",
      "3% to 5% named-storm deductibles across Gulf properties",
      "Strip only explicit dash bullet prefix",
      "Strip only explicit numbered list prefix",
    ]);

    expect(
      await within(deckCard).findByText("48-hour turnaround on geocoded Houston and Mobile SOVs"),
    ).toBeInTheDocument();
    expect(
      within(deckCard).getByText("2026 Treaty attachment stays at $45M per occurrence"),
    ).toBeInTheDocument();
    expect(
      within(deckCard).getByText("2.5% uplift on coastal wind deductible buy-downs"),
    ).toBeInTheDocument();
  });

  it("keeps the inline editor and dismiss form open with unsaved user edits and displays an error alert when mutations fail", async () => {
    const user = userEvent.setup();
    render(<App />);

    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    await user.click(within(nav).getByRole("button", { name: /Actions Already Taken/i }));

    await screen.findByText("Outreach to David Morales — CrestGuard Parametric Renewal Options");
    const emailCard = document.getElementById("action-act-ae-email") as HTMLElement;
    expect(emailCard).toBeTruthy();

    patchErrorDetail = "Artifact generator failed to rebuild .eml file.";

    await user.click(within(emailCard).getByRole("button", { name: /Edit Draft/i }));
    const titleInput = within(emailCard).getByLabelText("Action Title");
    const bodyInput = within(emailCard).getByLabelText("Email Body");

    const draftTitle = "Unsaved Custom Title — Harborline CFO Follow-Up";
    const draftBody = "Important custom CFO renewal terms that must never be discarded on error.";
    await user.clear(titleInput);
    await user.type(titleInput, draftTitle);
    await user.clear(bodyInput);
    await user.type(bodyInput, draftBody);

    await user.click(within(emailCard).getByRole("button", { name: /Save & Regenerate File/i }));

    const cardAlert = await within(emailCard).findByRole("alert");
    expect(cardAlert).toHaveTextContent("Artifact generator failed to rebuild .eml file.");

    // Inline editor must remain open with the user's edited fields preserved verbatim
    expect(within(emailCard).getByLabelText("Action Title")).toHaveValue(draftTitle);
    expect(within(emailCard).getByLabelText("Email Body")).toHaveValue(draftBody);
    expect(
      within(emailCard).getByRole("button", { name: /Save & Regenerate File/i }),
    ).toBeEnabled();

    // Verify failed dismiss also preserves the open dismiss form and typed reason
    const calCard = document.getElementById("action-act-ae-cal") as HTMLElement;
    expect(calCard).toBeTruthy();
    dismissErrorDetail = "Dismiss service temporarily unavailable.";

    await user.click(within(calCard).getByRole("button", { name: /^Dismiss$/i }));
    const reasonInput = within(calCard).getByLabelText("Dismiss Reason (optional)");
    await user.type(reasonInput, "Broker already confirmed Tuesday afternoon call");
    await user.click(within(calCard).getByRole("button", { name: /Confirm Dismiss/i }));

    const calAlert = await within(calCard).findByRole("alert");
    expect(calAlert).toHaveTextContent("Dismiss service temporarily unavailable.");
    expect(within(calCard).getByLabelText("Dismiss Reason (optional)")).toHaveValue(
      "Broker already confirmed Tuesday afternoon call",
    );
  });

  it("automatically switches to Marcus Thorne when deep-linking from a Today's News story whose actions belong only to chief_risk_actuary and displays source-scoped persona badges", async () => {
    const marcusOnlyStory: ResearchArticle = {
      id: "art-risk-only",
      title: "Midwest Convective Storm Severity Pressures 2026 XOL Retentions",
      published_at: "2026-12-10T09:15:00Z",
      two_sentences:
        "Midwest severe convective storm losses pushed working-layer property retentions upward across Q4 renewals. Actuarial teams are recalibrating secondary-peril frequency curves.",
      two_paragraphs:
        "Secondary-peril catastrophe losses continued to outpace historical five-year averages.\n\nReinsurance actuaries recommend stress testing per-occurrence treaty attachments.",
      two_pages: "## Actuarial Brief\n\nSecondary-peril volatility warrants updated Q2 reserve sensitivity.",
      breadth_of_impact_score: 0.88,
      novelty_score: 0.85,
      importance_score: 0.9,
      is_top_story_of_day: false,
      is_new_highlight: false,
      topics: ["Catastrophe Modeling", "Actuarial"],
      source_site_ids: ["site-1"],
      source_urls: [
        {
          title: "Insurance Journal Catastrophe Desk",
          url: EV_PARAMETRIC.url,
          site_name: "Insurance Journal",
          published_at: "2026-12-10T07:30:00Z",
        },
      ],
      related_articles: [],
      evaluation: BASE_EVAL,
      evidence_refs: [EV_PARAMETRIC],
    };

    const marcusOnlyAction: ActionItem = {
      id: "act-risk-scs-only",
      review_id: "rev-risk-scs",
      persona_id: "chief_risk_actuary",
      persona_name: "Marcus Thorne, FCAS",
      persona_role: "Chief Risk & Actuarial Lead",
      source_type: "article",
      source_id: "art-risk-only",
      source_title: marcusOnlyStory.title,
      source_published_at: marcusOnlyStory.published_at,
      source_importance_score: 0.9,
      source_novelty_score: 85,
      source_breadth_score: 88,
      action_type: "proposal_doc",
      title: "Midwest SCS Frequency Uplift & $45M XOL Attachment Stress Test",
      rationale:
        "Prepared an actuarial stress test exclusively for Marcus Thorne evaluating Midwest SCS volatility against the 2026 Property Catastrophe XOL Treaty.",
      workspace_context_used: ["SharePoint: 2026 Property Catastrophe XOL Treaty Summary"],
      status: "draft_ready",
      created_at: "2026-12-10T12:00:00Z",
      updated_at: "2026-12-10T12:00:00Z",
      approved_at: null,
      dismissed_at: null,
      dismiss_reason: null,
      payload: {
        document_title: "Midwest SCS Frequency Uplift & $45M XOL Attachment Stress Test",
        document_kind: "Actuarial Stress Test",
        audience: "CFO & Reserve Committee",
        sharepoint_library_id: "lib-reserves-pricing",
        executive_summary:
          "Updated Midwest severe convective storm curves indicate higher working-layer frequency below our $45M per-occurrence attachment.",
        sections: [
          {
            heading: "Secondary-Peril Frequency Calibration",
            body: "Adjusted Midwest SCS parameters by 12% for Q2 IBNR projections.",
            bullets: ["Re-run Cat Model v4.2 sensitivity exhibits before Reserve Committee."],
            citation_ids: ["ev-001"],
          },
        ],
        recommended_next_steps: ["Share exhibit with Nadia Patel ahead of Tuesday prep."],
      },
      evidence_ids: ["ev-001"],
      evidence_refs: [EV_PARAMETRIC],
      artifact: {
        filename: "Midwest-SCS-XOL-Stress-Test.docx",
        content_type:
          "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        size_bytes: 38_400,
        storage_key: "actions/artifacts/act-risk-scs-only/Midwest-SCS-XOL-Stress-Test.docx",
        sha256: "scs123docx",
        download_url: "/api/actions/act-risk-scs-only/artifact",
        attached_artifact_ids: [],
      },
      committed_workspace_ref: null,
      evaluation: BASE_EVAL,
    };

    articlesState = [TOP_STORY, SECOND_STORY, marcusOnlyStory];
    actionsState = [...actionsState, marcusOnlyAction];

    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText(marcusOnlyStory.title)).toBeInTheDocument();
    const marcusStoryCard = document.getElementById("article-art-risk-only") as HTMLElement;
    expect(marcusStoryCard).toBeTruthy();

    const storyActionsBtn = await within(marcusStoryCard).findByRole("button", {
      name: /Actions Already Taken/i,
    });
    expect(within(storyActionsBtn).getByText("1")).toBeInTheDocument();

    // Deep-link without explicit personaId
    await user.click(storyActionsBtn);

    // Must automatically switch from Elena Vance (0 actions) to Marcus Thorne (1 action)
    const marcusTab = await screen.findByRole("tab", { name: /Marcus Thorne, FCAS/i });
    const elenaTab = screen.getByRole("tab", { name: /Elena Vance/i });
    const priyaTab = screen.getByRole("tab", { name: /Priya Nair, JD/i });

    await waitFor(() => {
      expect(marcusTab).toHaveAttribute("aria-selected", "true");
    });
    expect(elenaTab).toHaveAttribute("aria-selected", "false");

    // Displays Marcus's action directly instead of a false empty state
    expect(
      await screen.findByRole("heading", {
        level: 3,
        name: "Midwest SCS Frequency Uplift & $45M XOL Attachment Stress Test",
      }),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/No actions prepared for Elena Vance on this item yet/i),
    ).not.toBeInTheDocument();

    // Source-scoped count badges show exact per-persona matches for this story (0, 1, 0)
    expect(within(elenaTab).getByLabelText("0 actions for this story")).toHaveTextContent("0");
    expect(within(marcusTab).getByLabelText("1 action for this story")).toHaveTextContent("1");
    expect(within(priyaTab).getByLabelText("0 actions for this story")).toHaveTextContent("0");

    // Cross-persona GET /api/actions?source_type=article&source_id=art-risk-only fired without persona_id
    expect(
      fetchMock.mock.calls.some(([reqUrl]) => {
        const s = String(reqUrl);
        return (
          s.includes("/api/actions?") &&
          !s.includes("persona_id=") &&
          s.includes("source_type=article") &&
          s.includes("source_id=art-risk-only")
        );
      }),
    ).toBe(true);

    // Manually selecting Elena Vance still works without snapping back to Marcus
    await user.click(elenaTab);
    expect(elenaTab).toHaveAttribute("aria-selected", "true");
    expect(
      await screen.findByText(/No actions prepared for Elena Vance on this item yet/i),
    ).toBeInTheDocument();

    // Clearing the source filter restores overall pending badges across personas
    const filterRegion = screen.getByRole("region", { name: "Active source filter" });
    await user.click(
      within(filterRegion).getByRole("button", { name: /Show All Stories & Trends/i }),
    );
    await waitFor(() => {
      expect(within(elenaTab).getByLabelText("4 actions awaiting approval")).toHaveTextContent(
        "4",
      );
    });
  });

  it("renders official Microsoft 365 service SVG icons instead of text labels on all 6 Action Queue & Artifacts cards and on M365 workspace tabs", async () => {
    const user = userEvent.setup();
    render(<App />);

    const expectedIconSrc: Record<MicrosoftServiceId, string> = {
      teams: teamsIconUrl,
      outlook: outlookIconUrl,
      calendar: calendarIconUrl,
      sharepoint: sharepointIconUrl,
      powerpoint: powerpointIconUrl,
      word: wordIconUrl,
    };
    expect(new Set(Object.values(expectedIconSrc)).size).toBe(6);

    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    await user.click(within(nav).getByRole("button", { name: /Actions Already Taken/i }));

    await screen.findByText("Harborline Logistics — CrestGuard Parametric Flood Renewal Deck");

    const assertSvgSrc = (src: string | null, service: MicrosoftServiceId) => {
      expect(src).toBe(expectedIconSrc[service]);
      expect(src).toMatch(
        new RegExp(`(${service}\\.svg$|^data:image\\/svg\\+xml,)`),
      );
    };

    const assertOfficialIconBadge = (
      cardId: string,
      actionType: string,
      service: MicrosoftServiceId,
      expectedLabel: string,
    ) => {
      const card = document.getElementById(cardId) as HTMLElement | null;
      expect(card).not.toBeNull();

      const badge = card!.querySelector<HTMLElement>(".action-type-badge.action-type-icon-badge");
      expect(badge).not.toBeNull();
      expect(badge).toHaveAttribute("role", "img");
      expect(badge).toHaveAttribute("aria-label", expectedLabel);
      expect(badge).toHaveAttribute("title", expectedLabel);
      expect(badge).toHaveAttribute("data-action-type", actionType);
      expect(badge).toHaveAttribute("data-microsoft-service", service);
      // Visible service label text (e.g. "Teams Message") must NOT be rendered inside the badge
      expect(badge!.textContent?.trim()).toBe("");

      const badgeImg = badge!.querySelector<HTMLImageElement>("img.microsoft-service-icon");
      expect(badgeImg).not.toBeNull();
      expect(badgeImg).toHaveAttribute("alt", "");
      expect(badgeImg).toHaveAttribute("aria-hidden", "true");
      assertSvgSrc(badgeImg!.getAttribute("src"), service);

      const previewImg = card!.querySelector<HTMLImageElement>(
        ".preview-frame-header img.microsoft-service-icon",
      );
      expect(previewImg).not.toBeNull();
      assertSvgSrc(previewImg!.getAttribute("src"), service);
    };

    // Elena Vance: Teams, Outlook, Calendar, PowerPoint
    assertOfficialIconBadge("action-act-ae-teams", "teams_message", "teams", "Teams Message");
    assertOfficialIconBadge("action-act-ae-email", "email_draft", "outlook", "Outlook Email Draft");
    assertOfficialIconBadge("action-act-ae-cal", "calendar_invite", "calendar", "Calendar Invite");
    assertOfficialIconBadge(
      "action-act-ae-deck",
      "pitch_deck",
      "powerpoint",
      "PowerPoint Pitch Deck",
    );

    // Marcus Thorne: Word
    await user.click(screen.getByRole("tab", { name: /Marcus Thorne, FCAS/i }));
    await waitFor(() => {
      expect(document.getElementById("action-act-risk-doc")).toBeTruthy();
    });
    assertOfficialIconBadge(
      "action-act-risk-doc",
      "proposal_doc",
      "word",
      "Word Proposal / Memo",
    );

    // Priya Nair: SharePoint
    await user.click(screen.getByRole("tab", { name: /Priya Nair, JD/i }));
    await waitFor(() => {
      expect(document.getElementById("action-act-reg-brief")).toBeTruthy();
    });
    assertOfficialIconBadge(
      "action-act-reg-brief",
      "sharepoint_brief",
      "sharepoint",
      "SharePoint Brief",
    );

    // M365WorkspaceViewer app tabs render official Microsoft icons alongside labels & remain interactive
    await user.click(screen.getByRole("tab", { name: /Simulated M365 Apps/i }));
    const m365Tablist = await screen.findByRole("tablist", {
      name: /Microsoft 365 apps/i,
    });

    const expectedTabs: Array<{ name: RegExp; service: MicrosoftServiceId }> = [
      { name: /Outlook Mail/i, service: "outlook" },
      { name: /Teams Chat/i, service: "teams" },
      { name: /Outlook Calendar/i, service: "calendar" },
      { name: /SharePoint/i, service: "sharepoint" },
    ];

    for (const { name, service } of expectedTabs) {
      const tab = within(m365Tablist).getByRole("tab", { name });
      const iconImg = tab.querySelector<HTMLImageElement>("img.microsoft-service-icon");
      expect(iconImg).not.toBeNull();
      expect(iconImg).toHaveAttribute("alt", "");
      expect(iconImg).toHaveAttribute("aria-hidden", "true");
      assertSvgSrc(iconImg!.getAttribute("src"), service);
    }

    const teamsTab = within(m365Tablist).getByRole("tab", { name: /Teams Chat/i });
    await user.click(teamsTab);
    expect(teamsTab).toHaveAttribute("aria-selected", "true");

    const calendarTab = within(m365Tablist).getByRole("tab", { name: /Outlook Calendar/i });
    await user.click(calendarTab);
    expect(calendarTab).toHaveAttribute("aria-selected", "true");

    const sharepointTab = within(m365Tablist).getByRole("tab", { name: /SharePoint/i });
    await user.click(sharepointTab);
    expect(sharepointTab).toHaveAttribute("aria-selected", "true");
  });
});
