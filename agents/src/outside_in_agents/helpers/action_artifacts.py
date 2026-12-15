"""Offline deterministic artifact builders for Persona-Driven Action Agent deliverables.

Generates real, downloadable, audit-ready work product 100% offline with zero network
calls or external dependencies beyond ``python-pptx``, ``python-docx``, and the Python
standard library:

* ``.pptx`` — 16:9 widescreen briefing/pitch decks (``build_pitch_deck_pptx``)
* ``.docx`` — structured commercial proposals, actuarial memos, and compliance briefs
  (``build_proposal_docx``)
* ``.ics``  — strict RFC 5545 calendar invitations with CRLF and 75-octet folding
  (``build_calendar_invite_ics``)
* ``.eml``  — RFC 5322 Outlook-ready drafts (``X-Unsent: 1``) with plain/HTML multipart
  bodies and optional companion binary attachments (``build_email_draft_eml``)
* ``.md``   — copy-ready Microsoft Teams channel posts (``build_teams_message_artifact``)
* ``.html`` — self-contained, zero-script SharePoint advisory pages
  (``build_sharepoint_brief_html``)

All entry points accept plain ``dict[str, Any]`` payloads (and transparently support
Pydantic models via ``model_dump()``) so this module remains completely decoupled from
parallel schema changes.
"""

from __future__ import annotations

import email.policy
import email.utils
import hashlib
import html
import io
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, is_dataclass
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlsplit

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches as DocxInches
from docx.shared import Pt as DocxPt
from docx.shared import RGBColor as DocxRGBColor
from pptx import Presentation
from pptx.dml.color import RGBColor as PptxRGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches as PptxInches
from pptx.util import Pt as PptxPt

# ---------------------------------------------------------------------------
# Brand Palette — Crestline Specialty Insurance / Botanical Folio
# ---------------------------------------------------------------------------

_DEFAULT_COMPANY = "Crestline Specialty Insurance"
_DEFAULT_DOMAIN = "crestline-ins.example"

_HEX_SPRUCE = "164E45"
_HEX_LINEN = "F4EFE6"
_HEX_INK = "1E1914"
_HEX_BRASS = "B58234"
_HEX_SLATE = "5A5044"
_HEX_IVORY = "FAF7F2"
_HEX_BORDER = "DDD4C4"
_HEX_SPRUCE_TINT = "EBF2F0"
_HEX_SPRUCE_RULE = "2E6D63"
_HEX_LIGHT_LINEN = "E6DDD0"
_HEX_WHITE = "FFFFFF"

_PPTX_SPRUCE = PptxRGBColor(0x16, 0x4E, 0x45)
_PPTX_LINEN = PptxRGBColor(0xF4, 0xEF, 0xE6)
_PPTX_INK = PptxRGBColor(0x1E, 0x19, 0x14)
_PPTX_BRASS = PptxRGBColor(0xB5, 0x82, 0x34)
_PPTX_SLATE = PptxRGBColor(0x5A, 0x50, 0x44)
_PPTX_IVORY = PptxRGBColor(0xFA, 0xF7, 0xF2)
_PPTX_BORDER = PptxRGBColor(0xDD, 0xD4, 0xC4)
_PPTX_SPRUCE_RULE = PptxRGBColor(0x2E, 0x6D, 0x63)
_PPTX_LIGHT_LINEN = PptxRGBColor(0xE6, 0xDD, 0xD0)
_PPTX_WHITE = PptxRGBColor(0xFF, 0xFF, 0xFF)

_DOCX_SPRUCE = DocxRGBColor(0x16, 0x4E, 0x45)
_DOCX_INK = DocxRGBColor(0x1E, 0x19, 0x14)
_DOCX_BRASS = DocxRGBColor(0xB5, 0x82, 0x34)
_DOCX_SLATE = DocxRGBColor(0x5A, 0x50, 0x44)
_DOCX_WHITE = DocxRGBColor(0xFF, 0xFF, 0xFF)

_FONT_DISPLAY = "Georgia"
_FONT_BODY = "Calibri"

# MIME content types
CONTENT_TYPE_PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
CONTENT_TYPE_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
CONTENT_TYPE_ICS = "text/calendar; charset=utf-8"
CONTENT_TYPE_EML = "message/rfc822"
CONTENT_TYPE_TEAMS_MD = "text/markdown; charset=utf-8"
CONTENT_TYPE_SHAREPOINT_HTML = "text/html; charset=utf-8"

_MAX_FILENAME_LEN = 80
_WINDOWS_RESERVED_STEMS: frozenset[str] = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
)
_ALLOWED_URL_SCHEMES: frozenset[str] = frozenset({"http", "https"})
_HEADER_CR_LF_RE = re.compile(r"[\r\n\x00]+")
_SLUG_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


# ---------------------------------------------------------------------------
# Public Data Contract & Filename Sanitizer
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GeneratedArtifact:
    """Immutable binary/text artifact materialized offline for an action item."""

    filename: str
    content_type: str
    data: bytes
    size_bytes: int
    sha256: str


def _make_artifact(filename: str, content_type: str, data: bytes) -> GeneratedArtifact:
    return GeneratedArtifact(
        filename=filename,
        content_type=content_type,
        data=data,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
    )


def sanitize_filename(stem: str, extension: str) -> str:
    """Return a safe, lowercase ASCII slug + extension (max 80 chars, no traversal)."""
    raw_ext = unicodedata.normalize("NFKD", str(extension or "")).encode("ascii", "ignore").decode("ascii")
    clean_ext = re.sub(r"[^a-z0-9]+", "", raw_ext.lower().lstrip("."))
    suffix = f".{clean_ext}" if clean_ext else ""

    raw_stem = unicodedata.normalize("NFKD", str(stem or "")).encode("ascii", "ignore").decode("ascii")
    raw_stem = raw_stem.strip()
    if clean_ext and raw_stem.lower().endswith(f".{clean_ext}"):
        raw_stem = raw_stem[: -(len(clean_ext) + 1)]

    slug = _SLUG_NON_ALNUM_RE.sub("-", raw_stem.lower()).strip("-")
    if not slug:
        slug = "artifact"
    if slug in _WINDOWS_RESERVED_STEMS:
        slug = f"{slug}-file"

    max_stem_len = max(1, _MAX_FILENAME_LEN - len(suffix))
    if len(slug) > max_stem_len:
        slug = slug[:max_stem_len].rstrip("-") or "artifact"[:max_stem_len]

    return f"{slug}{suffix}"


# ---------------------------------------------------------------------------
# Internal Input Normalization Helpers
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _PersonaInfo:
    name: str
    role: str
    company: str
    email: str
    sharepoint_site_name: str = ""


@dataclass(frozen=True)
class _SourceInfo:
    title: str
    source_type: str
    published_at: str
    published_dt: datetime | None
    url: str


@dataclass(frozen=True)
class _EvidenceItem:
    code: str
    ref_id: str
    title: str
    claim: str
    quote: str
    domain: str
    url: str
    reported_date: str


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump") and callable(value.model_dump):
        dumped = value.model_dump()
        return dumped if isinstance(dumped, dict) else {}
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    return {}


def _as_dict_list(values: Any) -> list[dict[str, Any]]:
    if values is None or isinstance(values, (str, bytes, dict)):
        return []
    if isinstance(values, Iterable):
        return [_as_dict(item) for item in values if item is not None]
    return []


def _clean_text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    text = str(value).strip()
    return text if text else default


def _sanitize_header_value(value: str) -> str:
    return _HEADER_CR_LF_RE.sub(" ", value).strip()


def _str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        cleaned = value.strip()
        return [cleaned] if cleaned else []
    if isinstance(value, Iterable):
        out: list[str] = []
        for item in value:
            if isinstance(item, dict):
                text = _clean_text(
                    item.get("text")
                    or item.get("title")
                    or item.get("name")
                    or item.get("label")
                    or item.get("summary")
                )
            else:
                text = _clean_text(item)
            if text:
                out.append(text)
        return out
    return []


def _safe_http_url(raw: Any) -> str:
    text = _clean_text(raw)
    if not text or any(ch.isspace() or ord(ch) < 32 for ch in text):
        return ""
    try:
        parsed = urlsplit(text)
    except ValueError:
        return ""
    if parsed.scheme.lower() not in _ALLOWED_URL_SCHEMES or not parsed.netloc:
        return ""
    return text


def _extract_domain(url: str) -> str:
    if not url:
        return ""
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _parse_iso_datetime(raw: Any) -> datetime | None:
    text = _clean_text(raw)
    if not text or text.lower() == "unknown":
        return None
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        dt = datetime.fromisoformat(candidate)
    except ValueError:
        if len(text) >= 10:
            try:
                dt = datetime.fromisoformat(text[:10])
            except ValueError:
                return None
        else:
            return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _format_display_date(dt: datetime | None, fallback_raw: str = "") -> str:
    if dt is not None:
        return dt.strftime("%B %d, %Y")
    cleaned = _clean_text(fallback_raw)
    if cleaned and cleaned.lower() != "unknown":
        return cleaned
    return datetime.now(UTC).strftime("%B %d, %Y")


def _resolve_persona(raw: Any) -> _PersonaInfo:
    data = _as_dict(raw)
    name = _clean_text(
        data.get("name") or data.get("display_name") or data.get("full_name"),
        default="Crestline Advisory Desk",
    )
    role = _clean_text(
        data.get("role") or data.get("title") or data.get("role_title"),
        default="Insurance Specialist",
    )
    company = _clean_text(
        data.get("company") or data.get("company_name") or data.get("organization"),
        default=_DEFAULT_COMPANY,
    )
    email_addr = _sanitize_header_value(_clean_text(data.get("email") or data.get("email_address")))
    if not email_addr or "@" not in email_addr:
        local_part = _SLUG_NON_ALNUM_RE.sub(
            ".",
            unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").lower(),
        ).strip(".")
        email_addr = f"{local_part or 'advisory'}@{_DEFAULT_DOMAIN}"
    sp_site = _clean_text(data.get("sharepoint_site_name"))
    return _PersonaInfo(
        name=name,
        role=role,
        company=company,
        email=email_addr,
        sharepoint_site_name=sp_site,
    )


def _resolve_source(raw: Any) -> _SourceInfo:
    data = _as_dict(raw)
    title = _clean_text(data.get("title") or data.get("source_title"), default="Market Intelligence Brief")
    source_type = _clean_text(data.get("source_type") or data.get("type"), default="article")
    published_raw = _clean_text(data.get("published_at") or data.get("date") or data.get("created_at"))
    published_dt = _parse_iso_datetime(published_raw)
    url = _safe_http_url(data.get("url"))
    return _SourceInfo(
        title=title,
        source_type=source_type,
        published_at=published_raw,
        published_dt=published_dt,
        url=url,
    )


