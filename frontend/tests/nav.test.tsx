import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { CHECK_ITEM, DOMAIN_NAV, KB_ITEMS, flatNav } from "../src/nav";
import App from "../src/App";

describe("left navigation contract", () => {
  it("lists Knowledge Base items in the mandated order", () => {
    expect(KB_ITEMS.map((i) => i.label)).toEqual([
      "Term glossary",
      "About this Project",
      "Tools & Frameworks",
      "Explain the Code",
      "API Reference",
    ]);
  });

  it("places Check My Understanding as the very last menu item", () => {
    const items = flatNav();
    expect(items[items.length - 1].label).toBe("Check My Understanding");
    expect(CHECK_ITEM.to).toBe("/kb/check");
  });

  it("keeps domain menus before the Knowledge Base", () => {
    const domainLabels = DOMAIN_NAV.items.map((i) => i.label);
    expect(domainLabels[0]).toBe("Dashboard");
    expect(domainLabels).toContain("Approvals");
    expect(flatNav().findIndex((i) => i.label === "Term glossary")).toBeGreaterThan(domainLabels.length - 1);
  });

  it("renders the Knowledge Base menu inside the sidebar in order", async () => {
    // App performs a dev login on mount; stub fetch so the shell renders offline.
    globalThis.fetch = (async () => new Response(JSON.stringify({ access_token: "t" }), { status: 200 })) as typeof fetch;
    render(<MemoryRouter initialEntries={["/kb/glossary"]}><App /></MemoryRouter>);
    const menu = await screen.findByTestId("kb-menu");
    const labels = within(menu).getAllByRole("link").map((a) => a.textContent);
    expect(labels).toEqual(KB_ITEMS.map((i) => i.label));
    expect(screen.getByTestId("check-last").textContent).toBe("Check My Understanding");
  });
});
