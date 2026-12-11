"""Microsoft Foundry Speech TTS client, US -> UK -> AUS voice rotation, and single-MP3 assembly.

Uses the verified Azure AI Services Speech REST endpoint:
    POST https://<foundry-account>.cognitiveservices.azure.com/tts/cognitiveservices/v1

Authentication uses Microsoft Entra ID tokens exclusively (`https://cognitiveservices.azure.com/.default`):
- When `settings.foundry_resource_id` is configured:
    `Authorization: Bearer aad#{foundry_resource_id}#{token}`
- Otherwise:
    `Authorization: Bearer {token}`

Zero API keys, zero stub runtime code, strict sandbox TLS (`trust_env=False`).
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import httpx

from outside_in_agents.helpers.auth import (
    COGNITIVE_SERVICES_SCOPE,
    create_http_client,
    get_bearer_token,
    get_entra_credential,
)
from outside_in_agents.helpers.config import Settings
from outside_in_agents.helpers.models import VoiceProfile, VoiceRotationState, utc_now_iso
from outside_in_agents.helpers.storage import StorageRepository

TokenProvider = Callable[[str], Awaitable[str]]

DEFAULT_TTS_OUTPUT_FORMAT = "audio-24khz-160kbitrate-mono-mp3"
MAX_SSML_CHUNK_CHARS = 3200
MAX_RECENT_GREETINGS = 6

# Six highest-quality Foundry Speech neural voices rotating strictly US -> UK -> AUS.
VOICE_ROTATION_ROSTER: tuple[VoiceProfile, ...] = (
    VoiceProfile(
        voice_name="Andrew",
        voice_id="en-US-Andrew:DragonHDV3Neural",
        voice_region="US",
        voice_locale="en-US",
        voice_family="DragonHDV3Neural",
        style="",
    ),
    VoiceProfile(
        voice_name="Sonia",
        voice_id="en-GB-Sonia:DragonHDV3Neural",
        voice_region="UK",
        voice_locale="en-GB",
        voice_family="DragonHDV3Neural",
        style="",
    ),
    VoiceProfile(
        voice_name="Isla",
        voice_id="en-AU-Isla:MAI-Voice-2.1",
        voice_region="AUS",
        voice_locale="en-AU",
        voice_family="MAI-Voice-2.1",
        style="",
    ),
    VoiceProfile(
        voice_name="Harper",
        voice_id="en-US-Harper:MAI-Voice-2.1",
        voice_region="US",
        voice_locale="en-US",
        voice_family="MAI-Voice-2.1",
        style="narrator",
    ),
    VoiceProfile(
        voice_name="Harry",
        voice_id="en-GB-Harry:MAI-Voice-2.1",
        voice_region="UK",
        voice_locale="en-GB",
        voice_family="MAI-Voice-2.1",
        style="narrator",
    ),
    VoiceProfile(
        voice_name="Sienna",
        voice_id="en-au-siennatopaz:DragonHDOmniLatestNeural",
        voice_region="AUS",
        voice_locale="en-AU",
        voice_family="DragonHDOmniLatestNeural",
        style="",
    ),
)

# Spec-valid MPEG-2 Layer III (24 kHz, 160 kbps, Mono, no CRC, no padding) silent frame:
# Header bytes: 0xFF 0xF3 0xE4 0xC4 -> frame length = floor(72 * 160000 / 24000) = 480 bytes (24 ms).
_SILENT_MP3_24KHZ_160KBPS_MONO_HEADER = b"\xff\xf3\xe4\xc4"
_SILENT_MP3_FRAME_BYTES = 480
_SILENT_MP3_FRAME = _SILENT_MP3_24KHZ_160KBPS_MONO_HEADER + (b"\x00" * (_SILENT_MP3_FRAME_BYTES - 4))

# Lookup tables for accurate MPEG Layer III frame header parsing.
_BITRATES_V1_L3: tuple[int, ...] = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0)
_BITRATES_V2_L3: tuple[int, ...] = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0)
_SAMPLE_RATES: dict[int, tuple[int, int, int]] = {
    3: (44100, 48000, 32000),  # MPEG Version 1
    2: (22050, 24000, 16000),  # MPEG Version 2
    0: (11025, 12000, 8000),  # MPEG Version 2.5
}


class FoundryTTSError(RuntimeError):
    """Structured error raised when Microsoft Foundry Speech synthesis fails."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def peek_next_voice(state: VoiceRotationState | None) -> VoiceProfile:
    """Return the next VoiceProfile in the US -> UK -> AUS rotation without mutating state."""
    idx = (state.next_index if state is not None else 0) % len(VOICE_ROTATION_ROSTER)
    return VOICE_ROTATION_ROSTER[idx]


