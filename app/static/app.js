(function () {
  const clips = document.getElementById("clips");
  const payout = document.getElementById("payout");
  const costOut = document.getElementById("cost-out");
  const revOut = document.getElementById("rev-out");
  if (clips && payout) {
    const paint = () => {
      const perDay = Math.max(0, Number(clips.value) || 0);
      const each = Math.max(0, Number(payout.value) || 0);
      const cost = perDay * 30 * 1.2;
      costOut.textContent = Math.round(cost).toLocaleString("th-TH");
      revOut.textContent = Math.round(perDay * 30 * each).toLocaleString("th-TH");
    };
    clips.addEventListener("input", paint);
    payout.addEventListener("input", paint);
    paint();
  }

  const hook = document.getElementById("hook");
  const caption = document.getElementById("caption");
  if (hook && caption) hook.addEventListener("input", () => { caption.textContent = hook.value; });

  const step = document.getElementById("step");
  if (step && step.dataset.job && ["queued", "processing"].includes(step.dataset.status)) {
    const source = new EventSource("/api/jobs/" + step.dataset.job + "/events");
    source.onmessage = (event) => {
      const data = JSON.parse(event.data);
      step.textContent = (data.step || data.status) + " · " + data.progress + "%";
      const bar = document.getElementById("bar");
      if (bar) bar.style.width = data.progress + "%";
      if (data.status === "completed" || data.status === "failed") {
        source.close();
        window.location.reload();
      }
    };
  }

  const queue = document.getElementById("queue");
  if (queue && queue.dataset.live === "1") {
    window.setTimeout(() => window.location.reload(), 4000);
  }

  const chartNode = document.getElementById("chart-data");
  const canvas = document.getElementById("roi");
  if (chartNode && canvas && window.Chart) {
    const rows = JSON.parse(chartNode.textContent || "[]");
    const byDate = new Map();
    rows.forEach((row) => {
      const current = byDate.get(row.record_date) || { commission: 0, cost: 0 };
      current.commission += Number(row.commission_thb) || 0;
      current.cost += Number(row.api_cost_thb) || 0;
      byDate.set(row.record_date, current);
    });
    const labels = Array.from(byDate.keys());
    new Chart(canvas, {
      type: "line",
      data: {
        labels,
        datasets: [
          { label: "ค่าคอม (บาท)", data: labels.map((key) => byDate.get(key).commission), borderColor: "#248a3d", tension: 0.25 },
          { label: "ต้นทุน (บาท)", data: labels.map((key) => byDate.get(key).cost), borderColor: "#007aff", tension: 0.25 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom" } },
      },
    });
  }
})();
