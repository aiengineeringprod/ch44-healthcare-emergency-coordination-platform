import { ApiProblem } from "../api";

export default function Problem({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof ApiProblem ? `${error.code}: ${error.message}` : String(error);
  return (
    <div className="problem" role="alert" data-testid="problem">
      <strong>Request not completed.</strong> {message}
    </div>
  );
}
