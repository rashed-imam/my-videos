"use strict";
document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (e) => { if (!confirm(form.dataset.confirm)) e.preventDefault(); });
});
document.querySelectorAll("button[data-confirm]").forEach((button) => {
  button.onclick = (e) => { if (!confirm(button.dataset.confirm)) e.preventDefault(); };
});
// Channels: what is ticked can be moved or removed together
const chosen = document.querySelector("#chosen");
if (chosen) {
  const boxes = [...document.querySelectorAll("[form=chosen]")];
  const count = () => {
    const on = boxes.filter((box) => box.checked).length;
    chosen.hidden = !on;
    chosen.querySelector(".count").textContent = `${on} selected`;
  };
  boxes.forEach((box) => { box.onchange = count; });
  count(); // the browser may have kept ticks from before
  const filter = document.querySelector(".filter");
  if (filter) filter.oninput = () => {
    const words = filter.value.toLowerCase().split(/\s+/);
    document.querySelectorAll("li[data-name]").forEach((row) => { row.hidden = !words.every((w) => row.dataset.name.includes(w)); });
    document.querySelectorAll("section").forEach((part) => { part.hidden = !part.querySelector("li:not([hidden])"); });
  };
}
// A new channel shows its name and videos once it was read, unless the parent is busy here
if (document.querySelector(".reading")) setInterval(() => {
  const busy = document.hidden || document.querySelector("details[open], [form=chosen]:checked") || document.activeElement.matches("input, select, textarea");
  if (!busy) location.replace("/parent/channels");
}, 8000);
document.querySelectorAll(".parent form").forEach((form) => {
  if (form.querySelector("[name=find]")) form.addEventListener("submit", () => { form.querySelector("button").textContent = "Searching..."; });
});
// A recording for a reminder is sent as soon as it is chosen
document.querySelectorAll("input[data-for]").forEach((input) => {
  input.onchange = async () => {
    const file = input.files[0], label = input.closest("label");
    if (!file) return;
    label.firstChild.textContent = "Sending...";
    try {
      const reply = await fetch(`/parent/clip?for=${input.dataset.for}`, { method: "POST", body: file, headers: { "Content-Type": file.type } });
      if (!reply.ok) throw new Error(await reply.text());
      location.replace("/parent/time?done=Recording+saved.");
    } catch (e) { label.firstChild.textContent = e.message.length < 80 ? `${e.message} Try again` : "Could not send it. Try again"; input.value = ""; }
  };
});
// A list is only read into the box, so the parent sees it before adding it
const list = document.querySelector(".list-file");
if (list) list.onchange = async () => {
  const file = list.files[0], label = list.closest("label"), box = document.querySelector("[name=links]");
  if (!file) return;
  if (file.size > 100000) { label.firstChild.textContent = "That file is too large (100 KB at most). Choose another"; list.value = ""; return; }
  box.value = (await file.text()).replace(/^\uFEFF/, "");
  box.rows = 10;
  label.firstChild.textContent = `${file.name} is in the box above. Look through it, then press Add`;
};
document.querySelectorAll(".idea").forEach((idea) => {
  idea.onclick = () => { const form = idea.closest("form"); form.task.value = idea.textContent; form.minutes.value = idea.dataset.minutes; };
});
const suggest = document.querySelector(".suggest");
if (suggest) suggest.onclick = () => {
  const box = document.querySelector(".words"), lines = (text) => text.split("\n").map((w) => w.trim()).filter(Boolean);
  box.value = [...new Set([...lines(box.value), ...lines(box.dataset.suggested)])].join("\n");
};
// A child's new request shows up by itself, but never while the parent is writing
let known = null;
async function pulse() {
  if (document.hidden) return;
  try {
    const { requests } = await (await fetch("/parent/pulse")).json();
    document.title = requests.length ? `(${requests.length}) Parent page` : "Parent page";
    document.querySelector(".tabs a").dataset.waiting = requests.length || "";
    const fresh = known && requests.some((id) => !known.includes(id));
    known = requests;
    const writing = [...document.querySelectorAll("input:not([type=hidden]), textarea")].some((box) => box.value !== box.defaultValue);
    if (fresh && location.pathname === "/parent" && !writing) location.replace("/parent");
  } catch { /* signed out or offline */ }
}
if (document.querySelector(".tabs")) { pulse(); setInterval(pulse, 15000); document.addEventListener("visibilitychange", pulse); }
const all = document.querySelector(".all");
if (all) all.onchange = () => document.querySelectorAll('[name="id"]').forEach((box) => { box.checked = all.checked; });
