import { useEffect, useRef, type CSSProperties } from "react";
import "./warp.css";

// Illustrative tickets only (PRODUCT.md: no real tickets yet).
const SAMPLES: [string, string][] = [
  ["bug", "Login fails on submit"],
  ["enhancement", "Add a dark theme"],
  ["bug", "CSV export is empty"],
  ["task", "Rotate API keys"],
  ["enhancement", "Bulk approve drafts"],
  ["bug", "Sync drops assignee"],
  ["task", "Write handoff tests"],
  ["bug", "Search ignores case"],
  ["enhancement", "Keyboard shortcuts"],
  ["task", "Bump Vite to 8"],
  ["bug", "Toast hides the button"],
  ["enhancement", "Link to Codebase ticket"],
];

const CODE = [
  "def approve(ticket):",
  "queue.put(ticket)",
  'status = "approved"',
  "POST /api/tickets",
  "sync.to_codebase(t)",
  'priority = "high"',
  "TKT-0041 → created",
  "for t in approved:",
  "codebase.create(t)",
  "201 Created",
  "draft(message)",
  "✓ in Codebase #1287",
];

const N = 10; // tickets in flight (balanced for smooth 60fps GPU compositing)
const DUR = 18; // seconds from the edge of the screen to the core; keep in step with warp.css

const tickets = Array.from({ length: N }, (_, i) => {
  const [type, summary] = SAMPLES[i % SAMPLES.length];
  const a = (i * 137.5) % 360; // golden angle spreads them round the tunnel
  const r = 420 + ((i * 97) % 280);
  const p = i / N; // how far along its flight the ticket starts
  return {
    id: 41 + i,
    type,
    summary,
    style: {
      "--a": `${a}deg`,
      "--r": `${r}px`,
      animationDelay: `${-p * DUR}s`,
      // where it rests when motion is reduced; the animation overrides this while it runs
      transform: `rotateZ(${a + 200 * p}deg) translateY(${r * (1 - 0.7 * p)}px) translateZ(${400 - 3600 * p}px) rotateY(${540 * p}deg)`,
    } as CSSProperties,
  };
});

const rows = Array.from({ length: 6 }, (_, i) => {
  const k = i % CODE.length;
  const line = [...CODE.slice(k), ...CODE.slice(0, k)].join("   ·   ") + "   ·   ";
  return { text: line + line, style: { animationDuration: `${14 + (i % 4) * 5}s` } as CSSProperties };
});

function Wall({ side }: { side: "left" | "right" }) {
  return (
    <div className={`warp-wall ${side}`}>
      {rows.map((row, i) => (
        <div key={i} className="warp-row" style={row.style}>
          {row.text}
        </div>
      ))}
    </div>
  );
}

/** Where the core is on screen, for things that fly into it. */
export function corePoint() {
  const r = document.querySelector(".warp-glyph")?.getBoundingClientRect();
  return r && { x: r.left + r.width / 2, y: r.top + r.height / 2 };
}

/** Decorative 3D backdrop: tickets spiral down a tunnel of code into a glowing Codebase core.
 *  go: the camera surges into the core and the scene fades out (warp.css times it). */
export default function Warp({ go = false }: { go?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let raf = 0;
    const move = (e: PointerEvent) => {
      if (raf) return;
      raf = requestAnimationFrame(() => {
        raf = 0;
        ref.current?.style.setProperty("--px", String((e.clientX / innerWidth) * 2 - 1));
        ref.current?.style.setProperty("--py", String((e.clientY / innerHeight) * 2 - 1));
      });
    };
    addEventListener("pointermove", move, { passive: true });
    return () => {
      if (raf) cancelAnimationFrame(raf);
      removeEventListener("pointermove", move);
    };
  }, []);

  return (
    <div className={go ? "warp go" : "warp"} ref={ref} aria-hidden="true">
      <div className="warp-cam">
        <div className="warp-roll">
          <div className="warp-floor" />
          <Wall side="left" />
          <Wall side="right" />
          <div className="warp-core">
            <div className="warp-glow" />
            <div className="warp-ring" />
            <div className="warp-ring" />
            <div className="warp-ring" />
            <div className="warp-glyph">&lt;/&gt;</div>
          </div>
          {tickets.map((t) => (
            <div key={t.id} className={`warp-tk k-${t.type}`} style={t.style}>
              <span className="warp-id">TKT-{String(t.id).padStart(4, "0")}</span>
              <span className="warp-sum">{t.summary}</span>
              <span className="warp-chip">{t.type}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