async def advance_voice_rotation(
    storage: StorageRepository,
    *,
    greeting_used: str,
) -> VoiceRotationState:
    """Advance the durable US -> UK -> AUS voice pointer and record the greeting used."""
    state = await storage.get_voice_rotation()
    cleaned_greeting = re.sub(r"\s+", " ", (greeting_used or "")).strip()
    updated_greetings = list(state.recent_greetings)
    if cleaned_greeting:
        updated_greetings.append(cleaned_greeting)
    updated_greetings = updated_greetings[-MAX_RECENT_GREETINGS:]

    updated = VoiceRotationState(
        next_index=(state.next_index + 1) % len(VOICE_ROTATION_ROSTER),
        recent_greetings=updated_greetings,
        updated_at=utc_now_iso(),
    )
    return await storage.save_voice_rotation(updated)


def build_ssml(text: str, voice: VoiceProfile, *, language: str | None = None) -> str:
    """Build valid Azure Speech SSML for the selected Foundry neural voice."""
    lang = (voice.voice_locale or language or "en-US").strip()
    escaped_text = xml_escape((text or "").strip())
    if voice.style.strip():
        inner = (
            f'<mstts:express-as style="{xml_escape(voice.style.strip())}">{escaped_text}</mstts:express-as>'
        )
    else:
        inner = escaped_text
    return (
        f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
        f'xmlns:mstts="https://www.w3.org/2001/mstts" xml:lang="{xml_escape(lang)}">'
        f'<voice name="{xml_escape(voice.voice_id)}">{inner}</voice>'
        "</speak>"
    )


def _split_text_for_ssml(text: str, *, max_chars: int = MAX_SSML_CHUNK_CHARS) -> list[str]:
    """Split long spoken narration along paragraph/sentence boundaries for bounded TTS requests."""
    cleaned = re.sub(r"\r\n?", "\n", (text or "")).strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    current = ""
    for para in [p.strip() for p in cleaned.split("\n") if p.strip()]:
        if len(para) <= max_chars:
            if current and len(current) + 2 + len(para) > max_chars:
                chunks.append(current)
                current = para
            else:
                current = f"{current}\n\n{para}" if current else para
            continue

        # Fall back to sentence splitting for very long paragraphs.
        for sentence in re.split(r"(?<=[.!?])\s+", para):
            sentence = sentence.strip()
            if not sentence:
                continue
            if current and len(current) + 1 + len(sentence) > max_chars:
                chunks.append(current)
                current = sentence
            else:
                current = f"{current} {sentence}" if current else sentence

    if current:
        chunks.append(current)
    return chunks


def strip_mp3_tags(raw: bytes) -> bytes:
    """Strip leading ID3v2 headers and trailing ID3v1 tags, leaving pure MPEG audio frames."""
    data = bytes(raw or b"")
    if not data:
        return b""

    # Strip one or more leading ID3v2 tags (`ID3` + version(2) + flags(1) + syncsafe size(4)).
    while len(data) >= 10 and data[:3] == b"ID3":
        flags = data[5]
        size = (
            ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
        )
        footer_len = 10 if (flags & 0x10) else 0
        total_tag_len = 10 + size + footer_len
        if total_tag_len > len(data):
            break
        data = data[total_tag_len:]

    # Strip trailing 128-byte ID3v1 tag (`TAG...`).
    if len(data) >= 128 and data[-128:-125] == b"TAG":
        data = data[:-128]

    return data


def generate_silent_mp3_frames(duration_ms: int = 350) -> bytes:
    """Generate spec-valid silent MPEG-2 Layer III frames (24 kHz, 160 kbps, mono; 24 ms/frame)."""
    if duration_ms <= 0:
        return b""
    frame_count = max(1, round(duration_ms / 24.0))
    return _SILENT_MP3_FRAME * frame_count


def estimate_mp3_duration_seconds(mp3_bytes: bytes, *, bitrate_kbps: int = 160) -> float:
    """Estimate MP3 duration by parsing MPEG Layer III frame headers, falling back to bitrate math."""
    clean = strip_mp3_tags(mp3_bytes)
    if not clean:
        return 0.0

    pos = 0
    total_len = len(clean)
    parsed_seconds = 0.0
    frames_parsed = 0

    while pos + 4 <= total_len:
        b0, b1, b2 = clean[pos], clean[pos + 1], clean[pos + 2]
        if b0 != 0xFF or (b1 & 0xE0) != 0xE0:
            pos += 1
            continue

        version_id = (b1 >> 3) & 0x03
        layer = (b1 >> 1) & 0x03
        bitrate_idx = (b2 >> 4) & 0x0F
        sr_idx = (b2 >> 2) & 0x03
        padding = (b2 >> 1) & 0x01

        if version_id not in _SAMPLE_RATES or layer != 1 or bitrate_idx in {0, 15} or sr_idx == 3:
            pos += 1
            continue

        bitrate_bps = (
            _BITRATES_V1_L3[bitrate_idx] if version_id == 3 else _BITRATES_V2_L3[bitrate_idx]
        ) * 1000
        sample_rate = _SAMPLE_RATES[version_id][sr_idx]
        if bitrate_bps <= 0 or sample_rate <= 0:
            pos += 1
            continue

        samples_per_frame = 1152 if version_id == 3 else 576
        coeff = 144 if version_id == 3 else 72
        frame_len = (coeff * bitrate_bps) // sample_rate + padding
        if frame_len < 4 or pos + frame_len > total_len:
            break

        parsed_seconds += samples_per_frame / sample_rate
        frames_parsed += 1
        pos += frame_len

    if frames_parsed > 0:
        return round(parsed_seconds, 2)

    bps = max(1, int(bitrate_kbps)) * 1000.0
    return round((len(clean) * 8.0) / bps, 2)


