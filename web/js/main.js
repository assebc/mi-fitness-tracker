// Event wiring and first render. Loaded last.
document.querySelectorAll(".range button").forEach(b => b.addEventListener("click", () => {
  document.querySelectorAll(".range button").forEach(x => x.setAttribute("aria-pressed", x === b));
  DAYS = +b.dataset.days; render();
}));
addEventListener("hashchange", render);
if (!DATA) $("main").innerHTML = '<p class="empty">No data. Run refresh.py.</p>';
if (DATA) $("#gen").textContent = `Updated ${DATA.generated} · data from Mi Fitness`;
if (DATA && DATA.demo) $("#demo").hidden = false;
if (DATA) renderHeader();
document.addEventListener("keydown", e => {
  if (!$("#act-dialog").open) return;
  if (e.key === "ArrowRight") adPage(1); else if (e.key === "ArrowLeft") adPage(-1);
});
// clicking the dimmed backdrop (outside the panel and pager) closes the dialog
$("#act-dialog").addEventListener("click", e => { if (e.target === e.currentTarget) e.currentTarget.close(); });
let rt; addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(render, 150); });
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", render);
if (DATA) render();
