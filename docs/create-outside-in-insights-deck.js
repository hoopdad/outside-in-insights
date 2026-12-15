"use strict";

const fs = require("fs");
const path = require("path");
const { execSync } = require("child_process");

function loadPptxGen() {
  const candidates = [
    "pptxgenjs",
    process.env.APPDATA
      ? path.join(process.env.APPDATA, "npm", "node_modules", "pptxgenjs")
      : null,
  ].filter(Boolean);

  for (const mod of candidates) {
    try {
      return require(mod);
    } catch (_) {
      // Try next candidate
    }
  }

  try {
    const globalRoot = execSync("npm root -g", {
      encoding: "utf8",
      stdio: ["ignore", "pipe", "ignore"],
    }).trim();
    if (globalRoot) {
      return require(path.join(globalRoot, "pptxgenjs"));
    }
  } catch (_) {
    // Fall through to descriptive error
  }

  throw new Error(
    "Unable to resolve 'pptxgenjs'. Install with `npm install -g pptxgenjs` or set NODE_PATH."
  );
}

function getImageSize(filePath) {
  const buf = fs.readFileSync(filePath);
  // PNG: signature 89 50 4E 47, IHDR width at 16..20, height at 20..24
  if (
    buf.length >= 24 &&
    buf[0] === 0x89 &&
    buf[1] === 0x50 &&
    buf[2] === 0x4e &&
    buf[3] === 0x47
  ) {
    return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) };
  }
  // JPEG: scan SOF0..SOF3/SOF5..SOF7/SOF9..SOF11/SOF13..SOF15 markers
  if (buf.length >= 4 && buf[0] === 0xff && buf[1] === 0xd8) {
    let offset = 2;
    while (offset + 9 < buf.length) {
      if (buf[offset] !== 0xff) {
        offset += 1;
        continue;
      }
      const marker = buf[offset + 1];
      if (marker === 0xd9 || marker === 0xda) break;
      const segLen = buf.readUInt16BE(offset + 2);
      const isSof =
        (marker >= 0xc0 && marker <= 0xc3) ||
        (marker >= 0xc5 && marker <= 0xc7) ||
        (marker >= 0xc9 && marker <= 0xcb) ||
        (marker >= 0xcd && marker <= 0xcf);
      if (isSof) {
        return {
          height: buf.readUInt16BE(offset + 5),
          width: buf.readUInt16BE(offset + 7),
        };
      }
      offset += 2 + segLen;
    }
  }
  throw new Error(`Unsupported or unreadable image dimensions: ${filePath}`);
}

const PptxGenJS = loadPptxGen();
const pres = new PptxGenJS();

pres.layout = "LAYOUT_WIDE"; // 13.333" x 7.5"
pres.author = "Mike Olivieri";
pres.company = "Microsoft";
pres.subject =
  "Persistent, Proactive Agents for Enterprise Business Processes — Three-Layer Reference Pattern";
pres.title = "Outside-in Insights: From External Signal to Decision-Ready Action";
pres.lang = "en-US";

const SLIDE_W = 13.333;
const TOTAL_SLIDES = 12;

// Midnight Executive / Microsoft Ignite palette (strictly 6-char hex, NO '#' prefix)
const C = {
  bg: "091F2E",
  card: "102B40",
  deep: "0C2335",
  tintBlue: "0E304A",
  tintTeal: "0C323C",
  tintIndigo: "15284A",
  tintCoral: "252033",
  border: "1F4460",
  borderBright: "2E6186",
  white: "FFFFFF",
  body: "E2E8F0",
  muted: "CBD5E1",
  footer: "B6CAE0",
  cerulean: "0EA5E9",
  glacier: "7DD3FC",
  teal: "14B8A6",
  aqua: "5EEAD4",
  indigo: "818CF8",
  lavender: "C7D2FE",
  coral: "F87171",
  amber: "F59E0B",
};

const FONT_HEAD = "Segoe UI Semibold";
const FONT_BODY = "Segoe UI";

const repo = path.resolve(__dirname, "..");
const assetsDir = path.join(repo, "docs", "assets");
const shotsDir = path.join(repo, "docs", "screenshots");

const IMG = {
  elevator: path.join(assetsDir, "pattern-three-layer-elevator-pitch-ignite.png"),
  business: path.join(assetsDir, "pattern-outside-in-insights-ignite.png"),
  technical: path.join(assetsDir, "pattern-bounded-autonomy-ignite.png"),
  foundry: path.join(
    assetsDir,
    "pattern-private-foundry-stock-and-loop-blueprint.png"
  ),
  news: path.join(shotsDir, "03-todays-news-light-mode-live.jpg"),
  refs: path.join(shotsDir, "07-article-references-attribution.jpg"),
  inbox: path.join(shotsDir, "10-actions-artifact-and-m365-workspace.jpg"),
  actionDraft: path.join(shotsDir, "09-actions-already-taken-queue.jpg"),
  telemetry: path.join(shotsDir, "06-foundry-iq-and-agent-loops.jpg"),
};

const REPO_URL = "https://github.com/hoopdad/outside-in-insights/blob/main";

// Fresh option object factories (PptxGenJS mutates shadow/line objects in place)
function makeShadow(opacity = 0.28, blur = 8, offset = 3) {
  return {
    type: "outer",
    color: "000000",
    blur,
    offset,
    angle: 135,
    opacity,
  };
}

function initSlide(slideNum) {
  const slide = pres.addSlide();
  slide.background = { color: C.bg };

  // Signature 3-layer thin top motif (Business -> Technical -> Foundry)
  const segW = SLIDE_W / 3;
  slide.addShape(pres.shapes.RECTANGLE, {
    x: 0,
    y: 0,
    w: segW + 0.01,
    h: 0.06,
    fill: { color: C.cerulean },
    line: { color: C.cerulean, width: 0 },
  });
  slide.addShape(pres.shapes.RECTANGLE, {
    x: segW,
    y: 0,
    w: segW + 0.01,
    h: 0.06,
    fill: { color: C.teal },
    line: { color: C.teal, width: 0 },
  });
  slide.addShape(pres.shapes.RECTANGLE, {
    x: segW * 2,
    y: 0,
    w: segW,
    h: 0.06,
    fill: { color: C.indigo },
    line: { color: C.indigo, width: 0 },
  });

  // Consistent subtle footer (strictly below y=7.04)
  slide.addText(
    "OUTSIDE-IN INSIGHTS  ·  PERSISTENT, PROACTIVE ENTERPRISE AGENTS",
    {
      x: 0.58,
      y: 7.08,
      w: 8.5,
      h: 0.22,
      fontFace: FONT_BODY,
      fontSize: 8.5,
      bold: true,
      charSpacing: 1.0,
      color: C.footer,
      margin: 0,
      valign: "middle",
    }
  );
  slide.addText(
    `${String(slideNum).padStart(2, "0")} / ${String(TOTAL_SLIDES).padStart(
      2,
      "0"
    )}`,
    {
      x: 11.55,
      y: 7.08,
      w: 1.2,
      h: 0.22,
      fontFace: FONT_HEAD,
      fontSize: 9,
      bold: true,
      color: C.footer,
      align: "right",
      margin: 0,
      valign: "middle",
    }
  );

  return slide;
}

function addPill(
  slide,
  text,
  { x, y, w, h = 0.28, fill = C.tintBlue, border = C.cerulean, textColor = C.glacier, fontSize = 9 }
) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, {
    x,
    y,
    w,
    h,
    rectRadius: 0.5,
    fill: { color: fill },
    line: { color: border, width: 1 },
  });
  slide.addText(text.toUpperCase(), {
    x,
    y,
    w,
    h,
    fontFace: FONT_HEAD,
    fontSize,
    bold: true,
    charSpacing: 1.1,
    color: textColor,
    align: "center",
    valign: "middle",
    margin: 0,
  });
}

function addHeader(
  slide,
  kicker,
  headline,
  {
    accent = C.cerulean,
    pillFill = C.tintBlue,
    pillText = C.glacier,
    pillW = 3.2,
    titleSize = 27,
  } = {}
) {
  addPill(slide, kicker, {
    x: 0.58,
    y: 0.36,
    w: pillW,
    h: 0.28,
    fill: pillFill,
    border: accent,
    textColor: pillText,
    fontSize: 8.5,
  });
  slide.addText(headline, {
    x: 0.58,
    y: 0.72,
    w: 12.18,
    h: 0.52,
    fontFace: FONT_HEAD,
    fontSize: titleSize,
    bold: true,
    color: C.white,
    margin: 0,
    valign: "middle",
  });
}

// Fits image strictly inside (boxX, boxY, boxW, boxH) with exact native aspect ratio
function addFramedImage(
  slide,
  imgPath,
  {
    x,
    y,
    w,
    h,
    pad = 0.06,
    frameFill = C.deep,
    frameBorder = C.borderBright,
    borderWidth = 1.2,
    alignX = "center",
    alignY = "middle",
    shadow = true,
    altText = "",
  }
) {
  const { width: pxW, height: pxH } = getImageSize(imgPath);
  const ratio = pxW / pxH;
  const maxImgW = w - pad * 2;
  const maxImgH = h - pad * 2;

  let drawW = maxImgW;
  let drawH = drawW / ratio;
  if (drawH > maxImgH) {
    drawH = maxImgH;
    drawW = drawH * ratio;
  }

  let imgX = x + (w - drawW) / 2;
  if (alignX === "left") imgX = x + pad;
  if (alignX === "right") imgX = x + w - pad - drawW;

  let imgY = y + (h - drawH) / 2;
  if (alignY === "top") imgY = y + pad;
  if (alignY === "bottom") imgY = y + h - pad - drawH;

  const frameX = imgX - pad;
  const frameY = imgY - pad;
  const frameW = drawW + pad * 2;
  const frameH = drawH + pad * 2;

  const frameOpts = {
    x: frameX,
    y: frameY,
    w: frameW,
    h: frameH,
    fill: { color: frameFill },
    line: { color: frameBorder, width: borderWidth },
  };
  if (shadow) frameOpts.shadow = makeShadow(0.32, 10, 4);
  slide.addShape(pres.shapes.RECTANGLE, frameOpts);

  slide.addImage({
    path: imgPath,
    x: imgX,
    y: imgY,
    w: drawW,
    h: drawH,
    altText,
  });

  return { frameX, frameY, frameW, frameH, imgX, imgY, drawW, drawH };
}

