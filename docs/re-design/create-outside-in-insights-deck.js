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
    // Fall through
  }

  throw new Error(
    "Unable to resolve 'pptxgenjs'. Install with `npm install -g pptxgenjs` or set NODE_PATH."
  );
}

function getImageSize(filePath) {
  const buf = fs.readFileSync(filePath);
  if (
    buf.length >= 24 &&
    buf[0] === 0x89 &&
    buf[1] === 0x50 &&
    buf[2] === 0x4e &&
    buf[3] === 0x47
  ) {
    return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) };
  }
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
  "Persistent, Proactive Agents for Enterprise Business Processes — Morning Alabaster Edition";
pres.title =
  "Outside-in Insights: From External Signal to Decision-Ready Action (Morning Alabaster)";
pres.lang = "en-US";

const SLIDE_W = 13.333;
const MARGIN_X = 0.68;
const CONTENT_W = SLIDE_W - MARGIN_X * 2; // 11.973"
const TOTAL_SLIDES = 12;

// Morning Alabaster · Japanese Ma · Luminous Stillness palette (strictly 6-char hex, NO '#' prefix)
const C = {
  canvas: "FAF8F3",       // Morning Alabaster primary daylight canvas
  linen: "F3EFE6",        // Sunlit Linen quiet secondary surface
  paper: "FFFFFF",        // Elevated Pressed Paper plane
  paperWarm: "FCFBF7",    // Warm gallery mat
  mist: "E8F2F0",         // Verdigris Mist wash
  skyWash: "EDF2F7",      // Morning Sky wash
  ochreWash: "F7F0DF",    // Dawn Ochre wash
  clayWash: "F8F0EC",     // Soft muted terracotta wash (Slide 2 contrast only)

  hairline: "D8D1C4",     // Subtle warm 0.75pt hairline
  hairlineSoft: "E6E0D3", // Quiet interior divider
  linenRule: "C4BBB0",    // Museum mat frame rule

  ink: "1C2323",          // Deep Sumi Charcoal (AAA >= 14:1 on alabaster)
  body: "333C3C",         // Warm Graphite body ink (AAA >= 10:1)
  muted: "4F5A5A",        // Stone Slate captions & footers (AAA >= 6.8:1)

  cobalt: "1A5B96",       // Layer 1 · Business Pattern (Architectural Slate-Cobalt)
  verdigris: "0E6F68",    // Layer 2 · Technical Pattern (Verdigris Spruce)
  spruce: "1B4D46",       // Deep Spruce emphasis
  indigo: "3B5580",       // Layer 3 · Foundry Pattern (Architectural Indigo-Slate)
  brass: "B57C28",        // Brushed Brass (hairlines, ticks, subtle warmth)
  brassInk: "734D10",     // Deep Umber Ochre ink (WCAG AA+ >= 6.3:1 on alabaster & ochre)
  clay: "9B3B2E",         // Muted Terracotta contrast (Slide 2 gap card only)
};

const FONT_SERIF = "Georgia";
const FONT_HEAD = "Segoe UI Semibold";
const FONT_BODY = "Segoe UI";
const FONT_MONO = "Consolas";

const repo = path.resolve(__dirname, "..", "..");
const redesignAssets = path.join(__dirname, "assets");
const shotsDir = path.join(repo, "docs", "screenshots");

const IMG = {
  bgCanvas: path.join(redesignAssets, "slide-bg-luminous-alabaster.png"),
  elevator: path.join(redesignAssets, "pattern-three-layer-elevator-pitch.png"),
  business: path.join(redesignAssets, "pattern-outside-in-insights.png"),
  technical: path.join(redesignAssets, "pattern-bounded-autonomy.png"),
  foundry: path.join(
    redesignAssets,
    "pattern-private-foundry-stock-and-loop-blueprint.png"
  ),
  news: path.join(redesignAssets, "crop-todays-news.jpg"),
  refs: path.join(redesignAssets, "crop-references.jpg"),
  inbox: path.join(shotsDir, "10-actions-artifact-and-m365-workspace.jpg"),
  actionDraft: path.join(shotsDir, "09-actions-already-taken-queue.jpg"),
  telemetry: path.join(redesignAssets, "crop-foundry-telemetry-drawer.jpg"),
};

const REPO_URL = "https://github.com/hoopdad/outside-in-insights/blob/main";

// Whisper-light paper elevation (Quiet Buoyancy — fresh object per call)
function makePaperShadow(opacity = 0.065, blur = 10, offset = 3) {
  return {
    type: "outer",
    color: "1C2323",
    blur,
    offset,
    angle: 135,
    opacity,
  };
}

function initSlide(slideNum) {
  const slide = pres.addSlide();
  slide.background = { path: IMG.bgCanvas };

  // Whisper-thin 3-layer architectural horizon hairline at top edge (0.028")
  const segW = SLIDE_W / 3;
  slide.addShape(pres.shapes.RECTANGLE, {
    x: 0,
    y: 0,
    w: segW + 0.01,
    h: 0.028,
    fill: { color: C.cobalt },
    line: { color: C.cobalt, width: 0 },
  });
  slide.addShape(pres.shapes.RECTANGLE, {
    x: segW,
    y: 0,
    w: segW + 0.01,
    h: 0.028,
    fill: { color: C.verdigris },
    line: { color: C.verdigris, width: 0 },
  });
  slide.addShape(pres.shapes.RECTANGLE, {
    x: segW * 2,
    y: 0,
    w: segW,
    h: 0.028,
    fill: { color: C.brass },
    line: { color: C.brass, width: 0 },
  });

  // Serene architectural footer hairline + quiet tracked folio
  slide.addShape(pres.shapes.LINE, {
    x: MARGIN_X,
    y: 6.96,
    w: CONTENT_W,
    h: 0,
    line: { color: C.hairline, width: 0.6 },
  });
  slide.addText(
    "OUTSIDE-IN INSIGHTS  ·  PERSISTENT, PROACTIVE ENTERPRISE AGENTS",
    {
      x: MARGIN_X,
      y: 7.04,
      w: 8.6,
      h: 0.24,
      fontFace: FONT_BODY,
      fontSize: 8.5,
      bold: true,
      charSpacing: 1.3,
      color: C.muted,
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
      x: SLIDE_W - MARGIN_X - 1.2,
      y: 7.04,
      w: 1.2,
      h: 0.24,
      fontFace: FONT_HEAD,
      fontSize: 8.8,
      bold: true,
      charSpacing: 0.8,
      color: C.muted,
      align: "right",
      margin: 0,
      valign: "middle",
    }
  );

  return slide;
}

// Editorial Confidence eyebrow (no noisy rounded pill clutter)
function addEyebrow(
  slide,
  text,
  { x = MARGIN_X, y = 0.4, w = 6.5, accent = C.verdigris, textColor = null } = {}
) {
  slide.addShape(pres.shapes.RECTANGLE, {
    x,
    y: y + 0.095,
    w: 0.22,
    h: 0.025,
    fill: { color: accent },
    line: { color: accent, width: 0 },
  });
  slide.addText(text.toUpperCase(), {
    x: x + 0.32,
    y,
    w: w - 0.32,
    h: 0.22,
    fontFace: FONT_HEAD,
    fontSize: 8.8,
    bold: true,
    charSpacing: 1.8,
    color: textColor || accent,
    margin: 0,
    valign: "middle",
  });
}

function addHeader(
  slide,
  kicker,
  headline,
  { accent = C.cobalt, titleSize = 25 } = {}
) {
  addEyebrow(slide, kicker, { x: MARGIN_X, y: 0.44, w: 9.5, accent });
  slide.addText(headline, {
    x: MARGIN_X,
    y: 0.72,
    w: CONTENT_W,
    h: 0.52,
    fontFace: FONT_SERIF,
    fontSize: titleSize,
    bold: true,
    color: C.ink,
    margin: 0,
    valign: "middle",
  });
}

