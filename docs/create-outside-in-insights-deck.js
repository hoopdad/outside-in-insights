const pptxgen = require("pptxgenjs");
const path = require("path");

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";
pres.author = "Mike Olivieri";
pres.subject = "Outside-in Insights executive pattern presentation";
pres.title = "Outside-in Insights";
pres.company = "Microsoft";
pres.lang = "en-US";

const W = 13.333;
const H = 7.5;
const NAVY = "071A3D";
const DEEP = "0B2554";
const CYAN = "20C6D7";
const SKY = "79A9FF";
const WHITE = "F7FAFF";
const INK = "12243A";
const PALE = "DCEAF7";
const CORAL = "FF8066";
const TEAL = "008C95";
const MUTED = "AFC2D9";

const repo = path.resolve(__dirname, "..");
const assets = path.join(repo, "docs", "assets");
const screenshots = path.join(repo, "docs", "screenshots");
const businessDiagram = path.join(assets, "pattern-outside-in-insights-ignite.png");
const technicalDiagram = path.join(assets, "pattern-bounded-autonomy-ignite.png");
const implementationDiagram = path.join(assets, "pattern-private-foundry-stock-and-loop-blueprint.png");
const newsScreenshot = path.join(screenshots, "03-todays-news-light-mode-live.jpg");
const referencesScreenshot = path.join(screenshots, "07-article-references-attribution.jpg");
const trustedScreenshot = path.join(screenshots, "04-trusted-sites-web-iq.jpg");

function bg(slide, color = NAVY) {
  slide.background = { color };
}

function title(slide, kicker, headline, sectionColor = CYAN, headlineColor = WHITE) {
  slide.addText(kicker.toUpperCase(), {
    x: 0.65, y: 0.38, w: 11.9, h: 0.28,
    fontFace: "Aptos", fontSize: 11, bold: true,
    charSpacing: 1.6, color: sectionColor, margin: 0
  });
  slide.addText(headline, {
    x: 0.65, y: 0.72, w: 11.9, h: 0.58,
    fontFace: "Aptos Display", fontSize: 28, bold: true,
    color: headlineColor, margin: 0, breakLine: false
  });
}

function footer(slide, number, color = MUTED) {
  slide.addText("OUTSIDE-IN INSIGHTS", {
    x: 0.65, y: 7.08, w: 2.4, h: 0.16,
    fontFace: "Aptos", fontSize: 7.5, bold: true,
    charSpacing: 1.2, color, margin: 0
  });
  slide.addText(String(number).padStart(2, "0"), {
    x: 12.05, y: 7.03, w: 0.6, h: 0.22,
    fontFace: "Aptos", fontSize: 9, bold: true,
    color, align: "right", margin: 0
  });
}

function notes(slide, text) {
  slide.addNotes(text);
}

function addCard(slide, x, y, w, h, heading, body, accent = CYAN) {
  slide.addShape(pres.ShapeType.roundRect, {
    x, y, w, h,
    rectRadius: 0.08,
    fill: { color: "102E63", transparency: 4 },
    line: { color: accent, width: 1.2, transparency: 20 },
  });
  slide.addShape(pres.ShapeType.rect, {
    x: x + 0.18, y: y + 0.18, w: 0.09, h: 0.46,
    fill: { color: accent }, line: { color: accent }
  });
  slide.addText(heading, {
    x: x + 0.38, y: y + 0.18, w: w - 0.58, h: 0.38,
    fontFace: "Aptos", fontSize: 16, bold: true,
    color: WHITE, margin: 0
  });
  slide.addText(body, {
    x: x + 0.38, y: y + 0.68, w: w - 0.58, h: h - 0.82,
    fontFace: "Aptos", fontSize: 12.5,
    color: PALE, breakLine: false, margin: 0,
    valign: "top", fit: "shrink"
  });
}