function addTopBarCard(
  slide,
  { x, y, w, h, accent = C.cerulean, fill = C.card, barH = 0.08, shadow = true }
) {
  const opts = {
    x,
    y,
    w,
    h,
    fill: { color: fill },
    line: { color: C.border, width: 1 },
  };
  if (shadow) opts.shadow = makeShadow(0.24, 8, 3);
  slide.addShape(pres.shapes.RECTANGLE, opts);
  slide.addShape(pres.shapes.RECTANGLE, {
    x,
    y,
    w,
    h: barH,
    fill: { color: accent },
    line: { color: accent, width: 0 },
  });
}

function addLeftBarCard(
  slide,
  {
    x,
    y,
    w,
    h,
    accent = C.cerulean,
    fill = C.card,
    barW = 0.07,
    heading,
    body,
    headingColor = C.white,
    headingSize = 13.5,
    bodySize = 11.5,
  }
) {
  slide.addShape(pres.shapes.RECTANGLE, {
    x,
    y,
    w,
    h,
    fill: { color: fill },
    line: { color: C.border, width: 1 },
  });
  slide.addShape(pres.shapes.RECTANGLE, {
    x,
    y,
    w: barW,
    h,
    fill: { color: accent },
    line: { color: accent, width: 0 },
  });
  const tx = x + barW + 0.14;
  const tw = w - barW - 0.24;
  slide.addText(heading, {
    x: tx,
    y: y + 0.1,
    w: tw,
    h: 0.28,
    fontFace: FONT_HEAD,
    fontSize: headingSize,
    bold: true,
    color: headingColor,
    margin: 0,
    valign: "top",
  });
  slide.addText(body, {
    x: tx,
    y: y + 0.4,
    w: tw,
    h: h - 0.48,
    fontFace: FONT_BODY,
    fontSize: bodySize,
    color: C.body,
    margin: 0,
    valign: "top",
    lineSpacingMultiple: 1.15,
  });
}

function addRightArrow(slide, x, y, w, h, color) {
  slide.addShape(pres.shapes.RIGHT_ARROW, {
    x,
    y,
    w,
    h,
    fill: { color },
    line: { color, width: 0 },
  });
}

// =============================================================================
// SLIDE 1 — COVER
// =============================================================================
{
  const slide = initSlide(1);

  addPill(slide, "AGENTS PREPARE · PEOPLE DECIDE", {
    x: 0.62,
    y: 0.82,
    w: 3.35,
    h: 0.34,
    fill: C.tintBlue,
    border: C.cerulean,
    textColor: C.glacier,
    fontSize: 9.5,
  });

  slide.addText("From External Signal to\nDecision-Ready Action", {
    x: 0.62,
    y: 1.38,
    w: 5.85,
    h: 1.56,
    fontFace: FONT_HEAD,
    fontSize: 36,
    bold: true,
    color: C.white,
    margin: 0,
    lineSpacingMultiple: 1.08,
    valign: "top",
  });

  slide.addText(
    "Persistent, Proactive Agents at Enterprise Scale on Microsoft Foundry",
    {
      x: 0.62,
      y: 3.08,
      w: 5.65,
      h: 0.78,
      fontFace: FONT_HEAD,
      fontSize: 18,
      bold: true,
      color: C.glacier,
      margin: 0,
      lineSpacingMultiple: 1.18,
      valign: "top",
    }
  );

  slide.addText(
    "A three-layer reusable reference pattern for Executives, Product Managers, and Solution Architects — turning external signals into role-ready work gated by human approval.",
    {
      x: 0.62,
      y: 4.02,
      w: 5.65,
      h: 0.96,
      fontFace: FONT_BODY,
      fontSize: 13.5,
      color: C.body,
      margin: 0,
      lineSpacingMultiple: 1.22,
      valign: "top",
    }
  );

  // Compact 3-layer stack chips
  const chips = [
    { label: "1 · Business Pattern", fill: C.tintBlue, border: C.cerulean, text: C.glacier, w: 1.76 },
    { label: "2 · Bounded Autonomy", fill: C.tintTeal, border: C.teal, text: C.aqua, w: 1.94 },
    { label: "3 · Private Foundry", fill: C.tintIndigo, border: C.indigo, text: C.lavender, w: 1.72 },
  ];
  let cx = 0.62;
  for (const ch of chips) {
    addPill(slide, ch.label, {
      x: cx,
      y: 5.26,
      w: ch.w,
      h: 0.32,
      fill: ch.fill,
      border: ch.border,
      textColor: ch.text,
      fontSize: 8.5,
    });
    cx += ch.w + 0.12;
  }

  // Right visual: crisp framed three-layer elevator pitch infographic
  const placed = addFramedImage(slide, IMG.elevator, {
    x: 6.55,
    y: 0.82,
    w: 6.18,
    h: 4.3,
    pad: 0.08,
    frameFill: C.bg,
    frameBorder: C.borderBright,
    borderWidth: 1.4,
    altText: "Three-layer Outside-in Insights pattern stack overview",
  });

  slide.addText(
    "Outside-in Insights to Action  ·  Bounded Autonomy  ·  Private Foundry Stock-and-Loop",
    {
      x: placed.frameX,
      y: placed.frameY + placed.frameH + 0.14,
      w: placed.frameW,
      h: 0.3,
      fontFace: FONT_BODY,
      fontSize: 10,
      color: C.muted,
      align: "center",
      margin: 0,
      valign: "top",
    }
  );

  // Bottom executive metadata strip
  slide.addShape(pres.shapes.RECTANGLE, {
    x: 0.62,
    y: 6.08,
    w: 12.11,
    h: 0.68,
    fill: { color: C.card },
    line: { color: C.border, width: 1 },
  });

  const stats = [
    { val: "6 MAF Hosted Agents", sub: "Dual-protocol GA workflows", col: C.glacier },
    { val: "5 Foundry Routines", sub: "Sole native scheduler · zero ACA Jobs", col: C.aqua },
    { val: "Zero Public IPs", sub: "Private Link · Entra ID · RBAC", col: C.lavender },
    { val: "MIT Open Source", sub: "github.com/hoopdad/outside-in-insights", col: C.white },
  ];
  const statW = 12.11 / 4;
  stats.forEach((st, idx) => {
    const sx = 0.62 + idx * statW;
    if (idx > 0) {
      slide.addShape(pres.shapes.LINE, {
        x: sx,
        y: 6.2,
        w: 0,
        h: 0.44,
        line: { color: C.border, width: 1 },
      });
    }
    slide.addText(st.val, {
      x: sx + 0.18,
      y: 6.14,
      w: statW - 0.36,
      h: 0.28,
      fontFace: FONT_HEAD,
      fontSize: 12.5,
      bold: true,
      color: st.col,
      margin: 0,
      valign: "middle",
    });
    slide.addText(st.sub, {
      x: sx + 0.18,
      y: 6.42,
      w: statW - 0.36,
      h: 0.24,
      fontFace: FONT_BODY,
      fontSize: 9.5,
      color: C.muted,
      margin: 0,
      valign: "middle",
    });
  });

  slide.addNotes(
    "Open with the core enterprise shift: reactive AI chatbots wait for busy leaders to ask the right question, while inside-out dashboards only report yesterday. Outside-in Insights demonstrates persistent, proactive agents on Microsoft Foundry that monitor curated external signals, verify every claim offline, and prepare role-specific deliverables awaiting explicit human approval — Agents Prepare, People Decide."
  );
}

