"use strict";
document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (e) => { if (!confirm(form.dataset.confirm)) e.preventDefault(); });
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
    const fresh = known && requests.some((id) => !known.includes(id));
    known = requests;
    const writing = [...document.querySelectorAll("input:not([type=hidden]), textarea")].some((box) => box.value !== box.defaultValue);
    if (fresh && location.pathname === "/parent" && !writing) location.replace("/parent");
  } catch { /* signed out or offline */ }
}
if (document.querySelector(".tabs")) { pulse(); setInterval(pulse, 15000); document.addEventListener("visibilitychange", pulse); }
const all = document.querySelector(".all");
if (all) all.onchange = () => document.querySelectorAll('[name="id"]').forEach((box) => { box.checked = all.checked; });
