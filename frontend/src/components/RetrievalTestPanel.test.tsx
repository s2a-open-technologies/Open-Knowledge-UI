// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { StageView } from "@/components/RetrievalTestPanel";
import type { TraceStage } from "@/lib/types";

afterEach(cleanup);

describe("StageView", () => {
  it("zeigt die Fragen des Query-Enhancements als Liste", () => {
    const stage = { stage: "query_enhancement", queries: ["frage a", "frage b"] } as unknown as TraceStage;
    const { getByText } = render(<StageView stage={stage} />);
    expect(getByText("frage a")).toBeTruthy();
    expect(getByText("frage b")).toBeTruthy();
  });

  it("stürzt nicht ab, wenn die Suchstufe nur die Anzahl der Fragen meldet", () => {
    // Die Suchstufe liefert `queries` als Zahl (len), nicht als Liste: Regression "a.map is not a function"
    const stage = { stage: "search", queries: 3, per_collection: { kb: 5 } } as unknown as TraceStage;
    const { getByText } = render(<StageView stage={stage} />);
    expect(getByText("Suchfragen: 3")).toBeTruthy();
  });
});
