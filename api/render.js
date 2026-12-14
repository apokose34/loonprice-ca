const fs = require("fs");
const path = require("path");

function esc(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function getSupabaseConfig() {
  try {
    const cfg = fs.readFileSync(path.join(process.cwd(), "config.js"), "utf8");
    const urlMatch = cfg.match(/SUPABASE_URL\s*:\s*["']([^"']+)["']/);
    const keyMatch = cfg.match(/SUPABASE_PUBLISHABLE_KEY\s*:\s*["']([^"']+)["']/);
    return {
      url: urlMatch ? urlMatch[1] : "",
      key: keyMatch ? keyMatch[1] : "",
    };
  } catch {
    return { url: "", key: "" };
  }
}

module.exports = async (req, res) => {
  try {
    let html = fs.readFileSync(path.join(process.cwd(), "index.html"), "utf8");
    const reqUrl = new URL(req.url, "https://www.loonprice.com");
    const slug = (reqUrl.searchParams.get("product") || "").trim();

    if (!slug) {
      const homeHead =
        `<link rel="canonical" href="https://www.loonprice.com/" />\n` +
        `<meta name="description" content="Compare Canadian prices in CAD across trusted retailers for Beauty, Skincare, and Personal Care Tech on LoonPrice." />\n`;
      html = html.replace("</head>", `${homeHead}</head>`);
      res.setHeader("Content-Type", "text/html; charset=utf-8");
      res.setHeader("Cache-Control", "s-maxage=3600, stale-while-revalidate=86400");
      return res.status(200).send(html);
    }

    const canonicalUrl = `https://www.loonprice.com/?product=${encodeURIComponent(slug)}`;
    let headTags = `<link rel="canonical" href="${canonicalUrl}" />\n`;
    const { url: sbUrl, key: sbKey } = getSupabaseConfig();

    if (sbUrl && sbKey) {
      try {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 3000);
        const apiRes = await fetch(
          `${sbUrl}/rest/v1/v_product_comparison?product_slug=eq.${encodeURIComponent(slug)}&select=*`,
          {
            headers: {
              apikey: sbKey,
              Authorization: `Bearer ${sbKey}`,
            },
            signal: controller.signal,
          }
        );
        clearTimeout(timer);

        if (apiRes.ok) {
          const rows = await apiRes.json();
          if (Array.isArray(rows) && rows.length > 0) {
            rows.sort((a, b) => Number(a.total_price_cad) - Number(b.total_price_cad));
            const first = rows[0];
            const brand = first.brand || "";
            const name = first.product_name || "";
            const prices = rows.map((r) => Number(r.total_price_cad));
            const lowPrice = Math.min(...prices).toFixed(2);
            const highPrice = Math.max(...prices).toFixed(2);
            const inStock = rows.some((r) => r.in_stock);

            const pageTitle = `${esc(brand)} ${esc(name)} — From $${lowPrice} CAD | LoonPrice`;
            const metaDesc = `Compare ${esc(brand)} ${esc(name)} prices across ${rows.length} Canadian retailers starting from $${lowPrice} CAD on LoonPrice.`;

            html = html.replace(/<title>[\s\S]*?<\/title>/i, `<title>${pageTitle}</title>`);

            const schemaJson = JSON.stringify({
              "@context": "https://schema.org/",
              "@type": "Product",
              name: `${brand} ${name}`.trim(),
              image: first.image_url ? [first.image_url] : [],
              brand: { "@type": "Brand", name: brand },
              sku: first.upc_barcode || slug,
              offers: {
                "@type": "AggregateOffer",
                url: canonicalUrl,
                priceCurrency: "CAD",
                lowPrice,
                highPrice,
                offerCount: rows.length,
                availability: inStock
                  ? "https://schema.org/InStock"
                  : "https://schema.org/OutOfStock",
              },
            });

            headTags +=
              `<meta name="description" content="${metaDesc}" />\n` +
              `<script id="loonprice-product-schema" type="application/ld+json">${schemaJson}</script>\n`;

            const listItems = rows
              .map(
                (r) =>
                  `<li>${esc(r.store_name)}: $${Number(r.total_price_cad).toFixed(2)} CAD</li>`
              )
              .join("");

            const ssrSummary =
              `<section id="productGrid" class="product-grid">` +
              `<article class="card">` +
              `<div class="card-brand">${esc(brand)}</div>` +
              `<h2 class="card-title">${esc(name)}</h2>` +
              `<p class="subtitle">From $${lowPrice} CAD across ${rows.length} Canadian retailers.</p>` +
              `<ul>${listItems}</ul>` +
              `</article></section>`;

            html = html.replace(
              '<section id="productGrid" class="product-grid"></section>',
              ssrSummary
            );
          }
        }
      } catch {
        // Supabase zaman aşımında bile canonical etiketi eklenmiş şekilde devam et
      }
    }

    html = html.replace("</head>", `${headTags}</head>`);
    res.setHeader("Content-Type", "text/html; charset=utf-8");
    res.setHeader("Cache-Control", "s-maxage=3600, stale-while-revalidate=86400");
    return res.status(200).send(html);
  } catch (err) {
    return res.status(500).send("Error loading page");
  }
};
