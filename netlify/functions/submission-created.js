// Netlify runs this on every verified (non-spam) form submission: the event name is the file name.
// It forwards the Iowa Game Today correction form to Brent's private Discord #forms channel, posted as the site's
// own bot name and icon. Every site's #forms card has the same layout (Brent, Dec 10, 2026; North Pole
// Picks is the model): title = emoji + what it's about, the message as the body, the other answers as
// Title Case fields (empty ones left out), footer "<site> <form> form · full copy in Netlify Forms".
// The webhook URL lives only in the Netlify env var DISCORD_FORMS_WEBHOOK, never in the repo. No webhook
// set = nothing posted, never an error, so the form keeps working and messages stay in Netlify Forms.

const TOPICS = {

};

const clip = (v, n) => {
  const s = String(v ?? "").trim();
  return s.length > n ? s.slice(0, n - 1) + "…" : s;
};

function buildMessage(payload) {
  const d = payload?.data ?? {};
  const fields = [
    ["Game", d.game],
    ["Source", d.source],
    ["Reply to", d.email],
    ["Sent from", d.referrer]
  ]
    .filter(([, v]) => String(v ?? "").trim())
    .map(([name, v]) => ({ name, value: clip(v, 1000), inline: false }));
  return {
    username: "Iowa Game Today",
    avatar_url: "https://iowagametoday.com/icon-512.png",
    allowed_mentions: { parse: [] }, // a message containing @everyone must not ping anyone
    embeds: [{
      title: clip("🏈 Correction", 250),
      description: clip(d.issue, 3500) || "(no message)",
      color: 0xffcd00,
      fields,
      footer: { text: "iowagametoday.com correction form · full copy in Netlify Forms" },
      timestamp: payload?.created_at || new Date().toISOString(),
    }],
  };
}

exports.buildMessage = buildMessage;
exports.handler = async (event) => {
  let payload;
  try {
    payload = JSON.parse(event.body || "{}").payload;
  } catch {
    return { statusCode: 200, body: "bad body, skipped" };
  }
  if (!payload || payload.form_name !== "correction") return { statusCode: 200, body: "not the correction form" };
  const hook = process.env.DISCORD_FORMS_WEBHOOK;
  if (!hook) return { statusCode: 200, body: "no webhook configured, skipped" };
  try {
    const res = await fetch(hook, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(buildMessage(payload)),
    });
    if (!res.ok) console.error("Discord said", res.status, await res.text());
  } catch (err) {
    console.error("Discord post failed", err);
  }
  return { statusCode: 200, body: "ok" };
};