def _normalize_evidence(
    evidence_refs: Any,
) -> tuple[list[_EvidenceItem], dict[str, str]]:
    items: list[_EvidenceItem] = []
    code_map: dict[str, str] = {}
    for idx, raw in enumerate(_as_dict_list(evidence_refs), start=1):
        code = f"C{idx}"
        ref_id = _clean_text(raw.get("id") or raw.get("evidence_id"), default=code)
        url = _safe_http_url(raw.get("url"))
        domain = _clean_text(
            raw.get("domain") or raw.get("source_domain") or raw.get("site_name")
        ) or _extract_domain(url)
        title = _clean_text(raw.get("title") or raw.get("source_title") or domain, default=f"Source {idx}")
        claim = _clean_text(raw.get("claim") or raw.get("excerpt") or raw.get("quote") or title)
        quote = _clean_text(raw.get("quote") or raw.get("excerpt"))
        reported_raw = _clean_text(
            raw.get("reported_published_at") or raw.get("published_at") or raw.get("date")
        )
        reported_date = (
            ""
            if not reported_raw or reported_raw.lower() == "unknown"
            else reported_raw[:10]
            if len(reported_raw) >= 10 and reported_raw[4:5] == "-"
            else reported_raw
        )

        item = _EvidenceItem(
            code=code,
            ref_id=ref_id,
            title=title,
            claim=claim,
            quote=quote,
            domain=domain or "Verified source",
            url=url,
            reported_date=reported_date,
        )
        items.append(item)
        code_map[ref_id] = code
        code_map[code] = code
        code_map[f"[{code}]"] = code
        code_map[code.lower()] = code
    return items, code_map


def _format_citation_badges(citation_ids: Any, code_map: dict[str, str]) -> str:
    raw_ids = _str_list(citation_ids)
    if not raw_ids:
        return ""
    seen: set[str] = set()
    badges: list[str] = []
    for raw_id in raw_ids:
        stripped = raw_id.strip().strip("[]")
        code = code_map.get(raw_id) or code_map.get(stripped) or code_map.get(stripped.lower()) or stripped
        if code and code not in seen:
            seen.add(code)
            badges.append(f"[{code}]")
    return " ".join(badges)


def _parse_contact_entries(raw: Any) -> list[tuple[str, str]]:
    """Normalize email/calendar contact inputs into ``(display_name, email)`` pairs."""
    if raw is None:
        return []
    entries: list[Any]
    if isinstance(raw, str):
        entries = [part.strip() for part in raw.split(",") if part.strip()]
    elif isinstance(raw, dict):
        entries = [raw]
    elif isinstance(raw, Iterable):
        entries = list(raw)
    else:
        return []

    contacts: list[tuple[str, str]] = []
    for entry in entries:
        if isinstance(entry, dict):
            name = _sanitize_header_value(
                _clean_text(entry.get("name") or entry.get("display_name") or entry.get("cn"))
            )
            addr = _sanitize_header_value(
                _clean_text(entry.get("email") or entry.get("address") or entry.get("mailto"))
            )
            if addr.lower().startswith("mailto:"):
                addr = addr[7:]
            if addr:
                contacts.append((name, addr))
        else:
            text = _sanitize_header_value(_clean_text(entry))
            if not text:
                continue
            name, addr = email.utils.parseaddr(text)
            if addr:
                contacts.append((_sanitize_header_value(name), _sanitize_header_value(addr)))
            elif "@" in text:
                contacts.append(("", text))
    return contacts


def _next_weekday_utc(anchor: datetime | None = None) -> datetime:
    base = (anchor or datetime.now(UTC)).astimezone(UTC).replace(hour=14, minute=0, second=0, microsecond=0)
    candidate = base + timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate += timedelta(days=1)
    return candidate


# ---------------------------------------------------------------------------
# 1. Pitch / Briefing Deck (.pptx)
# ---------------------------------------------------------------------------


