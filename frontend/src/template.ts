// The AI writes descriptions as template sections ("**Heading**" lines, see backend/ai/intent/template.md).
// Splitting them lets each section be its own field, and empty ones show as missing.
export type Section = { heading: string; body: string };

const HEADING = /^\*\*(.+?)\*\*\s*$/;
const MISSING = "Not given";

export function parseSections(md: string): Section[] | null {
  const sections: Section[] = [];
  for (const line of md.split(/\r?\n/)) {
    const match = line.trim().match(HEADING);
    if (match) sections.push({ heading: match[1].trim(), body: "" });
    else if (sections.length) sections[sections.length - 1].body += line + "\n";
    else if (line.trim()) return null; // text before the first heading: not template-shaped
  }
  if (!sections.length) return null;
  return sections.map((s) => {
    const body = s.body.trim();
    return { heading: s.heading, body: body === MISSING ? "" : body };
  });
}

export function joinSections(sections: Section[]): string {
  return sections.map((s) => `**${s.heading}**\n${s.body.trim() || MISSING}`).join("\n\n");
}

// Descriptions are bullet points ("- ..." lines, see backend/ai/intent/template.md).
// Any other line still becomes a point, so older or off-template replies stay editable.
const MARKER = /^\s*(?:[-*•]|\d+[.)])\s+|\*\*/g;

export function parsePoints(md: string): string[] {
  return md
    .split(/\r?\n/)
    .map((line) => line.replace(MARKER, "").trim())
    .filter(Boolean);
}

export const joinPoints = (points: string[]) =>
  points
    .map((p) => p.trim())
    .filter(Boolean)
    .map((p) => `- ${p}`)
    .join("\n");
