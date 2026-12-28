"use strict";
// What moves while something loads, on the children's pages and the parent page.
document.documentElement.classList.add("js");

// Pictures shimmer until they are there, then fade in
const near = new IntersectionObserver((seen) => seen.forEach((e) => e.target.classList.toggle("near", e.isIntersecting)));
const arrived = (image) => { const box = image.closest(".pic"); if (box) { box.classList.add("ok"); near.unobserve(box); } };
// Only those on screen move: dozens of moving ones further down would make scrolling jerky
const shimmer = () => document.querySelectorAll("a .pic:not(.ok)").forEach((box) => near.observe(box));
["load", "error"].forEach((name) => document.addEventListener(name, (e) => { if (e.target.matches?.(".thumb")) arrived(e.target); }, true));
document.querySelectorAll(".thumb").forEach((image) => { if (image.complete && image.currentSrc) arrived(image); });

shimmer();

// A video's picture grows into the player, and shrinks back into its place. Browsers without page transitions just skip this
const plain = (e) => !(e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey);
const pair = (box) => {
  document.querySelectorAll(".morph").forEach((other) => other.classList.remove("morph"));
  box?.classList.add("morph");
};
document.addEventListener("click", (e) => {
  const box = e.target.closest?.("a[data-id]")?.querySelector(".pic");
  if (!box || !plain(e)) return;
  pair(box);
  document.body.classList.add("handing-over"); // on a video's page the picture takes the part of the player
});
addEventListener("pagehide", () => { try { sessionStorage.setItem("from", location.pathname.split("/watch/")[1] || ""); } catch { /* storage is off */ } });
// Resolves when the page has stopped moving: heavy work waits for that
const settled = new Promise((resolve) => {
  if (!("onpagereveal" in window)) return resolve();
  addEventListener("pagereveal", (e) => {
    if (!e.viewTransition) return resolve();
    let from = "";
    try { from = sessionStorage.getItem("from"); } catch { /* storage is off */ }
    if (from && !document.querySelector("iframe")) {
      pair([...document.querySelectorAll(`a[data-id="${CSS.escape(from)}"] .pic`)].find((box) => {
        const { top, bottom, left, right } = box.getBoundingClientRect();
        return bottom > 60 && top < innerHeight - 60 && right > 0 && left < innerWidth;
      }));
    }
    e.viewTransition.finished.finally(() => { pair(null); resolve(); });
  });
  setTimeout(resolve, 900);
});

// Grey shapes of what is on its way
const bones = (count) => '<div class="bone" aria-hidden="true"><div class="pic"></div><div class="info"><span class="avatar"></span><div><p></p><p></p></div></div></div>'.repeat(count);
const bars = (count) => '<div class="bone row" aria-hidden="true"><span class="avatar"></span><div><p></p><p></p></div></div>'.repeat(count);
const SHAPES = {
  "/": () => `<div class="grid">${bones(6)}</div>`,
  "/subscriptions": () => `<div class="grid">${bones(6)}</div>`,
  "/you": () => `<div class="shelf">${bones(4)}</div><div class="shelf">${bones(4)}</div>`,
  "/tasks": () => `<div class="task-page"><div class="bone"><div class="pic top"></div></div>${bars(5)}</div>`,
  "/parent": () => `<div class="tiles">${'<div class="bone"><div class="pic tile"></div></div>'.repeat(4)}</div>${bars(5)}`,
};

// A tab lights up at once; if its page takes a moment, its shapes stand in for it
document.addEventListener("click", (e) => {
  const tab = e.target.closest?.("nav a, .tabs a, a.logo"), main = document.querySelector("main");
  if (!tab || !main || !plain(e)) return;
  const { pathname } = new URL(tab.href);
  const lit = tab.matches(".logo") ? document.querySelector('nav a[href="/"]') : tab;
  document.querySelectorAll("nav a, .tabs a").forEach((other) => other.removeAttribute("aria-current"));
  lit?.setAttribute("aria-current", "page");
  setTimeout(() => {
    if (main.querySelector(".stand-in")) return;
    const shape = pathname.startsWith("/watch/") || pathname === "/shorts" ? '<div class="bone"><div class="pic tall"></div></div>' : (SHAPES[pathname] || (() => bars(7)))();
    main.classList.add("leaving");
    main.insertAdjacentHTML("beforeend", `<div class="stand-in" role="status" aria-label="Loading">${shape}</div>`);
    scrollTo(0, 0);
  }, 120);
});

// A red line runs along the top while the next page loads, as on YouTube
addEventListener("beforeunload", () => {
  const line = Object.assign(document.createElement("div"), { className: "loading-line" });
  document.body.append(line);
  setTimeout(() => line.remove(), 15000); // it was a download, or the connection is gone
});
// Back again with the browser's button: the page is shown as it was left
addEventListener("pageshow", (e) => {
  if (!e.persisted) return;
  if (document.querySelector("iframe")) return location.reload(); // its player and notes are from before
  document.body.classList.remove("handing-over");
  document.querySelectorAll(".loading-line, .stand-in").forEach((part) => part.remove());
  document.querySelector("main")?.classList.remove("leaving");
  document.querySelectorAll("nav a, .tabs a").forEach((tab) => {
    if (new URL(tab.href).pathname === location.pathname) tab.setAttribute("aria-current", "page"); else tab.removeAttribute("aria-current");
  });
});
