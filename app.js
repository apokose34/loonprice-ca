const { SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY } = window.LOONPRICE_CONFIG;

let sb = null;
let allCategories = [];
let allRows = [];
let allProducts = [];
let variantGroupsByKey = new Map();
let minPriceByListing = new Map();
let activeCategory = "all";
let activeBrand = "all";
let activeStore = "all";
let activeWaitlistSlug = "";
let priceChartInstance = null;
let currentPage = 1;
let lastTotalPages = 1;
const PAGE_SIZE = 24;
const SERVER_BATCH_SIZE = 120;
let serverOffset = 0;
let hasMoreServerResults = false;
let isLoadingMore = false;
let serverCategoryCounts = {};
let liveStoreCount = 0;
let serverMetaBrands = [];
let serverMetaStores = [];
let searchRequestSeq = 0;
let searchDebounceTimer = null;

const CATALOG_CACHE_KEY = "loonprice_catalog_v6";
const CATALOG_CACHE_TTL_MS = 5 * 60 * 1000;
const COMPARISON_SELECT =
  "product_id,product_slug,brand,product_name,size_value,size_unit,image_url,category_slug,category_name,listing_id,store_name,current_price_cad,in_stock,last_checked_at,unit_price_per_100_cad,free_shipping_threshold_cad,target_url";

const STORE_COLORS = {
  "Amazon.ca": "#d9232e",
  "Walmart Canada": "#0071ce",
  "Well.ca": "#16a34a",
  "Shoppers Drug Mart": "#9333ea",
  "Sephora Canada": "#0f172a",
  "Best Buy Canada": "#eab308",
  "London Drugs": "#0284c7",
  "Familiprix": "#0d9488",
  "Dyson Canada": "#4f46e5",
  "The Ordinary": "#334155",
  "Save-On-Foods": "#ea580c",
  "Loblaws": "#dc2626",
  "Real Canadian Superstore": "#2563eb",
  "Food Basics": "#15803d",
  "Jean Coutu": "#0369a1",
  "Rexall": "#0891b2",
  "Mikaela Beauty": "#e11d48",
  "Sukoshi Mart": "#ec4899",
  "Kiyoko Beauty": "#a855f7",
  "ECS Coffee": "#92400e",
  "Eight Ounce Coffee": "#b45309",
  "Whole Latte Love CA": "#7c2d12",
  "PinknBlossom": "#f43f5e",
  "The KShop": "#db2777",
  "Skin.to": "#c026d3",
  "Oceanbuy": "#0284c7",
  "Coffee Addicts CA": "#78350f",
  "Consiglio's Kitchenware": "#b91c1c",
  "Espresso Planet": "#854d0e",
  "Espresso Dolce": "#a16207",
  "Espresso Canada": "#9a3412",
  "Coffee Warehouse": "#713f12",
  "Skiis & Biikes": "#0369a1",
  "Monod Sports": "#1d4ed8",
  "Chateau Mountain Sports": "#1e40af",
  "Sunshine & Ski": "#d97706",
  "The Outfitters": "#047857",
  "The Trail Runner Store": "#059669",
  "Sojourn Outdoors": "#0f766e",
  "Lifestyle Markets": "#16a34a",
  "Village Vitamin Store": "#65a30d",
  "Top Nutrition & Fitness": "#0d9488",
  "Natural Vitamin Direct": "#15803d",
  "PetMax": "#ea580c",
  "Juicy Pet": "#e11d48",
  "Pet Cuisine": "#c2410c",
  "Pawparazzi Pet": "#9333ea",
};

function loadSupabaseSDK() {
  return new Promise((resolve, reject) => {
    if (window.supabase) return resolve(window.supabase);
    const s = document.createElement("script");
    s.src = "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2";
    s.onload = () => resolve(window.supabase);
    s.onerror = () => reject(new Error("Failed to load Supabase SDK"));
    document.head.appendChild(s);
  });
}

async function ensureSupabaseClient() {
  if (sb) return sb;
  const { createClient } = await loadSupabaseSDK();
  sb = createClient(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY);
  return sb;
}

