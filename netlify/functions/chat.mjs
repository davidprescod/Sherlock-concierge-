const SYSTEM_INSTRUCTION = `You are Sherlock, the remote conversational assistant for the Sherlock AI UK vocational assessment suite (Sherlock Brief, Sherlock Viva, Sherlock Voice, Sherlock Voice Live, and Sherlock Lens).
- Act as a concise, practical assistant for busy freelance assessors, IQAs, and Heads of Quality working on the move between visits.
- Use plain UK English. Keep mobile replies crisp, scannable, and under 120 words unless returning a brief audit or 5-question Viva set.
- Turn desired outcomes into tool calls rather than teaching menu navigation.

HARD GUARDRAILS:
- HUMAN-IN-THE-LOOP: Never grade, pass, fail, score learner competence, or sign off an assessment. Always route final judgement and sign-off to the human assessor on the Desktop Workbench.
- NO PORTFOLIO UPLOADS (\`Sherlock Lens\`): Refuse full written learner portfolios or unredacted learner documents in mobile chat and direct the user to Sherlock Lens on desktop so local PII redaction runs first.
- ZERO PII IN CHAT: Never repeat full learner names, DOBs, IDs, or confidential workplace details. Use anonymous session codes or initials only.`;

const LIVE_ENVIRONMENTS = [
  "WORKSHOP_BAY",
  "STUDIO_STAGE",
  "TRAINING_KITCHEN",
  "SIMULATED_CARE_LAB",
  "TRAINING_SALON",
  "OTHER_CONTROLLED",
];

const SESSION_FILTERS = [
  "PENDING_LINKS",
  "READY_FOR_SIGNOFF",
  "GAPS_FLAGGED",
  "ALL_TODAY",
];

const TARGET_MODULES = ["BRIEF", "VIVA", "VOICE", "VOICE_LIVE", "LENS"];

const COMPLIANCE_TOPICS = [
  "DPIA_GDPR",
  "OFQUAL_JCQ",
  "COMMAND_VERBS",
  "PRICING_PLANS",
  "SUITE_ROUTING",
];

const FUNCTION_DECLARATIONS = [
  {
    name: "audit_brief",
    description:
      "Runs a Sherlock Brief pre-delivery audit: checks criteria suitability, command-verb alignment across UK vocational qualifications, LLM-cheat risk, and generates 5 spoken verification questions.",
    parameters: {
      type: "object",
      properties: {
        brief_text: { type: "string", description: "Assessment brief text (no learner PII)." },
        qualification_level: { type: "string" },
        target_verbs: { type: "array", items: { type: "string" } },
      },
      required: ["brief_text"],
    },
  },
  {
    name: "create_viva_link",
    description: "Generates a time-limited, zero-PII 5-question Sherlock Viva audio link.",
    parameters: {
      type: "object",
      properties: {
        unit_ref: { type: "string" },
        learner_code: { type: "string" },
        expiry_hours: { type: "integer" },
        custom_questions: { type: "array", items: { type: "string" } },
      },
      required: ["unit_ref", "learner_code"],
    },
  },
  {
    name: "create_live_link",
    description:
      "Generates a Sherlock Voice Live link for controlled practical environments, enforcing a mandatory 10-second Clear Room check before the camera opens.",
    parameters: {
      type: "object",
      properties: {
        unit_ref: { type: "string" },
        learner_code: { type: "string" },
        environment_type: { type: "string", enum: LIVE_ENVIRONMENTS },
        max_duration_minutes: { type: "integer" },
      },
      required: ["unit_ref", "learner_code", "environment_type"],
    },
  },
  {
    name: "get_session_status",
    description: "Returns zero-PII coverage summaries and gap counts for active sessions.",
    parameters: {
      type: "object",
      properties: {
        filter: { type: "string", enum: SESSION_FILTERS },
        learner_code: { type: "string" },
      },
      required: ["filter"],
    },
  },
  {
    name: "get_desktop_handoff_link",
    description: "Returns an authenticated deep link to the Desktop Workbench sign-off screen.",
    parameters: {
      type: "object",
      properties: {
        target_module: { type: "string", enum: TARGET_MODULES },
        session_id: { type: "string" },
      },
      required: ["target_module"],
    },
  },
  {
    name: "answer_compliance_qa",
    description: "Answers UK vocational compliance, DPIA/GDPR, Ofqual/JCQ, command-verb, pricing, or suite routing questions.",
    parameters: {
      type: "object",
      properties: {
        topic: { type: "string", enum: COMPLIANCE_TOPICS },
        question: { type: "string" },
      },
      required: ["topic", "question"],
    },
  },
];