// =============================================================================
// SLIDE 2 — THE ENTERPRISE OPPORTUNITY
// =============================================================================
{
  const slide = initSlide(2);
  addHeader(
    slide,
    "01 · EXECUTIVE OPPORTUNITY",
    "Why Chatbots Wait While Markets Move",
    { accent: C.cerulean, pillFill: C.tintBlue, pillText: C.glacier, pillW: 2.95 }
  );

  // Contrast Card Left: Reactive / Inside-Out
  addTopBarCard(slide, {
    x: 0.58,
    y: 1.44,
    w: 5.74,
    h: 2.7,
    accent: C.coral,
    fill: C.tintCoral,
  });
  slide.addText("TODAY'S GAP · REACTIVE & INSIDE-OUT", {
    x: 0.82,
    y: 1.64,
    w: 5.26,
    h: 0.24,
    fontFace: FONT_HEAD,
    fontSize: 9.5,
    bold: true,
    charSpacing: 1.2,
    color: C.coral,
    margin: 0,
  });
  slide.addText("Inside-Out Dashboards & Reactive Chatbots", {
    x: 0.82,
    y: 1.9,
    w: 5.26,
    h: 0.34,
    fontFace: FONT_HEAD,
    fontSize: 17,
    bold: true,
    color: C.white,
    margin: 0,
  });
  slide.addText(
    [
      {
        text: "Internal BI looks backward while regulatory, competitor, and market shifts hit unannounced.",
        options: { bullet: true, breakLine: true, paraSpaceAfter: 7 },
      },
      {
        text: "Chatbots sit idle until an executive remembers to prompt — creating blind spots during busy weeks.",
        options: { bullet: true, breakLine: true, paraSpaceAfter: 7 },
      },
      {
        text: 'Generic news alerts leave a wide "last-mile gap": teams still spend hours verifying sources and drafting emails, decks, and memos.',
        options: { bullet: true },
      },
    ],
    {
      x: 0.82,
      y: 2.34,
      w: 5.26,
      h: 1.68,
      fontFace: FONT_BODY,
      fontSize: 12.2,
      color: C.body,
      margin: 0,
      valign: "top",
    }
  );

  // Center transition arrow
  addRightArrow(slide, 6.46, 2.58, 0.42, 0.42, C.teal);

  // Contrast Card Right: Persistent, Proactive Agents
  addTopBarCard(slide, {
    x: 7.01,
    y: 1.44,
    w: 5.74,
    h: 2.7,
    accent: C.teal,
    fill: C.tintTeal,
  });
  slide.addText("THE FRONTIER SHIFT · OUTSIDE-IN & PROACTIVE", {
    x: 7.25,
    y: 1.64,
    w: 5.26,
    h: 0.24,
    fontFace: FONT_HEAD,
    fontSize: 9.5,
    bold: true,
    charSpacing: 1.2,
    color: C.aqua,
    margin: 0,
  });
  slide.addText("Persistent, Proactive Enterprise Agents", {
    x: 7.25,
    y: 1.9,
    w: 5.26,
    h: 0.34,
    fontFace: FONT_HEAD,
    fontSize: 17,
    bold: true,
    color: C.white,
    margin: 0,
  });
  slide.addText(
    [
      {
        text: "Scheduled daily and weekly sweeps watch curated external sources anchored strictly to Owner Goals.",
        options: { bullet: true, breakLine: true, paraSpaceAfter: 7 },
      },
      {
        text: "Strictly offline synthesis and action drafting ground every claim in verified citations — zero web hallucination.",
        options: { bullet: true, breakLine: true, paraSpaceAfter: 7 },
      },
      {
        text: "Role-specific .pptx, .docx, .eml, and .ics work products wait ready for one-click approval before the 9 a.m. meeting.",
        options: { bullet: true },
      },
    ],
    {
      x: 7.25,
      y: 2.34,
      w: 5.26,
      h: 1.68,
      fontFace: FONT_BODY,
      fontSize: 12.2,
      color: C.body,
      margin: 0,
      valign: "top",
    }
  );

  // 3 Sharp Executive Proof Points
  const proofs = [
    {
      accent: C.cerulean,
      head: "Close the Last Mile to Action",
      body: "Turn verified external shifts straight into ready-to-approve .pptx decks, .docx memos, .eml replies, and conflict-free .ics invites.",
    },
    {
      accent: C.teal,
      head: "Frontier Firm Operating Model",
      body: "Realizes Microsoft's human-led, agent-operated operating rhythm on repeatable, private Azure production infrastructure.",
    },
    {
      accent: C.indigo,
      head: "HITL by Design — Zero Rogue Sends",
      body: "Every prepared action stages in Awaiting Approval. Nothing sends, posts, or books until a human reviews, edits, or approves.",
    },
  ];
  proofs.forEach((pf, i) => {
    addLeftBarCard(slide, {
      x: 0.58 + i * 4.14,
      y: 4.38,
      w: 3.88,
      h: 1.44,
      accent: pf.accent,
      fill: C.card,
      heading: pf.head,
      body: pf.body,
      headingSize: 13.5,
      bodySize: 11.5,
    });
  });

  // 2026 Microsoft Terminology Clarification Strip
  slide.addShape(pres.shapes.RECTANGLE, {
    x: 0.58,
    y: 6.04,
    w: 12.17,
    h: 0.84,
    fill: { color: C.deep },
    line: { color: C.border, width: 1 },
  });
  slide.addShape(pres.shapes.RECTANGLE, {
    x: 0.58,
    y: 6.04,
    w: 0.08,
    h: 0.84,
    fill: { color: C.glacier },
    line: { color: C.glacier, width: 0 },
  });
  slide.addText(
    [
      {
        text: "Microsoft 2026 Naming Precision: ",
        options: { bold: true, color: C.glacier },
      },
      {
        text: "We frame this architecture as ",
        options: { color: C.body },
      },
      {
        text: "Persistent, Proactive Agents ",
        options: { bold: true, color: C.white },
      },
      {
        text: "(human-led, agent-operated · HITL by design) — staying clearly distinct from Microsoft's three specific Autopilot products: ",
        options: { color: C.body },
      },
      {
        text: "Foundry Autopilot",
        options: { bold: true, color: C.white },
      },
      {
        text: " (named organizational Hosted Agent blueprint; our stack is a direct on-ramp), ",
        options: { color: C.body },
      },
      {
        text: "Copilot Autopilot",
        options: { bold: true, color: C.white },
      },
      {
        text: " (personal cloud agent), and ",
        options: { color: C.body },
      },
      {
        text: "Windows Autopilot",
        options: { bold: true, color: C.white },
      },
      {
        text: " (device MDM).",
        options: { color: C.body },
      },
    ],
    {
      x: 0.82,
      y: 6.1,
      w: 11.78,
      h: 0.72,
      fontFace: FONT_BODY,
      fontSize: 10.5,
      margin: 0,
      valign: "middle",
      lineSpacingMultiple: 1.15,
    }
  );

  slide.addNotes(
    "Frame the executive business problem before showing architecture. Leaders are drowning in inside-out metrics and noisy alerts while reactive chatbots wait for prompts. Highlight the last-mile leap from reading a summary to opening a verified, ready-to-approve email, proposal, or slide deck — and clarify Microsoft's 2026 terminology cleanly so nobody conflates general proactive agents with Foundry, Copilot, or Windows Autopilot."
  );
}

// =============================================================================
// SLIDE 3 — BUILT TO SELL EVERY ROOM (VALUE BY STAKEHOLDER)
// =============================================================================
{
  const slide = initSlide(3);
  addHeader(
    slide,
    "02 · STAKEHOLDER VALUE",
    "Built to Sell Every Room — Value by Stakeholder",
    { accent: C.cerulean, pillFill: C.tintBlue, pillText: C.glacier, pillW: 2.75 }
  );

  const roles = [
    {
      accent: C.cerulean,
      pillFill: C.tintBlue,
      pillText: C.glacier,
      role: "Executives",
      sub: "CIO · COO · Line-of-Business Leaders",
      tag: "DECISION-READY BEFORE 9 A.M.",
      points: [
        {
          lead: "Proactive Morning Readiness: ",
          desc: "Calm daily briefs, weekly executive audio, and role-tailored drafts prepared before 9 a.m. standups.",
        },
        {
          lead: "Boardroom-Grade Auditability: ",
          desc: "Every factual claim traces to a primary trusted source quoted by the agent — zero ungrounded hand-waving.",
        },
        {
          lead: "Zero Public IPs & Zero Exemptions: ",
          desc: "Private Azure deployment with mandatory Entra ID auth and strict human approval gates.",
        },
      ],
    },
    {
      accent: C.teal,
      pillFill: C.tintTeal,
      pillText: C.aqua,
      role: "Product Managers",
      sub: "Product · Strategy · Business Owners",
      tag: "REAL ARTIFACTS · 1-TURN STEERING",
      points: [
        {
          lead: "Four Depths + Weekly Audio: ",
          desc: "One verified base rendered as 2 Sentences, 2 Paragraphs, 2 Pages, References, and a 6-voice HD podcast.",
        },
        {
          lead: "Real M365 Deliverables: ",
          desc: "Offline .pptx, .docx, .eml, .ics, Teams & SharePoint drafts with live inline-edit binary regeneration.",
        },
        {
          lead: "Zero Prompt Surgery or Redeploys: ",
          desc: "Steer coverage or tone in one plain-English note; conflict-checked live addendums take effect immediately.",
        },
      ],
    },
    {
      accent: C.indigo,
      pillFill: C.tintIndigo,
      pillText: C.lavender,
      role: "Architects & Security",
      sub: "Solution Architects · Cloud · InfoSec",
      tag: "SERVER-SIDE CONTROL · NATIVE FOUNDRY",
      points: [
        {
          lead: "Hard Server-Side Envelopes: ",
          desc: "Single-unit ticks (≤ 1/run), 300s leases, zero-token idle no-ops, backoff, and 3-strike quarantine in code.",
        },
        {
          lead: "Code Validators Before LLM Eval: ",
          desc: "Deterministic Python floors enforce citations, valid contacts, and free slots before Decision-1.1 grades.",
        },
        {
          lead: "Native Microsoft Foundry Stack: ",
          desc: "6 GA MAF Hosted Agents + 5 Foundry Routines, 100% Managed Identity RBAC, and AMPLS tracing.",
        },
      ],
    },
  ];

  roles.forEach((r, idx) => {
    const x = 0.58 + idx * 4.14;
    const w = 3.88;
    addTopBarCard(slide, {
      x,
      y: 1.46,
      w,
      h: 4.7,
      accent: r.accent,
      fill: C.card,
      barH: 0.1,
    });

    slide.addText(r.role, {
      x: x + 0.22,
      y: 1.72,
      w: w - 0.44,
      h: 0.38,
      fontFace: FONT_HEAD,
      fontSize: 19,
      bold: true,
      color: C.white,
      margin: 0,
    });
    slide.addText(r.sub, {
      x: x + 0.22,
      y: 2.12,
      w: w - 0.44,
      h: 0.26,
      fontFace: FONT_BODY,
      fontSize: 11,
      color: C.muted,
      margin: 0,
    });

    addPill(slide, r.tag, {
      x: x + 0.22,
      y: 2.48,
      w: w - 0.44,
      h: 0.3,
      fill: r.pillFill,
      border: r.accent,
      textColor: r.pillText,
      fontSize: 8.5,
    });

    let py = 2.94;
    r.points.forEach((pt, pIdx) => {
      slide.addShape(pres.shapes.OVAL, {
        x: x + 0.24,
        y: py + 0.08,
        w: 0.1,
        h: 0.1,
        fill: { color: r.accent },
        line: { color: r.accent, width: 0 },
      });
      slide.addText(
        [
          { text: pt.lead, options: { bold: true, color: C.white } },
          { text: pt.desc, options: { color: C.body } },
        ],
        {
          x: x + 0.44,
          y: py,
          w: w - 0.66,
          h: 0.98,
          fontFace: FONT_BODY,
          fontSize: 11.8,
          margin: 0,
          valign: "top",
          lineSpacingMultiple: 1.16,
        }
      );
      if (pIdx < r.points.length - 1) {
        slide.addShape(pres.shapes.LINE, {
          x: x + 0.22,
          y: py + 1.0,
          w: w - 0.44,
          h: 0,
          line: { color: C.border, width: 0.75 },
        });
      }
      py += 1.08;
    });
  });

  // Bottom unifying banner
  slide.addShape(pres.shapes.RECTANGLE, {
    x: 0.58,
    y: 6.34,
    w: 12.17,
    h: 0.54,
    fill: { color: C.tintBlue },
    line: { color: C.cerulean, width: 1 },
  });
  slide.addText(
    "One production codebase, three clean layers — adopt the entire stack or lift any single pattern into your own domain.",
    {
      x: 0.78,
      y: 6.36,
      w: 11.77,
      h: 0.5,
      fontFace: FONT_HEAD,
      fontSize: 13.5,
      bold: true,
      color: C.white,
      align: "center",
      valign: "middle",
      margin: 0,
    }
  );

  slide.addNotes(
    "Use this slide to align multi-disciplinary customer rooms. Executives see decision-ready work with verifiable provenance and zero policy exemptions. Product Managers see progressive depth, real M365 binary artifacts, and single-turn owner steering. Solution Architects and Security teams see hard server-side envelopes, deterministic code floors ahead of LLM evaluation, and native Microsoft Foundry hosting."
  );
}

