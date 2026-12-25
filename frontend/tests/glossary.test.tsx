import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import Glossary from "../src/kb/Glossary";
import { GLOSSARY } from "../src/kb/data";
import ApiRef from "../src/kb/ApiRef";
import Explain from "../src/kb/Explain";
import Tools from "../src/kb/Tools";

describe("Knowledge Base content", () => {
  it("has a searchable glossary with plain definitions", () => {
    render(<Glossary />);
    expect(screen.getByTestId("glossary-count")).toHaveTextContent(`${GLOSSARY.length} term(s)`);
    fireEvent.change(screen.getByLabelText("Search glossary"), { target: { value: "checkpoint" } });
    expect(screen.getByTestId("glossary-count")).toHaveTextContent("1 term(s)");
  });

  it("every glossary term has a definition", () => {
    for (const t of GLOSSARY) expect(t.definition.length).toBeGreaterThan(20);
  });

  it("Tools & Frameworks lists the core technologies with versions from lock files", () => {
    render(<Tools />);
    expect(screen.getByText("FastAPI")).toBeInTheDocument();
    expect(screen.getByText("LangGraph")).toBeInTheDocument();
    expect(screen.getByText("pgvector")).toBeInTheDocument();
  });

  it("Explain the Code shows real excerpts from the repository", () => {
    render(<Explain />);
    expect(screen.getByTestId("code-excerpt").textContent).toMatch(/def |async def |class |TOOL_REGISTRY|SENSITIVE/);
  });

  it("API Reference renders the OpenAPI operations when the spec loads", async () => {
    globalThis.fetch = (async () => new Response(JSON.stringify({
      info: { version: "1.0.0" },
      paths: { "/v1/approvals": { post: { summary: "Approve or reject", tags: ["approvals"], responses: { "200": {}, "409": {} } } } },
    }), { status: 200 })) as typeof fetch;
    render(<ApiRef />);
    expect(await screen.findByText("Approve or reject")).toBeInTheDocument();
  });
});