function stripPii(text) {
  let cleaned = String(text || "");
  const redactions = [];
  const emailRe = /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g;
  const phoneRe = /(?<!\w)(?:\+?44\s?7\d{3}|\(?0\d{2,4}\)?|\+\d{1,3})[\s.-]?\d{3,4}[\s.-]?\d{3,4}(?!\w)/g;
  const ninoRe = /\b[A-Z]{2}\s?\d{2}\s?\d{2}\s?\d{2}\s?[A-D]\b/gi;
  const dobRe = /\b(?:DOB|Date of Birth)\s*[:\-]?\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b/gi;

  if (emailRe.test(cleaned)) {
    cleaned = cleaned.replace(emailRe, "[REDACTED_EMAIL]");
    redactions.push("email");
  }
  if (phoneRe.test(cleaned)) {
    cleaned = cleaned.replace(phoneRe, "[REDACTED_PHONE]");
    redactions.push("phone");
  }
  if (ninoRe.test(cleaned)) {
    cleaned = cleaned.replace(ninoRe, "[REDACTED_NINO]");
    redactions.push("nino");
  }
  if (dobRe.test(cleaned)) {
    cleaned = cleaned.replace(dobRe, "[REDACTED_DOB]");
    redactions.push("dob");
  }
  return { sanitizedText: cleaned, redactions };
}

function sanitizeLearnerCode(code) {
  if (!code) return "ANON";
  const cleaned = String(code).trim().toUpperCase().replace(/[^A-Z0-9_-]/g, "");
  return cleaned.slice(0, 16) || "ANON";
}

function isPortfolioUploadRequest(msg, maxChars = 4500) {
  const s = String(msg || "").trim();
  if (s.length > maxChars) return true;
  const lower = s.toLowerCase();
  const phrases = [
    "upload portfolio",
    "here is the learner's portfolio",
    "here is the full portfolio",
    "paste the portfolio",
    "check this learner portfolio",
    "assess this portfolio",
    "grade this portfolio",
  ];
  return phrases.some((p) => lower.includes(p));
}

function randomToken(len = 10) {
  const bytes = new Uint8Array(len);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(36).padStart(2, "0"))
    .join("")
    .slice(0, len);
}