// 1. Title
{
  const slide = pres.addSlide();
  bg(slide, NAVY);
  slide.addShape(pres.ShapeType.rect, {
    x: 0, y: 0, w: 13.333, h: 0.12,
    fill: { color: CYAN }, line: { color: CYAN }
  });
  slide.addText("Outside-in Insights", {
    x: 0.75, y: 1.25, w: 7.4, h: 1.15,
    fontFace: "Aptos Display", fontSize: 42, bold: true,
    color: WHITE, margin: 0
  });
  slide.addText("Turning external change into verified, governed decisions", {
    x: 0.78, y: 2.48, w: 6.7, h: 0.75,
    fontFace: "Aptos", fontSize: 23, color: PALE, margin: 0
  });
  slide.addText("Three reusable patterns for executive intelligence and long-running AI", {
    x: 0.78, y: 3.42, w: 6.7, h: 0.48,
    fontFace: "Aptos", fontSize: 14, bold: true,
    color: CYAN, margin: 0
  });
  slide.addImage({ path: implementationDiagram, x: 7.55, y: 0.82, w: 5.2, h: 5.85, sizing: { type: "contain", w: 5.2, h: 5.85 } });
  slide.addText("Executive and product leadership", {
    x: 0.78, y: 6.78, w: 4.2, h: 0.28,
    fontFace: "Aptos", fontSize: 10.5, color: MUTED, margin: 0
  });
  footer(slide, 1);
  notes(slide, "Open with the business shift: the challenge is no longer whether AI can summarize the world. It is whether organizations can turn external change into decisions they can verify, govern, and act on without increasing operational risk.");
}

// 2. Problem
{
  const slide = pres.addSlide();
  bg(slide, "F4F7FB");
  title(slide, "The executive problem", "Leaders are not short on information. They are short on trusted action.", INK, INK);
  slide.addText("Signal", {
    x: 0.75, y: 1.52, w: 2.2, h: 0.28,
    fontFace: "Aptos", fontSize: 13, bold: true, color: TEAL, margin: 0
  });
  slide.addText("Noise", {
    x: 4.55, y: 1.52, w: 2.2, h: 0.28,
    fontFace: "Aptos", fontSize: 13, bold: true, color: "C56A55", margin: 0
  });
  slide.addText("Decision", {
    x: 8.35, y: 1.52, w: 2.2, h: 0.28,
    fontFace: "Aptos", fontSize: 13, bold: true, color: "315A9B", margin: 0
  });

  slide.addShape(pres.ShapeType.chevron, {
    x: 3.28, y: 2.18, w: 0.72, h: 1.15,
    fill: { color: "CBD9E8" }, line: { color: "CBD9E8" }
  });
  slide.addShape(pres.ShapeType.chevron, {
    x: 7.08, y: 2.18, w: 0.72, h: 1.15,
    fill: { color: "CBD9E8" }, line: { color: "CBD9E8" }
  });

  addCard(slide, 0.75, 1.95, 2.7, 3.25,
    "External reality moves",
    "Regulation, competitors, technology, and market expectations change faster than reporting cycles.",
    TEAL);
  addCard(slide, 4.55, 1.95, 2.7, 3.25,
    "Reporting creates overload",
    "Alerts mix real shifts with press releases and recycled analysis. Teams spend more time filtering than deciding.",
    CORAL);
  addCard(slide, 8.35, 1.95, 4.15, 3.25,
    "Unverified summaries destroy trust",
    "A polished answer is not decision-grade if sources, citations, and provenance cannot survive a tough executive question.",
    "315A9B");

  slide.addText("The opportunity", {
    x: 0.75, y: 5.68, w: 1.5, h: 0.28,
    fontFace: "Aptos", fontSize: 12, bold: true, color: TEAL, margin: 0
  });
  slide.addText("Create a calm, always-on outside-in operating rhythm that produces verified intelligence executives can use.", {
    x: 2.15, y: 5.55, w: 10.2, h: 0.72,
    fontFace: "Aptos", fontSize: 20, bold: true, color: INK, margin: 0
  });
  footer(slide, 2, INK);
  notes(slide, "Set the frame before introducing technology. The customer's concern is not a lack of feeds or AI tools. It is the cost of separating useful external change from noise, then proving that the resulting briefing is grounded before teams make a decision.");
}