// Museum-matted image frame strictly preserving native aspect ratio
function addFramedImage(
  slide,
  imgPath,
  {
    x,
    y,
    w,
    h,
    pad = 0.08,
    frameFill = C.canvas,
    frameBorder = C.linenRule,
    borderWidth = 0.85,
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
    line:
      borderWidth > 0
        ? { color: frameBorder, width: borderWidth }
        : { color: frameFill, width: 0 },
  };
  if (shadow) frameOpts.shadow = makePaperShadow(0.075, 12, 4);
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

// Elevated Paper Plane with razor-thin top hairline accent
function addPaperCard(
  slide,
  {
    x,
    y,
    w,
    h,
    accent = C.verdigris,
    fill = C.paper,
    border = C.hairline,
    barH = 0.032,
    shadow = true,
  }
) {
  const opts = {
    x,
    y,
    w,
    h,
    fill: { color: fill },
    line: { color: border, width: 0.75 },
  };
  if (shadow) opts.shadow = makePaperShadow(0.06, 10, 3);
  slide.addShape(pres.shapes.RECTANGLE, opts);
  if (barH > 0) {
    slide.addShape(pres.shapes.RECTANGLE, {
      x,
      y,
      w,
      h: barH,
      fill: { color: accent },
      line: { color: accent, width: 0 },
    });
  }
}

// Quiet editorial note card with whisper-thin left hairline
function addLeftHairlineCard(
  slide,
  {
    x,
    y,
    w,
    h,
    accent = C.verdigris,
    fill = C.paper,
    border = C.hairline,
    barW = 0.035,
    heading,
    body,
    headingColor = C.ink,
    headingFont = FONT_SERIF,
    headingSize = 12.5,
    bodySize = 10.6,
    shadow = true,
  }
) {
  const opts = {
    x,
    y,
    w,
    h,
    fill: { color: fill },
    line: { color: border, width: 0.75 },
  };
  if (shadow) opts.shadow = makePaperShadow(0.055, 9, 3);
  slide.addShape(pres.shapes.RECTANGLE, opts);
  slide.addShape(pres.shapes.RECTANGLE, {
    x,
    y,
    w: barW,
    h,
    fill: { color: accent },
    line: { color: accent, width: 0 },
  });
  const tx = x + barW + 0.16;
  const tw = w - barW - 0.28;
  slide.addText(heading, {
    x: tx,
    y: y + 0.11,
    w: tw,
    h: 0.28,
    fontFace: headingFont,
    fontSize: headingSize,
    bold: true,
    color: headingColor,
    margin: 0,
    valign: "top",
  });
  slide.addText(body, {
    x: tx,
    y: y + 0.41,
    w: tw,
    h: h - 0.5,
    fontFace: FONT_BODY,
    fontSize: bodySize,
    color: C.body,
    margin: 0,
    valign: "top",
    lineSpacingMultiple: 1.18,
  });
}

// Compact inline accent bullets (avoids PowerPoint's wide 0.38" default hanging indent)
function makeInlineBullets(items, bulletColor, paraSpaceAfter = 6) {
  const runs = [];
  items.forEach((txt, idx) => {
    runs.push({ text: "•  ", options: { bold: true, color: bulletColor } });
    runs.push({
      text: txt,
      options: {
        color: C.body,
        breakLine: idx < items.length - 1,
        paraSpaceAfter: idx < items.length - 1 ? paraSpaceAfter : 0,
      },
    });
  });
  return runs;
}

// Refined Japanese Ma hairline directional arrow
function addHairlineArrow(slide, x, y, w, color) {
  slide.addShape(pres.shapes.LINE, {
    x,
    y,
    w,
    h: 0,
    line: { color, width: 1.5, endArrowType: "triangle" },
  });
}

// =============================================================================
// SLIDE 1 — COVER (JAPANESE MA · MORNING ALABASTER · LUMINOUS STILLNESS)
// =============================================================================
{
  const slide = initSlide(1);

  addEyebrow(slide, "AGENTS PREPARE  ·  PEOPLE DECIDE", {
    x: MARGIN_X,
    y: 0.78,
    w: 5.1,
    accent: C.brass,
    textColor: C.verdigris,
  });

  // Clean 3-line display title — zero single-word orphans, ample gap above subtitle
  slide.addText("From External Signal\nto Decision-Ready\nAction", {
    x: MARGIN_X,
    y: 1.18,
    w: 5.2,
    h: 1.48,
    fontFace: FONT_SERIF,
    fontSize: 30,
    bold: true,
    color: C.ink,
    margin: 0,
    lineSpacingMultiple: 1.1,
    valign: "top",
  });

  slide.addText(
    "Persistent, Proactive Agents at Enterprise Scale on Microsoft Foundry",
    {
      x: MARGIN_X,
      y: 2.88,
      w: 5.1,
      h: 0.66,
      fontFace: FONT_SERIF,
      fontSize: 15.2,
      italic: true,
      color: C.verdigris,
      margin: 0,
      lineSpacingMultiple: 1.2,
      valign: "top",
    }
  );

  slide.addText(
    "A three-layer reusable reference pattern for Executives, Product Managers, and Solution Architects — turning curated external signals into role-ready work gated by human approval.",
    {
      x: MARGIN_X,
      y: 3.72,
      w: 5.1,
      h: 0.94,
      fontFace: FONT_BODY,
      fontSize: 11.8,
      color: C.body,
      margin: 0,
      lineSpacingMultiple: 1.24,
      valign: "top",
    }
  );

  // Quiet 3-layer hairline index (short horizontal accent rules matching Slide 2 motif)
  const layers = [
    { num: "01", name: "Business Pattern", desc: "Outside-in Insights to Action", col: C.cobalt },
    { num: "02", name: "Technical Pattern", desc: "Bounded Autonomy", col: C.verdigris },
    { num: "03", name: "Foundry Pattern", desc: "Private Foundry Stock-and-Loop", col: C.indigo },
  ];
  layers.forEach((ly, idx) => {
    const lyY = 4.84 + idx * 0.31;
    slide.addShape(pres.shapes.RECTANGLE, {
      x: MARGIN_X,
      y: lyY + 0.105,
      w: 0.22,
      h: 0.028,
      fill: { color: ly.col },
      line: { color: ly.col, width: 0 },
    });
    slide.addText(
      [
        { text: `${ly.num}  ${ly.name}  `, options: { bold: true, color: C.ink } },
        { text: `·  ${ly.desc}`, options: { color: C.muted } },
      ],
      {
        x: MARGIN_X + 0.32,
        y: lyY,
        w: 4.9,
        h: 0.24,
        fontFace: FONT_BODY,
        fontSize: 10.4,
        margin: 0,
        valign: "middle",
      }
    );
  });

  // Right gallery-matted 3-layer Morning Alabaster infographic (>=0.60" center Ma gutter)
  const placed = addFramedImage(slide, IMG.elevator, {
    x: 6.38,
    y: 0.88,
    w: 6.27,
    h: 4.24,
    pad: 0.08,
    frameFill: C.canvas,
    frameBorder: C.linenRule,
    borderWidth: 0.9,
    altText: "Three-layer Outside-in Insights pattern stack in Morning Alabaster",
  });

  slide.addText(
    "Reference Architecture  ·  Three Reusable Enterprise Layers",
    {
      x: placed.frameX,
      y: placed.frameY + placed.frameH + 0.24,
      w: placed.frameW,
      h: 0.24,
      fontFace: FONT_BODY,
      fontSize: 9.8,
      color: C.muted,
      align: "center",
      margin: 0,
      valign: "top",
    }
  );

  // Calm elevated bottom metadata strip with crisp dividers
  slide.addShape(pres.shapes.RECTANGLE, {
    x: MARGIN_X,
    y: 5.98,
    w: CONTENT_W,
    h: 0.72,
    fill: { color: C.paper },
    line: { color: C.hairline, width: 0.85 },
    shadow: makePaperShadow(0.05, 8, 2),
  });

  const stats = [
    { val: "6 MAF Hosted Agents", sub: "Dual-protocol GA workflows", col: C.cobalt },
    { val: "5 Foundry Routines", sub: "Sole native scheduler · zero ACA Jobs", col: C.verdigris },
    { val: "Zero Public IPs", sub: "Private Link · Entra ID · RBAC", col: C.indigo },
    { val: "MIT Open Source", sub: "github.com/hoopdad/outside-in-insights", col: C.brassInk },
  ];
  const statW = CONTENT_W / 4;
  stats.forEach((st, idx) => {
    const sx = MARGIN_X + idx * statW;
    if (idx > 0) {
      slide.addShape(pres.shapes.LINE, {
        x: sx,
        y: 6.12,
        w: 0,
        h: 0.44,
        line: { color: C.linenRule, width: 0.85 },
      });
    }
    slide.addText(st.val, {
      x: sx + 0.2,
      y: 6.07,
      w: statW - 0.36,
      h: 0.28,
      fontFace: FONT_SERIF,
      fontSize: 12,
      bold: true,
      color: st.col,
      margin: 0,
      valign: "middle",
    });
    slide.addText(st.sub, {
      x: sx + 0.2,
      y: 6.36,
      w: statW - 0.36,
      h: 0.24,
      fontFace: FONT_BODY,
      fontSize: 9.6,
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
    "01  ·  EXECUTIVE OPPORTUNITY",
    "Why Chatbots Wait While Markets Move",
    { accent: C.cobalt }
  );

  // Left Contrast Plane: Reactive & Inside-Out (widened 0.97" center Ma corridor)
  const topW = 5.5;
  addPaperCard(slide, {
    x: MARGIN_X,
    y: 1.48,
    w: topW,
    h: 2.58,
    accent: C.clay,
    fill: C.clayWash,
    border: C.hairline,
    barH: 0.032,
  });
  slide.addText("TODAY’S GAP  ·  REACTIVE & INSIDE-OUT", {
    x: MARGIN_X + 0.24,
    y: 1.66,
    w: topW - 0.48,
    h: 0.22,
    fontFace: FONT_HEAD,
    fontSize: 8.8,
    bold: true,
    charSpacing: 1.5,
    color: C.clay,
    margin: 0,
  });
  slide.addText("Inside-Out Dashboards & Reactive Chatbots", {
    x: MARGIN_X + 0.24,
    y: 1.92,
    w: topW - 0.48,
    h: 0.34,
    fontFace: FONT_SERIF,
    fontSize: 15.5,
    bold: true,
    color: C.ink,
    margin: 0,
  });
  slide.addText(
    makeInlineBullets(
      [
        "Internal BI looks backward while regulatory, competitor, and market shifts arrive unannounced.",
        "Chatbots sit idle until a busy leader remembers to prompt — creating blind spots in peak weeks.",
        "Generic news alerts leave a wide “last-mile gap”: teams still verify sources and draft decks manually.",
      ],
      C.clay,
      7
    ),
    {
      x: MARGIN_X + 0.24,
      y: 2.36,
      w: topW - 0.48,
      h: 1.58,
      fontFace: FONT_BODY,
      fontSize: 11.2,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.2,
    }
  );

  // Quiet Ma transition corridor + sleek hairline arrow
  addHairlineArrow(slide, 6.4, 2.77, 0.53, C.verdigris);

  // Right Elevated Paper Plane: Persistent, Proactive Agents
  const rightCardX = SLIDE_W - MARGIN_X - topW;
  addPaperCard(slide, {
    x: rightCardX,
    y: 1.48,
    w: topW,
    h: 2.58,
    accent: C.verdigris,
    fill: C.paper,
    border: C.hairline,
    barH: 0.032,
  });
  slide.addText("THE FRONTIER SHIFT  ·  OUTSIDE-IN & PROACTIVE", {
    x: rightCardX + 0.24,
    y: 1.66,
    w: topW - 0.48,
    h: 0.22,
    fontFace: FONT_HEAD,
    fontSize: 8.8,
    bold: true,
    charSpacing: 1.5,
    color: C.verdigris,
    margin: 0,
  });
  slide.addText("Persistent, Proactive Enterprise Agents", {
    x: rightCardX + 0.24,
    y: 1.92,
    w: topW - 0.48,
    h: 0.34,
    fontFace: FONT_SERIF,
    fontSize: 15.5,
    bold: true,
    color: C.ink,
    margin: 0,
  });
  slide.addText(
    makeInlineBullets(
      [
        "Scheduled daily and weekly sweeps watch curated external sources anchored strictly to Owner Goals.",
        "Strictly offline synthesis and action drafting ground every claim in citations — zero hallucination.",
        "Role-specific .pptx, .docx, .eml, and .ics deliverables wait ready for approval before 9 a.m.",
      ],
      C.verdigris,
      7
    ),
    {
      x: rightCardX + 0.24,
      y: 2.36,
      w: topW - 0.48,
      h: 1.58,
      fontFace: FONT_BODY,
      fontSize: 11.2,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.2,
    }
  );

  // Three Open Editorial Proof Columns (single-line headings, balanced >=0.22" rhythm)
  const proofs = [
    {
      num: "01",
      accent: C.cobalt,
      head: "Close the Last Mile to Action",
      body: "Turn verified external shifts straight into ready-to-approve .pptx decks, .docx memos, .eml replies, and conflict-free .ics invites.",
    },
    {
      num: "02",
      accent: C.verdigris,
      head: "Frontier Firm Operating Model",
      body: "Realizes Microsoft’s human-led, agent-operated operating rhythm on repeatable, private Azure production infrastructure.",
    },
    {
      num: "03",
      accent: C.brassInk,
      head: "HITL by Design · Zero Rogue Sends",
      body: "Every prepared action stages in Awaiting Approval. Nothing sends, posts, or books until a human reviews, edits, or approves.",
    },
  ];
  const colW = 3.74;
  const colGap = 0.376;
  proofs.forEach((pf, i) => {
    const px = MARGIN_X + i * (colW + colGap);
    slide.addShape(pres.shapes.LINE, {
      x: px,
      y: 4.4,
      w: colW,
      h: 0,
      line: { color: C.hairline, width: 0.9 },
    });
    slide.addShape(pres.shapes.RECTANGLE, {
      x: px,
      y: 4.39,
      w: 0.4,
      h: 0.03,
      fill: { color: pf.accent },
      line: { color: pf.accent, width: 0 },
    });
    slide.addText(pf.num, {
      x: px,
      y: 4.5,
      w: 0.38,
      h: 0.3,
      fontFace: FONT_SERIF,
      fontSize: 15,
      bold: true,
      color: pf.accent,
      margin: 0,
      valign: "middle",
    });
    slide.addText(pf.head, {
      x: px + 0.42,
      y: 4.5,
      w: colW - 0.42,
      h: 0.3,
      fontFace: FONT_SERIF,
      fontSize: 12,
      bold: true,
      color: C.ink,
      margin: 0,
      valign: "middle",
    });
    slide.addText(pf.body, {
      x: px,
      y: 4.92,
      w: colW,
      h: 0.88,
      fontFace: FONT_BODY,
      fontSize: 10.7,
      color: C.body,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.2,
    });
  });

  // 2026 Microsoft Terminology Clarification Strip (clean 2-line balanced copy, zero orphan)
  slide.addShape(pres.shapes.RECTANGLE, {
    x: MARGIN_X,
    y: 6.02,
    w: CONTENT_W,
    h: 0.68,
    fill: { color: C.linen },
    line: { color: C.hairline, width: 0.75 },
  });
  slide.addShape(pres.shapes.RECTANGLE, {
    x: MARGIN_X,
    y: 6.02,
    w: 0.038,
    h: 0.68,
    fill: { color: C.brass },
    line: { color: C.brass, width: 0 },
  });
  slide.addText(
    [
      {
        text: "Microsoft 2026 Naming Precision: ",
        options: { bold: true, color: C.brassInk },
      },
      { text: "Framed as ", options: { color: C.body } },
      {
        text: "Persistent, Proactive Agents ",
        options: { bold: true, color: C.ink },
      },
      {
        text: "(human-led, agent-operated · HITL by design) — distinct from Microsoft’s three Autopilot products: ",
        options: { color: C.body },
      },
      { text: "Foundry\u00A0Autopilot", options: { bold: true, color: C.ink } },
      {
        text: " (org Hosted Agent blueprint; direct on-ramp), ",
        options: { color: C.body },
      },
      { text: "Copilot Autopilot", options: { bold: true, color: C.ink } },
      { text: " (personal cloud agent), and ", options: { color: C.body } },
      { text: "Windows Autopilot", options: { bold: true, color: C.ink } },
      { text: " (device MDM).", options: { color: C.body } },
    ],
    {
      x: MARGIN_X + 0.2,
      y: 6.08,
      w: CONTENT_W - 0.36,
      h: 0.56,
      fontFace: FONT_BODY,
      fontSize: 10.0,
      margin: 0,
      valign: "middle",
      lineSpacingMultiple: 1.22,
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
    "02  ·  STAKEHOLDER VALUE",
    "Built to Sell Every Room — Value by Stakeholder",
    { accent: C.cobalt }
  );

  const roles = [
    {
      accent: C.cobalt,
      wash: C.skyWash,
      role: "Executives",
      sub: "CIO · COO · Line-of-Business Leaders",
      tag: "DECISION-READY BEFORE 9 A.M.",
      points: [
        {
          lead: "Proactive Morning Readiness: ",
          desc: "Calm daily briefs, weekly executive audio, and role-tailored drafts ready before 9 a.m.",
        },
        {
          lead: "Boardroom-Grade Auditability: ",
          desc: "Every factual claim links to a primary trusted source quoted by the agent — zero guesswork.",
        },
        {
          lead: "Zero Public IPs & Zero Exemptions: ",
          desc: "Private Azure topology with mandatory Entra ID auth and strict human approval gates.",
        },
      ],
    },
    {
      accent: C.verdigris,
      wash: C.mist,
      role: "Product Managers",
      sub: "Product · Strategy · Business Owners",
      tag: "REAL ARTIFACTS · 1-TURN STEERING",
      points: [
        {
          lead: "Four Depths + Weekly Audio: ",
          desc: "One verified base rendered as 2s, 2p, 2pg, References, plus a 6-voice HD briefing.",
        },
        {
          lead: "Real M365 Deliverables: ",
          desc: "Offline .pptx, .docx, .eml, .ics, Teams & SharePoint drafts with inline binary rebuilds.",
        },
        {
          lead: "Zero Prompt Surgery or Redeploys: ",
          desc: "Steer coverage or tone in one plain-English note; conflict-checked rules go live at once.",
        },
      ],
    },
    {
      accent: C.indigo,
      wash: C.skyWash,
      role: "Architects & Security",
      sub: "Solution Architects · Cloud · InfoSec",
      tag: "SERVER-SIDE CONTROL · FOUNDRY NATIVE",
      points: [
        {
          lead: "Hard Server-Side Envelopes: ",
          desc: "Single-unit ticks (≤ 1/run), 300s leases, zero-token idle exits, backoff & 3-strike quarantine.",
        },
        {
          lead: "Code Validators Before LLM Eval: ",
          desc: "Deterministic Python floors check citations, contacts & free slots ahead of Decision-1.1.",
        },
        {
          lead: "Native Microsoft Foundry Stack: ",
          desc: "6 GA MAF Hosted Agents, 5 Foundry Routines, Managed Identity RBAC & AMPLS traces.",
        },
      ],
    },
  ];

  const cardW = 3.74;
  const cardGap = 0.376;
  roles.forEach((r, idx) => {
    const x = MARGIN_X + idx * (cardW + cardGap);
    addPaperCard(slide, {
      x,
      y: 1.48,
      w: cardW,
      h: 4.4,
      accent: r.accent,
      fill: C.paper,
      barH: 0.036,
    });

    slide.addText(r.role, {
      x: x + 0.24,
      y: 1.7,
      w: cardW - 0.48,
      h: 0.36,
      fontFace: FONT_SERIF,
      fontSize: 18,
      bold: true,
      color: C.ink,
      margin: 0,
    });
    slide.addText(r.sub, {
      x: x + 0.24,
      y: 2.08,
      w: cardW - 0.48,
      h: 0.24,
      fontFace: FONT_BODY,
      fontSize: 10.6,
      color: C.muted,
      margin: 0,
    });

    // Subtle tinted thesis ribbon with generous padding
    slide.addShape(pres.shapes.RECTANGLE, {
      x: x + 0.22,
      y: 2.42,
      w: cardW - 0.44,
      h: 0.28,
      fill: { color: r.wash },
      line: { color: r.wash, width: 0 },
    });
    slide.addText(r.tag, {
      x: x + 0.26,
      y: 2.42,
      w: cardW - 0.52,
      h: 0.28,
      fontFace: FONT_HEAD,
      fontSize: 7.9,
      bold: true,
      charSpacing: 1.0,
      color: r.accent,
      align: "center",
      valign: "middle",
      margin: 0,
    });

    // Uniform 3-line points with >=0.20" balanced clearance around interior hairlines
    let py = 2.88;
    r.points.forEach((pt, pIdx) => {
      slide.addShape(pres.shapes.OVAL, {
        x: x + 0.24,
        y: py + 0.08,
        w: 0.075,
        h: 0.075,
        fill: { color: r.accent },
        line: { color: r.accent, width: 0 },
      });
      slide.addText(
        [
          { text: pt.lead, options: { bold: true, color: C.ink } },
          { text: pt.desc, options: { color: C.body } },
        ],
        {
          x: x + 0.4,
          y: py,
          w: cardW - 0.62,
          h: 0.78,
          fontFace: FONT_BODY,
          fontSize: 10.8,
          margin: 0,
          valign: "top",
          lineSpacingMultiple: 1.18,
        }
      );
      if (pIdx < r.points.length - 1) {
        slide.addShape(pres.shapes.LINE, {
          x: x + 0.24,
          y: py + 0.88,
          w: cardW - 0.48,
          h: 0,
          line: { color: C.hairlineSoft, width: 0.7 },
        });
      }
      py += 1.0;
    });
  });

  // Serene closing editorial statement (0.34" Ma gap below folio cards, 0.24" above footer)
  slide.addShape(pres.shapes.RECTANGLE, {
    x: MARGIN_X,
    y: 6.22,
    w: CONTENT_W,
    h: 0.5,
    fill: { color: C.linen },
    line: { color: C.hairline, width: 0.75 },
  });
  slide.addText(
    "One production codebase, three clean layers — adopt the entire stack or lift any single pattern into your own domain.",
    {
      x: MARGIN_X + 0.24,
      y: 6.24,
      w: CONTENT_W - 0.48,
      h: 0.46,
      fontFace: FONT_SERIF,
      fontSize: 12.6,
      italic: true,
      color: C.ink,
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

  // Consistent stacked left-aligned editorial header matching deck grid
  addHeader(
    slide,
    "03  ·  ELEVATOR-PITCH OVERVIEW",
    "The Three-Layer Pattern Stack in One View",
    { accent: C.cobalt, titleSize: 23.5 }
  );

  // Gallery-matted centerpiece infographic (>=0.22" below header, >=0.26" above cards)
  addFramedImage(slide, IMG.elevator, {
    x: MARGIN_X,
    y: 1.38,
    w: CONTENT_W,
    h: 4.38,
    pad: 0.08,
    frameFill: C.canvas,
    frameBorder: C.linenRule,
    borderWidth: 0.9,
    altText:
      "Three-layer elevator pitch diagram: Outside-in Insights to Action, Bounded Autonomy, and Private Foundry Stock-and-Loop",
  });

  // Three quiet elevated takeaway blocks with sleek hairline arrows (0.26" above footer)
  const takeaways = [
    {
      x: MARGIN_X,
      w: 3.54,
      accent: C.cobalt,
      title: "1. Business Value",
      text: "External signal → verified briefs & actions",
    },
    {
      x: 4.895,
      w: 3.54,
      accent: C.verdigris,
      title: "2. Technical Control",
      text: "Hard envelopes, offline gates & 3 loops",
    },
    {
      x: 9.11,
      w: 3.54,
      accent: C.indigo,
      title: "3. Foundry Realization",
      text: "6 MAF Hosted Agents · 5 Routines · Zero Public IPs",
    },
  ];
  takeaways.forEach((tk, idx) => {
    slide.addShape(pres.shapes.RECTANGLE, {
      x: tk.x,
      y: 6.04,
      w: tk.w,
      h: 0.66,
      fill: { color: C.paper },
      line: { color: C.hairline, width: 0.75 },
      shadow: makePaperShadow(0.05, 8, 2),
    });
    slide.addShape(pres.shapes.RECTANGLE, {
      x: tk.x,
      y: 6.04,
      w: 0.036,
      h: 0.66,
      fill: { color: tk.accent },
      line: { color: tk.accent, width: 0 },
    });
    slide.addText(
      [
        { text: `${tk.title}\n`, options: { bold: true, color: tk.accent, fontFace: FONT_SERIF, fontSize: 11.4 } },
        { text: tk.text, options: { color: C.body, fontFace: FONT_BODY, fontSize: 9.9 } },
      ],
      {
        x: tk.x + 0.16,
        y: 6.08,
        w: tk.w - 0.26,
        h: 0.58,
        margin: 0,
        valign: "middle",
        lineSpacingMultiple: 1.15,
      }
    );
    if (idx < 2) {
      addHairlineArrow(
        slide,
        tk.x + tk.w + 0.16,
        6.37,
        0.36,
        idx === 0 ? C.cobalt : C.verdigris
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
    "04  ·  PATTERN 1 — BUSINESS",
    "Outside-in Insights to Action: Signal to Role-Ready Work",
    { accent: C.cobalt }
  );

  // Left ~63%: Morning Alabaster Business Pattern diagram sized cleanly to leave >=0.24" Ma gap above takeaway
  const bizFig = addFramedImage(slide, IMG.business, {
    x: MARGIN_X,
    y: 1.48,
    w: 7.62,
    h: 4.14,
    pad: 0.08,
    frameFill: C.canvas,
    frameBorder: C.linenRule,
    borderWidth: 0.9,
    alignX: "left",
    alignY: "top",
    altText: "Business Pattern: Outside-in Insights to Action workflow diagram",
  });

  // Generously padded linen editorial note directly beneath diagram (zero overflow, 0.24" above footer)
  const leftNoteY = 5.86;
  const colBottom = 6.72;
  addLeftHairlineCard(slide, {
    x: bizFig.frameX,
    y: leftNoteY,
    w: bizFig.frameW,
    h: colBottom - leftNoteY,
    accent: C.brass,
    fill: C.linen,
    heading: "Calm Signal-to-Action Rhythm",
    body: "Curated external facts synthesize offline into four progressive reading depths plus weekly HD audio, then branch into role-ready M365 drafts paused in Awaiting Approval.",
    headingSize: 11.4,
    bodySize: 10.0,
    shadow: false,
  });

  // Right editorial narrative column — flush top (1.48) & bottom (6.72) with >=0.22" gaps
  const rx = 8.58;
  const rw = SLIDE_W - MARGIN_X - rx; // 4.073"

  addLeftHairlineCard(slide, {
    x: rx,
    y: 1.48,
    w: rw,
    h: 1.12,
    accent: C.cobalt,
    fill: C.paper,
    heading: "Goals, Curated Trust & Daily Sweep",
    body: "Owner business goals and vetted trusted domains scope daily Web IQ sweeps — filtering press noise before storage.",
    headingSize: 11.8,
    bodySize: 10.2,
  });

  addLeftHairlineCard(slide, {
    x: rx,
    y: 2.82,
    w: rw,
    h: 1.12,
    accent: C.verdigris,
    fill: C.paper,
    heading: "Offline Synthesis, 4 Depths & Audio",
    body: "Strictly offline synthesis links prior-story context and publishes 2s, 2p, 2pg, References & weekly HD audio.",
    headingSize: 11.8,
    bodySize: 10.2,
  });

  // Persona Action spotlight folio (single-line heading, WCAG AA+ dark umber eyebrow)
  const personaY = 4.16;
  addPaperCard(slide, {
    x: rx,
    y: personaY,
    w: rw,
    h: colBottom - personaY,
    accent: C.brass,
    fill: C.ochreWash,
    border: C.hairline,
    barH: 0.036,
  });

  slide.addText("ROLE-SPECIFIC PREPARED ACTIONS", {
    x: rx + 0.2,
    y: personaY + 0.16,
    w: rw - 0.4,
    h: 0.2,
    fontFace: FONT_HEAD,
    fontSize: 8.3,
    bold: true,
    charSpacing: 1.4,
    color: C.brassInk,
    margin: 0,
  });
  slide.addText("Crestline Specialty Insurance", {
    x: rx + 0.2,
    y: personaY + 0.4,
    w: rw - 0.4,
    h: 0.28,
    fontFace: FONT_SERIF,
    fontSize: 13,
    bold: true,
    color: C.ink,
    margin: 0,
  });

  const personas = [
    {
      name: "Elena Vance",
      role: "Commercial Sales",
      work: "Account .eml replies, renewal .pptx & .docx.",
      col: C.cobalt,
    },
    {
      name: "Marcus Thorne, FCAS",
      role: "Actuarial & Risk",
      work: "Rate memos, exposure .pptx & review .ics.",
      col: C.verdigris,
    },
    {
      name: "Priya Nair, JD",
      role: "Regulatory Counsel",
      work: "Compliance advisories, SharePoint & Teams.",
      col: C.indigo,
    },
  ];
  personas.forEach((p, idx) => {
    const py = personaY + 0.8 + idx * 0.56;
    slide.addShape(pres.shapes.RECTANGLE, {
      x: rx + 0.2,
      y: py + 0.04,
      w: 0.035,
      h: 0.42,
      fill: { color: p.col },
      line: { color: p.col, width: 0 },
    });
    slide.addText(
      [
        { text: `${p.name} `, options: { bold: true, color: C.ink } },
        { text: `· ${p.role}\n`, options: { bold: true, color: p.col, fontSize: 9.8 } },
        { text: p.work, options: { color: C.body, fontSize: 10.0 } },
      ],
      {
        x: rx + 0.32,
        y: py,
        w: rw - 0.5,
        h: 0.5,
        fontFace: FONT_BODY,
        fontSize: 10.4,
        margin: 0,
        valign: "top",
        lineSpacingMultiple: 1.15,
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
    "05  ·  LIVE PROOF #1 — VERIFIED INTELLIGENCE",
    "Live Proof: From Daily Signal to Claim-Verified Attribution",
    { accent: C.cobalt }
  );

  // Identical 1.117-ratio cropped Botanical Folio screenshots; eyebrows & captions locked flush to frame edges!
  const halfW = 5.76;
  const rightColX = SLIDE_W - MARGIN_X - halfW;

  const newsPlaced = addFramedImage(slide, IMG.news, {
    x: MARGIN_X,
    y: 1.74,
    w: halfW,
    h: 3.88,
    pad: 0.07,
    frameFill: C.paper,
    frameBorder: C.linenRule,
    borderWidth: 0.9,
    altText:
      "Live Today's News view showing NFIP Top Story and Actions Already Taken counters",
  });

  addEyebrow(slide, "01  ·  TODAY’S NEWS & ACTION COUNTERS", {
    x: newsPlaced.frameX,
    y: 1.42,
    w: newsPlaced.frameW,
    accent: C.cobalt,
  });

  addLeftHairlineCard(slide, {
    x: newsPlaced.frameX,
    y: 5.86,
    w: newsPlaced.frameW,
    h: 0.86,
    accent: C.cobalt,
    fill: C.paper,
    heading: "NFIP Top Story (84/100) + Action Counts",
    body: "Live Actions Already Taken (14 global · 3 story) beside 4 depth tabs (2s · 2p · 2pg · References).",
    headingSize: 11.4,
    bodySize: 9.9,
  });

  const refsPlaced = addFramedImage(slide, IMG.refs, {
    x: rightColX,
    y: 1.74,
    w: halfW,
    h: 3.88,
    pad: 0.07,
    frameFill: C.paper,
    frameBorder: C.linenRule,
    borderWidth: 0.9,
    altText:
      "Live References tab showing claim-level C1/C2 quotes and Foundry IQ connections",
  });

  addEyebrow(slide, "02  ·  CLAIM-LEVEL REFERENCES & LINEAGE", {
    x: refsPlaced.frameX,
    y: 1.42,
    w: refsPlaced.frameW,
    accent: C.verdigris,
  });

  addLeftHairlineCard(slide, {
    x: refsPlaced.frameX,
    y: 5.86,
    w: refsPlaced.frameW,
    h: 0.86,
    accent: C.verdigris,
    fill: C.paper,
    heading: "Claim Citations (‘quoted by agent from source’)",
    body: "Every claim (C1–C21) links to its trusted URL with quote attribution and offline Foundry IQ lineage.",
    headingSize: 11.4,
    bodySize: 9.9,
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
    "06  ·  LIVE PROOF #2 — ACTIONS ALREADY TAKEN",
    "From Inbox Context to Verified Ready-to-Send Draft",
    { accent: C.verdigris }
  );

  // Left Column: Elena's M365 Outlook Inbox (ratio 1.3321, leaves >=0.24" above verdigris note)
  const leftShot = addFramedImage(slide, IMG.inbox, {
    x: MARGIN_X,
    y: 1.72,
    w: 5.44,
    h: 3.64,
    pad: 0.08,
    frameFill: C.paper,
    frameBorder: C.linenRule,
    borderWidth: 0.85,
    alignX: "left",
    alignY: "top",
    altText:
      "Elena Vance Outlook inbox showing Harborline CFO Gulf warehouse flood deductible gap email",
  });

  addEyebrow(slide, "01  ·  ELENA’S M365 OUTLOOK CONTEXT", {
    x: leftShot.frameX,
    y: 1.4,
    w: leftShot.frameW,
    accent: C.cobalt,
  });

  // Right Column: Prepared Decision-1.1 Verified Draft (uniform 0.08" mat, flush bottom y = 6.72)
  const rightShot = addFramedImage(slide, IMG.actionDraft, {
    x: 7.64,
    y: 1.72,
    w: 5.01,
    h: 5.0,
    pad: 0.08,
    frameFill: C.paper,
    frameBorder: C.verdigris,
    borderWidth: 1.0,
    alignX: "right",
    alignY: "top",
    altText:
      "ActionAgent Decision-1.1 Verified Outlook email draft replying to Harborline Logistics with C1 citation and Approve, Edit, Dismiss controls",
  });

  addEyebrow(slide, "02  ·  DECISION-1.1 VERIFIED DRAFT (HITL GATE)", {
    x: rightShot.frameX,
    y: 1.4,
    w: rightShot.frameW,
    accent: C.verdigris,
  });

  // Offline M365 Artifact Suite note — >=0.22" below Outlook frame, generous bottom padding, Teams .md unbroken
  const leftCardY = leftShot.frameY + leftShot.frameH + 0.24;
  const rightBottom = rightShot.frameY + rightShot.frameH;
  addLeftHairlineCard(slide, {
    x: leftShot.frameX,
    y: leftCardY,
    w: leftShot.frameW,
    h: rightBottom - leftCardY,
    accent: C.verdigris,
    fill: C.mist,
    border: C.hairline,
    heading: "Full Offline M365 Work-Product Suite",
    body: "Reads Outlook, Teams, Calendar, and SharePoint offline to build .eml drafts, .pptx decks, .docx memos, conflict-free .ics invites, Teams\u00A0.md, and SharePoint\u00A0.html.",
    headingSize: 11.4,
    bodySize: 9.8,
    shadow: false,
  });

  // Calm open Ma center bridge vertically centered across the full column band
  const corridorLeft = leftShot.frameX + leftShot.frameW;
  const corridorRight = rightShot.frameX;
  const corridorMid = (corridorLeft + corridorRight) / 2;

  slide.addShape(pres.shapes.RECTANGLE, {
    x: corridorMid - 0.72,
    y: 3.34,
    w: 1.44,
    h: 0.56,
    fill: { color: C.paper },
    line: { color: C.verdigris, width: 0.75 },
    shadow: makePaperShadow(0.045, 6, 2),
  });
  slide.addText("OFFLINE\nACTION AGENT", {
    x: corridorMid - 0.72,
    y: 3.36,
    w: 1.44,
    h: 0.52,
    fontFace: FONT_HEAD,
    fontSize: 8.3,
    bold: true,
    charSpacing: 0.8,
    color: C.verdigris,
    align: "center",
    valign: "middle",
    margin: 0,
  });
  addHairlineArrow(slide, corridorMid - 0.46, 4.14, 0.92, C.verdigris);
  slide.addText("NFIP Signal\n+ C1 Citation", {
    x: corridorMid - 0.74,
    y: 4.34,
    w: 1.48,
    h: 0.46,
    fontFace: FONT_HEAD,
    fontSize: 9.4,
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
    "07  ·  PATTERN 2 — TECHNICAL",
    "Bounded Autonomy: Server-Side Grants, Not Wishful Prompts",
    { accent: C.verdigris }
  );

  // Left ~63%: Morning Alabaster Bounded Autonomy diagram + crisp 1-line invariant note
  const techFig = addFramedImage(slide, IMG.technical, {
    x: MARGIN_X,
    y: 1.48,
    w: 7.62,
    h: 4.74,
    pad: 0.08,
    frameFill: C.canvas,
    frameBorder: C.linenRule,
    borderWidth: 0.9,
    alignX: "left",
    alignY: "top",
    altText: "Technical Pattern: Bounded Autonomy architecture diagram",
  });
  const techBottom = techFig.frameY + techFig.frameH;

  // Crisp single-line invariant caption (>=0.22" below diagram, >=0.26" above footer)
  slide.addText(
    "Reliability invariant: at 92% prompt-only accuracy, unattended monthly ticks guarantee incidents — server code holds the boundary.",
    {
      x: techFig.frameX,
      y: techBottom + 0.22,
      w: techFig.frameW,
      h: 0.26,
      fontFace: FONT_BODY,
      fontSize: 9.0,
      italic: true,
      color: C.muted,
      margin: 0,
      valign: "middle",
    }
  );

  // Right technical narrative stack — flush top (1.48) & bottom (6.70) with generous 0.20" gaps
  const rx = 8.58;
  const rw = SLIDE_W - MARGIN_X - rx; // 4.073"
  const gap = 0.2;
  const totalH = 6.7 - 1.48; // 5.22"
  const cardH = (totalH - gap * 3) / 4; // 1.155"

  const cards = [
    {
      accent: C.verdigris,
      head: "Hard Server-Side Envelopes",
      body: "Code caps ≤ 1 unit/run, holds 300s leases, exits with zero tokens when idle, backs off (15→60→240m), and quarantines after 3 strikes.",
    },
    {
      accent: C.cobalt,
      head: "Dual Offline Isolation",
      body: "Both Research Author (synthesis) and Action Agent (drafting) execute strictly offline with zero web tools to block hallucinated claims.",
    },
    {
      accent: C.indigo,
      head: "Durable Atomic Stocks",
      body: "ETag compare-and-swap (update_json), round-robin persona fairness, and bounded retention prevent concurrency races and jams.",
    },
    {
      accent: C.brass,
      head: "HITL-by-Design Commits",
      body: "Prepared drafts stage in Awaiting Approval; inline edits atomically rebuild binary artifacts before explicit approval commits live.",
    },
  ];

  cards.forEach((cd, idx) => {
    addLeftHairlineCard(slide, {
      x: rx,
      y: 1.48 + idx * (cardH + gap),
      w: rw,
      h: cardH,
      accent: cd.accent,
      fill: C.paper,
      heading: cd.head,
      body: cd.body,
      headingSize: 11.8,
      bodySize: 10.1,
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
    "08  ·  QUALITY GATES & CONTROL LOOPS",
    "Two-Stage Quality Gate & Three Nested Feedback Loops",
    { accent: C.verdigris }
  );

  // TOP ZONE: Sleek Sunlit Linen Two-Stage Quality Gate Pipeline (ends cleanly at y = 3.70)
  slide.addShape(pres.shapes.RECTANGLE, {
    x: MARGIN_X,
    y: 1.44,
    w: CONTENT_W,
    h: 2.26,
    fill: { color: C.linen },
    line: { color: C.verdigris, width: 0.85, dashType: "dash" },
  });
  slide.addText(
    "TWO-STAGE QUALITY GATE  ·  DETERMINISTIC PYTHON CODE FLOORS RUN BEFORE LLM EVALUATION",
    {
      x: MARGIN_X + 0.22,
      y: 1.53,
      w: CONTENT_W - 0.44,
      h: 0.22,
      fontFace: FONT_HEAD,
      fontSize: 8.6,
      bold: true,
      charSpacing: 1.4,
      color: C.verdigris,
      margin: 0,
    }
  );

  // 4 uniformly framed pipeline boxes (y = 1.82..3.20, h = 1.38") with 0.34" sleek hairline arrow gutters
  const pipeY = 1.82;
  const pipeH = 1.38;

  // Node 1: Offline Author
  addPaperCard(slide, {
    x: 0.9,
    y: pipeY,
    w: 2.02,
    h: pipeH,
    accent: C.cobalt,
    fill: C.paper,
    border: C.hairline,
    barH: 0.032,
    shadow: false,
  });
  slide.addText("Offline Author", {
    x: 1.04,
    y: 1.94,
    w: 1.76,
    h: 0.24,
    fontFace: FONT_SERIF,
    fontSize: 11.6,
    bold: true,
    color: C.ink,
    margin: 0,
    valign: "top",
  });
  slide.addText(
    "Research Author or Action Agent (gpt-6.2-sol) drafts strictly offline from Evidence Ledger.",
    {
      x: 1.04,
      y: 2.24,
      w: 1.76,
      h: 0.88,
      fontFace: FONT_BODY,
      fontSize: 9.5,
      color: C.body,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.18,
    }
  );

  addHairlineArrow(slide, 2.98, pipeY + pipeH / 2, 0.28, C.cobalt);

  // Node 2: Stage 1 Python Validators (single-line heading, generous width = 3.80")
  addPaperCard(slide, {
    x: 3.32,
    y: pipeY,
    w: 3.8,
    h: pipeH,
    accent: C.verdigris,
    fill: C.mist,
    border: C.hairline,
    barH: 0.032,
    shadow: false,
  });
  slide.addText("Stage 1 · Python Validators", {
    x: 3.48,
    y: 1.94,
    w: 3.48,
    h: 0.24,
    fontFace: FONT_SERIF,
    fontSize: 11.6,
    bold: true,
    color: C.spruce,
    margin: 0,
    valign: "top",
  });
  slide.addText(
    makeInlineBullets(
      [
        "citation_validator.py: claim → evidence ID → URL",
        "action_validator.py: IDs, contacts, free slots, zero demo text",
        "5-gram shingle floor (≥ 45% high / ≥ 22% medium)",
      ],
      C.verdigris,
      4
    ),
    {
      x: 3.48,
      y: 2.24,
      w: 3.48,
      h: 0.88,
      fontFace: FONT_BODY,
      fontSize: 9.2,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.16,
    }
  );

  addHairlineArrow(slide, 7.18, pipeY + pipeH / 2, 0.28, C.verdigris);

  // Node 3: Stage 2 Independent Eval
  addPaperCard(slide, {
    x: 7.52,
    y: pipeY,
    w: 2.66,
    h: pipeH,
    accent: C.indigo,
    fill: C.skyWash,
    border: C.hairline,
    barH: 0.032,
    shadow: false,
  });
  slide.addText("Stage 2 · Independent Eval", {
    x: 7.66,
    y: 1.94,
    w: 2.38,
    h: 0.24,
    fontFace: FONT_SERIF,
    fontSize: 11.6,
    bold: true,
    color: C.indigo,
    margin: 0,
    valign: "top",
  });
  slide.addText(
    "Microsoft-Decision-1.1 grades binary rubrics: Owner Goals, persona mandate, HITL framing, and addendums.",
    {
      x: 7.66,
      y: 2.24,
      w: 2.38,
      h: 0.88,
      fontFace: FONT_BODY,
      fontSize: 9.5,
      color: C.body,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.18,
    }
  );

  addHairlineArrow(slide, 10.24, pipeY + pipeH / 2, 0.28, C.brass);

  // Node 4: Verified Output / HITL Gate
  addPaperCard(slide, {
    x: 10.58,
    y: pipeY,
    w: 1.85,
    h: pipeH,
    accent: C.brass,
    fill: C.ochreWash,
    border: C.hairline,
    barH: 0.032,
    shadow: false,
  });
  slide.addText("Verified Output", {
    x: 10.72,
    y: 1.94,
    w: 1.58,
    h: 0.24,
    fontFace: FONT_SERIF,
    fontSize: 11.6,
    bold: true,
    color: C.brassInk,
    margin: 0,
    valign: "top",
  });
  slide.addText(
    "Atomic Blob publish for briefs, or Awaiting Approval HITL queue for actions.",
    {
      x: 10.72,
      y: 2.24,
      w: 1.58,
      h: 0.88,
      fontFace: FONT_BODY,
      fontSize: 9.5,
      color: C.body,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.18,
    }
  );

  // Fail-closed rule with comfortable top & bottom Ma padding inside dashed frame
  slide.addText(
    "FAIL-CLOSED RULE: Any Stage 1 rejection bounces directly back to the author without burning a Decision-1.1 call.",
    {
      x: MARGIN_X + 0.22,
      y: 3.36,
      w: CONTENT_W - 0.44,
      h: 0.22,
      fontFace: FONT_HEAD,
      fontSize: 9.2,
      bold: true,
      color: C.muted,
      margin: 0,
      valign: "middle",
    }
  );

  // BOTTOM ZONE: Three Serene Loop Columns (y = 3.94..6.72, h = 2.78", left-aligned eyebrows + compact inline bullets -> zero overflow!)
  const loops = [
    {
      accent: C.verdigris,
      kicker: "LOOP 1  ·  SECONDS TO MINUTES",
      title: "Inner 4-Cycle Fail-Closed Repair",
      bullets: [
        "Exact validator or Decision-1.1 critique returns to the scoped workflow for targeted fixes.",
        "Hard cap of 4 evaluation cycles (max_revisions=3) prevents silent token spirals.",
        "Unresolved drafts never publish — backing off (15m→60m→240m) toward 3-strike quarantine.",
      ],
    },
    {
      accent: C.indigo,
      kicker: "LOOP 2  ·  DAYS TO WEEKS",
      title: "11/20 Eval-Trend Self-Adaptation",
      bullets: [
        "Tracks normalized critique themes across a 20-run window (1 vote/theme/run prevents retry skew).",
        "Triggers at ≥ 11/20 runs outside a 10-run cooldown; caps at 20 active rules per agent.",
        "Synthesizes one conflict-checked live rule with an owner alert and 1-click Acknowledge / Revert.",
      ],
    },
    {
      accent: C.cobalt,
      kicker: "LOOP 3  ·  ONGOING · EVENT-DRIVEN",
      title: "1-Turn Steering & HITL Commits",
      bullets: [
        "Owners steer any brief, trusted site, podcast, or prepared action in one plain-English note.",
        "Feedback Provider checks goal alignment, prevents conflicts, saves an auditable rule, and explains its effect.",
        "HITL workspace commits: Approve live into M365, inline Edit (binary rebuild), or Dismiss.",
      ],
    },
  ];

  const lpW = 3.74;
  const lpGap = 0.376;
  loops.forEach((lp, idx) => {
    const x = MARGIN_X + idx * (lpW + lpGap);
    addPaperCard(slide, {
      x,
      y: 3.94,
      w: lpW,
      h: 2.78,
      accent: lp.accent,
      fill: C.paper,
      barH: 0.036,
    });

    // Clean left-aligned deck eyebrow matching editorial system
    addEyebrow(slide, lp.kicker, {
      x: x + 0.22,
      y: 4.14,
      w: lpW - 0.44,
      accent: lp.accent,
    });

    slide.addText(lp.title, {
      x: x + 0.22,
      y: 4.44,
      w: lpW - 0.44,
      h: 0.32,
      fontFace: FONT_SERIF,
      fontSize: 13.4,
      bold: true,
      color: C.ink,
      margin: 0,
    });

    slide.addText(makeInlineBullets(lp.bullets, lp.accent, 6), {
      x: x + 0.22,
      y: 4.84,
      w: lpW - 0.44,
      h: 1.72,
      fontFace: FONT_BODY,
      fontSize: 10.3,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.18,
    });
  });

  slide.addNotes(
    "This slide is the engineering core of Bounded Autonomy. Top: never spend an evaluator call on mechanical invariants — deterministic Python validators (citation_validator.py, action_validator.py, 5-gram plagiarism floor) enforce safety floors before independent Microsoft-Decision-1.1 grades nuanced quality. Bottom: three nested feedback loops separate correction timescales — seconds/minutes for inner 4-cycle repair, days/weeks for 11/20 eval-trend adaptation with 10-run cooldown and 1-click revert, and ongoing single-turn human steering plus live HITL commits."
  );
}

// =============================================================================
// SLIDE 10 — PATTERN 3 (FOUNDRY): PRIVATE FOUNDRY STOCK-AND-LOOP
// =============================================================================
{
  const slide = initSlide(10);
  addHeader(
    slide,
    "09  ·  PATTERN 3 — MICROSOFT FOUNDRY",
    "Private Foundry Stock-and-Loop: Native Azure Realization",
    { accent: C.indigo }
  );

  // Left ~64%: Refreshed v2 Morning Alabaster vellum blueprint — borderWidth 0 avoids double frame!
  const fpFig = addFramedImage(slide, IMG.foundry, {
    x: MARGIN_X,
    y: 1.48,
    w: 7.72,
    h: 5.24,
    pad: 0.04,
    frameFill: C.canvas,
    borderWidth: 0,
    alignX: "left",
    alignY: "top",
    shadow: true,
    altText:
      "Private Foundry Stock-and-Loop Morning Alabaster vellum blueprint showing Private App and Identity, 5 Foundry Routines, 6 Hosted Workflows, Models and Tracing, Blob Stocks, Offline Foundry IQ, and Web IQ Compliance Boundary",
  });
  const fpBottom = fpFig.frameY + fpFig.frameH;

  // Right column: 4 elevated paper realization cards (wider 0.30" gutter, 0.20" vertical gaps)
  const rx = 8.7;
  const rw = SLIDE_W - MARGIN_X - rx; // 3.953"
  const gap = 0.2;
  const totalH = fpBottom - fpFig.frameY;
  const itemH = (totalH - gap * 3) / 4;

  const items = [
    {
      accent: C.indigo,
      head: "6 Dual-Protocol MAF Hosted Agents",
      body: "GA WorkflowBuilder agents (python_3_14) — Microsoft’s post-Dec-2026 path and a direct on-ramp to Foundry Autopilot blueprints.",
    },
    {
      accent: C.cobalt,
      head: "5 Native Foundry Routines (Zero Jobs)",
      body: "Sole scheduler (zero ACA Jobs). responses 2.0 background mode (< 100ms ack) beats the 30s timeout; invocations 2.0 serves sync API.",
    },
    {
      accent: C.verdigris,
      head: "Web IQ vs. Offline Foundry IQ",
      body: "Only News & Site Scouts call Responses web_search (≤ 100 allowed_domains). Research Author queries strictly offline Blob KB.",
    },
    {
      accent: C.brass,
      head: "Atomic Azure Blob Storage Stocks",
      body: "Single RBAC container holds Evidence, Developments, Audio MP3s, Personas, Action Queues & offline artifacts with ETag CAS and 300s leases.",
    },
  ];

  items.forEach((it, idx) => {
    addLeftHairlineCard(slide, {
      x: rx,
      y: fpFig.frameY + idx * (itemH + gap),
      w: rw,
      h: itemH,
      accent: it.accent,
      fill: C.paper,
      heading: it.head,
      body: it.body,
      headingSize: 11.6,
      bodySize: 10.0,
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
    "10  ·  SECURITY, COMPLIANCE & TELEMETRY",
    "Enterprise Zero-Trust Security, Compliance & Live Telemetry",
    { accent: C.indigo }
  );

  // Aligned top eyebrows for BOTH left & right columns
  const leftColW = 5.96;
  const secX = 6.96;
  const secW = SLIDE_W - MARGIN_X - secX; // 5.693"

  addEyebrow(slide, "LIVE PRODUCTION READOUT  ·  FOUNDRY & LOOPS DRAWER", {
    x: MARGIN_X,
    y: 1.4,
    w: leftColW,
    accent: C.indigo,
  });
  addEyebrow(slide, "ZERO-TRUST ARCHITECTURE & GOVERNANCE", {
    x: secX,
    y: 1.4,
    w: secW,
    accent: C.verdigris,
  });

  // Upper-Left: Bright sunlit cropped telemetry drawer (zero dark modal backdrop, 1.5x zoomed!)
  const telPlaced = addFramedImage(slide, IMG.telemetry, {
    x: MARGIN_X,
    y: 1.7,
    w: 3.68,
    h: 3.06,
    pad: 0.07,
    frameFill: C.paper,
    frameBorder: C.linenRule,
    borderWidth: 0.9,
    alignX: "left",
    alignY: "top",
    altText:
      "Cropped bright sunlit Foundry and Agent Loops telemetry drawer showing gpt-6.2-sol, Microsoft-Decision-1.1, Web IQ, and healthy offline Foundry IQ KB",
  });

  // Upper-Mid-Left: Serene Sunlit Linen Live Telemetry Spec Card flush top & bottom with drawer!
  const specX = telPlaced.frameX + telPlaced.frameW + 0.18;
  const specW = MARGIN_X + leftColW - specX;
  addPaperCard(slide, {
    x: specX,
    y: telPlaced.frameY,
    w: specW,
    h: telPlaced.frameH,
    accent: C.indigo,
    fill: C.linen,
    border: C.hairline,
    barH: 0.032,
    shadow: false,
  });
  slide.addText("ACTIVE RUNTIME", {
    x: specX + 0.16,
    y: telPlaced.frameY + 0.14,
    w: specW - 0.32,
    h: 0.2,
    fontFace: FONT_HEAD,
    fontSize: 8.1,
    bold: true,
    charSpacing: 1.3,
    color: C.indigo,
    margin: 0,
  });

  const liveSpecs = [
    { k: "Reasoning Model", v: "gpt-6.2-sol" },
    { k: "Independent Eval", v: "Decision-1.1" },
    { k: "Web IQ Scope", v: "10 allowed_domains" },
    { k: "Offline Foundry IQ", v: "Healthy Blob KB" },
    { k: "Backend & Stocks", v: "hosted · azure_blob" },
  ];
  liveSpecs.forEach((sp, i) => {
    const sy = telPlaced.frameY + 0.42 + i * 0.51;
    slide.addText(sp.k, {
      x: specX + 0.16,
      y: sy,
      w: specW - 0.32,
      h: 0.18,
      fontFace: FONT_BODY,
      fontSize: 8.4,
      color: C.muted,
      margin: 0,
    });
    slide.addText(sp.v, {
      x: specX + 0.16,
      y: sy + 0.18,
      w: specW - 0.32,
      h: 0.24,
      fontFace: FONT_HEAD,
      fontSize: 10.2,
      bold: true,
      color: C.ink,
      margin: 0,
    });
    if (i < liveSpecs.length - 1) {
      slide.addShape(pres.shapes.LINE, {
        x: specX + 0.16,
        y: sy + 0.45,
        w: specW - 0.32,
        h: 0,
        line: { color: C.hairline, width: 0.6 },
      });
    }
  });

  // Lower-Left: 2x2 Sculptural Numerals Grid — UNIFORM numeral column (0.94") so labels align laser-straight!
  const posture = [
    { num: "0", unit: "Public IPs", label: "Internal ACA + Private Link", col: C.cobalt },
    { num: "0", unit: "API / Storage Keys", label: "100% Entra Managed Identity", col: C.verdigris },
    { num: "0", unit: "Policy Exemptions", label: "Landing-zone safe (ADR-001)", col: C.indigo },
    { num: "100%", unit: "Traced Runs", label: "OTel GenAI → AMPLS", col: C.brassInk },
  ];
  const mColGap = 0.2;
  const mRowGap = 0.2;
  const mW = (leftColW - mColGap) / 2; // 2.88"
  const mH = 0.72;
  const mStartY = 5.06;
  posture.forEach((ps, idx) => {
    const colIdx = idx % 2;
    const rowIdx = Math.floor(idx / 2);
    const px = MARGIN_X + colIdx * (mW + mColGap);
    const py = mStartY + rowIdx * (mH + mRowGap);

    slide.addShape(pres.shapes.RECTANGLE, {
      x: px,
      y: py,
      w: mW,
      h: mH,
      fill: { color: C.paper },
      line: { color: C.hairline, width: 0.75 },
      shadow: makePaperShadow(0.05, 6, 2),
    });
    slide.addText(ps.num, {
      x: px + 0.1,
      y: py + 0.08,
      w: 0.86,
      h: 0.56,
      fontFace: FONT_SERIF,
      fontSize: ps.num.length > 2 ? 19 : 24,
      bold: true,
      color: ps.col,
      align: "center",
      valign: "middle",
      margin: 0,
    });
    slide.addShape(pres.shapes.LINE, {
      x: px + 1.0,
      y: py + 0.14,
      w: 0,
      h: 0.44,
      line: { color: C.hairlineSoft, width: 0.75 },
    });
    slide.addText(ps.unit, {
      x: px + 1.12,
      y: py + 0.12,
      w: mW - 1.22,
      h: 0.24,
      fontFace: FONT_HEAD,
      fontSize: 10.6,
      bold: true,
      color: C.ink,
      margin: 0,
      valign: "middle",
    });
    slide.addText(ps.label, {
      x: px + 1.12,
      y: py + 0.37,
      w: mW - 1.22,
      h: 0.24,
      fontFace: FONT_BODY,
      fontSize: 8.8,
      color: C.muted,
      margin: 0,
      valign: "middle",
    });
  });

  // Right Column: 4 high-clarity security & governance cards flush top (1.70) & bottom (6.70) with 0.20" gaps
  const secCards = [
    {
      accent: C.cobalt,
      head: "Zero Public IPs & Entra ID Built-in Auth (ADR-001)",
      body: "outside-in-web and outside-in-api run on Internal ACA behind mandatory Entra ID authConfigs, unprivileged nginx, same-origin /api/*, and outbound-blocked subnets.",
    },
    {
      accent: C.verdigris,
      head: "100% Managed Identity RBAC (Zero Key Sprawl)",
      body: "Every Foundry, Blob Storage (storage_use_azuread=true), and AI Search call authenticates via least-privilege Managed Identities — zero API keys, storage keys, or SAS secrets.",
    },
    {
      accent: C.brass,
      head: "Explicit ADR-002 Compliance Boundary",
      body: "Web IQ queries are documented as leaving the Azure compliance boundary and scoped to non-confidential Owner Goals; Research Author & Action Agent stay strictly offline.",
    },
    {
      accent: C.indigo,
      head: "Default-On Foundry OpenTelemetry Tracing",
      body: "All 6 hosted agents export MAF, web_search, and Decision-1.1 GenAI spans over Private Link (AMPLS) into App Insights and Foundry Tracing.",
    },
  ];
  const secGap = 0.2;
  const secH = (6.7 - 1.7 - secGap * 3) / 4; // 1.10"
  secCards.forEach((sc, idx) => {
    addLeftHairlineCard(slide, {
      x: secX,
      y: 1.7 + idx * (secH + secGap),
      w: secW,
      h: secH,
      accent: sc.accent,
      fill: C.paper,
      heading: sc.head,
      body: sc.body,
      headingFont: FONT_SERIF,
      headingSize: 11.4,
      bodySize: 10.0,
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
    "11  ·  30-DAY ADOPTION BLUEPRINT",
    "From Pilot to Production in 30 Days — Open-Source Reference Stack",
    { accent: C.cobalt, titleSize: 24 }
  );

  // 3-Phase Horizontal Roadmap with left-aligned eyebrows, compact inline bullets & cobalt-verdigris-brass triad
  const phW = 3.68;
  const phGap = 0.466;
  const phases = [
    {
      accent: C.cobalt,
      week: "PHASE 1  ·  WEEK 1",
      title: "Define 1 Signal & 3 Personas",
      steps: [
        "Author Owner Goals (goals[]) and curate your initial trusted allowed_domains list.",
        "Model 3 high-leverage roles (personas/profiles.json) and the exact M365 work products they need.",
        "Validate multi-depth brief quality and role relevance on real domain shifts.",
      ],
    },
    {
      accent: C.verdigris,
      week: "PHASE 2  ·  WEEKS 2–3",
      title: "Apply Bounded Autonomy",
      steps: [
        "Adapt deterministic Python validators (citation_validator.py, action_validator.py) to domain invariants.",
        "Configure binary Microsoft-Decision-1.1 rubrics, single-unit caps, backoff & 3-strike quarantine.",
        "Enable Loop 2 (11/20 trend adaptation) and Loop 3 single-turn owner steering.",
      ],
    },
    {
      accent: C.brass,
      week: "PHASE 3  ·  WEEK 4",
      title: "Deploy Private Foundry Stack",
      steps: [
        "Provision Private Link, Internal ACA + Entra ID Auth, and atomic Blob stocks via Terraform.",
        "Deploy 6 GA MAF Hosted Agents + 5 Routines; verify OpenTelemetry traces in Foundry Portal.",
        "Keep HITL approval active while graduating teams into daily production cadence.",
      ],
    },
  ];

  phases.forEach((ph, idx) => {
    const px = MARGIN_X + idx * (phW + phGap);
    addPaperCard(slide, {
      x: px,
      y: 1.48,
      w: phW,
      h: 2.86,
      accent: ph.accent,
      fill: C.paper,
      barH: 0.036,
    });

    // Clean left-aligned eyebrow flush with heading
    addEyebrow(slide, ph.week, {
      x: px + 0.22,
      y: 1.66,
      w: phW - 0.44,
      accent: ph.accent,
      textColor: ph.accent === C.brass ? C.brassInk : ph.accent,
    });

    slide.addText(ph.title, {
      x: px + 0.22,
      y: 1.96,
      w: phW - 0.44,
      h: 0.34,
      fontFace: FONT_SERIF,
      fontSize: 13.8,
      bold: true,
      color: C.ink,
      margin: 0,
    });

    slide.addText(
      makeInlineBullets(ph.steps, ph.accent === C.brass ? C.brassInk : ph.accent, 6),
      {
        x: px + 0.22,
        y: 2.38,
        w: phW - 0.44,
        h: 1.82,
        fontFace: FONT_BODY,
        fontSize: 10.4,
        margin: 0,
        valign: "top",
        lineSpacingMultiple: 1.18,
      }
    );

    if (idx < 2) {
      addHairlineArrow(
        slide,
        px + phW + 0.09,
        2.91,
        0.28,
        idx === 0 ? C.cobalt : C.verdigris
      );
    }
  });

  // Bottom Open-Source Reference Folio Strip (generous Ma above & balanced 1.46" cards below)
  addEyebrow(
    slide,
    "OPEN-SOURCE REFERENCE REPOSITORY (MIT)  ·  github.com/hoopdad/outside-in-insights",
    {
      x: MARGIN_X,
      y: 4.8,
      w: CONTENT_W,
      accent: C.brass,
      textColor: C.brassInk,
    }
  );

  const refs = [
    {
      accent: C.cobalt,
      title: "Pattern Guide",
      file: "docs/PATTERNS.md",
      desc: "3-layer executive pitch, naming lineage & role map",
      url: `${REPO_URL}/docs/PATTERNS.md`,
    },
    {
      accent: C.cobalt,
      title: "Functional Playbook",
      file: "docs/FUNCTIONAL_PLAYBOOK.md",
      desc: "F-01–F-24 personas, depths, audio & steering UX",
      url: `${REPO_URL}/docs/FUNCTIONAL_PLAYBOOK.md`,
    },
    {
      accent: C.verdigris,
      title: "Technical Playbook",
      file: "docs/TECHNICAL_PLAYBOOK.md",
      desc: "T-01–T-21 MAF graphs, validators, leases & IaC",
      url: `${REPO_URL}/docs/TECHNICAL_PLAYBOOK.md`,
    },
    {
      accent: C.indigo,
      title: "Editable Blueprint",
      file: "re-design/assets/*.drawio",
      desc: "Native draw.io Private Foundry architecture diagram",
      url: `${REPO_URL}/docs/re-design/assets/pattern-private-foundry-stock-and-loop-blueprint.drawio`,
    },
    {
      accent: C.brass,
      title: "3-Part Blog Series",
      file: "docs/blog-series/README.md",
      desc: "Field narrative for executives, PMs & architects",
      url: `${REPO_URL}/docs/blog-series/README.md`,
    },
  ];

  const refGap = 0.2;
  const refW = (CONTENT_W - refGap * 4) / 5; // 2.235"
  refs.forEach((rf, idx) => {
    const rx = MARGIN_X + idx * (refW + refGap);
    addPaperCard(slide, {
      x: rx,
      y: 5.2,
      w: refW,
      h: 1.48,
      accent: rf.accent,
      fill: C.paper,
      barH: 0.032,
      shadow: false,
    });
    slide.addText(rf.title, {
      x: rx + 0.14,
      y: 5.34,
      w: refW - 0.28,
      h: 0.26,
      fontFace: FONT_SERIF,
      fontSize: 11.8,
      bold: true,
      color: C.ink,
      margin: 0,
      hyperlink: { url: rf.url },
    });
    slide.addText(rf.file, {
      x: rx + 0.14,
      y: 5.72,
      w: refW - 0.28,
      h: 0.22,
      fontFace: FONT_MONO,
      fontSize: 7.7,
      bold: true,
      color: rf.accent === C.brass ? C.brassInk : rf.accent,
      margin: 0,
      valign: "top",
    });
    slide.addText(rf.desc, {
      x: rx + 0.14,
      y: 6.02,
      w: refW - 0.28,
      h: 0.56,
      fontFace: FONT_BODY,
      fontSize: 9.7,
      color: C.body,
      margin: 0,
      valign: "top",
      lineSpacingMultiple: 1.18,
    });
  });

  slide.addNotes(
    "Close with a concrete 30-day enterprise adoption plan. Week 1: pick one high-value external signal stream and 3 business personas. Weeks 2-3: adapt the deterministic Python validators and binary Decision-1.1 rubrics inside Bounded Autonomy. Week 4: deploy the zero-Public-IP Private Foundry Stock-and-Loop stack via Terraform with HITL approval enabled. Every pattern guide, playbook, editable .drawio blueprint, and blog post is MIT open source in hoopdad/outside-in-insights."
  );
}

const outPath = path.join(
  __dirname,
  "Outside-in-Insights-Customer-Presentation.pptx"
);

pres
  .writeFile({ fileName: outPath })
  .then(() => {
    console.log(`Generated ${TOTAL_SLIDES}-slide Morning Alabaster deck: ${outPath}`);
  })
  .catch((err) => {
    console.error("Failed to generate presentation:", err);
    process.exit(1);
  });
