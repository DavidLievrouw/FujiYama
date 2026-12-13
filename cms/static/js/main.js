const toggle = document.querySelector(".nav-toggle");
const nav = document.getElementById("site-nav");

// The menu is fully visible without JavaScript; it is only collapsed once the toggle works.
if (toggle && nav) {
  toggle.addEventListener("click", () => {
    const open = nav.classList.toggle("open");
    toggle.setAttribute("aria-expanded", String(open));
  });

  nav.addEventListener("click", (e) => {
    if (e.target.closest("a")) {
      nav.classList.remove("open");
      toggle.setAttribute("aria-expanded", "false");
    }
  });

  document.documentElement.classList.add("js");
}

// Tooltips: Escape closes the open one (WCAG 1.4.13); it reopens on the next hover or focus.
const tips = document.querySelectorAll(".tip");
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  for (const tip of tips) {
    if (tip.matches(":hover, :focus-within")) tip.classList.add("is-dismissed");
  }
});
for (const tip of tips) {
  for (const ev of ["mouseleave", "blur"]) {
    tip.addEventListener(ev, () => tip.classList.remove("is-dismissed"));
  }
}