def _pptx_set_slide_bg(slide: Any, color: PptxRGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _pptx_add_rect(
    slide: Any,
    left: float,
    top: float,
    width: float,
    height: float,
    *,
    fill_color: PptxRGBColor,
    line_color: PptxRGBColor | None = None,
    line_width_pt: float = 0.75,
) -> Any:
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        PptxInches(left),
        PptxInches(top),
        PptxInches(width),
        PptxInches(height),
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    if line_color is not None:
        shape.line.color.rgb = line_color
        shape.line.width = PptxPt(line_width_pt)
    else:
        shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def _pptx_add_textbox(
    slide: Any,
    left: float,
    top: float,
    width: float,
    height: float,
    *,
    anchor: MSO_ANCHOR = MSO_ANCHOR.TOP,
) -> Any:
    box = slide.shapes.add_textbox(
        PptxInches(left),
        PptxInches(top),
        PptxInches(width),
        PptxInches(height),
    )
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = PptxInches(0.04)
    tf.margin_right = PptxInches(0.04)
    tf.margin_top = PptxInches(0.02)
    tf.margin_bottom = PptxInches(0.02)
    return box


def _pptx_add_footer(
    slide: Any,
    persona: _PersonaInfo,
    slide_number: int,
    total_slides: int,
) -> None:
    _pptx_add_rect(slide, 0.75, 6.78, 11.83, 0.015, fill_color=_PPTX_BORDER)

    left_box = _pptx_add_textbox(slide, 0.75, 6.88, 9.60, 0.36, anchor=MSO_ANCHOR.MIDDLE)
    p_left = left_box.text_frame.paragraphs[0]
    run_left = p_left.add_run()
    run_left.text = f"{persona.company}  |  {persona.name}, {persona.role}"
    run_left.font.name = _FONT_BODY
    run_left.font.size = PptxPt(9.5)
    run_left.font.color.rgb = _PPTX_SLATE

    right_box = _pptx_add_textbox(slide, 10.55, 6.88, 2.03, 0.36, anchor=MSO_ANCHOR.MIDDLE)
    p_right = right_box.text_frame.paragraphs[0]
    p_right.alignment = PP_ALIGN.RIGHT
    run_right = p_right.add_run()
    run_right.text = f"{slide_number} / {total_slides}"
    run_right.font.name = _FONT_BODY
    run_right.font.size = PptxPt(9.5)
    run_right.font.bold = True
    run_right.font.color.rgb = _PPTX_SPRUCE


def build_pitch_deck_pptx(
    *,
    title: str,
    payload: dict[str, Any],
    persona: dict[str, Any],
    source: dict[str, Any],
    evidence_refs: list[dict[str, Any]],
) -> GeneratedArtifact:
    """Build a 16:9 Crestline Specialty Insurance PowerPoint deck (.pptx) offline."""
    data = _as_dict(payload)
    persona_info = _resolve_persona(persona)
    source_info = _resolve_source(source)
    evidence_items, code_map = _normalize_evidence(evidence_refs)

    deck_title = _clean_text(
        data.get("deck_title") or data.get("title") or title, default="Executive Briefing"
    )
    audience = _clean_text(data.get("audience") or data.get("target_account") or data.get("recipient"))
    subtitle = _clean_text(data.get("subtitle"))
    if not subtitle:
        if audience:
            subtitle = f"Prepared for {audience}"
        elif source_info.title:
            subtitle = f"Market Briefing: {source_info.title}"

    date_dt = _parse_iso_datetime(data.get("date")) or source_info.published_dt
    display_date = _format_display_date(date_dt, _clean_text(data.get("date")) or source_info.published_at)

    raw_slides = _as_dict_list(data.get("slides"))
    if not raw_slides:
        fallback_bullets = _str_list(data.get("bullets") or data.get("key_points"))
        fallback_summary = _clean_text(data.get("executive_summary") or data.get("summary"))
        if fallback_summary and not fallback_bullets:
            fallback_bullets = [fallback_summary]
        if fallback_bullets:
            raw_slides = [
                {
                    "title": "Executive Overview",
                    "bullets": fallback_bullets,
                    "speaker_notes": fallback_summary or deck_title,
                    "citation_ids": [item.code for item in evidence_items[:3]],
                }
            ]

    refs_per_slide = 5
    ref_chunks: list[list[_EvidenceItem]] = (
        [evidence_items[i : i + refs_per_slide] for i in range(0, len(evidence_items), refs_per_slide)]
        if evidence_items
        else [[]]
    )
    total_slides = 1 + len(raw_slides) + len(ref_chunks)

    prs = Presentation()
    prs.slide_width = PptxInches(13.333)
    prs.slide_height = PptxInches(7.5)
    prs.core_properties.title = deck_title
    prs.core_properties.author = f"{persona_info.name}, {persona_info.company}"
    prs.core_properties.subject = source_info.title
    blank_layout = prs.slide_layouts[6]

    # --- Slide 1: Cover Slide ---
    cover = prs.slides.add_slide(blank_layout)
    _pptx_set_slide_bg(cover, _PPTX_SPRUCE)
    _pptx_add_rect(cover, 0.0, 0.0, 0.22, 7.5, fill_color=_PPTX_BRASS)

    kicker_box = _pptx_add_textbox(cover, 0.85, 0.72, 11.4, 0.40)
    p_kicker = kicker_box.text_frame.paragraphs[0]
    r_kicker = p_kicker.add_run()
    r_kicker.text = persona_info.company.upper()
    r_kicker.font.name = _FONT_BODY
    r_kicker.font.size = PptxPt(11.5)
    r_kicker.font.bold = True
    r_kicker.font.color.rgb = _PPTX_LIGHT_LINEN

    _pptx_add_rect(cover, 0.85, 1.28, 1.70, 0.08, fill_color=_PPTX_BRASS)

    title_box = _pptx_add_textbox(cover, 0.85, 1.58, 11.60, 2.15, anchor=MSO_ANCHOR.TOP)
    p_title = title_box.text_frame.paragraphs[0]
    r_title = p_title.add_run()
    r_title.text = deck_title
    r_title.font.name = _FONT_DISPLAY
    r_title.font.size = PptxPt(30 if len(deck_title) > 72 else 36)
    r_title.font.bold = True
    r_title.font.color.rgb = _PPTX_WHITE

    if subtitle:
        sub_box = _pptx_add_textbox(cover, 0.85, 3.85, 11.20, 1.25)
        p_sub = sub_box.text_frame.paragraphs[0]
        r_sub = p_sub.add_run()
        r_sub.text = subtitle
        r_sub.font.name = _FONT_BODY
        r_sub.font.size = PptxPt(17)
        r_sub.font.color.rgb = _PPTX_LIGHT_LINEN

    _pptx_add_rect(cover, 0.85, 5.45, 11.60, 0.02, fill_color=_PPTX_SPRUCE_RULE)

    meta_left = _pptx_add_textbox(cover, 0.85, 5.68, 7.50, 1.25)
    p_ml1 = meta_left.text_frame.paragraphs[0]
    r_ml1 = p_ml1.add_run()
    r_ml1.text = f"Prepared by {persona_info.name}"
    r_ml1.font.name = _FONT_BODY
    r_ml1.font.size = PptxPt(13)
    r_ml1.font.bold = True
    r_ml1.font.color.rgb = _PPTX_LINEN

    p_ml2 = meta_left.text_frame.add_paragraph()
    p_ml2.space_before = PptxPt(3)
    r_ml2 = p_ml2.add_run()
    r_ml2.text = f"{persona_info.role}  |  {persona_info.company}"
    r_ml2.font.name = _FONT_BODY
    r_ml2.font.size = PptxPt(11.5)
    r_ml2.font.color.rgb = _PPTX_LIGHT_LINEN

    meta_right = _pptx_add_textbox(cover, 8.55, 5.68, 3.90, 1.25)
    p_mr1 = meta_right.text_frame.paragraphs[0]
    p_mr1.alignment = PP_ALIGN.RIGHT
    r_mr1 = p_mr1.add_run()
    r_mr1.text = display_date
    r_mr1.font.name = _FONT_BODY
    r_mr1.font.size = PptxPt(13)
    r_mr1.font.bold = True
    r_mr1.font.color.rgb = _PPTX_LINEN

    if source_info.title:
        p_mr2 = meta_right.text_frame.add_paragraph()
        p_mr2.alignment = PP_ALIGN.RIGHT
        p_mr2.space_before = PptxPt(3)
        r_mr2 = p_mr2.add_run()
        src_preview = source_info.title if len(source_info.title) <= 58 else source_info.title[:55] + "..."
        r_mr2.text = f"Briefing Source: {src_preview}"
        r_mr2.font.name = _FONT_BODY
        r_mr2.font.size = PptxPt(10)
        r_mr2.font.color.rgb = _PPTX_LIGHT_LINEN

    cover_notes = _clean_text(
        data.get("cover_notes"),
        default=f"{deck_title} — Prepared by {persona_info.name} ({persona_info.role}, {persona_info.company}) on {display_date}.",
    )
    cover.notes_slide.notes_text_frame.text = cover_notes

    # --- Content Slides ---
    for idx, slide_data in enumerate(raw_slides, start=2):
        slide = prs.slides.add_slide(blank_layout)
        _pptx_set_slide_bg(slide, _PPTX_LINEN)
        _pptx_add_rect(slide, 0.0, 0.0, 13.333, 0.14, fill_color=_PPTX_SPRUCE)

        s_title = _clean_text(
            slide_data.get("title") or slide_data.get("heading"),
            default=f"Key Insights ({idx - 1})",
        )
        s_kicker = _clean_text(slide_data.get("kicker"), default=f"SLIDE {idx:02d}  |  BRIEFING")
        s_takeaway = _clean_text(slide_data.get("subtitle") or slide_data.get("key_message"))
        s_bullets = _str_list(
            slide_data.get("bullets") or slide_data.get("points") or slide_data.get("items")
        )
        s_notes = _clean_text(slide_data.get("speaker_notes") or slide_data.get("notes"))
        s_badges = _format_citation_badges(
            slide_data.get("citation_ids") or slide_data.get("evidence_ids"),
            code_map,
        )

        k_box = _pptx_add_textbox(slide, 0.75, 0.28, 9.50, 0.28)
        p_k = k_box.text_frame.paragraphs[0]
        r_k = p_k.add_run()
        r_k.text = s_kicker.upper()
        r_k.font.name = _FONT_BODY
        r_k.font.size = PptxPt(9.5)
        r_k.font.bold = True
        r_k.font.color.rgb = _PPTX_SPRUCE

        t_box = _pptx_add_textbox(slide, 0.75, 0.58, 11.83, 0.66, anchor=MSO_ANCHOR.MIDDLE)
        p_t = t_box.text_frame.paragraphs[0]
        r_t = p_t.add_run()
        r_t.text = s_title
        r_t.font.name = _FONT_DISPLAY
        r_t.font.size = PptxPt(20 if len(s_title) > 64 else 24)
        r_t.font.bold = True
        r_t.font.color.rgb = _PPTX_INK

        _pptx_add_rect(slide, 0.75, 1.32, 1.15, 0.05, fill_color=_PPTX_BRASS)

        # Card surface
        _pptx_add_rect(
            slide,
            0.75,
            1.55,
            11.83,
            5.00,
            fill_color=_PPTX_IVORY,
            line_color=_PPTX_BORDER,
            line_width_pt=1.0,
        )

        bullet_top = 1.75
        bullet_height = 4.23
        if s_takeaway:
            tk_box = _pptx_add_textbox(slide, 1.05, 1.72, 11.23, 0.48)
            p_tk = tk_box.text_frame.paragraphs[0]
            r_tk = p_tk.add_run()
            r_tk.text = s_takeaway
            r_tk.font.name = _FONT_BODY
            r_tk.font.size = PptxPt(13.5)
            r_tk.font.italic = True
            r_tk.font.bold = True
            r_tk.font.color.rgb = _PPTX_SPRUCE
            bullet_top = 2.30
            bullet_height = 3.68

        if s_bullets:
            bullet_font_pt = 15.0 if len(s_bullets) <= 5 else 13.5 if len(s_bullets) <= 7 else 12.0
            bullet_space_pt = 11 if len(s_bullets) <= 5 else 8 if len(s_bullets) <= 7 else 5
            b_box = _pptx_add_textbox(slide, 1.05, bullet_top, 11.23, bullet_height)
            tf = b_box.text_frame
            for b_idx, bullet_text in enumerate(s_bullets):
                p_b = tf.paragraphs[0] if b_idx == 0 else tf.add_paragraph()
                p_b.space_after = PptxPt(bullet_space_pt)
                p_b.line_spacing = 1.18

                r_mark = p_b.add_run()
                r_mark.text = "\u25aa  "
                r_mark.font.name = _FONT_BODY
                r_mark.font.size = PptxPt(bullet_font_pt)
                r_mark.font.bold = True
                r_mark.font.color.rgb = _PPTX_BRASS

                r_body = p_b.add_run()
                r_body.text = bullet_text
                r_body.font.name = _FONT_BODY
                r_body.font.size = PptxPt(bullet_font_pt)
                r_body.font.color.rgb = _PPTX_INK

        if s_badges:
            c_box = _pptx_add_textbox(slide, 1.05, 6.08, 11.23, 0.34, anchor=MSO_ANCHOR.MIDDLE)
            p_c = c_box.text_frame.paragraphs[0]
            r_clabel = p_c.add_run()
            r_clabel.text = "Verified Sources: "
            r_clabel.font.name = _FONT_BODY
            r_clabel.font.size = PptxPt(10)
            r_clabel.font.bold = True
            r_clabel.font.color.rgb = _PPTX_SPRUCE

            r_cval = p_c.add_run()
            r_cval.text = s_badges
            r_cval.font.name = _FONT_BODY
            r_cval.font.size = PptxPt(10)
            r_cval.font.color.rgb = _PPTX_SLATE

        _pptx_add_footer(slide, persona_info, idx, total_slides)

        notes_lines: list[str] = []
        if s_notes:
            notes_lines.append(s_notes)
        elif s_bullets:
            notes_lines.append(f"Talking points for {s_title}: " + "; ".join(s_bullets[:3]))
        if s_badges and s_badges not in (s_notes or ""):
            notes_lines.append(f"Citations: {s_badges}")
        slide.notes_slide.notes_text_frame.text = "\n\n".join(notes_lines)

    # --- Final Slide(s): Verified Market Evidence & References ---
    for chunk_idx, chunk in enumerate(ref_chunks):
        slide_num = 1 + len(raw_slides) + chunk_idx + 1
        ref_slide = prs.slides.add_slide(blank_layout)
        _pptx_set_slide_bg(ref_slide, _PPTX_LINEN)
        _pptx_add_rect(ref_slide, 0.0, 0.0, 13.333, 0.14, fill_color=_PPTX_SPRUCE)

        ref_heading = (
            "Verified Market Evidence & References"
            if chunk_idx == 0
            else "Verified Market Evidence & References (Continued)"
        )

        rk_box = _pptx_add_textbox(ref_slide, 0.75, 0.28, 9.50, 0.28)
        p_rk = rk_box.text_frame.paragraphs[0]
        r_rk = p_rk.add_run()
        r_rk.text = "AUDIT TRAIL  |  PROVENANCE"
        r_rk.font.name = _FONT_BODY
        r_rk.font.size = PptxPt(9.5)
        r_rk.font.bold = True
        r_rk.font.color.rgb = _PPTX_SPRUCE

        rt_box = _pptx_add_textbox(ref_slide, 0.75, 0.58, 11.83, 0.66, anchor=MSO_ANCHOR.MIDDLE)
        p_rt = rt_box.text_frame.paragraphs[0]
        r_rt = p_rt.add_run()
        r_rt.text = ref_heading
        r_rt.font.name = _FONT_DISPLAY
        r_rt.font.size = PptxPt(24)
        r_rt.font.bold = True
        r_rt.font.color.rgb = _PPTX_INK

        _pptx_add_rect(ref_slide, 0.75, 1.32, 1.15, 0.05, fill_color=_PPTX_BRASS)

        _pptx_add_rect(
            ref_slide,
            0.75,
            1.55,
            11.83,
            5.00,
            fill_color=_PPTX_IVORY,
            line_color=_PPTX_BORDER,
            line_width_pt=1.0,
        )

        src_bar = _pptx_add_textbox(ref_slide, 1.05, 1.70, 11.23, 0.36)
        p_sb = src_bar.text_frame.paragraphs[0]
        r_sb1 = p_sb.add_run()
        r_sb1.text = "Primary Intelligence Brief: "
        r_sb1.font.name = _FONT_BODY
        r_sb1.font.size = PptxPt(10.5)
        r_sb1.font.bold = True
        r_sb1.font.color.rgb = _PPTX_SPRUCE
        r_sb2 = p_sb.add_run()
        r_sb2.text = f"{source_info.title} ({display_date})"
        r_sb2.font.name = _FONT_BODY
        r_sb2.font.size = PptxPt(10.5)
        r_sb2.font.color.rgb = _PPTX_SLATE

        ref_box = _pptx_add_textbox(ref_slide, 1.05, 2.14, 11.23, 4.24)
        rtf = ref_box.text_frame
        if chunk:
            for e_idx, item in enumerate(chunk):
                p_e = rtf.paragraphs[0] if e_idx == 0 else rtf.add_paragraph()
                p_e.space_after = PptxPt(9)
                p_e.line_spacing = 1.12

                r_code = p_e.add_run()
                r_code.text = f"[{item.code}]  "
                r_code.font.name = _FONT_BODY
                r_code.font.size = PptxPt(11.5)
                r_code.font.bold = True
                r_code.font.color.rgb = _PPTX_SPRUCE

                r_dom = p_e.add_run()
                r_dom.text = f"{item.domain}"
                r_dom.font.name = _FONT_BODY
                r_dom.font.size = PptxPt(11.5)
                r_dom.font.bold = True
                r_dom.font.color.rgb = _PPTX_BRASS

                date_suffix = f" ({item.reported_date})" if item.reported_date else ""
                r_title_part = p_e.add_run()
                r_title_part.text = f" — {item.title}{date_suffix}"
                r_title_part.font.name = _FONT_BODY
                r_title_part.font.size = PptxPt(11.5)
                r_title_part.font.color.rgb = _PPTX_INK

                if item.url:
                    p_url = rtf.add_paragraph()
                    p_url.space_after = PptxPt(6)
                    r_url = p_url.add_run()
                    r_url.text = f"      {item.url}"
                    r_url.font.name = _FONT_BODY
                    r_url.font.size = PptxPt(9.5)
                    r_url.font.color.rgb = _PPTX_SLATE
        else:
            p_empty = rtf.paragraphs[0]
            r_empty = p_empty.add_run()
            r_empty.text = f"Grounded in verified market intelligence: {source_info.title}."
            r_empty.font.name = _FONT_BODY
            r_empty.font.size = PptxPt(12)
            r_empty.font.color.rgb = _PPTX_SLATE

        _pptx_add_footer(ref_slide, persona_info, slide_num, total_slides)
        ref_slide.notes_slide.notes_text_frame.text = f"Source references backing {deck_title}. All market figures trace directly to the listed citations."

    buf = io.BytesIO()
    prs.save(buf)
    filename = sanitize_filename(
        _clean_text(data.get("filename_stem") or deck_title),
        "pptx",
    )
    return _make_artifact(filename, CONTENT_TYPE_PPTX, buf.getvalue())


# ---------------------------------------------------------------------------
# 2. Proposal / Memo Document (.docx)
# ---------------------------------------------------------------------------


def _docx_set_cell_shading(cell: Any, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tc_pr.append(shd)


def _docx_set_cell_margins(
    cell: Any,
    *,
    top: int = 90,
    bottom: int = 90,
    left: int = 130,
    right: int = 130,
) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, value in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _docx_set_table_borders(table: Any, border_hex: str = _HEX_BORDER) -> None:
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), border_hex)
        borders.append(el)
    tbl_pr.append(borders)