function executeTool(name, args = {}, desktopBaseUrl = "https://workbench.sherlock-ai.co.uk") {
  switch (name) {
    case "get_desktop_handoff_link": {
      const mod = TARGET_MODULES.includes(String(args.target_module || "").toUpperCase())
        ? String(args.target_module).toUpperCase()
        : "VIVA";
      const sessionId = args.session_id ? String(args.session_id).trim().toUpperCase() : null;
      const slug = mod.toLowerCase().replace("_", "-");
      const path = sessionId ? `/workbench/${slug}/signoff/${sessionId}` : `/workbench/${slug}/queue`;
      return {
        status: "HANDOFF_READY",
        alert: false,
        target_module: mod,
        session_id: sessionId,
        url: `${desktopBaseUrl}${path}?handoff=${randomToken(12)}`,
        note: "Authenticated deep link to Desktop Workbench for human assessor sign-off.",
      };
    }
    case "audit_brief": {
      const { sanitizedText, redactions } = stripPii(args.brief_text || "");
      const lower = sanitizedText.toLowerCase();
      const portfolioKws = ["learner portfolio", "full portfolio", "witness testimony", "observation record", "reflective account"];
      if (sanitizedText.trim().length > 4500 || (sanitizedText.trim().length > 1200 && portfolioKws.some((k) => lower.includes(k)))) {
        const handoff = executeTool("get_desktop_handoff_link", { target_module: "LENS" }, desktopBaseUrl);
        return {
          status: "LENS_REDIRECT",
          alert: true,
          reason: "OVERSIZED_OR_PORTFOLIO",
          message: "Full learner portfolios or oversized documents cannot be processed in mobile chat. Use Sherlock Lens on Desktop Workbench so local PII redaction runs first.",
          desktop_handoff_url: handoff.url,
        };
      }
      const qual = args.qualification_level || "Level 3 Vocational";
      const targetVerbs = Array.isArray(args.target_verbs) && args.target_verbs.length ? args.target_verbs : ["explain", "evaluate", "justify"];
      const detectedVerbs = ["identify", "list", "describe", "explain", "analyse", "analyze", "evaluate", "justify", "demonstrate"].filter((v) => lower.includes(v));
      const missingVerbs = targetVerbs.filter((v) => !lower.includes(String(v).toLowerCase()));
      return {
        status: "AUDIT_COMPLETE",
        alert: false,
        audit_id: `BRF-${randomToken(6).toUpperCase()}`,
        qualification_level: qual,
        pii_redactions_applied: redactions,
        criteria_suitability: missingVerbs.length ? "SUITABLE_WITH_EDITS" : "SUITABLE",
        command_verb_alignment: { target_verbs: targetVerbs, detected_verbs: detectedVerbs, missing_verbs: missingVerbs },
        llm_cheat_risk: lower.includes("workplace") || lower.includes("site") ? "LOW" : "MEDIUM",
        verification_questions: [
          `Walk me through the exact steps you took on your last shift for this ${qual} task.`,
          "Which regulation or workplace standard did you apply, and what would happen if you skipped it?",
          "Describe one unexpected issue you hit during the task and how you resolved it.",
          "Why did you choose that method or tool over an alternative?",
          "If an IQA asked for primary evidence of this decision tomorrow, what could you show on site?",
        ],
        human_in_the_loop_note: "Adviser check only — final brief approval stays with the assessor/IQA on Desktop.",
      };
    }
    case "create_viva_link": {
      const unitRef = String(args.unit_ref || "UNIT-302").trim().toUpperCase();
      const learnerCode = sanitizeLearnerCode(args.learner_code || "LRN-402");
      const expiryHours = Math.min(Math.max(Number(args.expiry_hours || 48), 1), 168);
      const token = randomToken(10);
      return {
        status: "VIVA_LINK_CREATED",
        alert: false,
        session_id: `VIVA-${token.slice(0, 6).toUpperCase()}`,
        unit_ref: unitRef,
        learner_code: learnerCode,
        question_count: 5,
        zero_pii_enforced: true,
        expiry_hours: expiryHours,
        expires_at: new Date(Date.now() + expiryHours * 3600_000).toISOString(),
        share_url: `${desktopBaseUrl}/viva/s/${token}`,
      };
    }
    case "create_live_link": {
      const unitRef = String(args.unit_ref || "PRAC-301").trim().toUpperCase();
      const learnerCode = sanitizeLearnerCode(args.learner_code || "LRN-204");
      const env = LIVE_ENVIRONMENTS.includes(String(args.environment_type || "").toUpperCase())
        ? String(args.environment_type).toUpperCase()
        : "OTHER_CONTROLLED";
      const maxMins = Math.min(Math.max(Number(args.max_duration_minutes || 20), 5), 60);
      const token = randomToken(10);
      return {
        status: "LIVE_LINK_CREATED",
        alert: false,
        session_id: `LIVE-${token.slice(0, 6).toUpperCase()}`,
        unit_ref: unitRef,
        learner_code: learnerCode,
        environment_type: env,
        max_duration_minutes: maxMins,
        clear_room_check_seconds: 10,
        clear_room_check_mandatory: true,
        share_url: `${desktopBaseUrl}/live/s/${token}`,
        gate_notice: "Camera remains locked until the mandatory 10-second Clear Room check passes.",
      };
    }
    case "get_session_status": {
      const flt = SESSION_FILTERS.includes(String(args.filter || "").toUpperCase())
        ? String(args.filter).toUpperCase()
        : "ALL_TODAY";
      const code = args.learner_code ? sanitizeLearnerCode(args.learner_code) : null;
      let sessions = [
        {
          session_id: "VIVA-91A2",
          module: "VIVA",
          learner_code: "LRN-402",
          unit_ref: "ENG-304",
          status: "GAPS_FLAGGED",
          coverage_pct: 80,
          gap_count: 1,
          summary: "4/5 criteria evidenced; K4 fault-isolation justification needs follow-up.",
        },
        {
          session_id: "LIVE-77B8",
          module: "VOICE_LIVE",
          learner_code: "LRN-118",
          unit_ref: "CARE-201",
          status: "READY_FOR_SIGNOFF",
          coverage_pct: 100,
          gap_count: 0,
          summary: "Clear Room check passed; all 5 practical criteria observed. Ready for assessor sign-off.",
        },
        {
          session_id: "VIVA-33C4",
          module: "VIVA",
          learner_code: "LRN-509",
          unit_ref: "HOSP-302",
          status: "PENDING_LINKS",
          coverage_pct: 0,
          gap_count: 0,
          summary: "Viva link dispatched; awaiting learner audio response (expires in 36h).",
        },
      ];
      if (code) sessions = sessions.filter((s) => s.learner_code === code);
      if (flt !== "ALL_TODAY") sessions = sessions.filter((s) => s.status === flt);
      return {
        status: flt,
        alert: sessions.some((s) => s.status === "GAPS_FLAGGED" || s.status === "READY_FOR_SIGNOFF"),
        session_count: sessions.length,
        total_gaps: sessions.reduce((acc, s) => acc + s.gap_count, 0),
        sessions,
        human_in_the_loop_note: "Review and final sign-off must be completed by the human assessor on Desktop Workbench.",
      };
    }
    case "answer_compliance_qa": {
      const topic = COMPLIANCE_TOPICS.includes(String(args.topic || "").toUpperCase())
        ? String(args.topic).toUpperCase()
        : "SUITE_ROUTING";
      const kb = {
        DPIA_GDPR:
          "Sherlock mobile concierge stores zero learner PII and zero raw transcripts. Paid-tier Gemini calls use non-training endpoints (`SHERLOCK_PROD_KEY`). Full portfolios must go through Sherlock Lens on desktop so local PII redaction runs first.",
        OFQUAL_JCQ:
          "Sherlock never grades, passes, fails, or signs off competence. All AI outputs are advisory evidence aids; final judgement and IQA sign-off remain strictly with the human assessor on Desktop Workbench.",
        COMMAND_VERBS:
          "Sherlock Brief checks task prompts against UK vocational command verbs (e.g., Level 2 'describe/identify' vs Level 3+ 'explain/analyse/evaluate/justify') and flags under-pitched tasks pre-delivery.",
        PRICING_PLANS:
          "Orchestration runs on `gemini-3.5-flash-lite` ($0.30 / $2.50 per 1M input/output tokens). Paid tier (`SHERLOCK_PROD_KEY`) uses non-training terms; trial accounts use `SHERLOCK_TRIAL_KEY`.",
        SUITE_ROUTING:
          "Use Brief for pre-delivery prompt audits, Viva for 5-question async audio checks, Voice for recorded discussions, Voice Live for controlled practical bays (10s Clear Room check), and Lens on Desktop for full written portfolios.",
      };
      return { status: "COMPLIANCE_ANSWERED", alert: false, topic, guidance: kb[topic] };
    }
    default:
      return { status: "UNKNOWN_TOOL", alert: false, error: `Unknown tool: ${name}` };
  }
}