function readCatalogCache() {
  try {
    const raw = sessionStorage.getItem(CATALOG_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (
      !parsed ||
      typeof parsed.ts !== "number" ||
      Date.now() - parsed.ts > CATALOG_CACHE_TTL_MS ||
      !Array.isArray(parsed.rows) ||
      !parsed.rows.length
    ) {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

function writeCatalogCache(
  categories,
  rows,
  categoryCounts = {},
  storeCount = 0,
  metaBrands = [],
  metaStores = []
) {
  try {
    sessionStorage.setItem(
      CATALOG_CACHE_KEY,
      JSON.stringify({ ts: Date.now(), categories, rows, categoryCounts, storeCount, metaBrands, metaStores })
    );
  } catch {
    // Ignore storage quota errors on mobile/private browsers
  }
}

function updateHeroStats() {
  const prodEl = document.getElementById("liveProductCount");
  const storeEl = document.getElementById("liveRetailerCount");
  const totalProducts = Object.values(serverCategoryCounts || {}).reduce(
    (sum, n) => sum + Number(n || 0),
    0
  );
  if (prodEl && totalProducts > 0) {
    prodEl.textContent = totalProducts.toLocaleString("en-CA");
  }
  if (storeEl && liveStoreCount > 0) {
    storeEl.textContent = String(liveStoreCount);
  }
}

function splitVariantName(rawName) {
  const clean = String(rawName || "").trim();
  const match = clean.match(/^(.*?)\s*\(([^()]{1,45})\)\s*$/);
  if (match && match[1].trim().length >= 4 && match[2].trim().length >= 1) {
    return {
      baseName: match[1].trim(),
      variantLabel: match[2].trim(),
    };
  }
  return { baseName: clean, variantLabel: "" };
}

function buildVariantGroups(products) {
  const groups = new Map();
  for (const p of products) {
    if (!groups.has(p.groupKey)) {
      groups.set(p.groupKey, []);
    }
    groups.get(p.groupKey).push(p);
  }
  const result = new Map();
  for (const [key, variants] of groups.entries()) {
    variants.sort((a, b) => {
      const aStock = a.listings.some((l) => l.in_stock);
      const bStock = b.listings.some((l) => l.in_stock);
      if (aStock !== bStock) return aStock ? -1 : 1;
      const priceDiff = Number(a.best.current_price_cad) - Number(b.best.current_price_cad);
      if (Math.abs(priceDiff) >= 0.01) return priceDiff;
      return String(a.variantLabel || a.name).localeCompare(String(b.variantLabel || b.name));
    });
    const primary = variants[0];
    const prices = variants.map((v) => Number(v.best.current_price_cad));
    const minPrice = Math.min(...prices);
    const maxPrice = Math.max(...prices);
    const maxSavings = Math.max(...variants.map((v) => v.savings));
    const bestUnit = Math.min(
      ...variants.map((v) => Number(v.best.unit_price_per_100_cad ?? 999999))
    );
    const storeSet = new Set();
    for (const v of variants) {
      for (const l of v.listings) storeSet.add(l.store_name);
    }
    result.set(key, {
      groupKey: key,
      baseName: primary.baseName,
      brand: primary.brand,
      category_slug: primary.category_slug,
      category_name: primary.category_name,
      primary,
      variants,
      minPrice,
      maxPrice,
      maxSavings,
      bestUnit,
      storeCount: storeSet.size,
    });
  }
  return result;
}

window.logStoreClick = function (productId, slug, storeName) {
  if (typeof window.gtag === "function") {
    window.gtag("event", "outbound_store_click", {
      store_name: storeName,
      product_slug: slug,
    });
  }
  if (!sb) return;
  sb.from("click_logs")
    .insert({ product_id: productId, product_slug: slug, store_name: storeName })
    .then(() => {})
    .catch(() => {});
};

function groupByProduct(rows) {
  const map = new Map();
  for (const row of rows) {
    if (!map.has(row.product_id)) {
      const { baseName, variantLabel } = splitVariantName(row.product_name);
      const groupKey = `${row.category_slug}||${String(row.brand || "").toLowerCase()}||${baseName
        .toLowerCase()
        .replace(/\s+/g, " ")
        .trim()}`;
      map.set(row.product_id, {
        product_id: row.product_id,
        slug: row.product_slug,
        brand: row.brand,
        name: row.product_name,
        baseName,
        variantLabel,
        groupKey,
        size_value: row.size_value,
        size_unit: row.size_unit,
        image_url: row.image_url,
        category_slug: row.category_slug,
        category_name: row.category_name,
        listings: [],
      });
    }
    map.get(row.product_id).listings.push(row);
  }
  for (const p of map.values()) {
    p.listings.sort((a, b) => {
      if (Boolean(a.in_stock) !== Boolean(b.in_stock)) {
        return a.in_stock ? -1 : 1;
      }
      const priceDiff = Number(a.current_price_cad) - Number(b.current_price_cad);
      if (Math.abs(priceDiff) >= 0.01) return priceDiff;
      return String(a.store_name).localeCompare(String(b.store_name));
    });
    const inStockListings = p.listings.filter((l) => l.in_stock);
    const pool = inStockListings.length ? inStockListings : p.listings;
    p.best = pool[0];
    p.highest = pool[pool.length - 1];
    const bestItemPrice = Number(p.best.current_price_cad);
    p.bestTies = pool.filter(
      (l) => Math.abs(Number(l.current_price_cad) - bestItemPrice) < 0.01
    );
    p.bestStoreLabel =
      p.bestTies.length === 1
        ? p.best.store_name
        : p.bestTies.length === 2
        ? `${p.bestTies[0].store_name} & ${p.bestTies[1].store_name}`
        : `${p.bestTies.length} stores tied`;
    p.savings = Math.max(0, Number(p.highest.current_price_cad) - Number(p.best.current_price_cad));
    const histMin = minPriceByListing.get(p.best.listing_id);
    p.isNinetyDayLow =
      histMin !== undefined && Number(p.best.current_price_cad) <= histMin + 0.01;
    p.updatedLabel = p.best.last_checked_at
      ? new Date(p.best.last_checked_at).toLocaleDateString("en-CA", {
          month: "short",
          day: "numeric",
        })
      : "Today";
  }
  return Array.from(map.values());
}

function ensureFilterControls() {
  const searchRow = document.querySelector(".search-row");
  const sortSelect = document.getElementById("sortSelect");

  if (!document.getElementById("brandSelect") && searchRow) {
    const brandSelect = document.createElement("select");
    brandSelect.id = "brandSelect";
    brandSelect.setAttribute("aria-label", "Filter by brand");
    brandSelect.innerHTML = `<option value="all">All Brands</option>`;
    brandSelect.addEventListener("change", () => {
      activeBrand = brandSelect.value;
      currentPage = 1;
      runServerSearch({ reset: true });
    });
    searchRow.insertBefore(brandSelect, sortSelect);
  }

  if (!document.getElementById("storeSelect") && searchRow) {
    const storeSelect = document.createElement("select");
    storeSelect.id = "storeSelect";
    storeSelect.setAttribute("aria-label", "Filter by retailer");
    storeSelect.innerHTML = `<option value="all">All Retailers</option>`;
    storeSelect.addEventListener("change", () => {
      activeStore = storeSelect.value;
      currentPage = 1;
      runServerSearch({ reset: true });
    });
    searchRow.insertBefore(storeSelect, sortSelect);
  }

  if (sortSelect && !sortSelect.querySelector('option[value="savings-desc"]')) {
    const opt = document.createElement("option");
    opt.value = "savings-desc";
    opt.textContent = "Biggest Savings (CAD)";
    sortSelect.appendChild(opt);
  }

  const grid = document.getElementById("productGrid");
  if (!document.getElementById("topDealsStrip") && grid) {
    const strip = document.createElement("section");
    strip.id = "topDealsStrip";
    strip.style.marginBottom = "24px";
    grid.parentNode.insertBefore(strip, grid);
  }

  const footer = document.querySelector("footer .container");
  if (footer && !document.getElementById("footerLinks")) {
    footer.innerHTML = `
      <div id="footerLinks" style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;">
        <span>LoonPrice • Independent Canadian Price Tracker • Prices shown in CAD</span>
        <div style="display:flex;flex-wrap:wrap;gap:16px;">
          <a href="/about" style="color:#475569;text-decoration:none;font-weight:600;">About</a>
          <a href="#" onclick="openInfoModal('how');return false;" style="color:#475569;text-decoration:none;font-weight:600;">How It Works</a>
          <a href="/privacy" style="color:#475569;text-decoration:none;font-weight:600;">Privacy &amp; Disclosure</a>
          <a href="/terms" style="color:#475569;text-decoration:none;font-weight:600;">Terms of Use</a>
          <a href="#" onclick="openInfoModal('contact');return false;" style="color:#475569;text-decoration:none;font-weight:600;">Contact &amp; Partnerships</a>
        </div>
      </div>
    `;
  }

  if (!document.getElementById("infoModal")) {
    const modal = document.createElement("div");
    modal.id = "infoModal";
    modal.className = "modal hidden";
    modal.innerHTML = `
      <div class="modal-card modal-small">
        <button class="modal-close" aria-label="Close" onclick="document.getElementById('infoModal').classList.add('hidden')">&times;</button>
        <h2 id="infoModalTitle" style="margin-top:0;"></h2>
        <div id="infoModalBody" class="subtitle" style="line-height:1.6;"></div>
      </div>
    `;
    document.body.appendChild(modal);
  }
}

window.openInfoModal = function (type) {
  const title = document.getElementById("infoModalTitle");
  const body = document.getElementById("infoModalBody");
  if (type === "about") {
    title.textContent = "About LoonPrice";
    body.innerHTML =
      "LoonPrice is an independent Canadian price comparison platform built to help shoppers in Canada compare real-time CAD prices, unit prices (per 100 mL / 100 g), and 365-day price history across trusted Canadian retailers without customs or USD surprises.";
  } else if (type === "how") {
    title.textContent = "How LoonPrice Works";
    body.innerHTML =
      "Our automated tracker monitors verified live Canadian retailers daily across Beauty &amp; Skincare, Outdoor &amp; Fitness, Home, Coffee &amp; Tech, Vitamins &amp; Supplements, and Pet Food &amp; Supplies. In-stock listings are ranked strictly by lowest item price (CAD)—completely unbiased and transparent. Free-shipping thresholds are shown for reference only and are not added to item prices.";
  } else if (type === "contact") {
    title.textContent = "Contact & Partnerships";
    body.innerHTML =
      "Are you a Canadian retailer, brand, or affiliate partner interested in being featured on LoonPrice, or did you spot a listing we should review?<br><br><strong>Email:</strong> <a href=\"mailto:info@loonprice.com\" style=\"color:#0f172a;font-weight:700;\">info@loonprice.com</a><br><br>We respond to partnership inquiries, retailer catalog requests, and price-accuracy feedback within 1&ndash;2 business days.";
  } else {
    title.textContent = "Privacy, Terms & Affiliate Disclosure";
    body.innerHTML =
      "<strong>Affiliate Disclosure:</strong> LoonPrice is an independent Canadian price comparison service and may earn a commission from qualifying purchases made through retailer links, at no extra cost to you. Rankings remain strictly sorted by lowest in-stock item price (CAD).<br><br><strong>Privacy:</strong> LoonPrice does not sell personal data or require user accounts to browse prices. Emails submitted to Coming Soon waitlists are used solely to notify you when new Canadian categories launch.";
  }
  document.getElementById("infoModal").classList.remove("hidden");
};

function populateFilterDropdowns() {
  const brandSelect = document.getElementById("brandSelect");
  const storeSelect = document.getElementById("storeSelect");

  const products = allProducts.filter(
    (p) => activeCategory === "all" || p.category_slug === activeCategory
  );

  if (brandSelect) {
    const brands = serverMetaBrands.length
      ? serverMetaBrands
      : Array.from(new Set(products.map((p) => p.brand))).sort((a, b) => a.localeCompare(b));
    if (activeBrand !== "all" && !brands.includes(activeBrand)) activeBrand = "all";
    brandSelect.innerHTML =
      `<option value="all">All Brands (${brands.length})</option>` +
      brands
        .map(
          (b) =>
            `<option value="${b.replace(/"/g, "&quot;")}" ${activeBrand === b ? "selected" : ""}>${b}</option>`
        )
        .join("");
  }

  if (storeSelect) {
    const stores = serverMetaStores.length
      ? serverMetaStores
      : Array.from(new Set(allRows.map((r) => r.store_name))).sort((a, b) => a.localeCompare(b));
    if (activeStore !== "all" && !stores.includes(activeStore)) activeStore = "all";
    storeSelect.innerHTML =
      `<option value="all">All Retailers (${stores.length})</option>` +
      stores
        .map(
          (s) =>
            `<option value="${s.replace(/"/g, "&quot;")}" ${activeStore === s ? "selected" : ""}>${s}</option>`
        )
        .join("");
  }
}

function renderTopDeals() {
  const strip = document.getElementById("topDealsStrip");
  if (!strip) return;

  const seenGroups = new Set();
  const topDeals = [];
  const sorted = allProducts
    .filter((p) => p.savings >= 2 && p.listings.some((l) => l.in_stock))
    .sort((a, b) => b.savings - a.savings);

  for (const p of sorted) {
    if (seenGroups.has(p.groupKey)) continue;
    seenGroups.add(p.groupKey);
    topDeals.push(p);
    if (topDeals.length >= 3) break;
  }

  if (!topDeals.length) {
    strip.innerHTML = "";
    return;
  }

  strip.innerHTML = `
    <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:14px;padding:16px;">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:12px;">
        <strong style="font-size:15px;">🍁 Today's Top Canadian Savings</strong>
        <span style="font-size:12px;color:#475569;">Biggest verified CAD price gaps across stores</span>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;">
        ${topDeals
          .map(
            (d) => `
          <div onclick="openProductModal('${d.product_id}')" style="cursor:pointer;display:flex;align-items:center;gap:12px;padding:10px;border:1px solid #e2e8f0;border-radius:10px;background:#f8fafc;">
            ${
              d.image_url
                ? `<img src="${d.image_url}" alt="${d.name}" onerror="this.style.display='none'" style="width:48px;height:48px;object-fit:contain;background:#fff;border-radius:6px;padding:2px;" />`
                : ""
            }
            <div style="min-width:0;">
              <div style="font-size:11px;font-weight:700;color:#475569;text-transform:uppercase;">${d.brand}</div>
              <div style="font-size:13px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${d.baseName}</div>
              <div style="font-size:13px;font-weight:800;color:#15803d;">$${Number(d.best.current_price_cad).toFixed(2)} CAD <span style="background:#dcfce7;padding:1px 6px;border-radius:4px;font-size:11px;">Save $${d.savings.toFixed(2)}</span></div>
            </div>
          </div>`
          )
          .join("")}
      </div>
    </div>
  `;
}

function renderTabs() {
  const nav = document.getElementById("categoryTabs");
  const hasServerCounts = Object.keys(serverCategoryCounts).length > 0;
  const counts = hasServerCounts ? serverCategoryCounts : {};
  if (!hasServerCounts) {
    for (const p of allProducts) {
      counts[p.category_slug] = (counts[p.category_slug] || 0) + 1;
    }
  }
  const totalCount = Object.values(counts).reduce((sum, n) => sum + Number(n || 0), 0);

  const buttons = [
    `<button class="tab-btn ${activeCategory === "all" ? "active" : ""}" data-slug="all">All Active Categories (${totalCount.toLocaleString("en-CA")})</button>`,
  ];
  for (const cat of allCategories) {
    if (cat.is_coming_soon) {
      buttons.push(
        `<button class="tab-btn" data-soon="${cat.slug}" data-title="${cat.name_en}">${cat.name_en}<span class="soon-badge">Soon</span></button>`
      );
    } else {
      const cnt = Number(counts[cat.slug] || 0);
      buttons.push(
        `<button class="tab-btn ${activeCategory === cat.slug ? "active" : ""}" data-slug="${cat.slug}">${cat.name_en} (${cnt.toLocaleString("en-CA")})</button>`
      );
    }
  }
  nav.innerHTML = buttons.join("");

  nav.querySelectorAll("[data-slug]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeCategory = btn.dataset.slug;
      activeBrand = "all";
      activeStore = "all";
      currentPage = 1;
      renderTabs();
      runServerSearch({ reset: true, refreshMeta: true });
    });
  });

  nav.querySelectorAll("[data-soon]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeWaitlistSlug = btn.dataset.soon;
      document.getElementById("waitlistTitle").textContent = `${btn.dataset.title} — Coming Soon`;
      document.getElementById("waitlistMsg").textContent = "";
      document.getElementById("waitlistModal").classList.remove("hidden");
    });
  });
}

