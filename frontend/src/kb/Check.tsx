import { useState } from "react";
import { QUESTIONS } from "./data";

/** Check My Understanding: multiple-choice questions with immediate feedback and a final score. */
export default function Check() {
  const [picked, setPicked] = useState<Record<string, number>>({});
  const answered = Object.keys(picked).length;
  const score = QUESTIONS.filter((q) => picked[q.id] === q.answer).length;
  const done = answered === QUESTIONS.length;

  return (
    <section>
      <h1>Check My Understanding</h1>
      <p className="muted">{QUESTIONS.length} questions grounded in this project. Pick one answer per question to see the explanation.</p>
      {QUESTIONS.map((q, i) => {
        const choice = picked[q.id];
        return (
          <fieldset key={q.id} className="card" style={{ marginBottom: "0.8rem", border: "1px solid var(--line)" }} data-testid="question">
            <legend><strong>Question {i + 1} of {QUESTIONS.length}</strong></legend>
            <p>{q.prompt}</p>
            {q.options.map((opt, idx) => {
              const cls = choice === undefined ? "" : idx === q.answer ? "correct" : choice === idx ? "wrong" : "";
              return (
                <button
                  key={opt}
                  type="button"
                  className={`quiz-option ${cls}`}
                  disabled={choice !== undefined}
                  onClick={() => setPicked((p) => ({ ...p, [q.id]: idx }))}
                  aria-label={`${q.id} option ${idx + 1}: ${opt}`}
                >
                  {String.fromCharCode(65 + idx)}. {opt}
                </button>
              );
            })}
            {choice !== undefined && (
              <p className="feedback" role="status" data-testid="feedback">
                {choice === q.answer ? "Correct. " : "Not quite. "}{q.explanation}
              </p>
            )}
          </fieldset>
        );
      })}
      <div className="card" data-testid="score">
        {done ? <h2>Score: {score} / {QUESTIONS.length}</h2> : <p className="muted">Answered {answered} of {QUESTIONS.length}. Your score appears when all are answered.</p>}
        {done && <button onClick={() => setPicked({})}>Try again</button>}
      </div>
    </section>
  );
}