// =============================================================================
// SLIDE 4 — THE ELEVATOR-PITCH EYEFUL (ALL 3 PATTERNS IN ONE VIEW)
// =============================================================================
{
  const slide = initSlide(4);

  // Compact single-row header with generous >=0.32" pill-to-title breathing room
  addPill(slide, "03 · ELEVATOR-PITCH OVERVIEW", {
    x: 0.58,
    y: 0.34,
    w: 2.9,
    h: 0.34,
    fill: C.tintBlue,
    border: C.cerulean,
    textColor: C.glacier,
    fontSize: 9,
  });
  slide.addText("The Three-Layer Pattern Stack in One View", {
    x: 3.8,
    y: 0.3,
    w: 8.95,
    h: 0.42,
    fontFace: FONT_HEAD,
    fontSize: 25,
    bold: true,
    color: C.white,
    margin: 0,
    valign: "middle",
  });

  // Large crisp centerpiece (exact 3:2 ratio -> >=0.24" top gap, >=0.28" bottom gap)
  addFramedImage(slide, IMG.elevator, {
    x: 0.58,
    y: 0.96,
    w: 12.17,
    h: 4.94,
    pad: 0.06,
    frameFill: C.bg,
    frameBorder: C.borderBright,
    borderWidth: 1.2,
    altText:
      "Three-layer elevator pitch diagram: Outside-in Insights to Action, Bounded Autonomy, and Private Foundry Stock-and-Loop",
  });

  // Slim 3-pill bottom takeaway bar with >=0.21" clear breathing room on each side of both arrows
  const takeaways = [
    {
      x: 0.58,
      w: 3.58,
      accent: C.cerulean,
      fill: C.tintBlue,
      title: "1. Business Value",
      text: "External signal → verified briefs & actions",
      titleColor: C.glacier,
    },
    {
      x: 4.875,
      w: 3.58,
      accent: C.teal,
      fill: C.tintTeal,
      title: "2. Technical Control",
      text: "Hard envelopes, offline gates & 3 loops",
      titleColor: C.aqua,
    },
    {
      x: 9.17,
      w: 3.58,
      accent: C.indigo,
      fill: C.tintIndigo,
      title: "3. Foundry Realization",
      text: "6 MAF Hosted Agents · 5 Routines · Zero IPs",
      titleColor: C.lavender,
    },
  ];
  takeaways.forEach((tk, idx) => {
    slide.addShape(pres.shapes.ROUNDED_RECTANGLE, {
      x: tk.x,
      y: 6.2,
      w: tk.w,
      h: 0.64,
      rectRadius: 0.25,
      fill: { color: tk.fill },
      line: { color: tk.accent, width: 1.2 },
    });
    slide.addText(
      [
        { text: `${tk.title}  `, options: { bold: true, color: tk.titleColor } },
        { text: `\n${tk.text}`, options: { color: C.body, fontSize: 10.2 } },
      ],
      {
        x: tk.x + 0.16,
        y: 6.24,
        w: tk.w - 0.32,
        h: 0.56,
        fontFace: FONT_BODY,
        fontSize: 11.5,
        margin: 0,
        valign: "middle",
        lineSpacingMultiple: 1.1,
      }
    );
    if (idx < 2) {
      addRightArrow(
        slide,
        tk.x + tk.w + 0.22,
        6.39,
        0.28,
        0.26,
        idx === 0 ? C.cerulean : C.teal
      );
    }
  });

  slide.addNotes(
    "Pause here — this is the single slide executives photograph. Top row: Business Pattern (Outside-in Insights to Action) shows how signals become verified briefs and role-specific prepared deliverables behind human approval. Middle row: Technical Pattern (Bounded Autonomy) enforces server-side envelopes, offline synthesis/drafting, two-stage gates, and three nested loops. Bottom row: Private Foundry Stock-and-Loop realizes both natively on Microsoft Foundry and private Azure."
  );
}

// =============================================================================
// SLIDE 5 — PATTERN 1 (BUSINESS): OUTSIDE-IN INSIGHTS TO ACTION
// =============================================================================
{
  const slide = initSlide(5);
  addHeader(
    slide,
    "04 · PATTERN 1 — BUSINESS",
    "Outside-in Insights to Action: Signal to Role-Ready Work",
    { accent: C.cerulean, pillFill: C.tintBlue, pillText: C.glacier, pillW: 2.95 }
  );

  // Left ~63%: exact 3:2 infographic (top-aligned so right column aligns flush top & bottom)
  const bizFig = addFramedImage(slide, IMG.business, {
    x: 0.58,
    y: 1.44,
    w: 7.72,
    h: 5.28,
    pad: 0.06,
    frameFill: C.bg,
    frameBorder: C.borderBright,
    borderWidth: 1.2,
    alignY: "top",
    altText: "Business Pattern: Outside-in Insights to Action workflow diagram",
  });
  const bizBottom = bizFig.frameY + bizFig.frameH;

  // Right executive narrative column — top & bottom edges locked flush with left diagram frame
  const rx = 8.54;
  const rw = 4.21;

  addLeftBarCard(slide, {
    x: rx,
    y: bizFig.frameY,
    w: rw,
    h: 1.08,
    accent: C.cerulean,
    fill: C.card,
    heading: "Goals, Curated Trust & Daily Sweep",
    body: "Owner business goals and vetted trusted domains scope daily Web IQ sweeps — filtering press noise before anything enters storage.",
    headingSize: 13,
    bodySize: 11,
  });

  addLeftBarCard(slide, {
    x: rx,
    y: bizFig.frameY + 1.22,
    w: rw,
    h: 1.12,
    accent: C.teal,
    fill: C.card,
    heading: "Offline Synthesis, 4 Depths & Audio",
    body: "Strictly offline synthesis links prior-story continuity and publishes 2 Sentences, 2 Paragraphs, 2 Pages, References, plus a weekly HD podcast.",
    headingSize: 13,
    bodySize: 11,
  });

  // Persona Action spotlight card (Crestline Specialty Insurance) — bottom flush with bizBottom
  const personaY = bizFig.frameY + 2.48;
  addTopBarCard(slide, {
    x: rx,
    y: personaY,
    w: rw,
    h: bizBottom - personaY,
    accent: C.cerulean,
    fill: C.tintBlue,
    barH: 0.08,
  });

  slide.addText("ROLE-SPECIFIC PREPARED ACTIONS", {
    x: rx + 0.18,
    y: personaY + 0.16,
    w: rw - 0.36,
    h: 0.22,
    fontFace: FONT_HEAD,
    fontSize: 9,
    bold: true,
    charSpacing: 1.1,
    color: C.glacier,
    margin: 0,
  });
  slide.addText("Crestline Specialty Insurance (3 Personas)", {
    x: rx + 0.18,
    y: personaY + 0.38,
    w: rw - 0.36,
    h: 0.28,
    fontFace: FONT_HEAD,
    fontSize: 13.5,
    bold: true,
    color: C.white,
    margin: 0,
  });

  const personas = [
    {
      name: "Elena Vance",
      role: "Commercial Sales",
      work: "Account .eml replies, renewal .pptx & .docx.",
      col: C.glacier,
    },
    {
      name: "Marcus Thorne, FCAS",
      role: "Actuarial & Risk",
      work: "Rate memos, exposure .pptx & review .ics.",
      col: C.aqua,
    },
    {
      name: "Priya Nair, JD",
      role: "Regulatory Counsel",
      work: "Compliance advisories, SharePoint & Teams.",
      col: C.lavender,
    },
  ];
  personas.forEach((p, idx) => {
    const py = personaY + 0.76 + idx * 0.6;
    slide.addShape(pres.shapes.RECTANGLE, {
      x: rx + 0.18,
      y: py + 0.04,
      w: 0.06,
      h: 0.44,
      fill: { color: p.col },
      line: { color: p.col, width: 0 },
    });
    slide.addText(
      [
        { text: `${p.name} `, options: { bold: true, color: C.white } },
        { text: `· ${p.role}\n`, options: { bold: true, color: p.col, fontSize: 10.3 } },
        { text: p.work, options: { color: C.body, fontSize: 10.5 } },
      ],
      {
        x: rx + 0.32,
        y: py,
        w: rw - 0.48,
        h: 0.52,
        fontFace: FONT_BODY,
        fontSize: 11,
        margin: 0,
        valign: "top",
        lineSpacingMultiple: 1.12,
      }
    );
  });

  slide.addNotes(
    "Walk Pattern 1 left to right. Owner goals and curated trusted domains anchor the daily sweep. Offline synthesis turns verified facts into four progressive reading depths plus a weekly HD audio briefing. Finally, the same verified shift branches into role-specific prepared actions for Crestline Specialty Insurance's three personas — Elena Vance (Commercial Sales), Marcus Thorne FCAS (Actuarial & Risk), and Priya Nair JD (Regulatory Counsel) — all waiting for human approval."
  );
}

