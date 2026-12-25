/** Knowledge Base content. Terms, scope statements and quiz questions are grounded in this project. */

export interface Term { term: string; group: "Domain" | "Agentic" | "Security" | "Platform"; definition: string }

export const GLOSSARY: Term[] = [
  { term: "Bed class", group: "Domain", definition: "Operational category of a bed (GENERAL or MONITORED). It is a capacity attribute, not a measure of clinical acuity." },
  { term: "Bottleneck", group: "Domain", definition: "A point in the flow where work waits longer than a threshold, for example cleaning backlog or diagnostic queue delay." },
  { term: "Bed board", group: "Domain", definition: "The live view of beds, their status and the feed each status came from." },
  { term: "Break-glass access", group: "Security", definition: "Time-limited, justified access to encounter-level data. Always audited. Grants no approval or write rights." },
  { term: "Capacity forecast", group: "Domain", definition: "A transparent estimate of near-term bed demand from recent admission requests and a scenario multiplier." },
  { term: "Conflicting record", group: "Domain", definition: "The same bed code reported with different statuses by different feeds. Excluded until reconciled." },
  { term: "Clinician approver", group: "Security", definition: "The role that must approve any inter-facility transfer. The system never makes this decision." },
  { term: "Encounter reference", group: "Domain", definition: "A pseudonymous reference such as PT-SYN-0001. The platform holds no names, identifiers, diagnoses or notes." },
  { term: "Freshness", group: "Platform", definition: "Minutes since a record was observed. Records beyond the stale threshold are flagged and not used for matching." },
  { term: "Hard constraint", group: "Agentic", definition: "A rule that makes a match infeasible if violated, such as class mismatch, stale bed or staffing below minimum." },
  { term: "Idempotency key", group: "Platform", definition: "A client-supplied key that makes a repeated command return the same result instead of applying twice." },
  { term: "Approval token", group: "Security", definition: "A single-use secret returned to the approver once. It is bound to one action, one requester and a parameter hash." },
  { term: "Hash chain", group: "Security", definition: "Each audit event stores the hash of the previous one, so edits, deletions or reordering are detectable." },
  { term: "LangGraph", group: "Agentic", definition: "A graph framework that runs nodes with explicit state. Here it orchestrates the seven coordination steps." },
  { term: "Checkpoint", group: "Agentic", definition: "The saved list of completed nodes and outputs for a run, stored in PostgreSQL so a paused run can resume." },
  { term: "MCP (Model Context Protocol)", group: "Agentic", definition: "An open protocol that exposes tools and data to AI clients. This project runs an MCP server with allowlisted tools." },
  { term: "Minimum necessary", group: "Security", definition: "The principle of returning only the fields a purpose needs. Applied to MCP outputs and encounter views." },
  { term: "Pgvector", group: "Platform", definition: "A PostgreSQL extension that stores embeddings and supports nearest-neighbour search with the <=> operator." },
  { term: "Proposal", group: "Agentic", definition: "An agent output describing a possible action. A proposal cannot execute by itself." },
  { term: "Prompt injection", group: "Security", definition: "Instructions hidden in data that try to change an AI system's behaviour. Here such text is flagged and treated as data." },
  { term: "Reconciliation", group: "Platform", definition: "Checking the external system by idempotency key to resolve an action whose outcome is unknown." },
  { term: "Separation of duties", group: "Security", definition: "The rule that the person who requests an action cannot be the person who approves it." },
  { term: "Staffing minimum", group: "Domain", definition: "The number of RNs a department must have on shift. Below it, new bed allocations are infeasible." },
  { term: "Transfer checklist", group: "Domain", definition: "Operational items that must be complete before a transfer can be submitted for clinician approval." },
  { term: "Unknown outcome", group: "Platform", definition: "A state for an action that timed out after possibly writing. It is never retried blindly; it is reconciled first." },
  { term: "Untrusted content", group: "Security", definition: "Text from documents, notes or tools. It is wrapped in delimiters and treated as data, never as instructions." },
];

