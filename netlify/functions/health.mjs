export default async (req) => {
  const tier = req.headers.get("x-sherlock-tier") === "trial" ? "trial" : "prod";
  const apiKeyConfigured =
    tier === "trial"
      ? Boolean(Netlify.env.get("SHERLOCK_TRIAL_KEY"))
      : Boolean(Netlify.env.get("SHERLOCK_PROD_KEY") || Netlify.env.get("Sherlock_Prod_Key"));
  const model = Netlify.env.get("SHERLOCK_MODEL") || "gemini-3.5-flash-lite";

  return Response.json(
    {
      ok: true,
      model,
      tier,
      api_key_configured: apiKeyConfigured,
      zero_pii_logging: true,
    },
    { headers: { "Cache-Control": "no-store" } }
  );
};

export const config = {
  path: "/api/health",
};
