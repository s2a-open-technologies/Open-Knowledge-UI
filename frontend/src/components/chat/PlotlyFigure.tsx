import { useEffect, useRef, useState } from "react";

export interface FigureSpec {
  data: Record<string, unknown>[];
  layout?: Record<string, unknown>;
}

/**
 * Zeichnet ein Plotly-Diagramm im Browser. plotly.js (Bundle „cartesian“) wird erst beim ersten
 * Diagramm nachgeladen. Der Worker liefert nur Daten, keine Bilder oder Skripte.
 */
export function PlotlyFigure({ figure }: { figure: FigureSpec }) {
  const ref = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let alive = true;
    void import("plotly.js-cartesian-dist-min")
      .then((mod) => {
        if (!alive) return;
        const Plotly = (mod as { default?: typeof mod }).default ?? mod;
        return (Plotly as unknown as PlotlyApi).react(
          el,
          figure.data,
          { autosize: true, margin: { t: 40, r: 20, b: 40, l: 50 }, ...(figure.layout ?? {}) },
          { responsive: true, displaylogo: false, displayModeBar: "hover" },
        );
      })
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
      void import("plotly.js-cartesian-dist-min").then((mod) => {
        const Plotly = (mod as { default?: typeof mod }).default ?? mod;
        (Plotly as unknown as PlotlyApi).purge(el);
      });
    };
  }, [figure]);

  if (failed) {
    return <p className="text-sm text-destructive">Das Diagramm konnte nicht angezeigt werden.</p>;
  }
  return <div ref={ref} className="h-96 w-full overflow-hidden rounded-lg border border-border bg-surface" />;
}

interface PlotlyApi {
  react: (el: HTMLElement, data: unknown[], layout: unknown, config: unknown) => Promise<unknown>;
  purge: (el: HTMLElement) => void;
}