// =============================================================================
// SLIDE 6 — LIVE PROOF #1: SIGNAL TO CLAIM-VERIFIED INTELLIGENCE
// =============================================================================
{
  const slide = initSlide(6);
  addHeader(
    slide,
    "05 · LIVE PROOF #1 — VERIFIED INTELLIGENCE",
    "Live Proof: From Daily Signal to Claim-Verified Attribution",
    { accent: C.cerulean, pillFill: C.tintBlue, pillText: C.glacier, pillW: 3.9 }
  );

  // Left Column: 03-todays-news-light-mode-live.jpg (1460x1326, ratio=1.1011)
  const newsPlaced = addFramedImage(slide, IMG.news, {
    x: 0.58,
    y: 1.8,
    w: 5.9,
    h: 3.98,
    pad: 0.06,
    frameFill: C.card,
    frameBorder: C.cerulean,
    borderWidth: 1.2,
    altText: "Live Today's News view showing NFIP Top Story and Actions Already Taken counters",
  });

  addPill(slide, "1 · TODAY'S NEWS & PROACTIVE ACTION COUNTERS", {
    x: newsPlaced.frameX,
    y: 1.38,
    w: newsPlaced.frameW,
    h: 0.26,
    fill: C.tintBlue,
    border: C.cerulean,
    textColor: C.glacier,
    fontSize: 8.5,
  });

  addLeftBarCard(slide, {
    x: 0.58,
    y: 6.02,
    w: 5.9,
    h: 0.88,
    accent: C.cerulean,
    fill: C.card,
    heading: "NFIP Top Story (84/100 Breadth) + Live Action Counts",
    body: "Shows Actions Already Taken (14) globally and per-story (3), alongside 4 depth tabs (2s · 2p · 2pg · References).",
    headingSize: 12,
    bodySize: 10.8,
  });

  // Right Column: 07-article-references-attribution.jpg (1452x1299, ratio=1.1178)
  const refsPlaced = addFramedImage(slide, IMG.refs, {
    x: 6.85,
    y: 1.8,
    w: 5.9,
    h: 3.98,
    pad: 0.06,
    frameFill: C.card,
    frameBorder: C.teal,
    borderWidth: 1.2,
    altText: "Live References tab showing claim-level C1/C2 quotes and Foundry IQ connections",
  });

  addPill(slide, "2 · CLAIM-LEVEL REFERENCES & FOUNDRY IQ LINEAGE", {
    x: refsPlaced.frameX,
    y: 1.38,
    w: refsPlaced.frameW,
    h: 0.26,
    fill: C.tintTeal,
    border: C.teal,
    textColor: C.aqua,
    fontSize: 8.5,
  });

  addLeftBarCard(slide, {
    x: 6.85,
    y: 6.02,
    w: 5.9,
    h: 0.88,
    accent: C.teal,
    fill: C.card,
    heading: "Claim-Level Citations ('quoted by agent from source')",
    body: "Every factual claim (C1–C21) links to its primary trusted URL with transparent quote attribution and offline Foundry IQ prior-story links.",
    headingSize: 12,
    bodySize: 10.8,
  });

  slide.addNotes(
    "Show live proof from production Azure. On the left, Today's News ranks the signed NFIP extension through March 19, 2027 as Top Story (84/100 Breadth), already linked to 3 prepared persona actions (14 across the workspace). On the right, clicking References reveals claim-level citations transparently marked 'quoted by agent from source' plus offline Foundry IQ connections to prior NFIP stories."
  );
}

// =============================================================================
// SLIDE 7 — LIVE PROOF #2: PROACTIVE PREPARED ACTIONS & M365 CONTEXT
// =============================================================================
{
  const slide = initSlide(7);
  addHeader(
    slide,
    "06 · LIVE PROOF #2 — ACTIONS ALREADY TAKEN",
    "From Inbox Context to Verified Ready-to-Send Draft",
    { accent: C.teal, pillFill: C.tintTeal, pillText: C.aqua, pillW: 4.05 }
  );

  // Left Column: Elena's M365 Outlook Inbox (10: 1460x1096, ratio=1.3321)
  const leftShot = addFramedImage(slide, IMG.inbox, {
    x: 0.58,
    y: 1.78,
    w: 5.64,
    h: 3.94,
    pad: 0.06,
    frameFill: C.card,
    frameBorder: C.cerulean,
    borderWidth: 1.2,
    alignX: "left",
    alignY: "top",
    altText: "Elena Vance Outlook inbox showing Harborline CFO Gulf warehouse flood deductible gap email",
  });

  addPill(slide, "1 · ELENA'S LIVE M365 OUTLOOK CONTEXT", {
    x: leftShot.frameX,
    y: 1.36,
    w: leftShot.frameW,
    h: 0.26,
    fill: C.tintBlue,
    border: C.cerulean,
    textColor: C.glacier,
    fontSize: 8.5,
  });

  // Right Column: Prepared Decision-1.1 Verified Draft (09: 1460x1514, ratio=0.9643)
  const rightShot = addFramedImage(slide, IMG.actionDraft, {
    x: 7.66,
    y: 1.78,
    w: 5.09,
    h: 5.1,
    pad: 0.06,
    frameFill: C.card,
    frameBorder: C.teal,
    borderWidth: 1.4,
    alignX: "right",
    alignY: "top",
    altText:
      "ActionAgent Decision-1.1 Verified Outlook email draft replying to Harborline Logistics with C1 citation and Approve, Edit, Dismiss controls",
  });

  addPill(slide, "2 · DECISION-1.1 VERIFIED DRAFT (HITL GATE)", {
    x: rightShot.frameX,
    y: 1.36,
    w: rightShot.frameW,
    h: 0.26,
    fill: C.tintTeal,
    border: C.teal,
    textColor: C.aqua,
    fontSize: 8.5,
  });

  // Offline M365 Artifact Suite callout — strictly locked to leftShot.frameX & leftShot.frameW, bottom flush with rightShot
  const leftCardY = leftShot.frameY + leftShot.frameH + 0.16;
  const rightBottom = rightShot.frameY + rightShot.frameH;
  addLeftBarCard(slide, {
    x: leftShot.frameX,
    y: leftCardY,
    w: leftShot.frameW,
    h: rightBottom - leftCardY,
    accent: C.teal,
    fill: C.tintTeal,
    heading: "Full Offline M365 Work-Product Suite",
    body: "Reads Outlook, Teams, Calendar & SharePoint offline to generate .eml drafts (with attachments), .pptx decks, .docx memos, conflict-free .ics invites, Teams .md & SharePoint .html.",
    headingSize: 11.8,
    bodySize: 10.1,
  });

  // Center bridge centered cleanly in the open corridor between leftShot and rightShot
  const corridorLeft = leftShot.frameX + leftShot.frameW;
  const corridorRight = rightShot.frameX;
  const corridorMid = (corridorLeft + corridorRight) / 2;

  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, {
    x: corridorMid - 0.66,
    y: 3.04,
    w: 1.32,
    h: 0.56,
    rectRadius: 0.2,
    fill: { color: C.tintTeal },
    line: { color: C.teal, width: 1.1 },
  });
  slide.addText("OFFLINE\nACTION AGENT", {
    x: corridorMid - 0.66,
    y: 3.06,
    w: 1.32,
    h: 0.52,
    fontFace: FONT_HEAD,
    fontSize: 8.5,
    bold: true,
    color: C.aqua,
    align: "center",
    valign: "middle",
    margin: 0,
  });
  addRightArrow(slide, corridorMid - 0.44, 3.74, 0.88, 0.44, C.teal);
  slide.addText("NFIP Signal\n+ C1 Citation", {
    x: corridorMid - 0.72,
    y: 4.3,
    w: 1.44,
    h: 0.48,
    fontFace: FONT_HEAD,
    fontSize: 9.5,
    bold: true,
    color: C.body,
    align: "center",
    valign: "top",
    margin: 0,
  });

  slide.addNotes(
    "This is the 'aha' moment for every customer room — the exact continuous NFIP to Harborline Logistics thread. Left: Harborline's CFO emailed Elena Vance about their $500K primary NFIP limit and Gulf warehouse flood deductible gap. Right: when the NFIP extension brief published, the strictly offline Action Agent matched the signal to Elena's Outlook, Teams, and Calendar context and prepared a Decision-1.1 Verified Outlook .eml reply citing C1, distinguishing the federal funding deadline from policy expiration, with Download .eml, Approve & Send, Edit Draft, and Dismiss. Nothing sends until Elena clicks Approve."
  );
}

