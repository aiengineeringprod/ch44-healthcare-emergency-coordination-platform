import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import StateBadge, { stateLabel } from "../src/components/StateBadge";
import Stepper from "../src/components/Stepper";

describe("workflow state badges", () => {
  it.each([
    ["PROPOSED", "Proposed"],
    ["APPROVED", "Approved"],
    ["EXECUTING", "Executing"],
    ["SUCCEEDED", "Succeeded"],
    ["FAILED", "Failed"],
    ["UNKNOWN_OUTCOME", "Unknown outcome"],
  ])("shows %s as '%s'", (state, label) => {
    render(<StateBadge state={state} />);
    const badge = screen.getByTestId("state-badge");
    expect(badge).toHaveTextContent(label);
    expect(badge).toHaveAttribute("data-state", state);
    expect(stateLabel(state)).toBe(label);
  });

  it("falls back to a readable label for unknown states", () => {
    expect(stateLabel("SOMETHING_NEW")).toBe("something new");
  });
});

describe("workflow stepper", () => {
  const order = ["situation_awareness", "capacity_forecast", "patient_flow"];

  it("marks completed nodes and the next active node", () => {
    render(<Stepper order={order} completed={["situation_awareness"]} status="RUNNING" />);
    const items = screen.getAllByRole("listitem");
    expect(items[0]).toHaveAttribute("data-done", "true");
    expect(items[1]).toHaveClass("step-active");
    expect(items[2]).toHaveAttribute("data-done", "false");
  });

  it("does not mark an active step when the run is not running", () => {
    render(<Stepper order={order} completed={[]} status="PAUSED" />);
    expect(document.querySelector(".step-active")).toBeNull();
  });
});