def _docx_set_paragraph_border(
    paragraph: Any,
    *,
    edge: str,
    color_hex: str,
    size_eighths: int = 12,
    space: int = 6,
) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = p_pr.find(qn("w:pBdr"))
    if p_bdr is None:
        p_bdr = OxmlElement("w:pBdr")
        p_pr.append(p_bdr)
    edge_el = OxmlElement(f"w:{edge}")
    edge_el.set(qn("w:val"), "single")
    edge_el.set(qn("w:sz"), str(size_eighths))
    edge_el.set(qn("w:space"), str(space))
    edge_el.set(qn("w:color"), color_hex)
    p_bdr.append(edge_el)


def _docx_set_paragraph_shading(paragraph: Any, fill_hex: str) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    p_pr.append(shd)


def _docx_set_repeat_header_row(row: Any) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tr_pr.append(tbl_header)


def _docx_style_heading(paragraph: Any, *, size_pt: float, color: DocxRGBColor = _DOCX_SPRUCE) -> None:
    for run in paragraph.runs:
        run.font.name = _FONT_DISPLAY
        run.font.size = DocxPt(size_pt)
        run.font.bold = True
        run.font.color.rgb = color


def build_proposal_docx(
    *,
    title: str,
    payload: dict[str, Any],
    persona: dict[str, Any],
    source: dict[str, Any],
    evidence_refs: list[dict[str, Any]],
) -> GeneratedArtifact:
    """Build a styled Crestline Specialty Insurance Word document (.docx) offline."""
    data = _as_dict(payload)
    persona_info = _resolve_persona(persona)
    source_info = _resolve_source(source)
    evidence_items, code_map = _normalize_evidence(evidence_refs)

    doc_title = _clean_text(
        data.get("document_title") or data.get("title") or title, default="Advisory Brief"
    )
    subtitle = _clean_text(data.get("subtitle"))
    doc_kind = _clean_text(
        data.get("document_kind") or data.get("kind") or data.get("doc_type"),
        default="Executive Proposal",
    )
    raw_audience = data.get("audience") or data.get("recipient") or data.get("prepared_for")
    audience = (
        ", ".join(_str_list(raw_audience))
        if isinstance(raw_audience, (list, tuple))
        else _clean_text(raw_audience, default="Executive Stakeholders")
    )
    executive_summary = _clean_text(data.get("executive_summary") or data.get("summary"))
    sections = _as_dict_list(data.get("sections"))
    next_steps = _str_list(
        data.get("recommended_next_steps") or data.get("next_steps") or data.get("action_items")
    )

    date_dt = _parse_iso_datetime(data.get("date")) or source_info.published_dt
    display_date = _format_display_date(date_dt, _clean_text(data.get("date")) or source_info.published_at)

    doc = Document()
    doc.core_properties.title = doc_title
    doc.core_properties.author = f"{persona_info.name}, {persona_info.company}"
    doc.core_properties.subject = f"{doc_kind} — {source_info.title}"

    # Base Normal typography
    normal_style = doc.styles["Normal"]
    normal_style.font.name = _FONT_BODY
    normal_style.font.size = DocxPt(10.5)
    normal_style.font.color.rgb = _DOCX_INK
    normal_style.paragraph_format.space_after = DocxPt(6)
    normal_style.paragraph_format.line_spacing = 1.15

    # Page margins & Header / Footer
    for section in doc.sections:
        section.page_width = DocxInches(8.5)
        section.page_height = DocxInches(11.0)
        section.top_margin = DocxInches(0.85)
        section.bottom_margin = DocxInches(0.85)
        section.left_margin = DocxInches(0.85)
        section.right_margin = DocxInches(0.85)

        header_p = section.header.paragraphs[0]
        header_p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        r_hdr_co = header_p.add_run(persona_info.company.upper())
        r_hdr_co.font.name = _FONT_BODY
        r_hdr_co.font.size = DocxPt(8.5)
        r_hdr_co.font.bold = True
        r_hdr_co.font.color.rgb = _DOCX_SPRUCE

        r_hdr_sep = header_p.add_run(f"   |   {doc_kind.upper()}")
        r_hdr_sep.font.name = _FONT_BODY
        r_hdr_sep.font.size = DocxPt(8.5)
        r_hdr_sep.font.bold = True
        r_hdr_sep.font.color.rgb = _DOCX_BRASS
        _docx_set_paragraph_border(header_p, edge="bottom", color_hex=_HEX_BRASS, size_eighths=8, space=4)

        footer_p = section.footer.paragraphs[0]
        footer_p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        r_ftr = footer_p.add_run(
            f"{persona_info.company}  —  Prepared by {persona_info.name}, {persona_info.role}  |  {display_date}"
        )
        r_ftr.font.name = _FONT_BODY
        r_ftr.font.size = DocxPt(8.5)
        r_ftr.font.color.rgb = _DOCX_SLATE
        _docx_set_paragraph_border(footer_p, edge="top", color_hex=_HEX_BORDER, size_eighths=4, space=4)

    # Kicker & Title
    kicker_p = doc.add_paragraph()
    kicker_p.paragraph_format.space_after = DocxPt(2)
    r_k = kicker_p.add_run(f"{persona_info.company.upper()}  •  {doc_kind.upper()}")
    r_k.font.name = _FONT_BODY
    r_k.font.size = DocxPt(9)
    r_k.font.bold = True
    r_k.font.color.rgb = _DOCX_BRASS

    title_h = doc.add_heading(doc_title, level=0)
    title_h.paragraph_format.space_before = DocxPt(2)
    title_h.paragraph_format.space_after = DocxPt(6)
    _docx_style_heading(title_h, size_pt=21, color=_DOCX_SPRUCE)
    _docx_set_paragraph_border(title_h, edge="bottom", color_hex=_HEX_BRASS, size_eighths=12, space=6)

    if subtitle:
        sub_p = doc.add_paragraph()
        sub_p.paragraph_format.space_after = DocxPt(10)
        r_sub = sub_p.add_run(subtitle)
        r_sub.font.name = _FONT_BODY
        r_sub.font.size = DocxPt(11.5)
        r_sub.font.italic = True
        r_sub.font.color.rgb = _DOCX_SLATE

    # Metadata Table
    source_display = f"{source_info.title}"
    if source_info.published_at and source_info.published_at.lower() != "unknown":
        source_display = f"{source_info.title} ({display_date})"
    meta_rows = [
        ("Prepared By", f"{persona_info.name}, {persona_info.role} — {persona_info.company}"),
        ("Audience / Recipient", audience),
        ("Document Kind", doc_kind),
        ("Date", display_date),
        ("Source Intelligence", source_display),
    ]
    meta_table = doc.add_table(rows=len(meta_rows), cols=2)
    meta_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_table.autofit = False
    _docx_set_table_borders(meta_table, _HEX_BORDER)
    meta_col_widths = (DocxInches(1.85), DocxInches(4.95))
    for r_idx, (label, val) in enumerate(meta_rows):
        row = meta_table.rows[r_idx]
        c0, c1 = row.cells[0], row.cells[1]
        c0.width, c1.width = meta_col_widths
        c0.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        c1.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _docx_set_cell_shading(c0, _HEX_LINEN)
        _docx_set_cell_shading(c1, _HEX_IVORY)
        _docx_set_cell_margins(c0, top=70, bottom=70, left=120, right=120)
        _docx_set_cell_margins(c1, top=70, bottom=70, left=120, right=120)

        p0 = c0.paragraphs[0]
        p0.paragraph_format.space_after = DocxPt(0)
        r0 = p0.add_run(label)
        r0.font.name = _FONT_BODY
        r0.font.size = DocxPt(9.5)
        r0.font.bold = True
        r0.font.color.rgb = _DOCX_SPRUCE

        p1 = c1.paragraphs[0]
        p1.paragraph_format.space_after = DocxPt(0)
        r1 = p1.add_run(val)
        r1.font.name = _FONT_BODY
        r1.font.size = DocxPt(9.5)
        r1.font.color.rgb = _DOCX_INK

    # Executive Summary Callout Block
    if executive_summary:
        es_heading = doc.add_heading("Executive Summary", level=1)
        es_heading.paragraph_format.space_before = DocxPt(14)
        es_heading.paragraph_format.space_after = DocxPt(6)
        _docx_style_heading(es_heading, size_pt=13.5, color=_DOCX_SPRUCE)

        es_paragraphs = [part.strip() for part in re.split(r"\n\s*\n", executive_summary) if part.strip()]
        for part in es_paragraphs:
            es_p = doc.add_paragraph()
            es_p.paragraph_format.left_indent = DocxInches(0.14)
            es_p.paragraph_format.right_indent = DocxInches(0.10)
            es_p.paragraph_format.space_before = DocxPt(4)
            es_p.paragraph_format.space_after = DocxPt(6)
            _docx_set_paragraph_shading(es_p, _HEX_SPRUCE_TINT)
            _docx_set_paragraph_border(es_p, edge="left", color_hex=_HEX_SPRUCE, size_eighths=24, space=10)
            r_es = es_p.add_run(part)
            r_es.font.name = _FONT_BODY
            r_es.font.size = DocxPt(10.5)
            r_es.font.color.rgb = _DOCX_INK

    # Structured Sections
    for sec in sections:
        sec_heading = _clean_text(sec.get("heading") or sec.get("title"), default="Analysis")
        sec_body = _clean_text(sec.get("body") or sec.get("content") or sec.get("narrative"))
        sec_bullets = _str_list(sec.get("bullets") or sec.get("points") or sec.get("items"))
        sec_badges = _format_citation_badges(
            sec.get("citation_ids") or sec.get("evidence_ids"),
            code_map,
        )

        h = doc.add_heading(sec_heading, level=1)
        h.paragraph_format.space_before = DocxPt(13)
        h.paragraph_format.space_after = DocxPt(5)
        _docx_style_heading(h, size_pt=13.5, color=_DOCX_SPRUCE)
        _docx_set_paragraph_border(h, edge="bottom", color_hex=_HEX_BORDER, size_eighths=4, space=3)

        if sec_body:
            for chunk in re.split(r"\n\s*\n", sec_body):
                chunk_clean = chunk.strip()
                if chunk_clean:
                    bp = doc.add_paragraph(chunk_clean)
                    bp.paragraph_format.space_after = DocxPt(5)

        for bullet in sec_bullets:
            lp = doc.add_paragraph(style="List Bullet")
            lp.paragraph_format.space_after = DocxPt(3)
            r_b = lp.add_run(bullet)
            r_b.font.name = _FONT_BODY
            r_b.font.size = DocxPt(10.5)
            r_b.font.color.rgb = _DOCX_INK

        if sec_badges:
            cp = doc.add_paragraph()
            cp.paragraph_format.space_before = DocxPt(2)
            cp.paragraph_format.space_after = DocxPt(6)
            r_cp = cp.add_run(f"Supporting Evidence: {sec_badges}")
            r_cp.font.name = _FONT_BODY
            r_cp.font.size = DocxPt(9)
            r_cp.font.italic = True
            r_cp.font.color.rgb = _DOCX_SLATE

    # Recommended Next Steps
    if next_steps:
        ns_h = doc.add_heading("Recommended Next Steps", level=1)
        ns_h.paragraph_format.space_before = DocxPt(14)
        ns_h.paragraph_format.space_after = DocxPt(6)
        _docx_style_heading(ns_h, size_pt=13.5, color=_DOCX_SPRUCE)
        _docx_set_paragraph_border(ns_h, edge="bottom", color_hex=_HEX_BORDER, size_eighths=4, space=3)

        for step in next_steps:
            sp = doc.add_paragraph(style="List Number")
            sp.paragraph_format.space_after = DocxPt(4)
            r_step = sp.add_run(step)
            r_step.font.name = _FONT_BODY
            r_step.font.size = DocxPt(10.5)
            r_step.font.color.rgb = _DOCX_INK

    # Verified Evidence Table
    ev_h = doc.add_heading("Verified Market Evidence", level=1)
    ev_h.paragraph_format.space_before = DocxPt(14)
    ev_h.paragraph_format.space_after = DocxPt(6)
    _docx_style_heading(ev_h, size_pt=13.5, color=_DOCX_SPRUCE)
    _docx_set_paragraph_border(ev_h, edge="bottom", color_hex=_HEX_BORDER, size_eighths=4, space=3)

    ev_col_widths = (DocxInches(0.65), DocxInches(3.25), DocxInches(1.25), DocxInches(1.65))
    ev_headers = ("ID", "Claim / Excerpt", "Source Domain", "URL")
    ev_rows_data: list[tuple[str, str, str, str]] = []
    if evidence_items:
        for item in evidence_items:
            excerpt = item.claim
            if item.title and item.title.lower() not in excerpt.lower():
                excerpt = f"{item.title}: {excerpt}"
            if item.reported_date:
                excerpt = f"{excerpt} ({item.reported_date})"
            ev_rows_data.append((f"[{item.code}]", excerpt, item.domain, item.url or "—"))
    else:
        ev_rows_data.append(
            ("—", f"Grounded in {source_info.title}", "Verified brief", source_info.url or "—")
        )

    ev_table = doc.add_table(rows=1 + len(ev_rows_data), cols=4)
    ev_table.alignment = WD_TABLE_ALIGNMENT.CENTER
    ev_table.autofit = False
    _docx_set_table_borders(ev_table, _HEX_BORDER)

    hdr_row = ev_table.rows[0]
    _docx_set_repeat_header_row(hdr_row)
    for c_idx, label in enumerate(ev_headers):
        cell = hdr_row.cells[c_idx]
        cell.width = ev_col_widths[c_idx]
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        _docx_set_cell_shading(cell, _HEX_SPRUCE)
        _docx_set_cell_margins(cell, top=80, bottom=80, left=100, right=100)
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = DocxPt(0)
        r = p.add_run(label)
        r.font.name = _FONT_BODY
        r.font.size = DocxPt(9)
        r.font.bold = True
        r.font.color.rgb = _DOCX_WHITE

    for r_idx, row_vals in enumerate(ev_rows_data, start=1):
        row = ev_table.rows[r_idx]
        bg_hex = _HEX_WHITE if r_idx % 2 == 1 else _HEX_IVORY
        for c_idx, val in enumerate(row_vals):
            cell = row.cells[c_idx]
            cell.width = ev_col_widths[c_idx]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
            _docx_set_cell_shading(cell, bg_hex)
            _docx_set_cell_margins(cell, top=70, bottom=70, left=100, right=100)
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = DocxPt(0)
            r = p.add_run(val)
            r.font.name = _FONT_BODY
            r.font.size = DocxPt(8.5 if c_idx == 3 else 9)
            if c_idx == 0:
                r.font.bold = True
                r.font.color.rgb = _DOCX_SPRUCE
            elif c_idx == 3:
                r.font.color.rgb = _DOCX_SLATE
            else:
                r.font.color.rgb = _DOCX_INK

    buf = io.BytesIO()
    doc.save(buf)
    filename = sanitize_filename(
        _clean_text(data.get("filename_stem") or doc_title),
        "docx",
    )
    return _make_artifact(filename, CONTENT_TYPE_DOCX, buf.getvalue())