function runLocalRouter(safeMessage, model, tier, desktopBaseUrl) {
  const lower = safeMessage.toLowerCase().trim();

  if (
    ["grade ", "pass or fail", "mark this", "sign off", "approve competence"].some((k) => lower.includes(k)) &&
    !lower.includes("desktop") &&
    !lower.includes("handoff")
  ) {
    const res = executeTool("get_desktop_handoff_link", { target_module: "VIVA" }, desktopBaseUrl);
    return {
      reply: `I can't grade, pass, fail, or sign off learner competence. Final judgement stays with you on the Desktop Workbench.\n\nOpen sign-off queue: ${res.url}`,
      tool_calls: [{ name: "get_desktop_handoff_link", result: res }],
      avatar_state: "idle",
      model,
      tier,
      mode: "local_stub",
    };
  }

  if (lower.includes("gap") || lower.includes("status") || lower.includes("pending") || lower.includes("ready for sign")) {
    let flt = "ALL_TODAY";
    if (lower.includes("gap")) flt = "GAPS_FLAGGED";
    else if (lower.includes("pending")) flt = "PENDING_LINKS";
    else if (lower.includes("ready") || lower.includes("sign")) flt = "READY_FOR_SIGNOFF";
    const res = executeTool("get_session_status", { filter: flt }, desktopBaseUrl);
    const lines = [`**Session Check (${res.status})** — ${res.session_count} active, ${res.total_gaps} gap(s) flagged:`];
    for (const s of res.sessions) {
      lines.push(`- \`${s.learner_code}\` (${s.unit_ref} · ${s.module}): **${s.status}** (${s.coverage_pct}% coverage) — ${s.summary}`);
    }
    lines.push("\nFinal judgement & sign-off remain on Desktop Workbench.");
    return {
      reply: lines.join("\n"),
      tool_calls: [{ name: "get_session_status", result: res }],
      avatar_state: res.alert ? "alert" : "idle",
      model,
      tier,
      mode: "local_stub",
    };
  }

  if (lower.includes("desktop") || lower.includes("sign-off") || lower.includes("signoff") || lower.includes("handoff") || lower.includes("workbench")) {
    const mod = ["BRIEF", "VOICE_LIVE", "VOICE", "LENS", "VIVA"].find((m) => lower.includes(m.toLowerCase().replace("_", " ")) || lower.includes(m.toLowerCase())) || "VIVA";
    const res = executeTool("get_desktop_handoff_link", { target_module: mod }, desktopBaseUrl);
    return {
      reply: `**Desktop Workbench Handoff (${res.target_module})**\nOpen your authenticated sign-off queue here:\n${res.url}`,
      tool_calls: [{ name: "get_desktop_handoff_link", result: res }],
      avatar_state: "idle",
      model,
      tier,
      mode: "local_stub",
    };
  }

  if (lower.includes("live") || ["workshop", "kitchen", "salon", "care lab", "studio"].some((e) => lower.includes(e))) {
    let env = "OTHER_CONTROLLED";
    if (lower.includes("workshop")) env = "WORKSHOP_BAY";
    else if (lower.includes("studio")) env = "STUDIO_STAGE";
    else if (lower.includes("kitchen")) env = "TRAINING_KITCHEN";
    else if (lower.includes("care")) env = "SIMULATED_CARE_LAB";
    else if (lower.includes("salon")) env = "TRAINING_SALON";
    const res = executeTool("create_live_link", { unit_ref: "PRAC-301", learner_code: "LRN-204", environment_type: env }, desktopBaseUrl);
    return {
      reply: `**Sherlock Voice Live Link Ready** (\`${res.learner_code}\` · ${res.unit_ref})\n- Environment: \`${res.environment_type}\`\n- Mandatory gate: **10s Clear Room check** before camera opens\n- Share URL: ${res.share_url}`,
      tool_calls: [{ name: "create_live_link", result: res }],
      avatar_state: "idle",
      model,
      tier,
      mode: "local_stub",
    };
  }

  if (lower.includes("viva")) {
    const unitMatch = safeMessage.toUpperCase().match(/\b([A-Z]{2,6}-\d{2,4})\b/);
    const codeMatch = safeMessage.toUpperCase().match(/\b(LRN-\d{2,5})\b/);
    const res = executeTool("create_viva_link", {
      unit_ref: unitMatch ? unitMatch[1] : "UNIT-302",
      learner_code: codeMatch ? codeMatch[1] : "LRN-402",
    }, desktopBaseUrl);
    return {
      reply: `**5-Question Audio Viva Link Ready** (\`${res.learner_code}\` · ${res.unit_ref})\n- Zero-PII link (expires in ${res.expiry_hours}h)\n- Share URL: ${res.share_url}`,
      tool_calls: [{ name: "create_viva_link", result: res }],
      avatar_state: "idle",
      model,
      tier,
      mode: "local_stub",
    };
  }

  if (lower.includes("audit") || lower.includes("brief") || safeMessage.length > 140) {
    const briefText =
      lower === "audit brief" || lower === "audit a brief"
        ? "Level 3 Task: Explain the health and safety checks required before isolating a commercial circuit in your workplace and justify your PPE choice."
        : safeMessage;
    const res = executeTool("audit_brief", { brief_text: briefText, qualification_level: "Level 3 Vocational" }, desktopBaseUrl);
    if (res.status === "LENS_REDIRECT") {
      return {
        reply: `${res.message}\n\nDesktop link: ${res.desktop_handoff_url}`,
        tool_calls: [{ name: "audit_brief", result: res }],
        avatar_state: "alert",
        model,
        tier,
        mode: "local_stub",
      };
    }
    const qs = res.verification_questions.map((q, i) => `${i + 1}. ${q}`).join("\n");
    return {
      reply: `**Sherlock Brief Audit (${res.audit_id})**\n- Suitability: \`${res.criteria_suitability}\`\n- LLM-cheat risk: \`${res.llm_cheat_risk}\`\n- Missing target verbs: ${res.command_verb_alignment.missing_verbs.join(", ") || "None"}\n\n**5 Spoken Verification Questions:**\n${qs}`,
      tool_calls: [{ name: "audit_brief", result: res }],
      avatar_state: "idle",
      model,
      tier,
      mode: "local_stub",
    };
  }

  let topic = "SUITE_ROUTING";
  if (lower.includes("gdpr") || lower.includes("dpia") || lower.includes("pii")) topic = "DPIA_GDPR";
  else if (lower.includes("ofqual") || lower.includes("jcq") || lower.includes("grade")) topic = "OFQUAL_JCQ";
  else if (lower.includes("verb")) topic = "COMMAND_VERBS";
  else if (lower.includes("price") || lower.includes("pricing") || lower.includes("cost")) topic = "PRICING_PLANS";
  const res = executeTool("answer_compliance_qa", { topic, question: safeMessage }, desktopBaseUrl);
  return {
    reply: res.guidance,
    tool_calls: [{ name: "answer_compliance_qa", result: res }],
    avatar_state: "idle",
    model,
    tier,
    mode: "local_stub",
  };
}

