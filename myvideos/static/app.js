"use strict";
// Likes, Watch later, history and progress stay on the child's own device (localStorage).
const $ = (selector, from = document) => from.querySelector(selector);
const $$ = (selector, from = document) => [...from.querySelectorAll(selector)];
const page = document.body.dataset.page;

const read = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
const write = (key, value) => { try { localStorage.setItem(key, value); } catch { /* storage full or off */ } };
let db = {};
try { db = JSON.parse(read("myvideos")) || {}; } catch { /* damaged: start again */ }
const record = (id) => (db[id] ??= {});
// The newest signals go along with each request, so that the server can sort for this child without remembering anything.
// Each is a video, a letter and the minute it happened: not for me, liked, saved, seen again and again, done, watched, or opened and soon left (see ranking.py)
const partly = (v) => v.t > Math.min(v.d * 0.3, 120); // less than this means: opened and soon left
function share() {
  const latest = (v) => Math.max(v.no || 0, v.like || 0, v.save || 0, v.done || 0, v.at || 0);
  const letter = (v) => (v.no ? "n" : v.like ? "l" : v.save ? "s" : v.n > 1 ? "r" : v.done ? "d" : v.t === 0 || partly(v) ? "w" : "o");
  const ids = Object.keys(db).filter((id) => /^[\w-]{11}$/.test(id) && latest(db[id])).sort((a, b) => latest(db[b]) - latest(db[a]));
  // Watched Shorts only tell what was seen. They are many, so they must not push out what says more
  const passing = (id) => db[id].short && !db[id].like && !db[id].save && !db[id].no;
  const sent = [...ids.filter((id) => !passing(id)).slice(0, 45), ...ids.filter(passing).slice(0, 15)];
  const minute = (v) => (v.short && !v.like && !v.save ? "" : Math.floor(latest(v) / 60000).toString(36));
  document.cookie = `taste=${sent.map((id) => id + letter(db[id]) + minute(db[id])).join(".")}; path=/; max-age=31536000; samesite=lax`;
}
const store = () => { write("myvideos", JSON.stringify(db)); share(); };
share();

const getText = async (url) => {
  const reply = await fetch(url);
  if (!reply.ok) throw new Error(reply.status);
  return reply.text();
};

let toastTimer;
function toast(text) {
  $(".toast")?.remove();
  const box = Object.assign(document.createElement("div"), { className: "toast", role: "status", textContent: text });
  document.body.append(box);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.remove(), 2500);
}

function clock(seconds) {
  const s = Math.round(seconds), two = (n) => String(n).padStart(2, "0");
  const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
  return h ? `${h}:${two(m)}:${two(s % 60)}` : `${m}:${two(s % 60)}`;
}

// Adds the red progress bar, and the length when the page did not know it
function decorate() {
  shimmer();
  $$("a[data-id]").forEach((card) => {
    const seen = db[card.dataset.id], picture = $(".pic", card);
    if (!seen?.d) return;
    if (!$("time", picture)) picture.append(Object.assign(document.createElement("time"), { textContent: clock(seen.d) }));
    const bar = $("i", picture) || document.createElement("i");
    bar.style.width = `${Math.min(100, ((seen.t || 0) / seen.d) * 100)}%`;
    if (!bar.parentElement) picture.append(bar);
  });
}

// Header -------------------------------------------------------------------
const search = $(".search");
const query = new URLSearchParams(location.search), asked = page === "results" ? query.get("q") : "";
search.value = asked;
if (asked) document.body.classList.add("searching");
$(".find").onclick = () => { if (document.body.classList.toggle("searching")) search.focus(); };