# ---------------------------------------------------------------------------
# 3. Calendar Invitation (.ics — Strict RFC 5545)
# ---------------------------------------------------------------------------


def _ics_escape_text(value: str) -> str:
    """Escape TEXT property values per RFC 5545 Section 3.3.11."""
    escaped = value.replace("\\", "\\\\")
    escaped = escaped.replace("\r\n", "\n").replace("\r", "\n")
    escaped = escaped.replace(";", r"\;")
    escaped = escaped.replace(",", r"\,")
    escaped = escaped.replace("\n", r"\n")
    return escaped


def _ics_escape_param(value: str) -> str:
    """Return a double-quoted RFC 5545 parameter value safe for CN=."""
    cleaned = _HEADER_CR_LF_RE.sub(" ", value).replace('"', "'").strip()
    return f'"{cleaned}"'


def _ics_format_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _ics_fold_line(line: str, max_octets: int = 75) -> str:
    """Fold a single RFC 5545 content line to <= 75 UTF-8 octets using CRLF + space.

    Avoids splitting multi-byte UTF-8 characters or two-character backslash escape
    sequences (``\\,``, ``\\;``, ``\\n``, ``\\\\``) across a fold boundary.
    """
    if len(line.encode("utf-8")) <= max_octets:
        return line

    segments: list[str] = []
    current_chars: list[str] = []
    current_bytes = 0
    limit = max_octets

    idx = 0
    length = len(line)
    while idx < length:
        if line[idx] == "\\" and idx + 1 < length and line[idx + 1] in ("\\", ",", ";", "n"):
            token = line[idx : idx + 2]
            idx += 2
        else:
            token = line[idx]
            idx += 1

        token_bytes = len(token.encode("utf-8"))
        if current_chars and current_bytes + token_bytes > limit:
            segments.append("".join(current_chars))
            current_chars = [" ", token]
            current_bytes = 1 + token_bytes
            limit = max_octets
        else:
            current_chars.append(token)
            current_bytes += token_bytes

    if current_chars:
        segments.append("".join(current_chars))
    return "\r\n".join(segments)