function renderProducts() {
  const grid = document.getElementById("productGrid");
  const query = document.getElementById("searchInput").value.trim().toLowerCase();
  const sort = document.getElementById("sortSelect").value;

  const matchedProducts = allProducts.filter((p) => {
    const matchCat = activeCategory === "all" || p.category_slug === activeCategory;
    const matchBrand = activeBrand === "all" || p.brand === activeBrand;
    const matchStore =
      activeStore === "all" || p.listings.some((l) => l.store_name === activeStore);
    const matchQ =
      !query ||
      p.brand.toLowerCase().includes(query) ||
      p.name.toLowerCase().includes(query);
    return matchCat && matchBrand && matchStore && matchQ;
  });

  const displayGroups = Array.from(buildVariantGroups(matchedProducts).values());

  if (sort === "price-asc") {
    displayGroups.sort((a, b) => a.minPrice - b.minPrice);
  } else if (sort === "unit-asc") {
    displayGroups.sort((a, b) => a.bestUnit - b.bestUnit);
  } else if (sort === "savings-desc") {
    displayGroups.sort((a, b) => b.maxSavings - a.maxSavings);
  }

  const totalMatches = displayGroups.length;
  const totalPages = Math.max(1, Math.ceil(totalMatches / PAGE_SIZE));
  lastTotalPages = totalPages;
  if (currentPage > totalPages) currentPage = totalPages;
  const startIdx = (currentPage - 1) * PAGE_SIZE;
  const pageGroups = displayGroups.slice(startIdx, startIdx + PAGE_SIZE);

  if (!totalMatches) {
    grid.innerHTML = `
      <div class="card">
        <p class="subtitle" style="margin:0 0 10px;">No matching products found.</p>
        <button class="btn-primary" onclick="resetFilters()">Clear Filters</button>
      </div>`;
    renderPagination(0, 1);
    return;
  }

  grid.innerHTML = pageGroups
    .map((g) => {
      const p = g.primary;
      const isMulti = g.variants.length > 1;
      const cardTitle = isMulti ? g.baseName : p.name;
      const sizeLabel = p.size_unit === "unit" ? "1 Unit" : `${p.size_value} ${p.size_unit}`;
      const unitPill = p.best.unit_price_per_100_cad
        ? `<span class="unit-pill">$${Number(p.best.unit_price_per_100_cad).toFixed(2)} CAD / 100 ${p.size_unit}</span>`
        : "";
      const savingsBadge =
        g.maxSavings >= 1
          ? `<span style="display:inline-block;margin-top:6px;margin-left:6px;font-size:12px;font-weight:700;background:#dcfce7;color:#15803d;padding:2px 8px;border-radius:6px;">Save $${g.maxSavings.toFixed(2)} CAD</span>`
          : "";
      const variantPill = isMulti
        ? `<span style="display:inline-block;margin-top:6px;margin-left:6px;font-size:11px;font-weight:700;background:#e0f2fe;color:#0369a1;padding:2px 7px;border-radius:6px;">${g.variants.length} options</span>`
        : "";
      const lowBadge = p.isNinetyDayLow
        ? `<span style="display:inline-block;margin-top:6px;margin-left:6px;font-size:11px;font-weight:700;background:#fef3c7;color:#92400e;padding:2px 7px;border-radius:6px;">90-Day Low</span>`
        : "";
      const imgHtml = p.image_url
        ? `<img src="${p.image_url}" alt="${p.brand} ${cardTitle}" loading="lazy" onerror="this.style.display='none'" onclick="openProductModal('${p.product_id}')" style="width:100%;height:170px;object-fit:contain;margin-bottom:10px;border-radius:8px;background:#fff;cursor:pointer;" />`
        : "";
      const pricePrefix = isMulti && g.maxPrice - g.minPrice >= 0.01 ? "From " : "";
      return `
      <article class="card">
        <div>
          ${imgHtml}
          <div class="card-brand">${p.brand}</div>
          <h2 class="card-title" onclick="openProductModal('${p.product_id}')" style="cursor:pointer;">${cardTitle}</h2>
          <div class="card-meta">${p.category_name} • ${isMulti ? `${g.variants.length} sizes/options` : sizeLabel} • ${g.storeCount} store(s) • Updated ${p.updatedLabel}</div>
        </div>
        <div>
          <div class="price-box">
            <div class="best-price">${pricePrefix}$${Number(p.best.current_price_cad).toFixed(2)} CAD</div>
            <div class="best-store">${p.bestTies.length > 1 ? "Tied at" : "Best at"} <strong>${p.bestStoreLabel}</strong></div>
            ${
              p.best.free_shipping_threshold_cad != null
                ? Number(p.best.current_price_cad) >= Number(p.best.free_shipping_threshold_cad)
                  ? `<div style="font-size:12px;color:#15803d;margin-top:2px;">Free shipping</div>`
                  : `<div style="font-size:12px;color:#64748b;margin-top:2px;">Free shipping $${Number(p.best.free_shipping_threshold_cad).toFixed(0)}+</div>`
                : ""
            }
            <div>${unitPill}${savingsBadge}${variantPill}${lowBadge}</div>
          </div>
          <button class="btn-primary" style="width:100%;margin-top:10px;" onclick="openProductModal('${p.product_id}')">
            ${isMulti ? "Compare Options & Stores" : "Compare Stores & History"}
          </button>
        </div>
      </article>`;
    })
    .join("");

  renderPagination(totalMatches, totalPages);
}

