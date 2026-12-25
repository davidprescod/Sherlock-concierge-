export default async () => {
  // Serverless functions are stateless; client-side metadata is also kept in localStorage.
  return Response.json(
    {
      events: [],
      note: "Zero-PII metadata-only mode active; no raw transcripts or learner PII are persisted.",
    },
    { headers: { "Cache-Control": "no-store" } }
  );
};

export const config = {
  path: "/api/audit-log",
};