def build_calendar_invite_ics(
    *,
    title: str,
    payload: dict[str, Any],
    persona: dict[str, Any],
    source: dict[str, Any],
    evidence_refs: list[dict[str, Any]],
) -> GeneratedArtifact:
    """Build a strict RFC 5545 calendar invitation (.ics) with CRLF & 75-octet folding."""
    data = _as_dict(payload)
    persona_info = _resolve_persona(persona)
    source_info = _resolve_source(source)
    evidence_items, _ = _normalize_evidence(evidence_refs)

    summary = _clean_text(
        data.get("summary") or data.get("subject") or data.get("title") or title, default="Strategy Briefing"
    )
    location = _clean_text(data.get("location"), default="Microsoft Teams Meeting")

    duration_raw = data.get("duration_minutes", 45)
    try:
        duration_minutes = max(15, int(duration_raw))
    except (TypeError, ValueError):
        duration_minutes = 45

    start_dt = (
        _parse_iso_datetime(data.get("start_iso"))
        or _parse_iso_datetime(data.get("start_at"))
        or _parse_iso_datetime(data.get("start_time"))
        or _parse_iso_datetime(data.get("start"))
        or _next_weekday_utc(source_info.published_dt)
    )
    end_dt = (
        _parse_iso_datetime(data.get("end_iso"))
        or _parse_iso_datetime(data.get("end_at"))
        or _parse_iso_datetime(data.get("end_time"))
        or _parse_iso_datetime(data.get("end"))
    )
    if end_dt is None or end_dt <= start_dt:
        end_dt = start_dt + timedelta(minutes=duration_minutes)

    dtstamp_dt = (
        _parse_iso_datetime(data.get("dtstamp"))
        or _parse_iso_datetime(data.get("created_at"))
        or source_info.published_dt
        or start_dt
    )

    organizer_contacts = _parse_contact_entries(data.get("organizer"))
    if organizer_contacts:
        org_name, org_email = organizer_contacts[0]
        org_name = org_name or persona_info.name
    else:
        org_name, org_email = persona_info.name, persona_info.email

    attendees = _parse_contact_entries(data.get("attendees") or data.get("participants"))

    intro = _clean_text(
        data.get("description") or data.get("objective") or data.get("notes") or data.get("context")
    )
    agenda_items = _str_list(data.get("agenda") or data.get("agenda_items") or data.get("bullets"))

    desc_blocks: list[str] = []
    if intro:
        desc_blocks.append(intro)
    if agenda_items:
        agenda_lines = ["Agenda:"] + [f"{i}. {item}" for i, item in enumerate(agenda_items, start=1)]
        desc_blocks.append("\n".join(agenda_lines))
    if source_info.title:
        desc_blocks.append(f"Source Intelligence: {source_info.title}")
    if evidence_items:
        ref_lines = ["Verified Market Evidence:"]
        for item in evidence_items:
            date_part = f" ({item.reported_date})" if item.reported_date else ""
            url_part = f" — {item.url}" if item.url else ""
            ref_lines.append(f"[{item.code}] {item.title} ({item.domain}){date_part}{url_part}")
        desc_blocks.append("\n".join(ref_lines))
    description_text = "\n\n".join(desc_blocks) or f"Prepared by {persona_info.name}, {persona_info.company}."

    uid_seed = _clean_text(data.get("uid"))
    if uid_seed:
        uid = uid_seed if "@" in uid_seed else f"{uid_seed}@{_DEFAULT_DOMAIN}"
    else:
        digest = hashlib.sha256(f"{summary}|{_ics_format_utc(start_dt)}|{org_email}".encode()).hexdigest()[
            :24
        ]
        uid = f"crestline-{digest}@{_DEFAULT_DOMAIN}"

    raw_lines: list[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Crestline Specialty Insurance//Outside-in Insights//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:REQUEST",
        "BEGIN:VEVENT",
        f"UID:{_sanitize_header_value(uid)}",
        f"DTSTAMP:{_ics_format_utc(dtstamp_dt)}",
        f"DTSTART:{_ics_format_utc(start_dt)}",
        f"DTEND:{_ics_format_utc(end_dt)}",
        f"SUMMARY:{_ics_escape_text(summary)}",
        f"LOCATION:{_ics_escape_text(location)}",
        f"ORGANIZER;CN={_ics_escape_param(org_name)}:mailto:{org_email}",
    ]

    for att_name, att_email in attendees:
        cn_val = att_name or att_email.split("@", 1)[0]
        raw_lines.append(f"ATTENDEE;CN={_ics_escape_param(cn_val)};RSVP=TRUE:mailto:{att_email}")

    raw_lines.extend(
        [
            "STATUS:TENTATIVE",
            "SEQUENCE:0",
            f"DESCRIPTION:{_ics_escape_text(description_text)}",
            "END:VEVENT",
            "END:VCALENDAR",
        ]
    )

    folded = "\r\n".join(_ics_fold_line(line) for line in raw_lines) + "\r\n"
    filename = sanitize_filename(
        _clean_text(data.get("filename_stem") or summary),
        "ics",
    )
    return _make_artifact(filename, CONTENT_TYPE_ICS, folded.encode("utf-8"))


# ---------------------------------------------------------------------------
# 4. Email Draft (.eml — RFC 5322 with X-Unsent: 1 & Attachments)
# ---------------------------------------------------------------------------


def _format_address_header(contacts: Sequence[tuple[str, str]]) -> str:
    formatted: list[str] = []
    for name, addr in contacts:
        if name:
            formatted.append(email.utils.formataddr((name, addr)))
        else:
            formatted.append(addr)
    return ", ".join(formatted)


def _extract_email_paragraphs(data: dict[str, Any]) -> list[str]:
    raw_body = data.get("body") or data.get("body_text") or data.get("message") or data.get("paragraphs")
    if isinstance(raw_body, list):
        return [p for p in (_clean_text(x) for x in raw_body) if p]
    text = _clean_text(raw_body)
    if not text:
        return []
    return [chunk.strip() for chunk in re.split(r"\n\s*\n", text) if chunk.strip()]


def build_email_draft_eml(
    *,
    title: str,
    payload: dict[str, Any],
    persona: dict[str, Any],
    source: dict[str, Any],
    evidence_refs: list[dict[str, Any]],
    attachments: list[GeneratedArtifact] | None = None,
) -> GeneratedArtifact:
    """Build an Outlook-ready RFC 5322 email draft (.eml) with plain/HTML bodies and attachments."""
    data = _as_dict(payload)
    persona_info = _resolve_persona(persona)
    source_info = _resolve_source(source)
    evidence_items, _ = _normalize_evidence(evidence_refs)

    subject = _sanitize_header_value(
        _clean_text(data.get("subject") or data.get("title") or title, default="Market Update")
    )
    from_contacts = _parse_contact_entries(data.get("from") or data.get("sender"))
    if not from_contacts:
        from_contacts = [(persona_info.name, persona_info.email)]
    to_contacts = _parse_contact_entries(
        data.get("to") or data.get("recipients") or data.get("to_recipients")
    )
    cc_contacts = _parse_contact_entries(data.get("cc") or data.get("cc_recipients"))

    greeting = _clean_text(data.get("greeting") or data.get("salutation"))
    paragraphs = _extract_email_paragraphs(data)
    bullets = _str_list(data.get("key_points") or data.get("bullets") or data.get("highlights"))
    closing = _clean_text(data.get("call_to_action") or data.get("closing") or data.get("next_step"))

    date_dt = (
        _parse_iso_datetime(data.get("date"))
        or _parse_iso_datetime(data.get("created_at"))
        or source_info.published_dt
        or datetime.now(UTC)
    )
    msg_digest = hashlib.sha256(
        f"{subject}|{_format_address_header(to_contacts)}|{persona_info.email}".encode()
    ).hexdigest()[:24]

    # --- Plain-text body ---
    plain_sections: list[str] = []
    if greeting:
        plain_sections.append(greeting)
    plain_sections.extend(paragraphs)
    if bullets:
        plain_sections.append("\n".join(f"- {b}" for b in bullets))
    if closing:
        plain_sections.append(closing)

    signature_plain = (
        f"Best regards,\n"
        f"{persona_info.name}\n"
        f"{persona_info.role} | {persona_info.company}\n"
        f"{persona_info.email}"
    )
    plain_sections.append(signature_plain)

    if evidence_items:
        footnote_lines = ["---", "Verified Market Sources:"]
        for item in evidence_items:
            date_part = f" ({item.reported_date})" if item.reported_date else ""
            url_part = f" - {item.url}" if item.url else ""
            footnote_lines.append(f"[{item.code}] {item.title} ({item.domain}){date_part}{url_part}")
        plain_sections.append("\n".join(footnote_lines))

    plain_body = "\n\n".join(plain_sections)

    # --- HTML body ---
    html_parts: list[str] = []
    if greeting:
        html_parts.append(f"<p style='margin:0 0 14px 0;'>{html.escape(greeting, quote=True)}</p>")
    for para in paragraphs:
        escaped_para = html.escape(para, quote=True).replace("\n", "<br>")
        html_parts.append(f"<p style='margin:0 0 14px 0;'>{escaped_para}</p>")
    if bullets:
        li_html = "".join(f"<li style='margin:0 0 6px 0;'>{html.escape(b, quote=True)}</li>" for b in bullets)
        html_parts.append(f"<ul style='margin:0 0 16px 20px; padding:0;'>{li_html}</ul>")
    if closing:
        html_parts.append(
            f"<p style='margin:0 0 16px 0; font-weight:600; color:#{_HEX_SPRUCE};'>"
            f"{html.escape(closing, quote=True)}</p>"
        )

    footnotes_html = ""
    if evidence_items:
        fn_items: list[str] = []
        for item in evidence_items:
            esc_title = html.escape(item.title, quote=True)
            esc_domain = html.escape(item.domain, quote=True)
            date_tag = f" ({html.escape(item.reported_date, quote=True)})" if item.reported_date else ""
            if item.url:
                esc_url = html.escape(item.url, quote=True)
                link_markup = (
                    f"<a href='{esc_url}' style='color:#{_HEX_SPRUCE}; text-decoration:underline;' "
                    f"target='_blank' rel='noopener noreferrer'>{esc_title}</a>"
                )
            else:
                link_markup = esc_title
            fn_items.append(
                f"<li style='margin:0 0 6px 0;'>"
                f"<strong style='color:#{_HEX_SPRUCE};'>[{html.escape(item.code, quote=True)}]</strong> "
                f"{link_markup} &mdash; <span style='color:#{_HEX_SLATE};'>{esc_domain}{date_tag}</span></li>"
            )
        footnotes_html = (
            f"<div style='margin-top:22px; padding-top:14px; border-top:1px solid #{_HEX_BORDER}; "
            f"font-size:12px; color:#{_HEX_SLATE};'>"
            f"<div style='font-weight:700; color:#{_HEX_SPRUCE}; text-transform:uppercase; "
            f"letter-spacing:0.05em; margin-bottom:8px;'>Verified Market Sources</div>"
            f"<ul style='margin:0; padding-left:18px;'>{''.join(fn_items)}</ul></div>"
        )

    html_body = (
        "<!DOCTYPE html>"
        "<html lang='en'><head><meta charset='utf-8'></head>"
        f"<body style='margin:0; padding:24px; background-color:#{_HEX_LINEN}; "
        f'font-family:"Segoe UI", Calibri, Arial, sans-serif; color:#{_HEX_INK}; line-height:1.55;\'>'
        f"<div style='max-width:680px; margin:0 auto; background-color:#{_HEX_IVORY}; "
        f"border:1px solid #{_HEX_BORDER}; border-top:4px solid #{_HEX_SPRUCE}; padding:28px 32px;'>"
        f"<div style='font-size:11px; font-weight:700; letter-spacing:0.08em; "
        f"text-transform:uppercase; color:#{_HEX_BRASS}; margin-bottom:14px;'>"
        f"{html.escape(persona_info.company, quote=True)}</div>"
        f"{''.join(html_parts)}"
        f"<div style='margin-top:24px; padding-top:14px; border-top:2px solid #{_HEX_BRASS};'>"
        f"<div style='font-weight:700; color:#{_HEX_INK};'>{html.escape(persona_info.name, quote=True)}</div>"
        f"<div style='font-size:13px; color:#{_HEX_SLATE};'>"
        f"{html.escape(persona_info.role, quote=True)} &nbsp;|&nbsp; "
        f"{html.escape(persona_info.company, quote=True)}</div>"
        f"<div style='font-size:12px; color:#{_HEX_SPRUCE};'>"
        f"{html.escape(persona_info.email, quote=True)}</div>"
        "</div>"
        f"{footnotes_html}"
        "</div></body></html>"
    )

    msg = EmailMessage(policy=email.policy.SMTP)
    msg["X-Unsent"] = "1"
    msg["From"] = _format_address_header(from_contacts)
    if to_contacts:
        msg["To"] = _format_address_header(to_contacts)
    if cc_contacts:
        msg["Cc"] = _format_address_header(cc_contacts)
    msg["Subject"] = subject
    msg["Date"] = email.utils.format_datetime(date_dt)
    msg["Message-ID"] = f"<crestline-{msg_digest}@{_DEFAULT_DOMAIN}>"

    msg.set_content(plain_body, subtype="plain", charset="utf-8")
    msg.add_alternative(html_body, subtype="html", charset="utf-8")

    for attachment in attachments or []:
        mime_base = attachment.content_type.split(";", 1)[0].strip()
        if "/" in mime_base:
            maintype, subtype = mime_base.split("/", 1)
        else:
            maintype, subtype = "application", "octet-stream"
        att_stem, _, att_ext = attachment.filename.rpartition(".")
        safe_att_name = (
            sanitize_filename(att_stem, att_ext)
            if att_stem and att_ext
            else sanitize_filename(attachment.filename, "bin")
        )
        msg.add_attachment(
            attachment.data,
            maintype=maintype,
            subtype=subtype,
            filename=safe_att_name,
        )

    filename = sanitize_filename(
        _clean_text(data.get("filename_stem") or subject),
        "eml",
    )
    return _make_artifact(filename, CONTENT_TYPE_EML, msg.as_bytes())