// 3. Business pattern 1
{
  const slide = pres.addSlide();
  bg(slide, NAVY);
  title(slide, "Pattern 1 — Business", "Outside-in Insights turns external signals into executive decisions.", CYAN);
  slide.addImage({ path: businessDiagram, x: 0.65, y: 1.4, w: 7.7, h: 4.35, sizing: { type: "contain", w: 7.7, h: 4.35 } });
  addCard(slide, 8.72, 1.43, 3.85, 1.25, "Start with the owner", "Goals define what the system watches.", CYAN);
  addCard(slide, 8.72, 2.88, 3.85, 1.25, "Draw a trust boundary", "Only vetted sources enter the evidence ledger.", SKY);
  addCard(slide, 8.72, 4.33, 3.85, 1.25, "Deliver by depth", "Scan, context, deep brief, or source review.", CORAL);
  slide.addText("Decision-grade external intelligence, continuously refreshed", {
    x: 8.72, y: 5.92, w: 3.85, h: 0.55,
    fontFace: "Aptos", fontSize: 15, bold: true, color: WHITE, margin: 0
  });
  footer(slide, 3);
  notes(slide, "Walk the executive story left to right. Stated owner goals narrow the search. A curated trust boundary keeps weak or candidate sources out. Continuous discovery is separated from offline synthesis. The result is delivered at different depths, and the owner can steer the system with a single-turn guidance loop.");
}

// 4. Business pattern 2
{
  const slide = pres.addSlide();
  bg(slide, "F4F7FB");
  title(slide, "Pattern 1 — Business", "One fact can create multiple moments of value.", INK, INK);
  slide.addImage({ path: newsScreenshot, x: 0.65, y: 1.42, w: 7.25, h: 4.62, sizing: { type: "cover", w: 7.25, h: 4.62 } });
  addCard(slide, 8.18, 1.42, 4.38, 1.26, "10 seconds", "Two sentences for an executive scan.", TEAL);
  addCard(slide, 8.18, 2.83, 4.38, 1.26, "1 minute", "Two paragraphs for business context.", SKY);
  addCard(slide, 8.18, 4.24, 4.38, 1.26, "Deep review", "Two pages plus clickable claim references.", CORAL);
  slide.addText("The same evidence is reusable by leaders, product managers, architects, and downstream agents.", {
    x: 8.18, y: 5.78, w: 4.38, h: 0.72,
    fontFace: "Aptos", fontSize: 14.5, bold: true, color: INK, margin: 0
  });
  footer(slide, 4, INK);
  notes(slide, "The product's useful innovation is not simply more content. It is adaptive depth around the same verified facts. Executives get a fast answer. Product managers get context and impact. Architects get references and prior-story lineage. A weekly audio format extends the same evidence into a separate moment of consumption.");
}

// 5. Technical pattern 1
{
  const slide = pres.addSlide();
  bg(slide, NAVY);
  title(slide, "Pattern 2 — Technical", "Bounded Autonomy keeps recurring work useful, predictable, and safe.", CYAN);
  slide.addImage({ path: technicalDiagram, x: 0.65, y: 1.42, w: 8.15, h: 4.78, sizing: { type: "contain", w: 8.15, h: 4.78 } });
  addCard(slide, 9.05, 1.42, 3.52, 1.2, "Server-side envelope", "Limits live in runtime code, not only prompts.", CYAN);
  addCard(slide, 9.05, 2.82, 3.52, 1.2, "Deterministic floors", "Code checks facts, links, overlap, and quotas.", SKY);
  addCard(slide, 9.05, 4.22, 3.52, 1.2, "Independent evaluation", "A decision model checks work a separate author produced.", CORAL);
  slide.addText("Autonomy is a controlled grant.", {
    x: 9.05, y: 5.82, w: 3.52, h: 0.5,
    fontFace: "Aptos", fontSize: 17, bold: true, color: WHITE, margin: 0
  });
  footer(slide, 5);
  notes(slide, "Use this slide to explain the central technical principle: autonomy is not a hopeful behavior of a model. It is a server-side grant bounded by tools, network, attempts, units of work, cost, state, and escalation. Deterministic checks run before probabilistic model judgment.");
}