// =============================================================================
// SLIDE 8 — PATTERN 2 (TECHNICAL): BOUNDED AUTONOMY
// =============================================================================
{
  const slide = initSlide(8);
  addHeader(
    slide,
    "07 · PATTERN 2 — TECHNICAL",
    "Bounded Autonomy: Server-Side Grants, Not Wishful Prompts",
    { accent: C.teal, pillFill: C.tintTeal, pillText: C.aqua, pillW: 2.95 }
  );

  // Left ~63%: exact 3:2 infographic (top-aligned so right column aligns flush top & bottom)
  const techFig = addFramedImage(slide, IMG.technical, {
    x: 0.58,
    y: 1.44,
    w: 7.72,
    h: 5.28,
    pad: 0.06,
    frameFill: C.bg,
    frameBorder: C.borderBright,
    borderWidth: 1.2,
    alignY: "top",
    altText: "Technical Pattern: Bounded Autonomy architecture diagram",
  });
  const techBottom = techFig.frameY + techFig.frameH;

  // Right technical narrative stack — top & bottom locked flush with left diagram frame
  const rx = 8.54;
  const rw = 4.21;
  const c1Y = techFig.frameY;
  const c2Y = c1Y + 1.36;
  const c3Y = c2Y + 1.32;
  const c4Y = c3Y + 1.28;
  const cards = [
    {
      y: c1Y,
      h: 1.22,
      accent: C.teal,
      head: "Hard Server-Side Envelopes",
      body: "Code caps ≤ 1 unit/run, holds 300s leases, exits with zero LLM tokens when idle, backs off (15→60→240m) & quarantines after 3 strikes.",
    },
    {
      y: c2Y,
      h: 1.18,
      accent: C.cerulean,
      head: "Dual Offline Isolation",
      body: "Both Research Author (synthesis) and Action Agent (drafting) execute strictly offline with zero web tools — preventing hallucinated external claims.",
    },
    {
      y: c3Y,
      h: 1.14,
      accent: C.indigo,
      head: "Durable Atomic Stocks",
      body: "ETag compare-and-swap (update_json), round-robin persona fairness, and bounded retention prevent concurrency races and backlog jams.",
    },
    {
      y: c4Y,
      h: techBottom - c4Y,
      accent: C.aqua,
      head: "HITL-by-Design Commits",
      body: "Prepared drafts stage in Awaiting Approval; inline human edits atomically regenerate binary artifacts before explicit approval commits live.",
    },
  ];

  cards.forEach((cd) => {
    addLeftBarCard(slide, {
      x: rx,
      y: cd.y,
      w: rw,
      h: cd.h,
      accent: cd.accent,
      fill: C.card,
      heading: cd.head,
      body: cd.body,
      headingSize: 13,
      bodySize: 11,
    });
  });

  slide.addNotes(
    "Explain why unattended proactive agents fail without Bounded Autonomy: 'prompt-and-pray' at 92% reliability guarantees a trust incident over hundreds of monthly ticks. Hard runtime envelopes in server code enforce single-unit throughput, 300s leases, zero-token idle no-ops, exponential backoff, 3-strike quarantine, strict offline isolation for BOTH synthesis and action drafting, and explicit HITL commit boundaries."
  );
}

// =============================================================================
// SLIDE 9 — TWO-STAGE QUALITY GATE & THREE NESTED FEEDBACK LOOPS
// =============================================================================
{
  const slide = initSlide(9);
  addHeader(
    slide,
    "08 · QUALITY GATES & CONTROL LOOPS",
    "Two-Stage Quality Gate & Three Nested Feedback Loops",
    { accent: C.teal, pillFill: C.tintTeal, pillText: C.aqua, pillW: 3.5 }
  );

  // TOP ZONE: Native Two-Stage Quality Gate Pipeline Diagram
  slide.addShape(pres.shapes.RECTANGLE, {
    x: 0.58,
    y: 1.36,
    w: 12.17,
    h: 2.58,
    fill: { color: C.deep },
    line: { color: C.teal, width: 1.2, dashType: "dash" },
  });
  slide.addText(
    "TWO-STAGE QUALITY GATE  ·  DETERMINISTIC PYTHON CODE FLOORS RUN BEFORE LLM EVALUATION",
    {
      x: 0.78,
      y: 1.46,
      w: 11.77,
      h: 0.22,
      fontFace: FONT_HEAD,
      fontSize: 9.5,
      bold: true,
      charSpacing: 1.1,
      color: C.aqua,
      margin: 0,
    }
  );

  // Node 1: Offline Draft (uniform valign: "top")
  addTopBarCard(slide, {
    x: 0.78,
    y: 1.78,
    w: 2.18,
    h: 1.6,
    accent: C.cerulean,
    fill: C.card,
    barH: 0.06,
    shadow: false,
  });
  slide.addText("Offline Author", {
    x: 0.92,
    y: 1.92,
    w: 1.9,
    h: 0.26,
    fontFace: FONT_HEAD,
    fontSize: 12.5,
    bold: true,
    color: C.white,
    margin: 0,
    valign: "top",
  });
  slide.addText(
    "Research Author or Action Agent (gpt-6.2-sol) drafts brief or role action strictly offline from Evidence Ledger.",
    {
      x: 0.92,
      y: 2.24,
      w: 1.9,
      h: 1.04,
      fontFace: FONT_BODY,
      fontSize: 10,
      color: C.body,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.18,
    }
  );

  addRightArrow(slide, 3.04, 2.45, 0.3, 0.26, C.cerulean);

  // Node 2: Stage 1 Code Validators (inline bullets — zero oversized PowerPoint hanging indent!)
  addTopBarCard(slide, {
    x: 3.42,
    y: 1.78,
    w: 3.66,
    h: 1.6,
    accent: C.teal,
    fill: C.tintTeal,
    barH: 0.06,
    shadow: false,
  });
  slide.addText("Stage 1 · Deterministic Python Validators", {
    x: 3.58,
    y: 1.92,
    w: 3.36,
    h: 0.26,
    fontFace: FONT_HEAD,
    fontSize: 12.5,
    bold: true,
    color: C.aqua,
    margin: 0,
    valign: "top",
  });
  slide.addText(
    [
      { text: "• ", options: { bold: true, color: C.aqua } },
      {
        text: "citation_validator.py: claim → evidence ID → URL",
        options: { color: C.body, breakLine: true, paraSpaceAfter: 5 },
      },
      { text: "• ", options: { bold: true, color: C.aqua } },
      {
        text: "action_validator.py: IDs, contacts, free slots, zero demo words",
        options: { color: C.body, breakLine: true, paraSpaceAfter: 5 },
      },
      { text: "• ", options: { bold: true, color: C.aqua } },
      {
        text: "5-gram shingle floor (≥ 45% high / ≥ 22% medium)",
        options: { color: C.body },
      },
    ],
    {
      x: 3.58,
      y: 2.24,
      w: 3.36,
      h: 1.04,
      fontFace: FONT_BODY,
      fontSize: 9.8,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.16,
    }
  );

  addRightArrow(slide, 7.16, 2.45, 0.3, 0.26, C.teal);

  // Node 3: Stage 2 Independent Decision Model (uniform valign: "top")
  addTopBarCard(slide, {
    x: 7.54,
    y: 1.78,
    w: 2.74,
    h: 1.6,
    accent: C.indigo,
    fill: C.tintIndigo,
    barH: 0.06,
    shadow: false,
  });
  slide.addText("Stage 2 · Independent Eval", {
    x: 7.7,
    y: 1.92,
    w: 2.44,
    h: 0.26,
    fontFace: FONT_HEAD,
    fontSize: 12.5,
    bold: true,
    color: C.lavender,
    margin: 0,
    valign: "top",
  });
  slide.addText(
    "Microsoft-Decision-1.1 grades binary criteria: Owner Goals, persona mandate, HITL draft framing, and live addendums (zero self-grading bias).",
    {
      x: 7.7,
      y: 2.24,
      w: 2.44,
      h: 1.04,
      fontFace: FONT_BODY,
      fontSize: 10,
      color: C.body,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.18,
    }
  );

  addRightArrow(slide, 10.36, 2.45, 0.3, 0.26, C.indigo);

  // Node 4: Durable Stock / HITL Gate (uniform valign: "top")
  addTopBarCard(slide, {
    x: 10.74,
    y: 1.78,
    w: 1.82,
    h: 1.6,
    accent: C.glacier,
    fill: C.tintBlue,
    barH: 0.06,
    shadow: false,
  });
  slide.addText("Verified Output", {
    x: 10.86,
    y: 1.92,
    w: 1.58,
    h: 0.26,
    fontFace: FONT_HEAD,
    fontSize: 12.5,
    bold: true,
    color: C.white,
    margin: 0,
    valign: "top",
  });
  slide.addText(
    "Atomic Blob publish for briefs, or Awaiting Approval HITL queue for actions.",
    {
      x: 10.86,
      y: 2.24,
      w: 1.58,
      h: 1.04,
      fontFace: FONT_BODY,
      fontSize: 10,
      color: C.body,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.18,
    }
  );

  // Clean >=0.18" top (3.56-3.38=0.18) and >=0.18" bottom (3.94-3.76=0.18) margins
  slide.addText(
    "FAIL-CLOSED RULE: Any Stage 1 rejection bounces directly back to the author without burning a Decision-1.1 call.",
    {
      x: 0.78,
      y: 3.56,
      w: 11.77,
      h: 0.2,
      fontFace: FONT_HEAD,
      fontSize: 9.5,
      bold: true,
      color: C.muted,
      margin: 0,
      valign: "middle",
    }
  );

  // BOTTOM ZONE: Three Nested Feedback Loops
  const loops = [
    {
      accent: C.teal,
      pillFill: C.tintTeal,
      pillText: C.aqua,
      kicker: "LOOP 1 · SECONDS TO MINUTES",
      title: "Inner 4-Cycle Fail-Closed Repair",
      bullets: [
        "Exact validator or Decision-1.1 critique returns to the scoped workflow for targeted fixes.",
        "Hard ceiling of 4 evaluation cycles (max_revisions=3) prevents silent token spirals.",
        "Unresolved drafts never publish — enter 15m → 60m → 240m backoff toward 3-strike quarantine.",
      ],
    },
    {
      accent: C.indigo,
      pillFill: C.tintIndigo,
      pillText: C.lavender,
      kicker: "LOOP 2 · DAYS TO WEEKS",
      title: "11/20 Eval-Trend Self-Adaptation",
      bullets: [
        "Tracks normalized critique themes across a 20-run window (1 vote/theme/run avoids retry skew).",
        "Triggers at ≥ 11/20 runs outside a 10-run anti-oscillation cooldown; caps at 20 active rules/agent.",
        "Synthesizes one conflict-checked live addendum with an owner alert and 1-click Acknowledge / Revert.",
      ],
    },
    {
      accent: C.cerulean,
      pillFill: C.tintBlue,
      pillText: C.glacier,
      kicker: "LOOP 3 · ONGOING · EVENT-DRIVEN",
      title: "1-Turn Steering & HITL Commits",
      bullets: [
        "Business owners steer any brief, trusted site, podcast, or prepared action in one plain-English turn.",
        "Feedback Provider checks goal alignment & conflicts, persists an auditable rule, and explains the change.",
        "HITL workspace commits: Approve live into M365, inline Edit (atomic binary rebuild), or Dismiss.",
      ],
    },
  ];

  loops.forEach((lp, idx) => {
    const x = 0.58 + idx * 4.14;
    const w = 3.88;
    addTopBarCard(slide, {
      x,
      y: 4.1,
      w,
      h: 2.8,
      accent: lp.accent,
      fill: C.card,
      barH: 0.08,
    });

    addPill(slide, lp.kicker, {
      x: x + 0.2,
      y: 4.28,
      w: w - 0.4,
      h: 0.26,
      fill: lp.pillFill,
      border: lp.accent,
      textColor: lp.pillText,
      fontSize: 8.3,
    });

    slide.addText(lp.title, {
      x: x + 0.2,
      y: 4.62,
      w: w - 0.4,
      h: 0.34,
      fontFace: FONT_HEAD,
      fontSize: 14.5,
      bold: true,
      color: C.white,
      margin: 0,
    });

    slide.addText(
      lp.bullets.map((b, bi) => ({
        text: b,
        options: {
          bullet: true,
          breakLine: bi < lp.bullets.length - 1,
          paraSpaceAfter: 5,
        },
      })),
      {
        x: x + 0.2,
        y: 5.02,
        w: w - 0.4,
        h: 1.76,
        fontFace: FONT_BODY,
        fontSize: 11,
        color: C.body,
        margin: 0,
        valign: "top",
      }
    );
  });

  slide.addNotes(
    "This slide is the engineering core of Bounded Autonomy. Top: never spend an evaluator call on mechanical invariants — deterministic Python validators (citation_validator.py, action_validator.py, 5-gram plagiarism floor) enforce safety floors before independent Microsoft-Decision-1.1 grades nuanced quality. Bottom: three nested feedback loops separate correction timescales — seconds/minutes for inner 4-cycle repair, days/weeks for 11/20 eval-trend adaptation with 10-run cooldown and 1-click revert, and ongoing single-turn human steering plus live HITL commits."
  );
}

