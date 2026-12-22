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

function formatShippingNote(row) {
  if (row.free_shipping_threshold_cad == null) return "See store";
  const thr = Number(row.free_shipping_threshold_cad);
  if (Number(row.current_price_cad) >= thr) return "Free Shipping";
  return `Free $${thr.toFixed(0)}+`;
}

module.exports = async (req, res) => {
  try {
    let html = fs.readFileSync(path.join(process.cwd(), "main.html"), "utf8");
    const reqUrl = new URL(req.url, "https://www.loonprice.com");
    const slug = (reqUrl.searchParams.get("product") || "").trim();

    if (!slug) {
      const homeHead =
        `<link rel="canonical" href="https://www.loonprice.com/" />\n` +
        `<meta name="description" content="Compare daily Canadian prices in CAD across 36 verified retailers for K-Beauty, Outdoor &amp; Fitness, Coffee &amp; Home Appliances, Vitamins, and Pet Supplies on LoonPrice." />\n`;
      html = html.replace(
        /<title>[\s\S]*?<\/title>/i,
        `<title>LoonPrice — Canadian Price Comparison | Skincare, Outdoor, Coffee, Vitamins &amp; Pet (CAD)</title>`
      );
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
        const timer = setTimeout(() => controller.abort(), 3500);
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
            rows.sort((a, b) => {
              if (Boolean(a.in_stock) !== Boolean(b.in_stock)) {
                return a.in_stock ? -1 : 1;
              }
              const diff = Number(a.current_price_cad) - Number(b.current_price_cad);
              if (Math.abs(diff) >= 0.01) return diff;
              return String(a.store_name).localeCompare(String(b.store_name));
            });

            const inStockRows = rows.filter((r) => r.in_stock);
            const pool = inStockRows.length ? inStockRows : rows;
            const best = pool[0];
            const highest = pool[pool.length - 1];

            const brand = best.brand || "";
            const name = best.product_name || "";
            const fullName = `${brand} ${name}`.trim();
            const catName = best.category_name || "Canada";
            const allPrices = rows.map((r) => Number(r.current_price_cad));
            const lowPrice = Math.min(...allPrices).toFixed(2);
            const highPrice = Math.max(...allPrices).toFixed(2);
            const bestPrice = Number(best.current_price_cad).toFixed(2);
            const savings = Math.max(
              0,
              Number(highest.current_price_cad) - Number(best.current_price_cad)
            );
            const inStock = inStockRows.length > 0;
            const sizeText =
              best.size_unit && best.size_unit !== "unit" && best.size_value
                ? `${best.size_value} ${best.size_unit}`
                : "";
            const unitText = best.unit_price_per_100_cad
              ? ` ($${Number(best.unit_price_per_100_cad).toFixed(2)} CAD per 100 ${best.size_unit})`
              : "";
            const checkedDate = best.last_checked_at
              ? new Date(best.last_checked_at).toISOString().slice(0, 10)
              : new Date().toISOString().slice(0, 10);

            const tiedStores = pool
              .filter(
                (r) =>
                  Math.abs(Number(r.current_price_cad) - Number(best.current_price_cad)) < 0.01
              )
              .map((r) => r.store_name);
            const bestStoreText = tiedStores.join(" and ");

            const pageTitle = `${esc(fullName)} — From $${bestPrice} CAD in Canada | LoonPrice`;
            const metaDesc =
              savings >= 1
                ? `Compare ${esc(fullName)} prices across ${rows.length} Canadian retailers. Lowest ${inStock ? "in-stock " : ""}price today is $${bestPrice} CAD at ${esc(bestStoreText)} — save up to $${savings.toFixed(2)} CAD.`
                : `Compare live Canadian CAD prices for ${esc(fullName)} across ${rows.length} verified retailers starting from $${bestPrice} CAD on LoonPrice.`;

            html = html.replace(/<title>[\s\S]*?<\/title>/i, `<title>${pageTitle}</title>`);

            const schemaJson = JSON.stringify({
              "@context": "https://schema.org/",
              "@type": "Product",
              name: fullName,
              category: catName,
              image: best.image_url ? [best.image_url] : [],
              brand: { "@type": "Brand", name: brand },
              sku: best.upc_barcode || slug,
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

            const tableRows = rows
              .map(
                (r) =>
                  `<tr>` +
                  `<td>${esc(r.store_name)}</td>` +
                  `<td>$${Number(r.current_price_cad).toFixed(2)} CAD</td>` +
                  `<td>${esc(formatShippingNote(r))}</td>` +
                  `<td>${r.in_stock ? "In Stock" : "Out of Stock"}</td>` +
                  `</tr>`
              )
              .join("");

            const freeShipStores = rows
              .filter((r) => r.free_shipping_threshold_cad != null)
              .map(
                (r) =>
                  `${esc(r.store_name)} ($${Number(r.free_shipping_threshold_cad).toFixed(0)}+ CAD)`
              );

            const shippingSentence = freeShipStores.length
              ? `Published Canadian free-shipping thresholds for these retailers include ${freeShipStores.join(", ")}.`
              : `Shipping policies vary by Canadian province and order size; check the retailer checkout for exact rates.`;

            const savingsSentence =
              savings >= 1
                ? ` Comparing Canadian stores today saves up to $${savings.toFixed(2)} CAD versus the highest listing ($${Number(highest.current_price_cad).toFixed(2)} CAD at ${esc(highest.store_name)}).`
                : ` Prices are currently closely matched across tracked Canadian retailers.`;

            const ssrSummary =
              `<section id="productGrid" class="product-grid">` +
              `<article class="card" style="grid-column:1 / -1;">` +
              `<div class="card-brand">${esc(brand)} • ${esc(catName)}${sizeText ? ` • ${esc(sizeText)}` : ""}</div>` +
              `<h1 class="card-title">${esc(fullName)} — Canada Price Comparison (CAD)</h1>` +
              `<p class="subtitle">` +
              `LoonPrice tracks live Canadian dollar (CAD) prices for ${esc(fullName)} across ${rows.length} verified retailers shipping within Canada. ` +
              `As of ${esc(checkedDate)}, the lowest ${inStock ? "in-stock " : ""}price is $${bestPrice} CAD${esc(unitText)} at ${esc(bestStoreText)}.` +
              `${savingsSentence}` +
              `</p>` +
              `<table class="compare-table"><thead><tr><th>Retailer</th><th>Price (CAD)</th><th>Free Shipping</th><th>Status</th></tr></thead><tbody>${tableRows}</tbody></table>` +
              `<h3>Where is the cheapest place to buy ${esc(fullName)} in Canada?</h3>` +
              `<p>Based on today's automated check (${esc(checkedDate)}), ${esc(bestStoreText)} offers the lowest ${inStock ? "in-stock " : ""}item price at $${bestPrice} CAD among ${rows.length} Canadian stores compared on LoonPrice.</p>` +
              `<h3>Do these Canadian retailers offer free shipping?</h3>` +
              `<p>${shippingSentence} All listed stores ship from within Canada in CAD with no surprise USD conversion.</p>` +
              `<h3>How often are LoonPrice listings verified?</h3>` +
              `<p>All active listings are automatically checked daily in Canadian dollars, and any retailer that fails verification for more than 72 hours is automatically removed from comparisons.</p>` +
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