// 6. Technical pattern 2
{
  const slide = pres.addSlide();
  bg(slide, "F4F7FB");
  title(slide, "Pattern 2 — Technical", "Three feedback loops correct mistakes at the right timescale.", INK, INK);

  addCard(slide, 0.65, 1.55, 3.85, 3.9,
    "1 — Inner repair",
    "Code or evaluator rejects a draft. Exact critique returns to the author inside a four-cycle repair budget. An unresolved item fails closed and enters quarantine.",
    TEAL);
  addCard(slide, 4.74, 1.55, 3.85, 3.9,
    "2 — Trend adaptation",
    "Recurring critique themes enter a bounded 20-run stock. Only a repeated 11-of-20 signal can trigger a vetted live instruction change.",
    SKY);
  addCard(slide, 8.83, 1.55, 3.85, 3.9,
    "3 — Human steering",
    "Owners tune goals and tone with single-turn guidance. Conflict and redundancy checks prevent rule bloat; each change remains reversible.",
    CORAL);

  slide.addText("Seconds to minutes", { x: 0.65, y: 5.72, w: 3.85, h: 0.28, fontFace: "Aptos", fontSize: 11, bold: true, color: TEAL, align: "center", margin: 0 });
  slide.addText("Days to weeks", { x: 4.74, y: 5.72, w: 3.85, h: 0.28, fontFace: "Aptos", fontSize: 11, bold: true, color: SKY, align: "center", margin: 0 });
  slide.addText("Ongoing", { x: 8.83, y: 5.72, w: 3.85, h: 0.28, fontFace: "Aptos", fontSize: 11, bold: true, color: CORAL, align: "center", margin: 0 });
  slide.addText("System integrity improves without turning every decision into a human approval queue.", {
    x: 1.1, y: 6.2, w: 11.1, h: 0.5,
    fontFace: "Aptos", fontSize: 18, bold: true, color: INK, align: "center", margin: 0
  });
  footer(slide, 6, INK);
  notes(slide, "Explain each loop separately. The first fixes today's draft. The second prevents recurring causes from surviving across runs. The third lets the owner change goals and tone without editing code. The pattern deliberately separates these timescales so rapid correction does not become over-tuning.");
}

// 7. Implementation pattern 1
{
  const slide = pres.addSlide();
  bg(slide, NAVY);
  title(slide, "Pattern 3 — Microsoft implementation", "Private Foundry Stock-and-Loop connects discovery, synthesis, and delivery.", CYAN);
  slide.addImage({ path: implementationDiagram, x: 0.65, y: 1.4, w: 8.2, h: 4.95, sizing: { type: "contain", w: 8.2, h: 4.95 } });
  addCard(slide, 9.1, 1.43, 3.45, 1.15, "Hosted agents", "Five Foundry workflows in scoped runtimes.", CYAN);
  addCard(slide, 9.1, 2.78, 3.45, 1.15, "Durable stocks", "Evidence, developments, candidates, and audio.", SKY);
  addCard(slide, 9.1, 4.13, 3.45, 1.15, "Private delivery", "Internal apps, Entra ID, managed identity.", CORAL);
  slide.addText("Microsoft foundry • private azure • traceable state", {
    x: 9.1, y: 5.68, w: 3.45, h: 0.72,
    fontFace: "Aptos", fontSize: 13, bold: true, color: WHITE, charSpacing: 0.5, margin: 0
  });
  footer(slide, 7);
  notes(slide, "Map the implementation from left to right. The owner's private browser enters an Internal Azure Container Apps boundary. Foundry Hosted Agents execute scoped workflows. Azure Blob Storage holds durable stocks between workflows. Foundry models provide reasoning, independent evaluation, speech, and tracing. Web search is the explicit external boundary.");
}

// 8. Implementation pattern 2
{
  const slide = pres.addSlide();
  bg(slide, "F4F7FB");
  title(slide, "Pattern 3 — Microsoft implementation", "The stack makes governance visible in the architecture.", INK, INK);

  slide.addImage({ path: referencesScreenshot, x: 0.65, y: 1.42, w: 6.15, h: 4.35, sizing: { type: "cover", w: 6.15, h: 4.35 } });
  addCard(slide, 7.05, 1.42, 5.55, 1.18, "Evidence over confidence",
    "Claim-level citations link each brief to the primary source.",
    TEAL);
  addCard(slide, 7.05, 2.78, 5.55, 1.18, "Isolation over convenience",
    "Discovery can access the web; synthesis is offline by construction.",
    SKY);
  addCard(slide, 7.05, 4.14, 5.55, 1.18, "Identity over secrets",
    "Managed identity, Entra ID, Private Link, and tracing replace API-key sprawl.",
    CORAL);
  slide.addText("The customer can see exactly where public evidence enters and where private state remains.", {
    x: 7.05, y: 5.62, w: 5.55, h: 0.82,
    fontFace: "Aptos", fontSize: 15.5, bold: true, color: INK, margin: 0
  });
  footer(slide, 8, INK);
  notes(slide, "This is the most important Microsoft implementation story for architects and security reviewers. External web search leaves the Azure compliance boundary, so the architecture calls that out explicitly. Inside the private boundary, evidence is stored and synthesized offline, identity is managed, and tracing exposes run behavior. This is a reference pattern, not a claim of universal compliance.");
}