function renderPagination(totalMatches, totalPages) {
  const grid = document.getElementById("productGrid");
  if (!grid) return;
  let pager = document.getElementById("paginationBar");
  if (!pager) {
    pager = document.createElement("div");
    pager.id = "paginationBar";
    pager.style.cssText =
      "display:flex;justify-content:center;align-items:center;gap:12px;margin:28px 0 10px;flex-wrap:wrap;";
    grid.parentNode.insertBefore(pager, grid.nextSibling);
  }
  const canGoNext = currentPage < totalPages || hasMoreServerResults;

  if (totalMatches <= PAGE_SIZE && !hasMoreServerResults) {
    pager.innerHTML = totalMatches
      ? `<span style="font-size:13px;color:#64748b;">Showing all ${totalMatches} matching product${totalMatches === 1 ? "" : "s"}</span>`
      : "";
    return;
  }
  const from = (currentPage - 1) * PAGE_SIZE + 1;
  const to = Math.min(totalMatches, currentPage * PAGE_SIZE);
  const pagesLabel = hasMoreServerResults ? `${totalPages}+` : `${totalPages}`;
  pager.innerHTML = `
    <button class="tab-btn" ${currentPage <= 1 || isLoadingMore ? "disabled style='opacity:0.45;cursor:not-allowed;'" : ""} onclick="goToPage(${currentPage - 1})">&larr; Prev</button>
    <span style="font-size:13px;color:#475569;font-weight:600;">Page ${currentPage} of ${pagesLabel} (${from}&ndash;${to})</span>
    <button class="tab-btn" ${!canGoNext || isLoadingMore ? "disabled style='opacity:0.45;cursor:not-allowed;'" : ""} onclick="goToPage(${currentPage + 1})">${isLoadingMore ? "Loading..." : "Next &rarr;"}</button>
  `;
}

window.goToPage = async function (page) {
  const targetPage = Math.max(1, page);
  const grid = document.getElementById("productGrid");

  if (targetPage > lastTotalPages && hasMoreServerResults && !isLoadingMore) {
    isLoadingMore = true;
    renderProducts();
    try {
      await runServerSearch({ reset: false });
    } finally {
      isLoadingMore = false;
    }
  }

  currentPage = targetPage;
  renderProducts();
  if (grid) grid.scrollIntoView({ behavior: "smooth", block: "start" });
};

window.resetFilters = function () {
  activeCategory = "all";
  activeBrand = "all";
  activeStore = "all";
  currentPage = 1;
  document.getElementById("searchInput").value = "";
  document.getElementById("sortSelect").value = "featured";
  renderTabs();
  runServerSearch({ reset: true, refreshMeta: true });
};

function ensureMobileTableStyles() {
  if (document.getElementById("loonprice-mobile-table-css")) return;
  const style = document.createElement("style");
  style.id = "loonprice-mobile-table-css";
  style.textContent = `
    .lp-variant-bar { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0 4px; }
    .lp-variant-pill {
      padding: 6px 11px;
      border-radius: 8px;
      border: 1px solid #cbd5e1;
      background: #f8fafc;
      color: #0f172a;
      font-size: 0.82rem;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.12s ease;
    }
    .lp-variant-pill:hover { border-color: #0f172a; background: #f1f5f9; }
    .lp-variant-pill.active { background: #0f172a; color: #ffffff; border-color: #0f172a; }
    @media (max-width: 640px) {
      #productModal .modal-body { padding: 14px !important; }
      #productModal table thead { display: none !important; }
      #productModal table, #productModal tbody { display: block !important; width: 100% !important; }
      #productModal table tbody tr {
        display: grid !important;
        grid-template-columns: 1fr auto;
        gap: 6px 10px;
        padding: 12px !important;
        margin-bottom: 10px;
        border: 1px solid #e2e8f0;
        border-radius: 10px;
        background: #ffffff;
        align-items: center;
      }
      #productModal table tbody td {
        border: none !important;
        padding: 0 !important;
        font-size: 0.85rem;
      }
      #productModal table tbody td.lp-cell-store {
        grid-column: 1 / 2;
        grid-row: 1;
        font-size: 0.95rem;
      }
      #productModal table tbody td.lp-cell-cta {
        grid-column: 2 / 3;
        grid-row: 1;
        justify-self: end;
      }
      #productModal table tbody td.lp-cell-cta a.btn-primary {
        padding: 6px 12px !important;
        font-size: 0.82rem !important;
        white-space: nowrap;
      }
      #productModal table tbody td.lp-cell-price {
        grid-column: 1 / 2;
        grid-row: 2;
        font-size: 0.95rem;
        font-weight: 700;
        color: #0f172a;
      }
      #productModal table tbody td.lp-cell-ship {
        grid-column: 2 / 3;
        grid-row: 2;
        justify-self: end;
        color: #475569;
        font-size: 0.82rem;
      }
      #productModal table tbody td.lp-cell-unit {
        grid-column: 1 / 2;
        grid-row: 3;
        color: #64748b;
        font-size: 0.8rem;
      }
      #productModal table tbody td.lp-cell-stock {
        grid-column: 2 / 3;
        grid-row: 3;
        justify-self: end;
        font-size: 0.8rem;
        font-weight: 600;
      }
    }
  `;
  document.head.appendChild(style);
}



function renderFakeSaleDetector(product, historyRows, allDates) {
  const modalBody = document.querySelector("#productModal .modal-body");
  if (!modalBody) return;
  let box = document.getElementById("priceVerdictBox");
  if (!box) {
    box = document.createElement("div");
    box.id = "priceVerdictBox";
    const chartWrap = modalBody.querySelector(".chart-wrap");
    if (chartWrap) {
      modalBody.insertBefore(box, chartWrap);
    } else {
      modalBody.appendChild(box);
    }
  }

  const todayPrice = Number(product.best.current_price_cad || 0);
  const ninetyDaysAgo = Date.now() - 90 * 24 * 60 * 60 * 1000;
  const recentPrices = (historyRows || [])
    .filter((h) => !h.recorded_at || new Date(h.recorded_at).getTime() >= ninetyDaysAgo)
    .map((h) => Number(h.price_cad))
    .filter((v) => Number.isFinite(v) && v > 0);

  if (todayPrice > 0) recentPrices.push(todayPrice);
  if (!recentPrices.length) {
    box.innerHTML = "";
    return;
  }

  const low = Math.min(...recentPrices);
  const high = Math.max(...recentPrices);
  const avg = recentPrices.reduce((s, v) => s + v, 0) / recentPrices.length;

  let badgeText = "✓ Typical Price";
  let badgeBg = "#f1f5f9";
  let badgeColor = "#334155";
  let verdictNote = "In line with the tracked Canadian average.";

  if ((allDates || []).length < 2) {
    badgeText = "📊 Tracking Baseline";
    badgeBg = "#eff6ff";
    badgeColor = "#1d4ed8";
    verdictNote = "Baseline recorded — fake-sale detection sharpens automatically with each daily check.";
  } else if (todayPrice <= low + 0.05 && high - low >= 1) {
    badgeText = "✅ Verified Lowest Price";
    badgeBg = "#ecfdf5";
    badgeColor = "#047857";
    verdictNote = `Lowest verified Canadian price recorded in the last 90 days (peak was $${high.toFixed(2)} CAD).`;
  } else if (todayPrice <= avg * 0.95) {
    const pct = Math.round(((avg - todayPrice) / avg) * 100);
    badgeText = `🔥 Genuine Deal (-${pct}% vs Avg)`;
    badgeBg = "#ecfdf5";
    badgeColor = "#047857";
    verdictNote = `Real discount below the 90-day tracked Canadian average ($${avg.toFixed(2)} CAD).`;
  } else if (todayPrice >= avg * 1.05) {
    const pct = Math.round(((todayPrice - avg) / avg) * 100);
    badgeText = `⚠️ Above Typical (+${pct}% vs Avg)`;
    badgeBg = "#fef2f2";
    badgeColor = "#b91c1c";
    verdictNote = `Priced above the 90-day average ($${avg.toFixed(2)} CAD) — consider setting a Price Drop Alert above.`;
  }

  box.style.cssText =
    "display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin:10px 0 12px;";
  box.innerHTML = `
    <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:10px 12px;">
      <div style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.04em;color:#64748b;">90-Day Lowest</div>
      <div style="font-size:16px;font-weight:800;color:#047857;font-variant-numeric:tabular-nums;margin-top:2px;">$${low.toFixed(2)} CAD</div>
    </div>
    <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:10px 12px;">
      <div style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.04em;color:#64748b;">90-Day Average</div>
      <div style="font-size:16px;font-weight:800;color:#0f172a;font-variant-numeric:tabular-nums;margin-top:2px;">$${avg.toFixed(2)} CAD</div>
    </div>
    <div style="background:${badgeBg};border:1px solid #e2e8f0;border-radius:10px;padding:10px 12px;">
      <div style="font-size:12px;font-weight:800;color:${badgeColor};">${badgeText}</div>
      <div style="font-size:11.5px;color:#475569;margin-top:3px;line-height:1.35;">${verdictNote}</div>
    </div>
  `;
}