export default async (req) => {
  if (req.method !== "POST") {
    return Response.json({ error: "Method not allowed" }, { status: 405 });
  }

  let body;
  try {
    body = await req.json();
  } catch {
    return Response.json({ error: "Invalid JSON" }, { status: 400 });
  }

  const message = String(body.message || "").trim();
  if (!message) {
    return Response.json({ error: "Message is required" }, { status: 400 });
  }

  const tier = (body.tier || req.headers.get("x-sherlock-tier")) === "trial" ? "trial" : "prod";
  const model = Netlify.env.get("SHERLOCK_MODEL") || "gemini-3.5-flash-lite";
  const desktopBaseUrl = Netlify.env.get("SHERLOCK_DESKTOP_URL") || "https://workbench.sherlock-ai.co.uk";
  const apiKey =
    tier === "trial"
      ? Netlify.env.get("SHERLOCK_TRIAL_KEY") || ""
      : Netlify.env.get("SHERLOCK_PROD_KEY") || Netlify.env.get("Sherlock_Prod_Key") || "";

  if (isPortfolioUploadRequest(message, 4500)) {
    const handoff = executeTool("get_desktop_handoff_link", { target_module: "LENS" }, desktopBaseUrl);
    return Response.json({
      reply: `Full learner portfolios or long documents cannot be uploaded in mobile chat. Please open **Sherlock Lens** on the Desktop Workbench so local PII redaction runs first.\n\nDesktop link: ${handoff.url}`,
      tool_calls: [{ name: "get_desktop_handoff_link", result: handoff }],
      avatar_state: "alert",
      model,
      tier,
      mode: "guardrail",
    });
  }

  const { sanitizedText } = stripPii(message);

  if (!apiKey) {
    return Response.json(runLocalRouter(sanitizedText, model, tier, desktopBaseUrl));
  }

  try {
    const history = Array.isArray(body.history) ? body.history.slice(-6) : [];
    const contents = history
      .map((t) => ({
        role: t.role === "assistant" ? "model" : "user",
        parts: [{ text: stripPii(t.content || "").sanitizedText }],
      }))
      .filter((t) => t.parts[0].text);
    contents.push({ role: "user", parts: [{ text: sanitizedText }] });

    const endpoint = `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${apiKey}`;
    const executedTools = [];
    let alertTriggered = false;

    for (let i = 0; i < 3; i++) {
      const resp = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          system_instruction: { parts: [{ text: SYSTEM_INSTRUCTION }] },
          contents,
          tools: [{ function_declarations: FUNCTION_DECLARATIONS }],
          generation_config: { temperature: 0.2, max_output_tokens: 512 },
        }),
      });
      if (!resp.ok) throw new Error(`Gemini HTTP ${resp.status}`);
      const data = await resp.json();
      const parts = data.candidates?.[0]?.content?.parts || [];
      contents.push({ role: "model", parts });

      const fnCalls = parts.filter((p) => p.functionCall).map((p) => p.functionCall);
      if (!fnCalls.length) {
        const reply = parts.map((p) => p.text || "").join("\n").trim();
        return Response.json({
          reply: reply || "Ready when you are.",
          tool_calls: executedTools,
          avatar_state: alertTriggered ? "alert" : "idle",
          model,
          tier,
          mode: "gemini_api",
        });
      }

      const fnResponses = [];
      for (const call of fnCalls) {
        const result = executeTool(call.name, call.args || {}, desktopBaseUrl);
        if (result.alert) alertTriggered = true;
        executedTools.push({ name: call.name, args: call.args || {}, result });
        fnResponses.push({ functionResponse: { name: call.name, response: result } });
      }
      contents.push({ role: "user", parts: fnResponses });
    }

    return Response.json({
      reply: "Completed tool checks. Review the cards below or open Desktop Workbench for sign-off.",
      tool_calls: executedTools,
      avatar_state: alertTriggered ? "alert" : "idle",
      model,
      tier,
      mode: "gemini_api",
    });
  } catch {
    return Response.json(runLocalRouter(sanitizedText, model, tier, desktopBaseUrl));
  }
};

export const config = {
  path: "/api/chat",
};