# ---------------------------------------------------------------------------
# 5. Microsoft Teams Message (.md)
# ---------------------------------------------------------------------------


def _escape_md_link_label(text: str) -> str:
    return text.replace("[", r"\[").replace("]", r"\]")


def build_teams_message_artifact(
    *,
    title: str,
    payload: dict[str, Any],
    persona: dict[str, Any],
    source: dict[str, Any],
    evidence_refs: list[dict[str, Any]],
) -> GeneratedArtifact:
    """Build a copy-ready Microsoft Teams Markdown message (.md) offline."""
    data = _as_dict(payload)
    persona_info = _resolve_persona(persona)
    source_info = _resolve_source(source)
    evidence_items, _ = _normalize_evidence(evidence_refs)

    raw_channel = _clean_text(
        data.get("channel")
        or data.get("channel_name")
        or data.get("channel_id")
        or data.get("target_channel"),
        default="general",
    )
    channel = f"#{raw_channel.lstrip('#')}"

    raw_mentions = _str_list(data.get("mentions") or data.get("at_mentions"))
    mentions = [f"@{m.lstrip('@')}" for m in raw_mentions]

    headline = _clean_text(
        data.get("headline") or data.get("title") or title, default="Market Intelligence Update"
    )
    summary = _clean_text(
        data.get("summary") or data.get("body_markdown") or data.get("message") or data.get("body")
    )
    bullets = _str_list(
        data.get("bullets") or data.get("key_points") or data.get("highlights") or data.get("action_items")
    )
    cta = _clean_text(data.get("call_to_action") or data.get("next_step") or data.get("ask"))

    lines: list[str] = [
        f"**Channel:** {channel}",
        f"**From:** {persona_info.name} — {persona_info.role}, {persona_info.company}",
    ]
    if mentions:
        lines.append(f"**Mentions:** {', '.join(mentions)}")
    lines.extend(["", "---", "", f"### **{headline}**"])

    if summary:
        lines.extend(["", summary])

    if bullets:
        lines.append("")
        for bullet in bullets:
            lines.append(f"- {bullet}")

    if cta:
        lines.extend(["", f"**Recommended Next Step:** {cta}"])

    if evidence_items:
        lines.extend(["", "**Verified References**"])
        for item in evidence_items:
            date_tag = f" ({item.reported_date})" if item.reported_date else ""
            label = _escape_md_link_label(item.title)
            if item.url:
                lines.append(f"- **[{item.code}]** [{label}]({item.url}) — `{item.domain}`{date_tag}")
            else:
                lines.append(f"- **[{item.code}]** {label} — `{item.domain}`{date_tag}")
    elif source_info.title:
        lines.extend(["", f"**Source Intelligence:** {source_info.title}"])

    content = "\n".join(lines).rstrip() + "\n"
    filename = sanitize_filename(
        _clean_text(data.get("filename_stem") or headline),
        "md",
    )
    return _make_artifact(filename, CONTENT_TYPE_TEAMS_MD, content.encode("utf-8"))


# ---------------------------------------------------------------------------
# 6. SharePoint Knowledge Brief (.html — Zero-Script Self-Contained HTML5)
# ---------------------------------------------------------------------------