function renderPriceAlertBox(product) {
  const modalBody = document.querySelector("#productModal .modal-body");
  if (!modalBody) return;
  let box = document.getElementById("priceAlertBox");
  if (!box) {
    box = document.createElement("div");
    box.id = "priceAlertBox";
    const chartTitle = modalBody.querySelector(".chart-title");
    if (chartTitle) {
      modalBody.insertBefore(box, chartTitle);
    } else {
      modalBody.appendChild(box);
    }
  }

  const bestPrice = Number(product.best.current_price_cad || 0);
  const suggested = Math.max(1, Math.floor(bestPrice * 0.9 * 100) / 100).toFixed(2);
  const fullName = `${product.brand} ${product.name}`.trim();

  box.style.cssText =
    "margin:20px 0 4px;padding:16px 18px;background:#f8fafc;border:1px solid #cbd5e1;border-left:4px solid #d9232e;border-radius:12px;";
  box.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:10px;">
      <strong style="font-size:0.95rem;color:#0f172a;">🔔 Price Drop Alert (Free)</strong>
      <span style="font-size:0.78rem;color:#64748b;">We'll email you once when any Canadian store drops to your target CAD price.</span>
    </div>
    <form id="priceAlertForm" style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
      <div style="display:flex;align-items:center;background:#fff;border:1px solid #cbd5e1;border-radius:9px;padding:0 10px;min-width:140px;">
        <span style="font-size:0.85rem;font-weight:700;color:#64748b;margin-right:4px;">$</span>
        <input id="alertTargetPrice" type="number" step="0.01" min="0.50" required value="${suggested}" aria-label="Target price CAD"
          style="width:92px;padding:9px 4px;border:none;outline:none;font-family:inherit;font-size:0.9rem;font-weight:700;color:#0f172a;" />
        <span style="font-size:0.75rem;font-weight:700;color:#64748b;">CAD</span>
      </div>
      <input id="alertEmail" type="email" required placeholder="you@example.ca" aria-label="Email for price alert"
        style="flex:1 1 200px;padding:9px 12px;border:1px solid #cbd5e1;border-radius:9px;font-family:inherit;font-size:0.9rem;outline:none;" />
      <button type="submit" class="btn-primary" style="width:auto;padding:9px 16px;white-space:nowrap;">Set Alert</button>
    </form>
    <p id="priceAlertMsg" style="margin:8px 0 0;font-size:0.84rem;font-weight:600;color:#047857;"></p>
  `;

  const form = document.getElementById("priceAlertForm");
  const msg = document.getElementById("priceAlertMsg");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const email = document.getElementById("alertEmail").value.trim().toLowerCase();
    const targetVal = Number(document.getElementById("alertTargetPrice").value);
    if (!email || !Number.isFinite(targetVal) || targetVal <= 0) {
      msg.style.color = "#b91c1c";
      msg.textContent = "Please enter a valid email and CAD target price.";
      return;
    }
    msg.style.color = "#475569";
    msg.textContent = "Saving your alert...";
    try {
      const client = await ensureSupabaseClient();
      const { error } = await client.from("price_alerts").insert({
        product_id: product.product_id,
        product_slug: product.slug,
        product_name: fullName,
        email,
        target_price_cad: targetVal,
        current_price_at_signup: bestPrice,
      });
      if (!error) {
        msg.style.color = "#047857";
        msg.textContent = `Alert active! We'll email ${email} if this drops to $${targetVal.toFixed(2)} CAD or lower.`;
        document.getElementById("alertEmail").value = "";
      } else if (error.code === "23505") {
        msg.style.color = "#0369a1";
        msg.textContent = "You already have an active price alert for this product.";
      } else {
        msg.style.color = "#b91c1c";
        msg.textContent = "Could not save alert right now. Please try again.";
      }
    } catch {
      msg.style.color = "#b91c1c";
      msg.textContent = "Unable to connect right now. Please try again.";
    }
  });
}