// While someone types: what this device searched before, then words from titles it may see. Nothing is asked of YouTube
{
  const hints = $(".hints"), form = search.form;
  let old = [], run = 0, wait;
  try { old = JSON.parse(read("searches")) || []; } catch { /* damaged: start again */ }
  const keep = (list) => { old = list.slice(0, 20); write("searches", JSON.stringify(old)); };
  if (asked) keep([asked, ...old.filter((words) => words !== asked)]);
  const make = (tag, parts) => Object.assign(document.createElement(tag), parts);
  const hide = () => { run++; clearTimeout(wait); hints.hidden = true; };
  const paint = (mine, found) => {
    hints.replaceChildren(...[...mine, ...found.filter((words) => !mine.includes(words))].slice(0, 10).map((words) => {
      const row = make("li", { className: mine.includes(words) ? "old" : "" });
      row.append(make("a", { href: `/results?${new URLSearchParams({ q: words })}`, textContent: words }));
      const side = mine.includes(words) ? make("button", { type: "button", textContent: "\u00d7", ariaLabel: `Remove ${words}`, onclick: () => { keep(old.filter((other) => other !== words)); search.focus(); update(); } })
        : make("button", { type: "button", textContent: "\u2196", ariaLabel: `Write ${words}`, onclick: () => { search.value = `${words} `; search.focus(); update(); } });
      row.append(side);
      return row;
    }));
    hints.hidden = !hints.children.length;
  };
  const update = async () => {
    const mine = ++run, typed = search.value.trim().toLowerCase();
    const before = old.filter((words) => words.toLowerCase().startsWith(typed)).slice(0, typed ? 3 : 10);
    if (!typed) return paint(before, []);
    try {
      const found = JSON.parse(await getText(`/suggest?${new URLSearchParams({ q: typed })}`));
      if (mine === run) paint(before, found);
    } catch { if (mine === run) paint(before, []); }
  };
  search.oninput = () => { clearTimeout(wait); wait = setTimeout(update, 120); };
  search.onfocus = update;
  form.addEventListener("focusout", (e) => { if (!form.contains(e.relatedTarget)) hide(); });
  hints.onmousedown = (e) => e.preventDefault(); // a click must not close the list before it counts
  form.onkeydown = (e) => {
    if (e.key === "Escape") return hide();
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key], links = $$("a", hints);
    if (!step || hints.hidden || !links.length) return;
    e.preventDefault();
    const next = links.indexOf(document.activeElement) + step;
    (next < 0 ? search : links[Math.min(next, links.length - 1)]).focus();
  };
  form.onsubmit = (e) => { if (!search.value.trim()) e.preventDefault(); };
}

$$("[data-act]").forEach((button) => {
  const key = button.dataset.act;
  const paint = button.paint = () => button.setAttribute("aria-pressed", Boolean(record(button.dataset.for)[key]));
  paint();
  button.onclick = () => {
    const item = record(button.dataset.for); // Shorts change it while the page stays open
    item[key] = item[key] ? 0 : Date.now();
    if (item[key] && key !== "save") item[key === "like" ? "no" : "like"] = 0; // one or the other
    store(); $$("[data-act]").forEach((other) => other.paint());
    if (key === "no") return toast(item.no ? "You will see less like this" : "It counts again");
    const list = key === "like" ? "Liked videos" : "Watch later";
    toast(item[key] ? `Added to ${list}` : `Removed from ${list}`);
  };
});

// Subscriptions are kept on the server, for each device
const paintSubscribe = (button, on) => { button.setAttribute("aria-pressed", on); button.textContent = on ? "Subscribed" : "Subscribe"; };
$$(".subscribe").forEach((button) => {
  button.onclick = async () => {
    const { channel } = button.dataset, on = button.getAttribute("aria-pressed") !== "true";
    paintSubscribe(button, on);
    button.disabled = true;
    try {
      const reply = await fetch("/subscribe", { method: "POST", body: new URLSearchParams({ channel, on: on ? 1 : 0 }) });
      if (!reply.ok) throw new Error(reply.status);
      button.dispatchEvent(new CustomEvent("subscribed", { detail: { channel, on } }));
      toast(on ? "Added to Subscriptions" : "Removed from Subscriptions");
    } catch {
      if (button.dataset.channel === channel) paintSubscribe(button, !on);
      toast("Can't save it. Check the Wi-Fi.");
    } finally { button.disabled = false; }
  };
});

