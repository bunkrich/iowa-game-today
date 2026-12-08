// Approximate area for the "Channel numbers" card: ZIP, city and state from Netlify's
// IP geolocation. Called only when someone opens the card. Nothing is stored or logged.
export default async (request, context) => {
  const g = context.geo || {};
  const us = g.country && g.country.code === "US";
  const body = {
    zip: us ? String(g.postalCode || "").slice(0, 5) : "",
    city: us ? g.city || "" : "",
    region: us && g.subdivision ? g.subdivision.code || "" : "",
    us: !!us,
  };
  return new Response(JSON.stringify(body), {
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "private, no-store" },
  });
};

export const config = { path: "/api/where" };
