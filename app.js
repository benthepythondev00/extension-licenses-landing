'use strict';

const keys = ['gclid', 'utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content'];
const lifetime = 30 * 86400 * 1000;

function firstTouch(query, saved, now) {
  for (const raw of saved) {
    if (!raw) continue;
    try {
      const {params, expires} = JSON.parse(raw);
      if (Number.isFinite(expires) && expires > now && expires <= now + lifetime &&
          params && Object.keys(params).length &&
          Object.entries(params).every(([key, value]) => keys.includes(key) &&
            typeof value === 'string' && value.trim() && value.length <= 256)) {
        return {params, expires};
      }
    } catch { /* Try the next storage location. */ }
  }
  const params = {};
  for (const key of keys) {
    const value = query.get(key)?.trim().slice(0, 256);
    if (value) params[key] = value;
  }
  return {params, expires: now + lifetime};
}

function sessionId(saved, now) {
  if (typeof saved === 'string' && /^[a-z0-9-]{8,64}$/i.test(saved)) return saved;
  return globalThis.crypto?.randomUUID?.() || now.toString(36) + '-' + Math.random().toString(36).slice(2);
}

function receiptTotal(checked, prices) {
  return prices.reduce((sum, price, i) => sum + (checked[i] ? price : 0), 0);
}

function wireReceipt() {
  const receipt = document.querySelector('#receipt');
  if (!receipt) return;
  const boxes = Array.from(receipt.querySelectorAll('input[name=license]'));
  const prices = boxes.map(box => Number(box.dataset.priceCents));
  const output = document.querySelector('#receipt-total');
  function update() {
    const cents = receiptTotal(boxes.map(box => box.checked), prices);
    const total = '$' + (cents / 100).toFixed(cents % 100 ? 2 : 0);
    if (output.textContent === total) return;
    output.textContent = total;
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
      output.animate?.([{transform:'translateY(-4px)',opacity:0.6}, {transform:'none',opacity:1}], 180);
    }
  }
  receipt.querySelector('fieldset').disabled = false;
  receipt.addEventListener('change', update);
  receipt.addEventListener('input', update);
  window.addEventListener('pageshow', update);
  update();
}

// Privacy controls can disable any one of these stores independently.
function optional(action) {
  try { return action(); } catch { return null; }
}

function readCookie(name) {
  const entry = document.cookie.split('; ').find(item => item.startsWith(name + '='));
  return entry && decodeURIComponent(entry.slice(name.length + 1));
}

function saveCookie(name, value, seconds) {
  document.cookie = name + '=' + encodeURIComponent(value) + '; Path=/; SameSite=Lax; Max-Age=' +
    seconds + (location.protocol === 'https:' ? '; Secure' : '');
}

function attribution() {
  const now = Date.now();
  const session = sessionId(optional(() => localStorage.getItem('ie_session')) ||
    optional(() => readCookie('ie_session')), now);
  optional(() => localStorage.setItem('ie_session', session));
  optional(() => saveCookie('ie_session', session, lifetime / 1000));

  const key = 'ie_first_touch';
  const touch = firstTouch(new URLSearchParams(location.search), [
    optional(() => localStorage.getItem(key)), optional(() => sessionStorage.getItem(key)),
    optional(() => readCookie(key))
  ], now);
  const tagged = Object.keys(touch.params).length > 0;
  if (tagged) {
    const raw = JSON.stringify(touch);
    optional(() => localStorage.setItem(key, raw));
    optional(() => sessionStorage.setItem(key, raw));
    optional(() => saveCookie(key, raw, Math.floor((touch.expires - now) / 1000)));
  }
  const {utmSource, utmMedium, utmCampaign} = document.body.dataset;
  const campaign = {utm_source:utmSource, utm_medium:utmMedium, utm_campaign:utmCampaign, ...touch.params};
  return {session, campaign, tagged};
}

function wireFunnel() {
  const {session, campaign, tagged} = attribution();
  const track = (event, fields) => window.dataLayer.push({event, session_id:session, ...fields});
  for (const link of document.querySelectorAll('a.market')) {
    const url = new URL(link.href);
    for (const [key, value] of Object.entries(campaign)) url.searchParams.set(key, value);
    // Keep direct organic links canonical until the buyer interacts with them.
    const tag = () => { link.href = url.href; };
    if (tagged) tag();
    else link.addEventListener('pointerdown', tag, {once:true});
    link.addEventListener('click', () => {
      tag();
      track('checkout_start', {marketplace:url.hostname});
    });
  }

  const pricingEl = document.querySelector('#pricing');
  if (pricingEl) {
    const pricing = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        pricing.disconnect();
        track('pricing_view');
      }
    });
    pricing.observe(pricingEl);
  }

  const host = document.querySelector('#sample-email');
  if (!host) return;
  host.addEventListener('submit', () => {
    // The widget reads location.href synchronously. Send only attribution and
    // the guide anchor, never unrelated query fields from an inbound URL.
    const original = location.href;
    const source = new URL(location.pathname, location.origin);
    source.search = new URLSearchParams({ie_session:session, ...campaign});
    source.hash = 'sample';
    history.replaceState(history.state, '', source);
    setTimeout(() => {
      if (location.href === source.href) history.replaceState(history.state, '', original);
    }, 0);
  }, true);
  const leads = new MutationObserver(() => {
    const status = host.querySelector('.ie-cap-ok')?.textContent.trim();
    if (status && !/previously unsubscribed/i.test(status)) {
      leads.disconnect();
      track('generate_lead');
    }
  });
  leads.observe(host, {subtree:true, childList:true, attributes:true, characterData:true});
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = {firstTouch, sessionId, receiptTotal};
} else {
  wireReceipt();
  wireFunnel();
}