// Wishes for the parents ---------------------------------------------------
async function ask(text, task = "") {
  try {
    const { sent } = await (await fetch("/ask", { method: "POST", body: new URLSearchParams({ text, task }) })).json();
    toast(sent ? "Sent to your parents" : "Your parents have many wishes to read first");
    return sent;
  } catch { toast("Can't send it. Check the Wi-Fi."); }
}
$$("button[data-text]").forEach((button) => { button.onclick = async () => { button.disabled = Boolean(await ask(button.dataset.text)); }; });
$$("form.ask").forEach((form) => { form.onsubmit = async (e) => { e.preventDefault(); if (await ask(form.text.value)) form.reset(); }; });

$$("button[data-task]").forEach((button) => { button.onclick = async () => { button.disabled = Boolean(await ask("", button.dataset.task)); }; });
const redeem = $("form.redeem");
if (redeem && page !== "gate") redeem.onsubmit = async (e) => {
  e.preventDefault();
  try {
    const { minutes, error } = await (await fetch("/redeem", { method: "POST", body: new URLSearchParams(new FormData(redeem)) })).json();
    if (error) return toast(error);
    toast(`Well done! ${minutes} more minutes`);
    setTimeout(() => { location.href = "/"; }, 1500);
  } catch { toast("Can't check the code. Check the Wi-Fi."); }
};

// Without a recording the device reads the words aloud; a chime where it can't (Android apps have no voice)
function speak(text) {
  if (window.speechSynthesis && speechSynthesis.getVoices().length) return speechSynthesis.speak(new SpeechSynthesisUtterance(text));
  try {
    const audio = new AudioContext();
    [660, 880].forEach((pitch, n) => {
      const tone = audio.createOscillator(), volume = audio.createGain(), at = audio.currentTime + n * 0.25;
      tone.frequency.value = pitch;
      volume.gain.setValueAtTime(0.2, at);
      volume.gain.exponentialRampToValueAtTime(0.001, at + 0.6);
      tone.connect(volume).connect(audio.destination);
      tone.start(at); tone.stop(at + 0.6);
    });
  } catch { /* silent */ }
}

// Tasks with a timer: the server measures too, this only shows it
$$(".timer").forEach((box) => {
  const end = Date.now() + box.dataset.left * 1000, button = $("button", box.nextElementSibling);
  let over = Number(box.dataset.left) === 0;
  const tick = () => {
    const left = Math.max(0, Math.ceil((end - Date.now()) / 1000));
    box.textContent = left ? clock(left) : "Time is up. Well done!";
    button.disabled = left > 0;
    if (!left && !over) { over = true; speak("Time is up. Well done!"); }
  };
  tick(); setInterval(tick, 500);
});

// A parent's message stops the video and waits for OK
let stopVideo = () => {};
async function tell({ text, clip, video }, done) {
  if ($("dialog")) return;
  stopVideo();
  if (document.fullscreenElement) await document.exitFullscreen().catch(() => {});
  const box = document.createElement("dialog"), button = Object.assign(document.createElement("button"), { textContent: "OK" });
  box.append(Object.assign(document.createElement("p"), { textContent: text }));
  if (clip) box.append(Object.assign(document.createElement(video ? "video" : "audio"), { src: clip, controls: true, autoplay: true, playsInline: true }));
  else speak(text);
  box.append(button);
  button.onclick = () => box.close();
  box.onclose = () => { window.speechSynthesis?.cancel(); box.remove(); done(); };
  document.body.append(box);
  box.showModal();
}

function banner(title, text, href) {
  $(".banner")?.remove();
  const box = Object.assign(document.createElement("div"), { className: "banner", role: "status" });
  const words = document.createElement(href ? "a" : "div");
  if (href) words.href = href;
  words.append(Object.assign(document.createElement("b"), { textContent: title }), Object.assign(document.createElement("span"), { textContent: text }));
  const close = Object.assign(document.createElement("button"), { textContent: "\u00d7", ariaLabel: "Close", onclick: () => box.remove() });
  box.append(words, close);
  document.body.append(box);
  setTimeout(() => box.remove(), 15000);
}