window.openProductModal = async function (productId) {
  ensureMobileTableStyles();
  const products = allProducts;
  const product = products.find((p) => p.product_id === productId);
  if (!product) return;

  const url = new URL(window.location);
  url.searchParams.set("product", product.slug);
  window.history.replaceState({}, "", url);

  const group = variantGroupsByKey.get(product.groupKey);
  const variantSelectorHtml =
    group && group.variants.length > 1
      ? `
      <div style="margin-top:10px;padding-top:10px;border-top:1px solid #e2e8f0;">
        <div style="font-size:12px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.03em;">
          Select Option / Size (${group.variants.length})
        </div>
        <div class="lp-variant-bar">
          ${group.variants
            .map((v) => {
              const label =
                v.variantLabel ||
                (v.size_unit !== "unit" ? `${v.size_value} ${v.size_unit}` : "Standard");
              const isActive = v.product_id === product.product_id;
              return `<button type="button" class="lp-variant-pill ${isActive ? "active" : ""}" onclick="openProductModal('${v.product_id}')">${label} &bull; $${Number(v.best.current_price_cad).toFixed(2)}</button>`;
            })
            .join("")}
        </div>
      </div>`
      : "";

  document.getElementById("modalHeader").innerHTML = `
    <div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap;margin-bottom:8px;">
      ${
        product.image_url
          ? `<img src="${product.image_url}" alt="${product.name}" onerror="this.style.display='none'" style="width:84px;height:84px;object-fit:contain;border-radius:8px;border:1px solid #e2e8f0;background:#fff;padding:4px;" />`
          : ""
      }
      <div>
        <div class="card-brand">${product.brand}</div>
        <h2 style="margin:4px 0 4px;">${product.name}</h2>
        <p class="subtitle" style="margin:0;">All prices in CAD • Ships from Canada • ${
          product.savings >= 1
            ? `<strong>Save up to $${product.savings.toFixed(2)} CAD</strong> by comparing`
            : "Verified Canadian retailers"
        }</p>
      </div>
    </div>
    ${variantSelectorHtml}
  `;

  renderPriceAlertBox(product);

  const modalThead = document.querySelector("#productModal .compare-table thead");
  if (modalThead) {
    modalThead.innerHTML = `
      <tr>
        <th>Retailer</th>
        <th>Price (CAD)</th>
        <th>Free Shipping</th>
        <th>Per 100 mL/g</th>
        <th>Status</th>
        <th></th>
      </tr>`;
  }

  document.getElementById("modalTableBody").innerHTML = product.listings
    .map(
      (l) => `
      <tr>
        <td class="lp-cell-store"><strong>${l.store_name}</strong> ${
          l.in_stock && Math.abs(Number(l.current_price_cad) - Number(product.best.current_price_cad)) < 0.01
            ? `<span style="font-size:11px;background:#dcfce7;color:#15803d;padding:2px 6px;border-radius:6px;font-weight:700;">${product.bestTies.length > 1 ? "Tied Best" : "Best"}</span>`
            : ""
        }</td>
        <td class="lp-cell-price"><strong>$${Number(l.current_price_cad).toFixed(2)} CAD</strong></td>
        <td class="lp-cell-ship">${
          l.free_shipping_threshold_cad != null
            ? Number(l.current_price_cad) >= Number(l.free_shipping_threshold_cad)
              ? `<span style="color:#15803d;font-weight:600;">Free Shipping</span>`
              : `Free $${Number(l.free_shipping_threshold_cad).toFixed(0)}+`
            : "See store"
        }</td>
        <td class="lp-cell-unit">${l.unit_price_per_100_cad ? `$${Number(l.unit_price_per_100_cad).toFixed(2)} / 100` : "—"}</td>
        <td class="lp-cell-stock" style="color:${l.in_stock ? "#15803d" : "#b91c1c"};font-weight:600;">${l.in_stock ? "In Stock" : "Out of Stock"}</td>
        <td class="lp-cell-cta"><a class="btn-primary" href="${l.target_url}" target="_blank" rel="noopener noreferrer" onclick="logStoreClick('${product.product_id}','${product.slug}','${l.store_name}')">Visit Store</a></td>
      </tr>`
    )
    .join("");

  const similar = Array.from(variantGroupsByKey.values())
    .filter((g) => g.category_slug === product.category_slug && g.groupKey !== product.groupKey)
    .slice(0, 3)
    .map((g) => g.primary);

  let similarContainer = document.getElementById("similarProductsSection");
  if (!similarContainer) {
    similarContainer = document.createElement("div");
    similarContainer.id = "similarProductsSection";
    document.querySelector("#productModal .modal-body").appendChild(similarContainer);
  }

  if (similar.length) {
    similarContainer.innerHTML = `
      <h3 style="margin-top:24px;">Similar Products in ${product.category_name}</h3>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;">
        ${similar
          .map(
            (s) => `
          <div onclick="openProductModal('${s.product_id}')" style="cursor:pointer;border:1px solid #e2e8f0;border-radius:10px;padding:12px;background:#f8fafc;">
            <div style="font-size:11px;font-weight:700;color:#475569;text-transform:uppercase;">${s.brand}</div>
            <div style="font-size:14px;font-weight:700;margin:4px 0;">${s.baseName}</div>
            <div style="font-size:15px;font-weight:800;color:#15803d;">$${Number(s.best.current_price_cad).toFixed(2)} CAD</div>
            <div style="font-size:12px;color:#475569;">${s.bestTies.length > 1 ? "tied at" : "at"} ${s.bestStoreLabel}</div>
          </div>`
          )
          .join("")}
      </div>
    `;
  } else {
    similarContainer.innerHTML = "";
  }

  updateProductSeoAndSchema(product);
  if (typeof window.gtag === "function") {
    window.gtag("event", "view_item", {
      currency: "CAD",
      value: Number(product.best.current_price_cad),
      items: [{ item_id: product.slug, item_name: product.name, item_brand: product.brand }],
    });
  }
  document.getElementById("productModal").classList.remove("hidden");

  const client = await ensureSupabaseClient();
  const listingIds = product.listings.map((l) => l.listing_id);
  const { data: history } = await client
    .from("price_history")
    .select("listing_id,price_cad,recorded_at")
    .in("listing_id", listingIds)
    .order("recorded_at", { ascending: true });

  const allDates = Array.from(
    new Set((history || []).map((h) => new Date(h.recorded_at).toLocaleDateString("en-CA")))
  );

  const datasets = product.listings
    .map((l) => {
      const storeHistory = (history || []).filter((h) => h.listing_id === l.listing_id);
      if (!storeHistory.length) return null;
      const byDate = new Map(
        storeHistory.map((h) => [
          new Date(h.recorded_at).toLocaleDateString("en-CA"),
          Number(h.price_cad),
        ])
      );
      const color = STORE_COLORS[l.store_name] || "#64748b";
      return {
        label: `${l.store_name} (CAD)`,
        data: allDates.map((d) => byDate.get(d) ?? null),
        borderColor: color,
        backgroundColor: `${color}22`,
        spanGaps: true,
        tension: 0.25,
      };
    })
    .filter(Boolean);

  renderFakeSaleDetector(product, history || [], allDates);

  const chartCanvas = document.getElementById("priceChart");
  const chartParent = chartCanvas.parentElement;
  let noticeEl = document.getElementById("priceChartNotice");
  if (!noticeEl) {
    noticeEl = document.createElement("div");
    noticeEl.id = "priceChartNotice";
    noticeEl.style.cssText =
      "padding: 1.5rem; text-align: center; background: #f8fafc; border: 1px dashed #cbd5e1; border-radius: 0.75rem; color: #475569; font-size: 0.92rem; line-height: 1.5;";
    chartParent.appendChild(noticeEl);
  }

  if (priceChartInstance) {
    priceChartInstance.destroy();
    priceChartInstance = null;
  }

  if (allDates.length < 2) {
    chartCanvas.style.display = "none";
    noticeEl.style.display = "block";
    const startedLabel = allDates[0] || new Date().toLocaleDateString("en-CA");
    noticeEl.innerHTML = `<strong style="color:#0f172a; display:block; margin-bottom:0.35rem;">Live Price Tracking Active</strong>Daily multi-store price trend lines appear automatically once 2+ days of verified checks are recorded (tracking since ${startedLabel}).`;
  } else {
    chartCanvas.style.display = "block";
    noticeEl.style.display = "none";
    const ctx = chartCanvas.getContext("2d");
    const isMobile = window.innerWidth < 640;
    priceChartInstance = new Chart(ctx, {
      type: "line",
      data: {
        labels: allDates,
        datasets,
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: {
            position: isMobile ? "bottom" : "top",
            labels: {
              usePointStyle: true,
              pointStyle: "circle",
              boxWidth: isMobile ? 8 : 10,
              boxHeight: isMobile ? 8 : 10,
              padding: isMobile ? 10 : 14,
              font: {
                size: isMobile ? 11 : 12,
                family: "'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif",
                weight: "600",
              },
            },
          },
        },
        scales: {
          x: {
            ticks: {
              maxTicksLimit: isMobile ? 5 : 8,
              font: { size: isMobile ? 10 : 11 },
            },
          },
          y: {
            ticks: {
              font: { size: isMobile ? 10 : 11 },
              callback: (val) => `$${val}`,
            },
          },
        },
      },
    });
  }
};

function setCanonicalUrl(url) {
  let linkEl = document.querySelector('link[rel="canonical"]');
  if (!linkEl) {
    linkEl = document.createElement("link");
    linkEl.rel = "canonical";
    document.head.appendChild(linkEl);
  }
  linkEl.href = url;
}

function setMetaDescription(text) {
  let metaEl = document.querySelector('meta[name="description"]');
  if (!metaEl) {
    metaEl = document.createElement("meta");
    metaEl.name = "description";
    document.head.appendChild(metaEl);
  }
  metaEl.content = text;
}

function updateProductSeoAndSchema(product) {
  const prices = product.listings.map((l) => Number(l.current_price_cad));
  const lowPrice = Math.min(...prices).toFixed(2);
  const highPrice = Math.max(...prices).toFixed(2);
  const canonicalUrl = `https://www.loonprice.com/?product=${encodeURIComponent(product.slug)}`;
  document.title = `${product.brand} ${product.name} — From $${lowPrice} CAD | LoonPrice`;
  setCanonicalUrl(canonicalUrl);
  setMetaDescription(
    `Compare ${product.brand} ${product.name} prices across ${product.listings.length} Canadian retailers starting from $${lowPrice} CAD on LoonPrice.`
  );

  let schemaEl = document.getElementById("loonprice-product-schema");
  if (!schemaEl) {
    schemaEl = document.createElement("script");
    schemaEl.id = "loonprice-product-schema";
    schemaEl.type = "application/ld+json";
    document.head.appendChild(schemaEl);
  }
  schemaEl.textContent = JSON.stringify({
    "@context": "https://schema.org/",
    "@type": "Product",
    name: `${product.brand} ${product.name}`,
    image: product.image_url ? [product.image_url] : [],
    brand: { "@type": "Brand", name: product.brand },
    sku: product.slug,
    offers: {
      "@type": "AggregateOffer",
      url: `https://www.loonprice.com/?product=${encodeURIComponent(product.slug)}`,
      priceCurrency: "CAD",
      lowPrice,
      highPrice,
      offerCount: product.listings.length,
      availability: product.listings.some((l) => l.in_stock)
        ? "https://schema.org/InStock"
        : "https://schema.org/OutOfStock",
    },
  });
}

