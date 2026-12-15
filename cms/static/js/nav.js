// Loaded in <head>, before the first paint: the menu collapses before anything is drawn (no layout shift), and the
// toggle works through event delegation, so the menu is only collapsed when this script runs. Without JavaScript the
// menu stays fully visible.
document.documentElement.classList.add("js");

document.addEventListener("click", (e) => {
  const nav = document.getElementById("site-nav");
  const toggle = document.querySelector(".nav-toggle");
  if (!nav || !toggle) return;
  if (e.target.closest(".nav-toggle")) {
    const open = nav.classList.toggle("open");
    toggle.setAttribute("aria-expanded", String(open));
  } else if (e.target.closest("#site-nav a")) {
    nav.classList.remove("open");
    toggle.setAttribute("aria-expanded", "false");
  }
});