// =============================================================================
// SLIDE 10 — PATTERN 3 (FOUNDRY IMPLEMENTATION): PRIVATE FOUNDRY STOCK-AND-LOOP
// =============================================================================
{
  const slide = initSlide(10);
  addHeader(
    slide,
    "09 · PATTERN 3 — MICROSOFT FOUNDRY",
    "Private Foundry Stock-and-Loop: Native Azure Realization",
    { accent: C.indigo, pillFill: C.tintIndigo, pillText: C.lavender, pillW: 3.6 }
  );

  // Left ~65%: exact 3:2 cobalt engineering blueprint
  addFramedImage(slide, IMG.foundry, {
    x: 0.58,
    y: 1.44,
    w: 7.84,
    h: 5.32,
    pad: 0.06,
    frameFill: "03254C",
    frameBorder: C.indigo,
    borderWidth: 1.4,
    altText:
      "Private Foundry Stock-and-Loop architecture blueprint showing Private App and Identity, 5 Foundry Routines, 6 Hosted Workflows, Models and Tracing, Blob Stocks, Offline Foundry IQ, and Web IQ Compliance Boundary",
  });

  // Right column: 4 Foundry realization proof cards
  const rx = 8.64;
  const rw = 4.11;
  const items = [
    {
      y: 1.44,
      h: 1.28,
      accent: C.indigo,
      head: "6 Dual-Protocol MAF Hosted Agents",
      body: "GA WorkflowBuilder agents (python_3_14) — Microsoft's official post-Dec-2026 path and a direct on-ramp to Foundry Autopilot blueprints.",
    },
    {
      y: 2.84,
      h: 1.26,
      accent: C.cerulean,
      head: "5 Native Foundry Routines (Zero Jobs)",
      body: "Sole scheduler (zero ACA Jobs). responses 2.0 background mode (< 100ms ack) beats the 30s timeout; invocations 2.0 serves sync API.",
    },
    {
      y: 4.22,
      h: 1.18,
      accent: C.teal,
      head: "Web IQ vs. Offline Foundry IQ",
      body: "Only News & Site Scouts call Responses web_search (≤ 100 allowed_domains). Research Author queries strictly offline Blob KB for story lineage.",
    },
    {
      y: 5.52,
      h: 1.22,
      accent: C.lavender,
      head: "Atomic Azure Blob Storage Stocks",
      body: "Single RBAC container holds Evidence, Developments, Audio MP3s, Personas, Action Queues & offline binary artifacts with ETag CAS and 300s leases.",
    },
  ];

  items.forEach((it) => {
    addLeftBarCard(slide, {
      x: rx,
      y: it.y,
      w: rw,
      h: it.h,
      accent: it.accent,
      fill: C.card,
      heading: it.head,
      body: it.body,
      headingSize: 12.8,
      bodySize: 10.8,
    });
  });

  slide.addNotes(
    "Walk the Private Foundry Stock-and-Loop blueprint left to right. Private App & Identity keeps zero Public IPs behind Internal ACA and Entra ID. Inside the Foundry Project, 5 Foundry Routines serve as the sole scheduler (zero Container Apps Jobs) triggering 6 dual-protocol GA MAF Hosted Agents over responses 2.0 background mode to handle 30-370s cyclic runs cleanly past the 30s timeout. Web IQ is cleanly isolated on the right while offline Foundry IQ and atomic Blob Storage stocks keep synthesis and action preparation strictly offline."
  );
}

// =============================================================================
// SLIDE 11 — ENTERPRISE ZERO-TRUST SECURITY, COMPLIANCE & LIVE TELEMETRY
// =============================================================================
{
  const slide = initSlide(11);
  addHeader(
    slide,
    "10 · SECURITY, COMPLIANCE & TELEMETRY",
    "Enterprise Zero-Trust Security, Compliance & Live Telemetry",
    { accent: C.indigo, pillFill: C.tintIndigo, pillText: C.lavender, pillW: 3.9 }
  );

  // Left Column: Wide telemetry screenshot (06: 1882x901, ratio=2.0888) + caption + 2x2 posture metrics
  const telPlaced = addFramedImage(slide, IMG.telemetry, {
    x: 0.58,
    y: 1.8,
    w: 6.16,
    h: 2.88,
    pad: 0.06,
    frameFill: C.card,
    frameBorder: C.indigo,
    borderWidth: 1.2,
    alignX: "left",
    alignY: "top",
    altText: "Live Foundry and Agent Loops telemetry drawer showing gpt-6.2-sol, Microsoft-Decision-1.1, Web IQ, and healthy offline Foundry IQ KB",
  });

  addPill(slide, "LIVE PRODUCTION READOUT · FOUNDRY & LOOPS DRAWER", {
    x: telPlaced.frameX,
    y: 1.38,
    w: telPlaced.frameW,
    h: 0.26,
    fill: C.tintIndigo,
    border: C.indigo,
    textColor: C.lavender,
    fontSize: 8.5,
  });

  slide.addText(
    "Live drawer: gpt-6.2-sol, Microsoft-Decision-1.1, Web IQ (10 allowed_domains), healthy offline Foundry IQ KB, hosted backend & azure_blob stocks.",
    {
      x: 0.58,
      y: telPlaced.frameY + telPlaced.frameH + 0.14,
      w: 6.16,
      h: 0.44,
      fontFace: FONT_BODY,
      fontSize: 10.5,
      color: C.muted,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.15,
    }
  );

  // 2x2 Zero-Trust Posture Metrics below caption
  const posture = [
    { val: "0 Public IPs", label: "Internal ACA + Private Link only", col: C.glacier },
    { val: "0 API / Storage Keys", label: "100% Entra Managed Identity RBAC", col: C.aqua },
    { val: "0 Policy Exemptions", label: "Landing-zone compliant (ADR-001)", col: C.lavender },
    { val: "100% Traced Runs", label: "OpenTelemetry GenAI → AMPLS", col: C.white },
  ];
  posture.forEach((ps, idx) => {
    const colIdx = idx % 2;
    const rowIdx = Math.floor(idx / 2);
    const px = 0.58 + colIdx * 3.16;
    const py = 5.46 + rowIdx * 0.72;
    slide.addShape(pres.shapes.RECTANGLE, {
      x: px,
      y: py,
      w: 3.0,
      h: 0.64,
      fill: { color: C.deep },
      line: { color: C.border, width: 1 },
    });
    slide.addText(ps.val, {
      x: px + 0.14,
      y: py + 0.06,
      w: 2.72,
      h: 0.26,
      fontFace: FONT_HEAD,
      fontSize: 12.5,
      bold: true,
      color: ps.col,
      margin: 0,
    });
    slide.addText(ps.label, {
      x: px + 0.14,
      y: py + 0.34,
      w: 2.72,
      h: 0.24,
      fontFace: FONT_BODY,
      fontSize: 9.8,
      color: C.body,
      margin: 0,
    });
  });

  // Right Column: 4 high-contrast security & governance proof cards
  const secCards = [
    {
      y: 1.44,
      accent: C.cerulean,
      head: "Zero Public IPs & Entra ID Built-in Auth (ADR-001)",
      body: "outside-in-web and outside-in-api run on Internal Azure Container Apps behind mandatory Entra ID authConfigs, unprivileged nginx, same-origin /api/*, and deny-internet-outbound subnets.",
    },
    {
      y: 2.82,
      accent: C.teal,
      head: "100% Managed Identity RBAC (Zero Key Sprawl)",
      body: "Every Foundry, Blob Storage (storage_use_azuread=true), and AI Search call authenticates via least-privilege Entra Managed Identities — zero API keys, zero storage keys, zero SAS secrets.",
    },
    {
      y: 4.2,
      accent: C.amber,
      head: "Explicit ADR-002 Compliance Boundary",
      body: "Web IQ queries are explicitly documented as leaving the Azure compliance boundary and restricted to non-confidential Owner Goals; Research Author & Action Agent stay strictly offline.",
    },
    {
      y: 5.58,
      accent: C.indigo,
      head: "Default-On Foundry OpenTelemetry Tracing",
      body: "All 6 hosted agents export MAF workflow, web_search, and Microsoft-Decision-1.1 GenAI spans over Private Link (AMPLS) into Application Insights and Foundry Portal → Tracing.",
    },
  ];

  secCards.forEach((sc) => {
    addLeftBarCard(slide, {
      x: 7.0,
      y: sc.y,
      w: 5.75,
      h: 1.24,
      accent: sc.accent,
      fill: C.card,
      heading: sc.head,
      body: sc.body,
      headingSize: 13,
      bodySize: 11.1,
    });
  });

  slide.addNotes(
    "This is the InfoSec and CISO sign-off slide. Left: live telemetry from the running Foundry & Loops drawer shows real models, Web IQ domain count, healthy offline Foundry IQ, hosted backend, and azure_blob storage. Right: four auditable enterprise controls — zero Public IPs with Internal ACA and Entra ID Built-in Auth (ADR-001), 100% Managed Identity RBAC, explicit ADR-002 Web IQ compliance boundary with strictly offline synthesis and action drafting, and default-on Foundry OpenTelemetry tracing over AMPLS."
  );
}