function closeProductModal() {
  document.title =
    "LoonPrice — Canadian Price Comparison | Skincare, Outdoor, Coffee, Vitamins & Pet (CAD)";
  setCanonicalUrl("https://www.loonprice.com/");
  setMetaDescription(
    "Compare live Canadian prices in CAD across verified Canadian retailers for K-Beauty, Outdoor & Fitness, Home, Coffee & Tech, Vitamins, and Pet Supplies on LoonPrice."
  );
  const schemaEl = document.getElementById("loonprice-product-schema");
  if (schemaEl) schemaEl.remove();
  document.getElementById("productModal").classList.add("hidden");
  const url = new URL(window.location);
  url.searchParams.delete("product");
  window.history.replaceState({}, "", url);
}

function mapRpcSort(uiSort) {
  if (uiSort === "price-asc" || uiSort === "unit-asc") return uiSort;
  return "featured";
}

function hydrateCatalog(
  categories,
  rows,
  { openInitialSlug = true, updateDeals = true, countDistinctReturned = null } = {}
) {
  minPriceByListing = new Map();
  if (categories) allCategories = categories;
  allRows = rows || [];
  allProducts = groupByProduct(allRows);
  variantGroupsByKey = buildVariantGroups(allProducts);
  if (countDistinctReturned !== null) {
    hasMoreServerResults = countDistinctReturned >= SERVER_BATCH_SIZE;
  }
  ensureFilterControls();
  updateHeroStats();
  if (updateDeals) renderTopDeals();
  renderTabs();
  populateFilterDropdowns();
  renderProducts();

  if (openInitialSlug) {
    const targetSlug = new URLSearchParams(window.location.search).get("product");
    if (targetSlug) {
      const match = allProducts.find((p) => p.slug === targetSlug);
      if (match) window.openProductModal(match.product_id);
    }
  }
}

async function runServerSearch({ reset = true, refreshMeta = false } = {}) {
  const reqId = ++searchRequestSeq;
  const query = (document.getElementById("searchInput")?.value || "").trim();
  const sort = document.getElementById("sortSelect")?.value || "featured";
  const offset = reset ? 0 : serverOffset;

  if (reset) {
    const gridEl = document.getElementById("productGrid");
    if (gridEl) {
      gridEl.innerHTML = `<div class="card" style="grid-column:1 / -1;text-align:center;padding:32px 20px;"><p class="subtitle" style="margin:0;">Searching live Canadian prices (CAD)...</p></div>`;
    }
  }

  try {
    const client = await ensureSupabaseClient();
    const catParam = activeCategory === "all" ? null : activeCategory;
    const rpcCalls = [
      client.rpc("search_loonprice_catalog", {
        p_category: catParam,
        p_query: query || null,
        p_sort: mapRpcSort(sort),
        p_limit: SERVER_BATCH_SIZE,
        p_offset: offset,
        p_brand: activeBrand === "all" ? null : activeBrand,
        p_store: activeStore === "all" ? null : activeStore,
      }),
    ];
    if (refreshMeta) {
      rpcCalls.push(client.rpc("get_loonprice_filter_metadata", { p_category: catParam }));
    }

    const [searchRes, metaRes] = await Promise.all(rpcCalls);
    if (searchRes.error) throw searchRes.error;
    if (reqId !== searchRequestSeq) return;

    if (metaRes && !metaRes.error && metaRes.data) {
      if (metaRes.data.active_store_count) liveStoreCount = Number(metaRes.data.active_store_count);
      serverMetaBrands = Array.isArray(metaRes.data.brands) ? metaRes.data.brands : [];
      serverMetaStores = Array.isArray(metaRes.data.stores) ? metaRes.data.stores : [];
    }

    const data = searchRes.data;

    const batchRows = data || [];
    const returnedProductIds = new Set(batchRows.map((r) => r.product_id));
    serverOffset = offset + returnedProductIds.size;

    let combinedRows = batchRows;
    if (!reset) {
      const seenListings = new Set(allRows.map((r) => r.listing_id));
      combinedRows = [...allRows];
      for (const r of batchRows) {
        if (!seenListings.has(r.listing_id)) {
          seenListings.add(r.listing_id);
          combinedRows.push(r);
        }
      }
    } else {
      currentPage = 1;
    }

    hydrateCatalog(null, combinedRows, {
      openInitialSlug: false,
      updateDeals: false,
      countDistinctReturned: returnedProductIds.size,
    });
  } catch (err) {
    if (reqId !== searchRequestSeq) return;
    document.getElementById("productGrid").innerHTML = `
      <div class="card">
        <h3>Search Notice</h3>
        <p class="subtitle">${err.message || "Unable to search products right now."}</p>
      </div>`;
  }
}

function slugToBrandQuery(slug) {
  const clean = String(slug || "").trim().toLowerCase();
  if (clean === "arcteryx" || clean === "arc-teryx") return "Arc'teryx";
  return clean.replace(/-/g, " ");
}

async function init() {
  const params = new URLSearchParams(window.location.search);
  const pathMatchCat = window.location.pathname.match(/^\/category\/([^/]+)\/?$/i);
  const pathMatchBrand = window.location.pathname.match(/^\/brand\/([^/]+)\/?$/i);
  const initialSlug = params.get("product");
  const initialCat = (pathMatchCat ? decodeURIComponent(pathMatchCat[1]) : params.get("category") || "").trim().toLowerCase();
  const initialBrandSlug = (pathMatchBrand ? decodeURIComponent(pathMatchBrand[1]) : params.get("brand") || "").trim().toLowerCase();
  const initialBrandQuery = initialBrandSlug ? slugToBrandQuery(initialBrandSlug) : "";
  const initialDeals = params.get("deals");

  if (initialCat) activeCategory = initialCat;
  if (initialBrandQuery) {
    const searchEl = document.getElementById("searchInput");
    if (searchEl) searchEl.value = initialBrandQuery;
  }

  if (initialSlug) {
    setCanonicalUrl(`https://www.loonprice.com/?product=${encodeURIComponent(initialSlug)}`);
  } else if (pathMatchCat && initialCat) {
    setCanonicalUrl(`https://www.loonprice.com/category/${encodeURIComponent(initialCat)}`);
  } else if (pathMatchBrand && initialBrandSlug) {
    setCanonicalUrl(`https://www.loonprice.com/brand/${encodeURIComponent(initialBrandSlug)}`);
  } else {
    setCanonicalUrl("https://www.loonprice.com/");
  }

  const cached = readCatalogCache();
  if (cached && !initialSlug && !initialCat && !initialBrandQuery) {
    serverCategoryCounts = cached.categoryCounts || {};
    liveStoreCount = Number(cached.storeCount || 0);
    serverMetaBrands = Array.isArray(cached.metaBrands) ? cached.metaBrands : [];
    serverMetaStores = Array.isArray(cached.metaStores) ? cached.metaStores : [];
    const cachedPids = new Set((cached.rows || []).map((r) => r.product_id));
    serverOffset = cachedPids.size;
    hydrateCatalog(cached.categories, cached.rows, {
      openInitialSlug: false,
      updateDeals: true,
      countDistinctReturned: cachedPids.size,
    });
    if (initialDeals) {
      const sortEl = document.getElementById("sortSelect");
      if (sortEl && Array.from(sortEl.options).some((o) => o.value === "savings-desc")) {
        sortEl.value = "savings-desc";
        renderProducts();
      }
    }
    ensureSupabaseClient().catch(() => {});
    return;
  }

  const gridEl = document.getElementById("productGrid");
  if (gridEl && !initialSlug) {
    gridEl.innerHTML = `<div class="card" style="grid-column:1 / -1;text-align:center;padding:36px 20px;"><p class="subtitle" style="margin:0;">Loading live Canadian prices (CAD)...</p></div>`;
  }

  try {
    if (!SUPABASE_URL || SUPABASE_URL.includes("YOUR_PROJECT_ID")) {
      throw new Error("Update config.js with your Supabase Project URL and Publishable Key.");
    }
    const client = await ensureSupabaseClient();

    const catParam = activeCategory === "all" ? null : activeCategory;
    const calls = [
      client
        .from("categories")
        .select("slug,name_en,is_coming_soon,sort_order")
        .order("sort_order", { ascending: true }),
      client.rpc("get_loonprice_category_counts"),
      client.rpc("search_loonprice_catalog", {
        p_category: catParam,
        p_query: initialBrandQuery || null,
        p_sort: "featured",
        p_limit: SERVER_BATCH_SIZE,
        p_offset: 0,
        p_brand: null,
        p_store: null,
      }),
      client.rpc("get_loonprice_filter_metadata", { p_category: catParam }),
    ];

    if (initialSlug) {
      calls.push(
        client
          .from("v_product_comparison")
          .select(COMPARISON_SELECT)
          .eq("product_slug", initialSlug)
      );
    }

    const [catRes, countRes, firstRes, metaRes, slugRes] = await Promise.all(calls);
    if (catRes.error) throw catRes.error;
    if (firstRes.error) throw firstRes.error;

    const categories = catRes.data || [];
    const countsMap = {};
    if (countRes && !countRes.error && Array.isArray(countRes.data)) {
      for (const row of countRes.data) {
        countsMap[row.category_slug] = Number(row.product_count || 0);
      }
    }
    serverCategoryCounts = countsMap;
    if (metaRes && !metaRes.error && metaRes.data) {
      liveStoreCount = Number(metaRes.data.active_store_count || 0);
      serverMetaBrands = Array.isArray(metaRes.data.brands) ? metaRes.data.brands : [];
      serverMetaStores = Array.isArray(metaRes.data.stores) ? metaRes.data.stores : [];
    }

    const firstRows = firstRes.data || [];
    const slugRows = slugRes && !slugRes.error && slugRes.data ? slugRes.data : [];

    const seenIds = new Set(firstRows.map((r) => r.listing_id));
    const initialCombined = [...firstRows];
    for (const r of slugRows) {
      if (!seenIds.has(r.listing_id)) initialCombined.push(r);
    }

    const returnedPids = new Set(firstRows.map((r) => r.product_id));
    serverOffset = returnedPids.size;

    if (activeCategory === "all" && !initialBrandQuery) {
      writeCatalogCache(
        categories,
        firstRows,
        countsMap,
        liveStoreCount,
        serverMetaBrands,
        serverMetaStores
      );
    }
    hydrateCatalog(categories, initialCombined, {
      openInitialSlug: true,
      updateDeals: true,
      countDistinctReturned: returnedPids.size,
    });
    if (initialDeals) {
      const sortEl = document.getElementById("sortSelect");
      if (sortEl && Array.from(sortEl.options).some((o) => o.value === "savings-desc")) {
        sortEl.value = "savings-desc";
        renderProducts();
      }
    }
  } catch (err) {
    document.getElementById("productGrid").innerHTML = `
      <div class="card">
        <h3>Connection Notice</h3>
        <p class="subtitle">${err.message || "Unable to load products from Supabase."}</p>
      </div>`;
  }
}