// A parent's new recommendations slide in on whatever page is open -----------
function announce(picks) {
  const seen = Number(read("picked")) || 0;
  const fresh = picks.filter((pick) => pick.at > seen && !location.pathname.endsWith(pick.id));
  if (picks.length) write("picked", Math.max(seen, ...picks.map((pick) => pick.at)));
  if (!fresh.length) return;
  const [{ id, title, note }] = fresh;
  if (fresh.length === 1) banner(note || "From your parents", title, `/watch/${id}`);
  else banner("From your parents", `${fresh.length} new videos`, "/");
}

// "5 minutes left" and so on: each once, also when the child opens another video in between
function remind(due) {
  const shown = (read("reminded") || "").split("|"), keys = due.map((r) => r.key).join("|");
  const fresh = due.filter((r) => !shown.includes(r.key));
  if (fresh.length) tell(fresh.at(-1), () => write("reminded", keys));
  else write("reminded", keys);
}

// Close or open by itself when video time changes ---------------------------
async function checkTime() {
  if (document.hidden || page === "gate") return;
  try {
    const { open, picks, message, say, praise } = await (await fetch("/status")).json();
    if (message && !(Number(read("message")) >= message.id)) tell(message, () => write("message", message.id));
    if (praise && !(Number(read("praised")) >= praise.at)) {
      write("praised", praise.at);
      if (page === "tasks" && !$(".task-page textarea:focus")) return location.replace("/tasks");
      banner(praise.good ? `\u2b50 ${praise.note}` : praise.note, praise.title + (praise.minutes ? ` \u00b7 ${praise.minutes} more minutes` : ""), "/tasks");
    }
    if (page === "tasks") return;
    if (open === (page === "closed")) location.replace(page === "closed" ? location.href : "/");
    else if (open) { announce(picks); remind(say); }
  } catch { /* offline for a moment */ }
}
setInterval(checkTime, 20000);
document.addEventListener("visibilitychange", checkTime);
checkTime();

