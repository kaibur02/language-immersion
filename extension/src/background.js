// Language immersion — background (Firefox MV2 persistent page / Chromium MV3 worker).
// Holds one native-messaging port to the daemon, answers resolve requests (with a
// cache), fans the global hold key out to tabs and captures the tab for colour sampling.
"use strict";

const api = globalThis.browser ?? globalThis.chrome;
const HOST = "com.language_immersion.host";

let port = null;
let connected = false;
let config = null;
let held = false;
let reqId = 0;
const pending = new Map();      // req_id -> resolve fn
const cache = new Map();        // key -> result (LRU by insertion order)
const CACHE_MAX = 2000;
let backoff = 500;
let reconnectTimer = 0;

function connect() {
  clearTimeout(reconnectTimer);
  try {
    port = api.runtime.connectNative(HOST);
  } catch (e) {
    scheduleReconnect();
    return;
  }
  port.onMessage.addListener(onDaemon);
  port.onDisconnect.addListener(() => {
    port = null;
    if (connected) broadcast({ type: "status", connected: false });
    connected = false;
    held = false;
    for (const r of pending.values()) r(null);
    pending.clear();
    scheduleReconnect();
  });
}

function scheduleReconnect() {
  clearTimeout(reconnectTimer);
  reconnectTimer = setTimeout(connect, backoff);
  backoff = Math.min(backoff * 2, 5000);
}

function onDaemon(msg) {
  switch (msg.t) {
    case "welcome":
      connected = true;
      backoff = 500;
      config = msg.config;
      cache.clear();
      broadcast({ type: "config", config });
      if (msg.hold) setHeld(msg.hold.state === "down");
      // the browser may start after `immersion on`: apply (or clear) the header rule now
      applyAcceptLanguage(msg.immersion === "on");
      break;
    case "config":
      config = msg.config;
      cache.clear();
      broadcast({ type: "config", config });
      if (msg.immersion) applyAcceptLanguage(msg.immersion === "on");
      break;
    case "hold":
      setHeld(msg.state === "down");
      break;
    case "resolved": {
      const r = pending.get(msg.req_id);
      if (r) { pending.delete(msg.req_id); r(msg); }
      break;
    }
  }
}

function setHeld(h) {
  held = h;
  broadcastActive({ type: "hold", state: h ? "down" : "up", source: "global" });
}

// The pointer can only be over a visible tab, so only active tabs need the hold.
async function broadcastActive(msg) {
  try {
    const tabs = await api.tabs.query({ active: true });
    for (const t of tabs) api.tabs.sendMessage(t.id, msg).catch(() => {});
  } catch (_) {}
}
async function broadcast(msg) {
  try {
    const tabs = await api.tabs.query({});
    for (const t of tabs) api.tabs.sendMessage(t.id, msg).catch(() => {});
  } catch (_) {}
}

function resolve(m) {
  const key = m.word_start + ":" + m.word_end + ":" + m.sentence;
  if (cache.has(key)) {
    const v = cache.get(key);
    cache.delete(key); cache.set(key, v);
    return Promise.resolve(v);
  }
  if (!port || !connected) return Promise.resolve(null);
  const id = ++reqId;
  return new Promise(res => {
    pending.set(id, res);
    port.postMessage({ v: 1, t: "resolve", req_id: id, sentence: m.sentence, word_start: m.word_start, word_end: m.word_end });
    setTimeout(() => { if (pending.has(id)) { pending.delete(id); res(null); } }, 1500);
  }).then(r => {
    const v = r && r.english ? { english: r.english, mode_hint: r.mode_hint, confidence: r.confidence, low_conf: r.low_conf } : { english: null };
    cache.set(key, v);
    if (cache.size > CACHE_MAX) cache.delete(cache.keys().next().value);
    return v;
  });
}

// Accept-Language while immersion mode is on (session rule, removed when off).
async function applyAcceptLanguage(on) {
  const dnr = api.declarativeNetRequest;
  if (!dnr) return;
  try {
    const value = (config && config.browser && config.browser.accept_language) || "sr-Latn-RS,sr-Latn;q=0.9,sr;q=0.7,en;q=0.3";
    await dnr.updateDynamicRules({
      removeRuleIds: [1],
      addRules: on ? [{ id: 1, priority: 1,
        action: { type: "modifyHeaders", requestHeaders: [{ header: "accept-language", operation: "set", value }] },
        condition: { resourceTypes: ["main_frame", "sub_frame", "xmlhttprequest"] } }] : [],
    });
  } catch (e) { console.warn("immersion: accept-language rule", e); }
}

// sendResponse + `return true` works in both Firefox and Chromium (promise returns do not).
api.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  const p = handle(msg, sender);
  if (p) { p.then(sendResponse, () => sendResponse(null)); return true; }
});

function handle(msg, sender) {
  if (!msg) return;
  if (msg.type === "resolve") return resolve(msg);
  if (msg.type === "hello") return Promise.resolve({ config, connected, held });
  if (msg.type === "page_hold" && sender.tab) {
    // a frame saw the key; every frame of that tab should know (pointer may be in another frame)
    api.tabs.sendMessage(sender.tab.id, { type: "hold", state: msg.state, source: "page" }).catch(() => {});
    return;
  }
  if (msg.type === "capture" && sender.tab) {
    return api.tabs.captureVisibleTab(sender.tab.windowId, { format: "png" })
      .then(dataUrl => ({ dataUrl }))
      .catch(e => ({ error: String(e) }));
  }
}

connect();
// Chromium may start the worker without a port; also reconnect on any browser activity.
api.runtime.onStartup?.addListener(() => { if (!port) connect(); });
api.tabs.onActivated.addListener(() => { if (!port) connect(); });