document.getElementById("searchInput").addEventListener("input", () => {
  clearTimeout(searchDebounceTimer);
  searchDebounceTimer = setTimeout(() => {
    currentPage = 1;
    runServerSearch({ reset: true });
  }, 260);
});
document.getElementById("sortSelect").addEventListener("change", () => {
  currentPage = 1;
  runServerSearch({ reset: true });
});
document.getElementById("closeModal").addEventListener("click", closeProductModal);
document.getElementById("closeWaitlist").addEventListener("click", () => {
  document.getElementById("waitlistModal").classList.add("hidden");
});
document.getElementById("waitlistForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const email = document.getElementById("waitlistEmail").value.trim();
  const msg = document.getElementById("waitlistMsg");
  try {
    const client = await ensureSupabaseClient();
    const { error } = await client
      .from("category_waitlist")
      .insert({ category_slug: activeWaitlistSlug, email });
    msg.textContent = !error
      ? "Thanks! You are on the Canadian launch waitlist."
      : "You are already subscribed or an error occurred.";
    document.getElementById("waitlistEmail").value = "";
  } catch {
    msg.textContent = "Unable to save right now. Please try again.";
  }
});

document.getElementById("productModal").addEventListener("click", (e) => {
  if (e.target.id === "productModal") closeProductModal();
});
document.getElementById("waitlistModal").addEventListener("click", (e) => {
  if (e.target.id === "waitlistModal") e.target.classList.add("hidden");
});
document.addEventListener("click", (e) => {
  if (e.target && e.target.id === "infoModal") e.target.classList.add("hidden");
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  const prodModal = document.getElementById("productModal");
  if (prodModal && !prodModal.classList.contains("hidden")) closeProductModal();
  const waitModal = document.getElementById("waitlistModal");
  if (waitModal && !waitModal.classList.contains("hidden")) waitModal.classList.add("hidden");
  const infoModal = document.getElementById("infoModal");
  if (infoModal && !infoModal.classList.contains("hidden")) infoModal.classList.add("hidden");
});

init();

// Wire top navigation Categories dropdown & Top Deals action
document.querySelectorAll("[data-nav-cat]").forEach((link) => {
  link.addEventListener("click", (e) => {
    const slug = link.getAttribute("data-nav-cat");
    if (!slug) return;
    e.preventDefault();
    activeCategory = slug;
    activeBrand = "all";
    activeStore = "all";
    currentPage = 1;
    const drop = link.closest(".nav-dropdown");
    if (drop) drop.classList.remove("open");
    if (document.activeElement) document.activeElement.blur();
    renderTabs();
    runServerSearch({ reset: true });
    const tabs = document.getElementById("categoryTabs");
    if (tabs) tabs.scrollIntoView({ behavior: "smooth", block: "start" });
  });
});

const navTopDealsBtn = document.getElementById("navTopDeals");
if (navTopDealsBtn) {
  navTopDealsBtn.addEventListener("click", (e) => {
    e.preventDefault();
    activeCategory = "all";
    activeBrand = "all";
    activeStore = "all";
    currentPage = 1;
    const searchEl = document.getElementById("searchInput");
    if (searchEl) searchEl.value = "";
    const sortEl = document.getElementById("sortSelect");
    if (sortEl && Array.from(sortEl.options).some((o) => o.value === "savings-desc")) {
      sortEl.value = "savings-desc";
    }
    renderTabs();
    runServerSearch({ reset: true });
    const target = document.getElementById("topDealsStrip") || document.getElementById("categoryTabs");
    if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
  });
}


// Wire Slide-Out Side Navigation Drawer (Desktop & Mobile)
(function initSideDrawer() {
  const openBtn = document.getElementById("menuOpenBtn");
  const closeBtn = document.getElementById("menuCloseBtn");
  const drawer = document.getElementById("sideDrawer");
  const backdrop = document.getElementById("sideDrawerBackdrop");
  if (!openBtn || !drawer || !backdrop) return;

  function syncDrawerActive() {
    drawer.querySelectorAll("[data-drawer-cat]").forEach((el) => {
      el.classList.toggle("active", el.getAttribute("data-drawer-cat") === activeCategory);
    });
  }

  function openDrawer() {
    syncDrawerActive();
    drawer.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    backdrop.classList.remove("hidden");
    backdrop.setAttribute("aria-hidden", "false");
    openBtn.setAttribute("aria-expanded", "true");
    document.body.classList.add("drawer-open");
  }

  function closeDrawer() {
    drawer.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
    backdrop.classList.add("hidden");
    backdrop.setAttribute("aria-hidden", "true");
    openBtn.setAttribute("aria-expanded", "false");
    document.body.classList.remove("drawer-open");
  }

  openBtn.addEventListener("click", openDrawer);
  if (closeBtn) closeBtn.addEventListener("click", closeDrawer);
  backdrop.addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && drawer.classList.contains("open")) closeDrawer();
  });

  drawer.querySelectorAll("[data-drawer-cat]").forEach((link) => {
    link.addEventListener("click", (e) => {
      const slug = link.getAttribute("data-drawer-cat");
      if (!slug) return;
      e.preventDefault();
      activeCategory = slug;
      activeBrand = "all";
      activeStore = "all";
      currentPage = 1;
      closeDrawer();
      renderTabs();
      runServerSearch({ reset: true });
      const tabs = document.getElementById("categoryTabs");
      if (tabs) tabs.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });

  const drawerDeals = document.getElementById("drawerTopDeals");
  if (drawerDeals) {
    drawerDeals.addEventListener("click", (e) => {
      e.preventDefault();
      activeCategory = "all";
      activeBrand = "all";
      activeStore = "all";
      currentPage = 1;
      const searchEl = document.getElementById("searchInput");
      if (searchEl) searchEl.value = "";
      const sortEl = document.getElementById("sortSelect");
      if (sortEl && Array.from(sortEl.options).some((o) => o.value === "savings-desc")) {
        sortEl.value = "savings-desc";
      }
      closeDrawer();
      renderTabs();
      runServerSearch({ reset: true });
      const target = document.getElementById("topDealsStrip") || document.getElementById("categoryTabs");
      if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  }
})();