def build_sharepoint_brief_html(
    *,
    title: str,
    payload: dict[str, Any],
    persona: dict[str, Any],
    source: dict[str, Any],
    evidence_refs: list[dict[str, Any]],
) -> GeneratedArtifact:
    """Build a self-contained, strictly escaped, zero-script SharePoint HTML5 brief."""
    data = _as_dict(payload)
    persona_info = _resolve_persona(persona)
    source_info = _resolve_source(source)
    evidence_items, code_map = _normalize_evidence(evidence_refs)

    page_title = _clean_text(data.get("page_title") or data.get("title") or title, default="Market Advisory")
    subtitle = _clean_text(data.get("subtitle"))
    site_name = _clean_text(
        data.get("site_name")
        or data.get("library_name")
        or data.get("library")
        or data.get("hub")
        or data.get("sharepoint_site")
        or persona_info.sharepoint_site_name
        or data.get("sharepoint_library_id"),
        default="Crestline Knowledge Hub",
    )
    category = _clean_text(
        data.get("category") or data.get("page_kind") or data.get("badge"), default="Market Advisory"
    )
    summary = _clean_text(data.get("summary") or data.get("executive_summary"))
    sections = _as_dict_list(data.get("sections"))
    next_steps = _str_list(data.get("recommended_next_steps") or data.get("next_steps"))
    raw_related = (
        data.get("related_documents")
        or data.get("related_workspace_documents")
        or data.get("workspace_documents")
        or data.get("related_docs")
    )

    date_dt = _parse_iso_datetime(data.get("date")) or source_info.published_dt
    display_date = _format_display_date(date_dt, _clean_text(data.get("date")) or source_info.published_at)

    def _esc(value: Any) -> str:
        return html.escape(str(value), quote=True)

    sections_html: list[str] = []
    for sec in sections:
        sec_heading = _clean_text(sec.get("heading") or sec.get("title"), default="Analysis")
        sec_body = _clean_text(sec.get("body") or sec.get("content") or sec.get("narrative"))
        sec_bullets = _str_list(sec.get("bullets") or sec.get("points") or sec.get("items"))
        sec_badges = _format_citation_badges(
            sec.get("citation_ids") or sec.get("evidence_ids"),
            code_map,
        )

        body_blocks: list[str] = []
        if sec_body:
            for chunk in re.split(r"\n\s*\n", sec_body):
                c_text = chunk.strip()
                if c_text:
                    body_blocks.append(f"<p>{_esc(c_text).replace(chr(10), '<br>')}</p>")
        if sec_bullets:
            li_markup = "".join(f"<li>{_esc(b)}</li>" for b in sec_bullets)
            body_blocks.append(f"<ul>{li_markup}</ul>")
        if sec_badges:
            body_blocks.append(f"<p class='citations'>Supporting Evidence: {_esc(sec_badges)}</p>")

        sections_html.append(
            f"<section class='card'><h2>{_esc(sec_heading)}</h2>{''.join(body_blocks)}</section>"
        )

    next_steps_html = ""
    if next_steps:
        ns_li = "".join(f"<li>{_esc(step)}</li>" for step in next_steps)
        next_steps_html = f"<section class='card'><h2>Recommended Next Steps</h2><ol>{ns_li}</ol></section>"

    related_entries: list[Any]
    if raw_related is None:
        related_entries = []
    elif isinstance(raw_related, (str, dict)):
        related_entries = [raw_related]
    elif isinstance(raw_related, Iterable) and not isinstance(raw_related, bytes):
        related_entries = list(raw_related)
    else:
        related_entries = []

    related_items_html: list[str] = []
    for doc_entry in related_entries:
        if isinstance(doc_entry, dict):
            doc_name = _clean_text(doc_entry.get("title") or doc_entry.get("name"))
            doc_lib = _clean_text(
                doc_entry.get("library") or doc_entry.get("folder") or doc_entry.get("path")
            )
            doc_note = _clean_text(doc_entry.get("note") or doc_entry.get("description"))
            doc_url = _safe_http_url(doc_entry.get("url"))
        else:
            doc_name = _clean_text(doc_entry)
            doc_lib = ""
            doc_note = ""
            doc_url = ""
        if not doc_name:
            continue
        if doc_url:
            name_markup = (
                f"<a href='{_esc(doc_url)}' target='_blank' rel='noopener noreferrer'>{_esc(doc_name)}</a>"
            )
        else:
            name_markup = f"<strong>{_esc(doc_name)}</strong>"
        meta_suffix = f" <span class='muted'>({_esc(doc_lib)})</span>" if doc_lib else ""
        note_suffix = f" &mdash; {_esc(doc_note)}" if doc_note else ""
        related_items_html.append(f"<li>{name_markup}{meta_suffix}{note_suffix}</li>")

    related_html = ""
    if related_items_html:
        related_html = (
            "<section class='card'>"
            "<h2>Related Workspace Documents</h2>"
            f"<ul class='doc-list'>{''.join(related_items_html)}</ul>"
            "</section>"
        )

    ref_rows_html: list[str] = []
    for item in evidence_items:
        date_str = _esc(item.reported_date) if item.reported_date else "&mdash;"
        if item.url:
            title_markup = (
                f"<a href='{_esc(item.url)}' target='_blank' rel='noopener noreferrer'>{_esc(item.title)}</a>"
            )
            url_markup = (
                f"<a href='{_esc(item.url)}' target='_blank' rel='noopener noreferrer'>{_esc(item.url)}</a>"
            )
        else:
            title_markup = _esc(item.title)
            url_markup = "&mdash;"
        ref_rows_html.append(
            "<tr>"
            f"<td class='ref-code'>[{_esc(item.code)}]</td>"
            f"<td><div class='ref-title'>{title_markup}</div>"
            f"<div class='ref-claim'>{_esc(item.claim)}</div></td>"
            f"<td>{_esc(item.domain)}</td>"
            f"<td>{date_str}</td>"
            f"<td class='ref-url'>{url_markup}</td>"
            "</tr>"
        )

    if not ref_rows_html:
        ref_rows_html.append(
            f"<tr><td class='ref-code'>&mdash;</td>"
            f"<td colspan='4'>Grounded in verified brief: {_esc(source_info.title)}</td></tr>"
        )

    summary_html = (
        "<section class='summary-callout'>"
        "<h2>Executive Summary</h2>"
        + "".join(
            f"<p>{_esc(chunk.strip()).replace(chr(10), '<br>')}</p>"
            for chunk in re.split(r"\n\s*\n", summary)
            if chunk.strip()
        )
        + "</section>"
        if summary
        else ""
    )
    subtitle_html = f"<p class='hero-subtitle'>{_esc(subtitle)}</p>" if subtitle else ""

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'none'; script-src 'none';">
  <title>{_esc(page_title)} | {_esc(persona_info.company)}</title>
  <style>
    :root {{
      --spruce: #{_HEX_SPRUCE};
      --linen: #{_HEX_LINEN};
      --ivory: #{_HEX_IVORY};
      --ink: #{_HEX_INK};
      --brass: #{_HEX_BRASS};
      --slate: #{_HEX_SLATE};
      --border: #{_HEX_BORDER};
      --spruce-tint: #{_HEX_SPRUCE_TINT};
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--linen);
      color: var(--ink);
      font-family: "Segoe UI", Calibri, system-ui, -apple-system, sans-serif;
      line-height: 1.6;
    }}
    .shell {{
      max-width: 960px;
      margin: 0 auto;
      padding: 28px 20px 48px;
    }}
    .hero {{
      background: var(--spruce);
      color: #FFFFFF;
      border-left: 6px solid var(--brass);
      padding: 28px 32px;
      border-radius: 4px;
      margin-bottom: 20px;
    }}
    .hero-kicker {{
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: #{_HEX_LIGHT_LINEN};
      margin-bottom: 10px;
    }}
    .hero h1 {{
      font-family: Georgia, "Times New Roman", serif;
      font-size: 30px;
      line-height: 1.25;
      margin: 0 0 10px 0;
      color: #FFFFFF;
    }}
    .hero-subtitle {{
      margin: 0 0 18px 0;
      font-size: 16px;
      color: #{_HEX_LIGHT_LINEN};
    }}
    .meta-bar {{
      display: flex;
      flex-wrap: wrap;
      gap: 12px 24px;
      padding-top: 14px;
      border-top: 1px solid #{_HEX_SPRUCE_RULE};
      font-size: 13px;
      color: #{_HEX_LINEN};
    }}
    .meta-bar strong {{
      color: #FFFFFF;
    }}
    .summary-callout {{
      background: var(--spruce-tint);
      border: 1px solid var(--border);
      border-left: 5px solid var(--spruce);
      border-radius: 4px;
      padding: 20px 24px;
      margin-bottom: 20px;
    }}
    .summary-callout h2,
    .card h2 {{
      font-family: Georgia, "Times New Roman", serif;
      color: var(--spruce);
      font-size: 20px;
      margin: 0 0 12px 0;
      padding-bottom: 6px;
      border-bottom: 1px solid var(--border);
    }}
    .card {{
      background: var(--ivory);
      border: 1px solid var(--border);
      border-radius: 4px;
      padding: 22px 26px;
      margin-bottom: 18px;
    }}
    .card p {{
      margin: 0 0 12px 0;
    }}
    .card ul,
    .card ol {{
      margin: 0 0 12px 22px;
      padding: 0;
    }}
    .card li {{
      margin-bottom: 6px;
    }}
    .citations {{
      font-size: 13px;
      font-style: italic;
      color: var(--slate);
      margin-top: 8px;
    }}
    .muted {{
      color: var(--slate);
      font-size: 13px;
    }}
    a {{
      color: var(--spruce);
      text-decoration: underline;
    }}
    table.evidence {{
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
    }}
    table.evidence th {{
      background: var(--spruce);
      color: #FFFFFF;
      text-align: left;
      padding: 9px 10px;
      font-weight: 600;
    }}
    table.evidence td {{
      padding: 9px 10px;
      border-bottom: 1px solid var(--border);
      vertical-align: top;
    }}
    table.evidence tr:nth-child(even) td {{
      background: #FFFFFF;
    }}
    .ref-code {{
      font-weight: 700;
      color: var(--spruce);
      white-space: nowrap;
    }}
    .ref-title {{
      font-weight: 600;
      margin-bottom: 3px;
    }}
    .ref-claim {{
      color: var(--slate);
    }}
    .ref-url {{
      word-break: break-all;
      font-size: 12px;
    }}
    .footer {{
      text-align: center;
      font-size: 12px;
      color: var(--slate);
      margin-top: 24px;
      padding-top: 14px;
      border-top: 1px solid var(--border);
    }}
  </style>
</head>
<body>
  <main class="shell">
    <header class="hero">
      <div class="hero-kicker">{_esc(persona_info.company)} &middot; {_esc(site_name)} &middot; {_esc(category)}</div>
      <h1>{_esc(page_title)}</h1>
      {subtitle_html}
      <div class="meta-bar">
        <div><strong>Author:</strong> {_esc(persona_info.name)}, {_esc(persona_info.role)}</div>
        <div><strong>Date:</strong> {_esc(display_date)}</div>
        <div><strong>Source Intelligence:</strong> {_esc(source_info.title)}</div>
      </div>
    </header>
    {summary_html}
    {"".join(sections_html)}
    {next_steps_html}
    {related_html}
    <section class="card">
      <h2>Verified Market Evidence &amp; References</h2>
      <table class="evidence">
        <thead>
          <tr>
            <th>ID</th>
            <th>Source &amp; Claim</th>
            <th>Domain</th>
            <th>Reported</th>
            <th>URL</th>
          </tr>
        </thead>
        <tbody>
          {"".join(ref_rows_html)}
        </tbody>
      </table>
    </section>
    <footer class="footer">
      {_esc(persona_info.company)} &mdash; {_esc(site_name)} &mdash; Published by {_esc(persona_info.name)}
    </footer>
  </main>
</body>
</html>
"""
    filename = sanitize_filename(
        _clean_text(data.get("filename_stem") or page_title),
        "html",
    )
    return _make_artifact(filename, CONTENT_TYPE_SHAREPOINT_HTML, html_doc.encode("utf-8"))


# ---------------------------------------------------------------------------
# Single Dispatcher Entry Point
# ---------------------------------------------------------------------------

_ACTION_TYPE_ALIASES: dict[str, str] = {
    # PowerPoint decks
    "pitch_deck": "pitch_deck",
    "pitch_deck_pptx": "pitch_deck",
    "briefing_deck": "pitch_deck",
    "slide_deck": "pitch_deck",
    "presentation": "pitch_deck",
    "deck": "pitch_deck",
    "powerpoint": "pitch_deck",
    "pptx": "pitch_deck",
    # Word proposals / memos
    "proposal_doc": "proposal_doc",
    "proposal_docx": "proposal_doc",
    "proposal": "proposal_doc",
    "word_doc": "proposal_doc",
    "document": "proposal_doc",
    "memo": "proposal_doc",
    "risk_memo": "proposal_doc",
    "policy_memo": "proposal_doc",
    "compliance_memo": "proposal_doc",
    "docx": "proposal_doc",
    # Calendar invites
    "calendar_invite": "calendar_invite",
    "calendar_event": "calendar_invite",
    "meeting_invite": "calendar_invite",
    "calendar": "calendar_invite",
    "meeting": "calendar_invite",
    "ics": "calendar_invite",
    # Email drafts
    "email_draft": "email_draft",
    "outlook_email": "email_draft",
    "outreach_email": "email_draft",
    "email": "email_draft",
    "eml": "email_draft",
    # Teams messages
    "teams_message": "teams_message",
    "teams_post": "teams_message",
    "teams_brief": "teams_message",
    "teams_card": "teams_message",
    "teams": "teams_message",
    # SharePoint briefs
    "sharepoint_brief": "sharepoint_brief",
    "sharepoint_page": "sharepoint_brief",
    "sharepoint_post": "sharepoint_brief",
    "sharepoint_advisory": "sharepoint_brief",
    "sharepoint": "sharepoint_brief",
    "html_brief": "sharepoint_brief",
}


def materialize_action_artifact(
    *,
    action_type: str,
    title: str,
    payload: dict[str, Any],
    persona: dict[str, Any],
    source: dict[str, Any],
    evidence_refs: list[dict[str, Any]],
    companion_attachments: list[GeneratedArtifact] | None = None,
) -> GeneratedArtifact:
    """Dispatch an action item to its corresponding offline artifact builder."""
    normalized = _clean_text(action_type).lower().replace("-", "_").replace(" ", "_")
    canonical = _ACTION_TYPE_ALIASES.get(normalized)
    if canonical == "pitch_deck":
        return build_pitch_deck_pptx(
            title=title,
            payload=payload,
            persona=persona,
            source=source,
            evidence_refs=evidence_refs,
        )
    if canonical == "proposal_doc":
        return build_proposal_docx(
            title=title,
            payload=payload,
            persona=persona,
            source=source,
            evidence_refs=evidence_refs,
        )
    if canonical == "calendar_invite":
        return build_calendar_invite_ics(
            title=title,
            payload=payload,
            persona=persona,
            source=source,
            evidence_refs=evidence_refs,
        )
    if canonical == "email_draft":
        return build_email_draft_eml(
            title=title,
            payload=payload,
            persona=persona,
            source=source,
            evidence_refs=evidence_refs,
            attachments=companion_attachments,
        )
    if canonical == "teams_message":
        return build_teams_message_artifact(
            title=title,
            payload=payload,
            persona=persona,
            source=source,
            evidence_refs=evidence_refs,
        )
    if canonical == "sharepoint_brief":
        return build_sharepoint_brief_html(
            title=title,
            payload=payload,
            persona=persona,
            source=source,
            evidence_refs=evidence_refs,
        )
    raise ValueError(f"Unsupported action_type: {action_type!r}")
