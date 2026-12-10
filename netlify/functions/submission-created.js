// Form submissions -> Discord #forms (Brent HQ Alerts server).
// Netlify runs a function named "submission-created" automatically for every verified
// (non-spam) Netlify Forms submission. It posts the fields to the Discord webhook stored in
// the DISCORD_FORMS_WEBHOOK environment variable (set in Netlify, never in the repo).
// Any failure is logged and ignored, so it can never affect the submission itself.
const SITE = "iowagametoday.com";
const TITLE_EMOJI = "🏈";
const COLOR = 0xffcd00;
const SKIP = new Set(["ip", "user_agent", "referrer", "form-name", "bot-field", "company"]);

exports.handler = async (event) => {
  const hook = process.env.DISCORD_FORMS_WEBHOOK;
  if (!hook) {
    console.log("Discord forward skipped: DISCORD_FORMS_WEBHOOK is not set");
    return { statusCode: 200, body: "no webhook" };
  }
  try {
    const p = (JSON.parse(event.body || "{}").payload) || {};
    const data = p.data || {};
    const fields = Object.entries(data)
      .filter(([k]) => !SKIP.has(k))
      .slice(0, 25)
      .map(([k, v]) => {
        const text = String(Array.isArray(v) ? v.join(", ") : v ?? "").trim();
        return { name: k.slice(0, 256), value: (text || "—").slice(0, 1000), inline: false };
      });
    const body = {
      username: "Iowa Game Today",  // each site posts as its own bot (Brent, Dec 10, 2026)
      avatar_url: "https://iowagametoday.com/icon-512.png",
      embeds: [{
        title: `${TITLE_EMOJI} New ${p.form_name || "form"} submission — ${SITE}`,
        color: COLOR,
        fields,
        timestamp: p.created_at || new Date().toISOString(),
        footer: { text: "Netlify Forms" },
      }],
    };
    const r = await fetch(hook, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    console.log("Discord forward", r.status, (p.form_name || "form"), fields.length + " fields");
    return { statusCode: 200, body: "Discord " + r.status };
  } catch (err) {
    console.log("Discord forward failed:", err && err.message);
    return { statusCode: 200, body: "Discord failed" };
  }
};