// 9. Learn more
{
  const slide = pres.addSlide();
  bg(slide, NAVY);
  title(slide, "Pattern suite", "Start with the pattern that matches the decision you need to make.", CYAN);

  addCard(slide, 0.65, 1.55, 3.85, 3.25,
    "Business pattern",
    "Outside-in Insights\n\nWhat the product does, who it serves, and how it earns trust.",
    CYAN);
  addCard(slide, 4.74, 1.55, 3.85, 3.25,
    "Technical pattern",
    "Bounded Autonomy\n\nHow recurring agents stay bounded, correctable, and observable.",
    SKY);
  addCard(slide, 8.83, 1.55, 3.85, 3.25,
    "Implementation pattern",
    "Private Foundry Stock-and-Loop\n\nHow Microsoft Foundry and Azure realize the pattern.",
    CORAL);

  slide.addText("Pattern links", {
    x: 0.65, y: 5.18, w: 2.0, h: 0.32,
    fontFace: "Aptos", fontSize: 12, bold: true, color: CYAN, margin: 0
  });
  slide.addText([
    { text: "Outside-in Insights", options: { hyperlink: { url: "https://github.com/hoopdad/outside-in-insights/blob/main/docs/PATTERN_OUTSIDE_IN_INSIGHTS.md" }, breakLine: true } },
    { text: "Bounded Autonomy", options: { hyperlink: { url: "https://github.com/hoopdad/outside-in-insights/blob/main/docs/PATTERN_BOUNDED_AUTONOMY.md" }, breakLine: true } },
    { text: "Private Foundry Stock-and-Loop", options: { hyperlink: { url: "https://github.com/hoopdad/outside-in-insights/blob/main/docs/PATTERN_PRIVATE_FOUNDRY_STOCK_AND_LOOP.md" } } }
  ], {
    x: 0.65, y: 5.52, w: 4.15, h: 1.15,
    fontFace: "Aptos", fontSize: 13, color: WHITE, margin: 0,
    breakLine: false
  });

  slide.addText("Microsoft Learn", {
    x: 5.05, y: 5.18, w: 2.0, h: 0.32,
    fontFace: "Aptos", fontSize: 12, bold: true, color: CYAN, margin: 0
  });
  slide.addText([
    { text: "Microsoft Foundry hosted agents", options: { hyperlink: { url: "https://learn.microsoft.com/azure/ai-foundry/agents/overview" }, breakLine: true } },
    { text: "Microsoft Agent Framework", options: { hyperlink: { url: "https://learn.microsoft.com/agent-framework/overview/agent-framework-overview" }, breakLine: true } },
    { text: "Foundry Agents evaluation", options: { hyperlink: { url: "https://learn.microsoft.com/azure/ai-foundry/concepts/evaluation-approach-gen-ai" }, breakLine: true } },
    { text: "Microsoft Foundry models", options: { hyperlink: { url: "https://learn.microsoft.com/azure/ai-foundry/foundry-models/concepts/models" } } }
  ], {
    x: 5.05, y: 5.52, w: 7.5, h: 1.15,
    fontFace: "Aptos", fontSize: 12.5, color: WHITE, margin: 0
  });
  footer(slide, 9);
  notes(slide, "Close by directing the audience to the three pattern documents and Microsoft Learn. The links support three follow-up audiences: executives can read the business pattern, architects can read bounded autonomy, and platform engineers can use the private stack blueprint.");
}

pres.writeFile({ fileName: path.join(repo, "docs", "Outside-in-Insights-Customer-Presentation.pptx") });