// =============================================================================
// SLIDE 12 — 30-DAY CUSTOMER ADOPTION BLUEPRINT & NEXT STEPS
// =============================================================================
{
  const slide = initSlide(12);
  addHeader(
    slide,
    "11 · 30-DAY ADOPTION BLUEPRINT",
    "From Pilot to Production in 30 Days — Open-Source Reference Stack",
    { accent: C.cerulean, pillFill: C.tintBlue, pillText: C.glacier, pillW: 3.35, titleSize: 25.5 }
  );

  // 3-Phase Horizontal Roadmap
  const phases = [
    {
      x: 0.58,
      accent: C.cerulean,
      pillFill: C.tintBlue,
      pillText: C.glacier,
      week: "PHASE 1 · WEEK 1",
      title: "Define 1 Signal & 3 Personas",
      steps: [
        "Author Owner Goals (goals[]) and curate your initial trusted allowed_domains list.",
        "Model 3 high-leverage roles (personas/profiles.json) and the exact M365 work products they need.",
        "Validate multi-depth brief quality and role relevance on real domain shifts.",
      ],
    },
    {
      x: 4.78,
      accent: C.teal,
      pillFill: C.tintTeal,
      pillText: C.aqua,
      week: "PHASE 2 · WEEKS 2–3",
      title: "Apply Bounded Autonomy",
      steps: [
        "Adapt deterministic Python validators (citation_validator.py, action_validator.py) to domain invariants.",
        "Configure binary Microsoft-Decision-1.1 rubrics, single-unit caps, backoff & 3-strike quarantine.",
        "Enable Loop 2 (11/20 trend adaptation) and Loop 3 single-turn owner steering.",
      ],
    },
    {
      x: 8.98,
      accent: C.indigo,
      pillFill: C.tintIndigo,
      pillText: C.lavender,
      week: "PHASE 3 · WEEK 4",
      title: "Deploy Private Foundry Stack",
      steps: [
        "Provision Private Link landing zone, Internal ACA + Entra ID Auth, and atomic Blob stocks with Terraform.",
        "Deploy 6 GA MAF Hosted Agents + 5 Foundry Routines; verify OpenTelemetry traces in Foundry Portal.",
        "Keep HITL approval active while graduating teams into daily production cadence.",
      ],
    },
  ];

  phases.forEach((ph, idx) => {
    const w = 3.77;
    addTopBarCard(slide, {
      x: ph.x,
      y: 1.46,
      w,
      h: 3.12,
      accent: ph.accent,
      fill: C.card,
      barH: 0.09,
    });

    addPill(slide, ph.week, {
      x: ph.x + 0.2,
      y: 1.7,
      w: 2.05,
      h: 0.26,
      fill: ph.pillFill,
      border: ph.accent,
      textColor: ph.pillText,
      fontSize: 8.5,
    });

    slide.addText(ph.title, {
      x: ph.x + 0.2,
      y: 2.06,
      w: w - 0.4,
      h: 0.36,
      fontFace: FONT_HEAD,
      fontSize: 14.5,
      bold: true,
      color: C.white,
      margin: 0,
    });

    slide.addText(
      ph.steps.map((s, si) => ({
        text: s,
        options: {
          bullet: true,
          breakLine: si < ph.steps.length - 1,
          paraSpaceAfter: 6,
        },
      })),
      {
        x: ph.x + 0.2,
        y: 2.52,
        w: w - 0.4,
        h: 1.94,
        fontFace: FONT_BODY,
        fontSize: 11.4,
        color: C.body,
        margin: 0,
        valign: "top",
      }
    );

    if (idx < 2) {
      addRightArrow(
        slide,
        ph.x + w + 0.08,
        2.86,
        0.28,
        0.3,
        idx === 0 ? C.cerulean : C.teal
      );
    }
  });

  // Bottom Reference Playbooks & Open-Source Repo Strip
  slide.addText(
    "START WITH THE OPEN-SOURCE REFERENCE REPOSITORY (MIT LICENSE)  ·  github.com/hoopdad/outside-in-insights",
    {
      x: 0.58,
      y: 4.82,
      w: 12.17,
      h: 0.24,
      fontFace: FONT_HEAD,
      fontSize: 9.5,
      bold: true,
      charSpacing: 1.0,
      color: C.glacier,
      margin: 0,
    }
  );

  const refs = [
    {
      accent: C.cerulean,
      title: "Pattern Guide",
      file: "docs/PATTERNS.md",
      desc: "3-layer executive pitch, naming lineage & role map",
      url: `${REPO_URL}/docs/PATTERNS.md`,
    },
    {
      accent: C.cerulean,
      title: "Functional Playbook",
      file: "docs/FUNCTIONAL_PLAYBOOK.md",
      desc: "F-01..F-24 personas, depths, audio & steering UX",
      url: `${REPO_URL}/docs/FUNCTIONAL_PLAYBOOK.md`,
    },
    {
      accent: C.teal,
      title: "Technical Playbook",
      file: "docs/TECHNICAL_PLAYBOOK.md",
      desc: "T-01..T-21 MAF graphs, validators, leases & IaC",
      url: `${REPO_URL}/docs/TECHNICAL_PLAYBOOK.md`,
    },
    {
      accent: C.indigo,
      title: "Editable Blueprint",
      file: "docs/assets/*.drawio",
      desc: "Native draw.io Private Foundry architecture diagram",
      url: `${REPO_URL}/docs/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio`,
    },
    {
      accent: C.indigo,
      title: "3-Part Blog Series",
      file: "docs/blog-series/README.md",
      desc: "Field narrative for executives, PMs & architects",
      url: `${REPO_URL}/docs/blog-series/README.md`,
    },
  ];

  const refW = 2.31;
  const refGap = 0.155;
  refs.forEach((rf, idx) => {
    const rx = 0.58 + idx * (refW + refGap);
    addTopBarCard(slide, {
      x: rx,
      y: 5.14,
      w: refW,
      h: 1.72,
      accent: rf.accent,
      fill: C.deep,
      barH: 0.06,
      shadow: false,
    });
    slide.addText(rf.title, {
      x: rx + 0.14,
      y: 5.28,
      w: refW - 0.28,
      h: 0.28,
      fontFace: FONT_HEAD,
      fontSize: 12.5,
      bold: true,
      color: C.white,
      margin: 0,
      hyperlink: { url: rf.url },
    });
    slide.addText(rf.file, {
      x: rx + 0.14,
      y: 5.6,
      w: refW - 0.28,
      h: 0.3,
      fontFace: "Consolas",
      fontSize: 8.8,
      bold: true,
      color: rf.accent === C.cerulean ? C.glacier : rf.accent === C.teal ? C.aqua : C.lavender,
      margin: 0,
      valign: "top",
    });
    slide.addText(rf.desc, {
      x: rx + 0.14,
      y: 5.96,
      w: refW - 0.28,
      h: 0.78,
      fontFace: FONT_BODY,
      fontSize: 10.2,
      color: C.body,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.14,
    });
  });

  slide.addNotes(
    "Close with a concrete 30-day enterprise adoption plan. Week 1: pick one high-value external signal stream and 3 business personas. Weeks 2-3: adapt the deterministic Python validators and binary Decision-1.1 rubrics inside Bounded Autonomy. Week 4: deploy the zero-Public-IP Private Foundry Stock-and-Loop stack via Terraform with HITL approval enabled. Every pattern guide, playbook, editable .drawio blueprint, and blog post is MIT open source in hoopdad/outside-in-insights."
  );
}

const outPath = path.join(
  repo,
  "docs",
  "Outside-in-Insights-Customer-Presentation.pptx"
);

pres
  .writeFile({ fileName: outPath })
  .then(() => {
    console.log(`Generated ${TOTAL_SLIDES}-slide deck: ${outPath}`);
  })
  .catch((err) => {
    console.error("Failed to generate presentation:", err);
    process.exit(1);
  });

