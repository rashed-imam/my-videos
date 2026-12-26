"use strict";
// What moves while something loads, on the children's pages and the parent page.
document.documentElement.classList.add("js");

// Pictures shimmer until they are there, then fade in
const arrived = (image) => image.closest(".pic")?.classList.add("ok");
["load", "error"].forEach((name) => document.addEventListener(name, (e) => { if (e.target.matches?.(".thumb")) arrived(e.target); }, true));
document.querySelectorAll(".thumb").forEach((image) => { if (image.complete && image.currentSrc) arrived(image); });

// Grey shapes of what is on its way
const bones = (count) => '<div class="bone" aria-hidden="true"><div class="pic"></div><div class="info"><span class="avatar"></span><div><p></p><p></p></div></div></div>'.repeat(count);
const bars = (count) => '<div class="bone row" aria-hidden="true"><span class="avatar"></span><div><p></p><p></p></div></div>'.repeat(count);
const SHAPES = {
  "/": () => `<div class="grid">${bones(6)}</div>`,
  "/you": () => `<div class="shelf">${bones(4)}</div><div class="shelf">${bones(4)}</div>`,
  "/tasks": () => `<div class="task-page"><div class="bone"><div class="pic top"></div></div>${bars(5)}</div>`,
};

// A tab lights up at once; if its page takes a moment, its shapes stand in for it
document.addEventListener("click", (e) => {
  const tab = e.target.closest?.("nav a, .tabs a, a.logo"), main = document.querySelector("main");
  if (!tab || !main || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey) return;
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
  document.querySelectorAll(".loading-line, .stand-in").forEach((part) => part.remove());
  document.querySelector("main")?.classList.remove("leaving");
  document.querySelectorAll("nav a, .tabs a").forEach((tab) => {
    if (new URL(tab.href).pathname === location.pathname) tab.setAttribute("aria-current", "page"); else tab.removeAttribute("aria-current");
  });
});
