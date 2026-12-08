// @vitest-environment jsdom
import { createRef, useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Composer } from "@/components/chat/Composer";
import type { PromptItem } from "@/lib/prompts";
import type { SkillItem } from "@/lib/skills";

// jsdom hat kein scrollIntoView
Element.prototype.scrollIntoView = () => {};

afterEach(cleanup);

const prompt = (id: number, name: string, body: string): PromptItem => ({
  id, name, description: "", body, placeholders: [], is_public: false, owner_id: 1, owner: null, mine: true, updated_at: null,
});
const PROMPTS = [prompt(1, "Zusammenfassung", "Fasse {{thema}} für {{zielgruppe}} zusammen."), prompt(2, "Übersetzen", "Übersetze ins Englische:")];

const SKILL: SkillItem = {
  id: 7, name: "Vertrag prüfen", description: "Prüft Verträge", is_public: false, owner_id: 1, owner: null,
  mine: true, version: 1, has_scripts: false, files: [], updated_at: null,
};

function Harness({ onSubmit = () => {}, onSelectSkill = () => {}, skill = null }: { onSubmit?: () => void; onSelectSkill?: (s: SkillItem | null) => void; skill?: SkillItem | null }) {
  const [value, setValue] = useState("");
  return (
    <Composer
      value={value}
      onChange={setValue}
      onSubmit={onSubmit}
      onStop={() => {}}
      streaming={false}
      attachments={[]}
      onAttach={() => {}}
      onRemoveAttachment={() => {}}
      knowledge={[]}
      selectedKnowledge={null}
      onSelectKnowledge={() => {}}
      knowledgeLocked={false}
      models={[]}
      selectedModel=""
      onSelectModel={() => {}}
      recording={false}
      onToggleMic={() => {}}
      textareaRef={createRef<HTMLTextAreaElement>()}
      prompts={PROMPTS}
      skills={[SKILL]}
      skill={skill}
      onSelectSkill={onSelectSkill}
    />
  );
}

const box = () => screen.getByRole("textbox") as HTMLTextAreaElement;

describe("Composer: Prompt-Menü", () => {
  it("öffnet mit / und filtert beim Tippen", () => {
    render(<Harness />);
    expect(screen.queryByRole("listbox")).toBeNull();
    fireEvent.change(box(), { target: { value: "/" } });
    expect(screen.getAllByRole("option")).toHaveLength(3); // Skill und zwei Prompts
    fireEvent.change(box(), { target: { value: "/über" } });
    expect(screen.getAllByRole("option")).toHaveLength(1);
    fireEvent.change(box(), { target: { value: "/ über" } });
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("fügt den Prompt mit Enter ein und sendet dabei nicht", () => {
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} />);
    fireEvent.change(box(), { target: { value: "/zus" } });
    fireEvent.keyDown(box(), { key: "Enter" });
    expect(box().value).toBe("Fasse {{thema}} für {{zielgruppe}} zusammen.");
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("wählt mit den Pfeiltasten und schließt mit Escape", () => {
    render(<Harness />);
    fireEvent.change(box(), { target: { value: "/" } });
    fireEvent.keyDown(box(), { key: "ArrowDown" });
    expect(screen.getAllByRole("option")[1].getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(box(), { key: "Escape" });
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(box().value).toBe("/");
  });

  it("wählt per Klick", () => {
    render(<Harness />);
    fireEvent.change(box(), { target: { value: "/" } });
    fireEvent.mouseDown(screen.getAllByRole("option")[2]);
    expect(box().value).toBe("Übersetze ins Englische:");
  });
});

describe("Composer: Skills", () => {
  it("wählt einen Skill aus dem Menü, leert das Feld und meldet ihn", () => {
    const onSelectSkill = vi.fn();
    render(<Harness onSelectSkill={onSelectSkill} />);
    fireEvent.change(box(), { target: { value: "/vertr" } });
    fireEvent.keyDown(box(), { key: "Enter" });
    expect(onSelectSkill).toHaveBeenCalledWith(SKILL);
    expect(box().value).toBe("");
  });

  it("zeigt den gewählten Skill als Chip und entfernt ihn per Knopf", () => {
    const onSelectSkill = vi.fn();
    render(<Harness skill={SKILL} onSelectSkill={onSelectSkill} />);
    expect(screen.getByText("Skill: Vertrag prüfen")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Skill entfernen"));
    expect(onSelectSkill).toHaveBeenCalledWith(null);
  });
});