// Home and search results --------------------------------------------------
function startHome() {
  const chips = $$(".chips button"), grid = $(".grid"), none = $(".none"), more = $(".more"), picks = $(".front"), again = $(".again");
  if (!grid) return;
  let shelf = $(".shorts-shelf"), row = shelf && $(".shelf", shelf);
  const size = Number(more.dataset.size);
  let category = "", from = size, run = 0, busy = false;
  const get = (extra) => getText(`/cards?${new URLSearchParams({ q: asked, sort: query.get("sort") || "", c: category, ...extra })}`);

  const settle = () => { grid.classList.remove("waiting"); $$(".bone", grid).forEach((bone) => bone.remove()); };

  async function show() {
    const mine = ++run;
    busy = true;
    // Only when it takes a moment: shapes that flash up for an instant look worse than none
    const slow = setTimeout(() => { settle(); grid.classList.add("waiting"); grid.insertAdjacentHTML("beforeend", bones(8)); }, 150);
    try {
      const [videos, shorts] = await Promise.all([get({}), get({ short: 1 })]);
      if (mine !== run) return; // another category was chosen
      $$(":scope > a", grid).forEach((card) => card.remove());
      grid.insertAdjacentHTML("beforeend", videos);
      const first = $(":scope > a", grid);
      if (first) grid.prepend(first);
      row.innerHTML = shorts;
      row.scrollLeft = 0;
      shelf.hidden = !shorts;
      picks.hidden = Boolean(category);
      none.hidden = Boolean(videos || shorts);
      more.hidden = !videos;
      from = size;
      decorate();
    } catch { if (mine === run) toast("Can't load the videos. Check the Wi-Fi."); }
    finally { clearTimeout(slow); if (mine === run) { busy = false; settle(); } }
  }

  async function loadMore() {
    if (busy || more.hidden) return;
    const mine = run;
    busy = true;
    grid.insertAdjacentHTML("beforeend", bones(4));
    try {
      const videos = await get({ from });
      if (mine !== run) return;
      const box = document.createElement("template");
      box.innerHTML = videos;
      const here = new Set($$(":scope > a", grid).map((card) => card.dataset.id));
      $$("a", box.content).forEach((card) => { if (here.has(card.dataset.id)) card.remove(); }); // the order can change in between
      grid.append(box.content);
      from += size;
      more.hidden = !videos;
      decorate();
    } catch { return; } // scrolling again tries again
    finally { if (mine === run) { busy = false; settle(); } }
    if (!more.hidden && more.getBoundingClientRect().top < innerHeight + 1500) loadMore();
  }

  // Back from a video: the same cards at the same place, also those that came while scrolling
  const copy = (box) => box.innerHTML.replace(/<i style="[^"]*"/g, "<i"); // the page allows no styles in HTML; decorate() sets them again
  history.scrollRestoration = "manual";
  const key = page + location.search;
  addEventListener("pagehide", () => {
    settle();
    const kept = { key, category, from, y: scrollY, more: more.hidden };
    if (page === "home") Object.assign(kept, { none: none.hidden, shelf: shelf.hidden, picks: picks.hidden, again: again.hidden ? "" : copy($(".shelf", again)) });
    kept.grid = copy(grid); // a new copy of the page may be in another order
    try { sessionStorage.setItem(page, JSON.stringify(kept)); } catch { sessionStorage.removeItem(page); }
  });
  function comeBack() {
    let kept;
    try { kept = JSON.parse(sessionStorage.getItem(page)); } catch { /* storage is off */ }
    if (kept?.key !== key || performance.getEntriesByType("navigation")[0]?.type !== "back_forward") return false;
    if (kept.grid) {
      grid.innerHTML = kept.grid;
      ({ category, from } = kept);
      more.hidden = kept.more;
    }
    if (kept.grid && page === "home") {
      shelf = $(".shorts-shelf"); row = $(".shelf", shelf);
      [none.hidden, shelf.hidden, picks.hidden] = [kept.none, kept.shelf, kept.picks];
      if (kept.again) { $(".shelf", again).innerHTML = kept.again; again.hidden = false; }
      chips.forEach((chip) => chip.setAttribute("aria-pressed", chip.value === category));
    }
    decorate();
    scrollTo(0, kept.y);
    return true;
  }
  const returned = comeBack();
  if (!returned && page === "home") {
    const open = (v) => !v.short && !v.no && v.d > 90 && partly(v) && v.t < v.d * 0.95;
    fill(again, Object.keys(db).filter((id) => open(db[id])).sort((a, b) => db[b].at - db[a].at).slice(0, 10));
  }

  new IntersectionObserver((seen) => { if (seen[0].isIntersecting) loadMore(); }, { rootMargin: "1500px" }).observe(more);
  chips.forEach((chip) => {
    chip.onclick = () => {
      category = chip.value;
      chips.forEach((c) => c.setAttribute("aria-pressed", c === chip));
      scrollTo(0, 0);
      show();
    };
  });
}

// A row of videos that only this device knows about
function fill(section, ids) {
  if (!ids.length) return;
  const shelf = $(".shelf", section);
  section.hidden = false;
  shelf.innerHTML = bones(Math.min(ids.length, 6));
  getText(`/cards?ids=${ids.join()}`).then((cards) => {
    shelf.innerHTML = cards;
    if (!cards) { if (section.matches(".again")) section.hidden = true; return; }
    $(":scope > .dim", section)?.setAttribute("hidden", "");
    decorate();
  }).catch(() => { shelf.innerHTML = ""; toast("Can't load your lists. Check the Wi-Fi."); });
}

// You ----------------------------------------------------------------------
function startYou() {
  for (const [key, name] of [["at", ".history"], ["save", ".later"], ["like", ".liked"]]) {
    const ids = Object.keys(db).filter((id) => db[id][key]).sort((a, b) => db[b][key] - db[a][key]).slice(0, 60);
    fill($(name), ids);
  }
}