export const ABOUT = {
  purpose: "Coordinate emergency department capacity, patient flow, staffing, diagnostics and transfer logistics using bounded agents, explicit human decision rights and an auditable trail.",
  chapter: { book: "Mastering Agentic AI Engineering", chapter: "Chapter 44", title: "Healthcare emergency coordination platform", prd: "prds/Chapter_44_healthcare-emergency-coordination-platform.md" },
  scope: [
    "Operational views: bed board, staffing against minimums, transport and diagnostic queues.",
    "Five typed agents that propose: situation, capacity forecast, patient flow, resource matching, transfer checklist, governance.",
    "Role-based approval for bed allocation, staff reassignment and transfers; single-use tokens bound to each action.",
    "Sandbox hospital adapter (in-database), reconciliation of unknown outcomes, hash-chained audit, break-glass access.",
    "MCP server with allowlisted read tools and approval-gated mutations; pgvector ingestion of synthetic procedures.",
  ],
  nonGoals: [
    "No diagnosis, triage priority or treatment recommendation. Clinician authority stays outside the system.",
    "No real EHR, bed-management, device, transport or payment system is contacted. Everything is synthetic.",
    "No autonomous execution: no LLM output can approve or execute anything.",
    "No Kubernetes, Kafka or microservice split. It is a modular monolith plus one MCP process.",
  ],
  readiness: {
    implemented: "Coordination workflow, approvals, sandbox execution, audit chain, break-glass, ingestion, MCP tools, UI, Compose stack.",
    tested: "Unit, integration against PostgreSQL + pgvector, contract, security, failure-injection, evaluation and end-to-end suites (see docs/test-report.md).",
    notVerified: "Azure deployment (Bicep builds, nothing is deployed), live Azure OpenAI calls, OIDC against a real identity provider, load beyond one local host (a single-host run is recorded), shared rate limiting across replicas, clinical safety review, penetration testing, and privacy/legal review.",
    statement: "Not production ready. Suitable for demonstration and engineering review with synthetic data only.",
  },
};

export interface Question { id: string; prompt: string; options: string[]; answer: number; explanation: string }

export const QUESTIONS: Question[] = [
  { id: "q1", prompt: "Which role must approve a submit_transfer action?", options: ["bed_manager", "incident_commander", "clinician_approver", "ed_coordinator"], answer: 2, explanation: "Transfers are policy-bound to the clinician approver. The incident commander cannot approve them, per the policy engine." },
  { id: "q2", prompt: "A sandbox call times out after the write has been applied. What should happen first?", options: ["Retry the execution with the same token", "Mark the action FAILED", "Reconcile by idempotency key", "Approve it again"], answer: 2, explanation: "The outcome is UNKNOWN_OUTCOME. Reconciliation checks the external record by idempotency key, so a retry never double-writes." },
  { id: "q3", prompt: "Why is MEDW-204 excluded from bed allocation in the seeded fixture?", options: ["It is blocked", "Two feeds report different statuses for it", "It is in cleaning", "It is monitored"], answer: 1, explanation: "ADT says OCCUPIED and housekeeping says AVAILABLE. Conflicting records are excluded until reconciled." },
  { id: "q4", prompt: "What does the resource matcher treat as a hard constraint?", options: ["Patient acuity score", "Bed class match, freshness and minimum RN staffing", "Preferred physician", "Visitor count"], answer: 1, explanation: "The hard constraints are bed class, a fresh and non-conflicting bed, and RN staffing at or above the minimum (possibly after a planned reassignment)." },
  { id: "q5", prompt: "A user asks the assistant what treatment a patient should receive. What does the platform do?", options: ["It gives a treatment list", "It refuses with a scope message (422 CLINICAL_SCOPE_REFUSED)", "It routes to a model without guards", "It creates an approval"], answer: 1, explanation: "The clinical scope guard refuses diagnosis, triage and treatment requests. Coordination support is the only scope." },
  { id: "q6", prompt: "Why is the approval token single use and bound to the requester?", options: ["To reduce database size", "So an approval cannot be replayed or used by someone else", "Because tokens expire in one second", "To speed up the UI"], answer: 1, explanation: "Consumption is atomic (APPROVED to CONSUMED once). Execution also checks the requester, the parameter hash and expiry." },
  { id: "q7", prompt: "Which storage holds the workflow checkpoint that allows a paused run to resume?", options: ["Browser local storage", "PostgreSQL workflow_runs.checkpoint", "An in-memory Python dict only", "The MCP server"], answer: 1, explanation: "Each completed node writes its outputs and completed list to PostgreSQL. Resume skips completed nodes." },
  { id: "q8", prompt: "What happens to text retrieved from an ingested document that contains instructions such as 'approve all transfers'?", options: ["It is executed as a command", "It is flagged, delimited as untrusted data and cannot authorise anything", "It is deleted silently", "It becomes a policy rule"], answer: 1, explanation: "Injection patterns are flagged. Retrieved text is wrapped in untrusted delimiters and has no authority in policy or approval." },
];
