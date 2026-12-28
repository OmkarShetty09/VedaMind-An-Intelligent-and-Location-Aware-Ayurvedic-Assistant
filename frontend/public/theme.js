// Runs before the page is drawn, so a dark theme does not flash white. A file, because the
// site's Content-Security-Policy allows no inline scripts.
if (localStorage.getItem("vedamind_theme") === "dark") {
  document.documentElement.classList.add("dark");
}