// Player: YouTube reports state, position and length; we send commands ------
function startPlayer({ onState, onError, loops }) {
  const frame = $("iframe"), origin = new URL(frame.dataset.src).origin;
  let id = frame.dataset.id, playing = id, item = record(id), ready = false, state = null, saved = 0, wanted = null, seen = false;
  const send = (message) => frame.contentWindow.postMessage(JSON.stringify({ id: 1, channel: "widget", ...message }), origin);
  const command = (func, ...args) => send({ event: "command", func, args });
  // YouTube's player is heavy: it starts once the page has stopped moving
  settled.then(() => {
    frame.src = frame.dataset.src;
    const hello = setInterval(() => (ready ? clearInterval(hello) : send({ event: "listening" })), 300);
  });

  // The picture and a spinner stay until the video moves
  const here = () => frame.parentElement.classList.remove("waiting");
  frame.parentElement.classList.add("waiting");
  setTimeout(here, 10000);

  addEventListener("message", (e) => {
    if (e.origin !== origin || e.source !== frame.contentWindow) return;
    let message;
    try { message = JSON.parse(e.data); } catch { return; }
    if (!ready) {
      ready = true;
      setTimeout(here, 1500); // it may wait for a tap, so its own button must show
      ["onStateChange", "onError"].forEach((name) => command("addEventListener", name));
      if (wanted) command("loadVideoById", wanted); // swiped before the player had started
    }
    const info = message.info && typeof message.info === "object" ? message.info : {};
    if (info.videoData?.video_id) playing = info.videoData.video_id;
    if (playing !== id) return; // still about the Short that was just swiped away
    if (message.event === "onError") here();
    if (message.event === "onError") return onError(Number(message.info), id);
    const now = message.event === "onStateChange" ? message.info : info.playerState;
    if (info.duration) item.d = info.duration;
    if (typeof now === "number" && now !== state) {
      state = now;
      if (state === 1) here();
      if (state === 1) { item.at = Date.now(); if (loops) item.short = 1; beat(); }
      onState(state);
      store();
      if (state === 0) finished();
    }
    if (state === 1 && typeof info.currentTime === "number") {
      item.t = info.currentTime;
      if (item.d && item.t >= item.d * 0.95) finished();
      else if (!loops && item.t < item.d / 2) seen = false; // watched again from the start
      if (Date.now() - saved > 3000) { saved = Date.now(); store(); }
    }
  });
  addEventListener("pagehide", store);
  // One view, for the parents' clean-up; a Short that repeats by itself counts once
  const finished = () => { if (!seen) { seen = true; item.done = Date.now(); item.n = (item.n || 0) + 1; store(); fetch("/watched", { method: "POST", keepalive: true, body: new URLSearchParams({ id, done: 1 }) }).catch(() => {}); } };
  // Tells the server that a video is playing: for the daily limit and, if parents want it, the report
  const beat = () => { if (state === 1) fetch("/watched", { method: "POST", body: new URLSearchParams({ id }) }).then(checkTime, () => {}); };
  setInterval(beat, 20000);
  stopVideo = () => command("pauseVideo");
  // Another video in the same player: no new page, so it starts at once
  const load = (next) => { id = next; item = record(id); state = null; seen = false; if (ready) command("loadVideoById", id); else wanted = id; };
  return { item, command, load };
}

function reportProblem(id, code) {
  fetch("/report", { method: "POST", body: new URLSearchParams({ id, code }) }).catch(() => {});
}

// Watch: resume, end screen (hides YouTube's own suggestions), optional autoplay
function startWatch() {
  const end = $(".end"), next = $("a", end), note = $("p", end), again = $("button", end), auto = $(".auto");
  const isOn = () => read("autoplay") === "1";
  let countdown = 0;
  const stop = () => { clearInterval(countdown); countdown = 0; note.textContent = ""; };
  const paint = () => auto.setAttribute("aria-checked", isOn());

  const { item, command } = startPlayer({
    onState(state) {
      if (state === 1) {
        end.hidden = true;
        stop();
        if (resume) { command("seekTo", resume, true); resume = 0; }
      }
      if (state !== 0) return;
      item.t = 0;
      end.hidden = false;
      if (next && isOn() && !countdown) {
        let left = 5;
        note.textContent = `Next video in ${left}`;
        countdown = setInterval(() => {
          note.textContent = `Next video in ${--left}`;
          if (left < 1) { stop(); location.href = next.href; }
        }, 1000);
      }
    },
    onError(code) {
      note.textContent = "This video can't play here.";
      again.hidden = true;
      end.hidden = false;
      reportProblem($("iframe").dataset.id, code);
    },
  });
  let resume = item.d && item.t > 10 && item.t < item.d * 0.95 ? item.t : 0;
  paint();
  auto.onclick = () => { write("autoplay", isOn() ? "0" : "1"); paint(); stop(); toast(`Autoplay is ${isOn() ? "on" : "off"}`); };
  again.onclick = () => { stop(); command("seekTo", 0, true); command("playVideo"); };
}