def assemble_mp3_segments(
    segments: list[bytes],
    *,
    pause_ms: int = 350,
    bitrate_kbps: int = 160,
) -> tuple[bytes, float]:
    """Strip ID3 tags from segments, join with valid silent MP3 transitions, and return (mp3, duration_s)."""
    cleaned_segments = [strip_mp3_tags(seg) for seg in segments]
    non_empty = [seg for seg in cleaned_segments if seg]
    if not non_empty:
        return b"", 0.0

    silence = generate_silent_mp3_frames(duration_ms=pause_ms) if pause_ms > 0 else b""
    assembled_parts: list[bytes] = []
    for idx, seg in enumerate(non_empty):
        if idx > 0 and silence:
            assembled_parts.append(silence)
        assembled_parts.append(seg)

    combined = b"".join(assembled_parts)
    duration = estimate_mp3_duration_seconds(combined, bitrate_kbps=bitrate_kbps)
    return combined, duration


class FoundryTTSClient:
    """Async Microsoft Foundry Speech TTS client using Entra ID bearer authentication."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        token_provider: TokenProvider | None = None,
        timeout: float = 60.0,
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._token_provider = token_provider
        self._timeout = timeout
        self._credential: Any | None = None
        self._http_client: httpx.AsyncClient | None = None

    @property
    def tts_url(self) -> str:
        base = self._settings.resolve_foundry_speech_endpoint()
        if not base:
            raise ValueError(
                "OUTSIDE_IN_FOUNDRY_SPEECH_ENDPOINT (or OUTSIDE_IN_FOUNDRY_SERVICES_ENDPOINT / "
                "OUTSIDE_IN_FOUNDRY_OPENAI_ENDPOINT) is required for Foundry Speech TTS."
            )
        return f"{base.rstrip('/')}/tts/cognitiveservices/v1"

    def build_authorization_header(self, token: str) -> str:
        """Format custom-subdomain AIServices Speech Entra ID Authorization header."""
        resource_id = (self._settings.foundry_resource_id or "").strip()
        if resource_id:
            return f"Bearer aad#{resource_id}#{token}"
        return f"Bearer {token}"

    async def _get_token(self) -> str:
        if self._token_provider is not None:
            token = await self._token_provider(COGNITIVE_SERVICES_SCOPE)
            if not token:
                raise FoundryTTSError("Entra ID token provider returned an empty token.")
            return token

        if self._credential is None:
            self._credential = get_entra_credential(self._settings)
        return await get_bearer_token(
            self._settings,
            COGNITIVE_SERVICES_SCOPE,
            credential=self._credential,
        )

    def _get_http_client(self) -> httpx.AsyncClient:
        if self._http_client is None:
            self._http_client = create_http_client(
                timeout=self._timeout,
                follow_redirects=False,
                transport=self._transport,
            )
        return self._http_client

    async def synthesize_text(
        self,
        text: str,
        voice: VoiceProfile,
        *,
        language: str | None = None,
    ) -> bytes:
        """Synthesize spoken prose into clean MP3 bytes using the selected Foundry neural voice."""
        chunks = _split_text_for_ssml(text)
        if not chunks:
            return b""

        url = self.tts_url
        token = await self._get_token()
        auth_header = self.build_authorization_header(token)
        output_format = (self._settings.podcast_tts_output_format or DEFAULT_TTS_OUTPUT_FORMAT).strip()
        headers = {
            "Authorization": auth_header,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": output_format,
            "User-Agent": "OutsideInInsightsPodcast",
        }
        client = self._get_http_client()

        raw_parts: list[bytes] = []
        for chunk in chunks:
            ssml = build_ssml(chunk, voice, language=language)
            try:
                response = await client.post(url, content=ssml.encode("utf-8"), headers=headers)
            except httpx.HTTPError as exc:
                raise FoundryTTSError(f"Foundry Speech TTS transport error ({type(exc).__name__}).") from None

            if response.status_code != 200:
                raise FoundryTTSError(
                    f"Foundry Speech TTS returned HTTP {response.status_code} for voice '{voice.voice_id}'.",
                    status_code=response.status_code,
                )
            audio_chunk = strip_mp3_tags(response.content)
            if not audio_chunk:
                raise FoundryTTSError(
                    f"Foundry Speech TTS returned empty audio for voice '{voice.voice_id}'.",
                    status_code=response.status_code,
                )
            raw_parts.append(audio_chunk)

        if len(raw_parts) == 1:
            return raw_parts[0]
        combined, _ = assemble_mp3_segments(raw_parts, pause_ms=120)
        return combined

    async def close(self) -> None:
        if self._http_client is not None:
            await self._http_client.aclose()
            self._http_client = None
        if self._credential is not None and hasattr(self._credential, "close"):
            await self._credential.close()
            self._credential = None
