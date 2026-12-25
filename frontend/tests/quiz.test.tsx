import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import Check from "../src/kb/Check";
import { QUESTIONS } from "../src/kb/data";

describe("Check My Understanding", () => {
  it("has at least seven grounded multiple-choice questions with four options each", () => {
    expect(QUESTIONS.length).toBeGreaterThanOrEqual(7);
    for (const q of QUESTIONS) {
      expect(q.options).toHaveLength(4);
      expect(q.answer).toBeGreaterThanOrEqual(0);
      expect(q.answer).toBeLessThan(4);
      expect(q.explanation.length).toBeGreaterThan(20);
    }
  });

  it("renders every question and gives immediate feedback on a pick", () => {
    render(<Check />);
    expect(screen.getAllByTestId("question")).toHaveLength(QUESTIONS.length);
    const first = QUESTIONS[0];
    fireEvent.click(screen.getByLabelText(`${first.id} option ${first.answer + 1}: ${first.options[first.answer]}`));
    expect(screen.getByTestId("feedback").textContent).toContain("Correct.");
  });

  it("shows the final score only after all questions are answered", () => {
    render(<Check />);
    expect(screen.queryByText(/Score:/)).toBeNull();
    for (const q of QUESTIONS) {
      fireEvent.click(screen.getByLabelText(`${q.id} option ${q.answer + 1}: ${q.options[q.answer]}`));
    }
    expect(screen.getByText(`Score: ${QUESTIONS.length} / ${QUESTIONS.length}`)).toBeInTheDocument();
  });
});
