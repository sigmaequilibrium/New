// Point at a chart, drag over it or use the arrow keys: a line marks the spot and the values appear below.
const readouts = JSON.parse(document.getElementById("readouts").textContent);
for (const [name, rows] of Object.entries(readouts)) {
  const figure = document.querySelector(`figure[data-chart="${name}"]`);
  const charts = [...figure.querySelectorAll("svg[data-track]")];
  const text = document.createElement("p");
  text.className = "readout";
  text.setAttribute("aria-live", "polite");
  text.textContent = "Touch or point at the chart to read the values. The arrow keys work, too.";
  figure.querySelector("figcaption").after(text);
  figure.dataset.live = "";
  figure.tabIndex = 0;
  let row = -1;

  const show = (next) => {
    row = Math.max(0, Math.min(rows.length - 1, next));
    text.textContent = rows[row];
    for (const chart of charts) {
      const [from, to, top, bottom] = chart.dataset.track.split(" ").map(Number);
      const x = from + ((to - from) * row) / (rows.length - 1);
      let needle = chart.querySelector(".needle");
      if (!needle) {
        needle = document.createElementNS("http://www.w3.org/2000/svg", "line");
        needle.setAttribute("class", "needle");
        needle.setAttribute("y1", top);
        needle.setAttribute("y2", bottom);
        chart.append(needle);
      }
      needle.setAttribute("x1", x);
      needle.setAttribute("x2", x);
    }
  };

  for (const chart of charts) {
    const follow = (event) => {
      const [from, to] = chart.dataset.track.split(" ").map(Number);
      const area = chart.getBoundingClientRect();
      const x = ((event.clientX - area.left) / area.width) * chart.viewBox.baseVal.width;
      show(Math.round(((x - from) / (to - from)) * (rows.length - 1)));
    };
    chart.addEventListener("pointermove", follow);
    chart.addEventListener("pointerdown", follow);
  }
  figure.addEventListener("keydown", (event) => {
    const steps = { ArrowLeft: -1, ArrowRight: 1, PageDown: -10, PageUp: 10, Home: -rows.length, End: rows.length };
    if (event.target === figure && event.key in steps) {
      event.preventDefault();
      show(row + steps[event.key]);
    }
  });
}