// Shorts: the picture follows the finger and one player stays open for all of them.
// A layer over the player catches every touch: swipe to move, tap to pause or play.
function startShorts() {
  const stage = $(".stage"), track = $(".track"), layer = $(".swipe"), like = $("[data-act=like]");
  const subscribe = $(".subscribe"), subscribed = new Set(JSON.parse(stage.dataset.subs));
  subscribe.addEventListener("subscribed", ({ detail: { channel, on } }) => {
    subscribed[on ? "add" : "delete"](channel);
    paintSubscribe(subscribe, subscribed.has(subscribe.dataset.channel)); // another Short may be here by now
  });
  const ids = stage.dataset.ids.split(",");
  let at = ids.indexOf($("iframe").dataset.id), drag = null, finish = null, moved = false, wheelAt = 0, late;
  let before = $(".before"), cover = $(".cover"), after = $(".after");
  const infos = new Map([[ids[at], $(".bar .info")]]);
  const is = (name) => stage.classList.contains(name);

  function poster(image, id) {
    const plain = `https://i.ytimg.com/vi/${id}/mqdefault.jpg`;
    image.hidden = !id;
    if (!id || image.dataset.id === id) return;
    image.dataset.id = id;
    // The tall picture is missing for some; YouTube then sends a tiny grey one
    image.onload = () => { if (image.naturalWidth <= 120 && image.src !== plain) image.src = plain; };
    image.onerror = () => { if (image.src !== plain) image.src = plain; };
    image.src = `https://i.ytimg.com/vi/${id}/oar2.jpg`;
  }
  const posters = () => { poster(before, ids[at - 1]); poster(cover, ids[at]); poster(after, ids[at + 1]); };

  async function describe() {
    const id = ids[at], missing = ids.slice(Math.max(0, at - 5), at + 25).filter((i) => !infos.has(i));
    const paint = () => {
      const info = infos.get(ids[at]);
      if (!info) return;
      $(".bar .info").replaceWith(info);
      const { channel } = info.dataset, link = $(".to-channel");
      if (channel) link.href = `/channel?${new URLSearchParams({ u: channel })}`; else link.removeAttribute("href");
      subscribe.hidden = !channel;
      subscribe.dataset.channel = channel;
      paintSubscribe(subscribe, subscribed.has(channel));
      document.title = $(".title", info).textContent;
    };
    paint();
    if (!missing.length || (infos.has(id) && infos.has(ids[at + 3] ?? id))) return;
    try {
      const box = document.createElement("template");
      box.innerHTML = await getText(`/cards?ids=${missing.join()}`);
      $$("a[data-id]", box.content).forEach((card) => infos.set(card.dataset.id, $(".info", card)));
      paint();
    } catch { /* the next swipe tries again */ }
  }

  // Autoplay can be refused: then show the play sign instead of waiting for ever
  const expectPlay = () => { clearTimeout(late); late = setTimeout(() => { if (!is("playing")) stage.classList.add("paused"); }, 4000); };
  const { command, load } = startPlayer({
    loops: true,
    onState(state) {
      if (state === 1) { clearTimeout(late); stage.classList.add("playing"); stage.classList.remove("paused", "manual"); }
      if (state === 2 && is("playing")) stage.classList.add("paused");
      if (state === 0) { command("seekTo", 0, true); command("playVideo"); }
    },
    onError(code, id) {
      toast("This Short can't play here.");
      reportProblem(id, code);
      setTimeout(() => { if (ids[at] === id) go(1); }, 1500);
    },
  });

  function slide(percent, speed) {
    track.style.transition = speed ? `transform ${speed}ms cubic-bezier(.2,.8,.3,1)` : "none";
    track.style.transform = percent ? `translateY(${percent}%)` : "";
  }

  function go(direction) {
    finish?.();
    if (!ids[at + direction]) { slide(0, 200); if (direction > 0) toast("That was the last Short."); return; }
    const speed = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 220;
    slide(-100 * direction, speed);
    const timer = setTimeout(() => finish?.(), speed);
    finish = () => {
      clearTimeout(timer);
      finish = null;
      at += direction;
      // The picture that slid in stays as the cover until its video plays
      if (direction > 0) [before, cover, after] = [cover, after, before];
      else [before, cover, after] = [after, before, cover];
      before.className = "before"; cover.className = "cover"; after.className = "after";
      stage.classList.remove("playing", "paused", "manual");
      slide(0, 0);
      posters();
      load(ids[at]);
      expectPlay();
      history.replaceState(null, "", `/watch/${ids[at]}`);
      like.dataset.for = ids[at];
      like.paint();
      describe();
    };
  }

  layer.onpointerdown = (e) => {
    if (!e.isPrimary) return;
    finish?.(); // a fast second swipe does not wait for the first
    layer.setPointerCapture(e.pointerId);
    drag = { y: e.clientY, last: e.clientY, time: e.timeStamp, speed: 0 };
    moved = false;
  };
  layer.onpointermove = (e) => {
    if (!drag || !e.isPrimary) return;
    const distance = e.clientY - drag.y, passed = e.timeStamp - drag.time;
    if (!moved && Math.abs(distance) < 8) return;
    moved = true;
    if (passed > 0) drag.speed = 0.6 * ((e.clientY - drag.last) / passed) + 0.4 * drag.speed;
    drag.last = e.clientY; drag.time = e.timeStamp;
    const loose = ids[at + (distance < 0 ? 1 : -1)] ? 1 : 0.25; // heavy at both ends
    track.style.transition = "none";
    track.style.transform = `translateY(${distance * loose}px)`;
  };
  layer.onpointerup = layer.onpointercancel = (e) => {
    if (!drag || !e.isPrimary) return;
    const distance = drag.last - drag.y, speed = e.timeStamp - drag.time < 80 ? drag.speed : 0;
    drag = null;
    if (!moved) return;
    const far = Math.abs(distance) > stage.clientHeight * 0.2, flick = Math.abs(speed) > 0.35 && speed * distance > 0;
    if (e.type === "pointerup" && (far || flick)) go(distance < 0 ? 1 : -1);
    else slide(0, 200);
  };
  layer.onclick = () => {
    if (moved) return;
    if (is("playing") && !is("paused")) return command("pauseVideo");
    stage.classList.remove("paused");
    command("playVideo");
    // Some browsers want the tap on YouTube's own button: uncover it
    if (!is("playing")) { clearTimeout(late); late = setTimeout(() => { if (!is("playing")) stage.classList.add("manual"); }, 2000); }
  };
  $(".steps .next").onclick = () => go(1);
  $(".steps .prev").onclick = () => go(-1);
  addEventListener("wheel", (e) => {
    if (Math.abs(e.deltaY) < 20 || Date.now() - wheelAt < 500) return; // one step for one turn of the wheel
    wheelAt = Date.now();
    go(Math.sign(e.deltaY));
  });
  addEventListener("keydown", (e) => {
    if (e.target.matches("input")) return;
    if (e.key === "ArrowDown") go(1);
    if (e.key === "ArrowUp") go(-1);
  });
  posters();
  describe();
  expectPlay();
}

if (navigator.userAgent.includes("MyVideosApp")) $(".app-settings")?.removeAttribute("hidden");
if ($("a.go")) location.replace($("a.go").href);
({ home: startHome, results: startHome, you: startYou, watching: startWatch, shorts: startShorts })[page]?.();
decorate();
