// MCTS Visualization Dashboard — vanilla JS + D3

(function () {
  "use strict";

  const API = "";
  let ws = null;
  let currentSnapshot = null;
  let metricsHistory = { collisions: [], entropy: [], times: [] };

  const WORKER_COLORS = [
    "#74c0fc", "#69db7c", "#ffd866", "#ff6b6b", "#da77f2",
    "#f783ac", "#63e6be", "#ffa94d",
  ];

  // -- D3 Tree Setup -------------------------------------------------------

  const treeSvg = d3.select("#tree-svg");
  const treeG = treeSvg.append("g");
  const zoom = d3.zoom()
    .scaleExtent([0.1, 5])
    .filter((event) => event.target.tagName !== "circle")
    .on("zoom", (e) => {
      treeG.attr("transform", e.transform);
    });
  treeSvg.call(zoom);

  const tooltip = document.getElementById("tooltip");

  function qColor(q) {
    // red (0) -> yellow (0.5) -> green (1)
    const r = q < 0.5 ? 255 : Math.round(255 * (1 - q) * 2);
    const g = q > 0.5 ? 255 : Math.round(255 * q * 2);
    return `rgb(${r},${g},80)`;
  }

  function renderTree(snap) {
    if (!snap || !snap.nodes || snap.nodes.length === 0) return;

    const nodeMap = {};
    snap.nodes.forEach((n) => (nodeMap[n.id] = n));

    // build hierarchy
    const root = nodeMap[snap.root_id];
    if (!root) return;

    function buildHierarchy(nodeData) {
      const kids = (nodeData.children || [])
        .map((cid) => nodeMap[cid])
        .filter(Boolean);
      return {
        data: nodeData,
        children: kids.length ? kids.map(buildHierarchy) : null,
      };
    }

    const hierarchy = d3.hierarchy(buildHierarchy(root), (d) => d.children);
    const container = document.getElementById("tree-container");
    const w = container.clientWidth;
    const h = container.clientHeight;

    treeSvg.attr("width", w).attr("height", h);

    const treeLayout = d3.tree().size([h - 40, w - 160]);
    treeLayout(hierarchy);

    // links
    const links = treeG
      .selectAll(".link")
      .data(hierarchy.links(), (d) => d.target.data.data.id);
    links
      .enter()
      .append("path")
      .attr("class", "link")
      .merge(links)
      .attr(
        "d",
        d3
          .linkHorizontal()
          .x((d) => d.y + 80)
          .y((d) => d.x + 20)
      );
    links.exit().remove();

    // nodes
    const nodes = treeG
      .selectAll(".node")
      .data(hierarchy.descendants(), (d) => d.data.data.id);
    const entered = nodes.enter().append("g").attr("class", "node");
    entered.append("circle");
    entered.append("text");
    entered.append("text").attr("class", "vl-badge");

    const merged = entered.merge(nodes);
    merged.attr(
      "transform",
      (d) => `translate(${d.y + 80},${d.x + 20})`
    );

    merged
      .select("circle")
      .attr("r", (d) => Math.max(5, Math.log(d.data.data.N + 1) * 4))
      .style("fill", (d) => qColor(Math.max(0, Math.min(1, d.data.data.Q))))
      .style("stroke", (d) =>
        d.data.data.locked_by ? "#ff6b6b" : "#69db7c"
      )
      .style("stroke-width", (d) =>
        Math.max(1, Math.min(4, d.data.data.ucb))
      )
      .on("mouseover", (event, d) => {
        const n = d.data.data;
        tooltip.style.display = "block";
        tooltip.innerHTML = `<strong>${n.id.slice(0, 8)}</strong><br>
          Op: ${n.operator}<br>
          N=${n.N} Q=${n.Q.toFixed(3)} W=${n.W.toFixed(3)}<br>
          VL=${n.VL} UCB=${n.ucb.toFixed(3)}<br>
          Locked: ${n.locked_by || "—"}`;
        tooltip.style.left = event.pageX + 12 + "px";
        tooltip.style.top = event.pageY - 10 + "px";
      })
      .on("mouseout", () => {
        tooltip.style.display = "none";
      })
      .on("click", (event, d) => {
        event.stopPropagation();
        showPromptPanel(d.data.data);
      });

    merged
      .select("text:not(.vl-badge)")
      .attr("dy", -10)
      .attr("text-anchor", "middle")
      .text((d) => {
        const n = d.data.data;
        return n.operator ? n.operator.slice(0, 8) : "";
      });

    merged
      .select(".vl-badge")
      .attr("dx", 10)
      .attr("dy", -6)
      .text((d) => (d.data.data.VL > 0 ? d.data.data.VL : ""));

    // worker path halos
    treeG.selectAll(".worker-halo").remove();
    if (snap.workers) {
      snap.workers.forEach((w, i) => {
        if (!w.current_path || w.current_path.length === 0) return;
        const color = WORKER_COLORS[i % WORKER_COLORS.length];
        w.current_path.forEach((nid) => {
          const nd = merged
            .filter((d) => d.data.data.id === nid)
            .node();
          if (nd) {
            const sel = d3.select(nd);
            sel
              .append("circle")
              .attr("class", "worker-halo")
              .attr("r", 14)
              .style("stroke", color);
          }
        });
      });
    }

    nodes.exit().remove();
  }

  // -- Worker Panel --------------------------------------------------------

  function renderWorkers(snap) {
    const tbody = document.getElementById("worker-tbody");
    if (!snap || !snap.workers) {
      tbody.innerHTML = '<tr><td colspan="4">No workers</td></tr>';
      return;
    }
    tbody.innerHTML = snap.workers
      .map(
        (w) => `<tr>
        <td>${w.worker_id}</td>
        <td><span class="state-badge state-${w.state}">${w.state}</span></td>
        <td>${w.locked_leaf ? w.locked_leaf.slice(0, 8) : "—"}</td>
        <td>${w.current_path ? w.current_path.length : 0}</td>
      </tr>`
      )
      .join("");
  }

  // -- Charts (simple canvas) ---------------------------------------------

  function drawLineChart(canvasId, data, color) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || data.length === 0) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.parentElement.clientWidth - 12;
    const h = canvas.parentElement.clientHeight - 28;
    canvas.width = w;
    canvas.height = h;

    ctx.clearRect(0, 0, w, h);
    const max = Math.max(...data, 0.001);
    const step = w / Math.max(data.length - 1, 1);

    ctx.beginPath();
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.5;
    data.forEach((v, i) => {
      const x = i * step;
      const y = h - (v / max) * (h - 4) - 2;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
  }

  function drawScatter(canvasId, nodes) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || !nodes) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.parentElement.clientWidth - 12;
    const h = canvas.parentElement.clientHeight - 28;
    canvas.width = w;
    canvas.height = h;
    ctx.clearRect(0, 0, w, h);

    const maxN = Math.max(...nodes.map((n) => n.N), 1);
    const maxQ = Math.max(...nodes.map((n) => Math.abs(n.Q)), 0.001);

    nodes.forEach((n) => {
      const x = (n.N / maxN) * (w - 10) + 5;
      const y = h - (n.Q / maxQ) * (h - 10) - 5;
      ctx.beginPath();
      ctx.arc(x, y, 3, 0, Math.PI * 2);
      ctx.fillStyle = qColor(Math.max(0, Math.min(1, n.Q)));
      ctx.fill();
    });
  }

  function drawStackedBar(canvasId, breakdown) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || !breakdown || breakdown.length === 0) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.parentElement.clientWidth - 12;
    const h = canvas.parentElement.clientHeight - 28;
    canvas.width = w;
    canvas.height = h;
    ctx.clearRect(0, 0, w, h);

    const barW = Math.max(8, w / breakdown.length - 4);
    const maxUCB = Math.max(...breakdown.map((b) => Math.abs(b.ucb_total)), 0.001);

    breakdown.forEach((b, i) => {
      const x = i * (barW + 4) + 2;
      const qH = (Math.abs(b.Q_eff) / maxUCB) * (h - 4);
      const eH = (b.exploration_term / maxUCB) * (h - 4);

      ctx.fillStyle = "#74c0fc";
      ctx.fillRect(x, h - qH - eH - 2, barW, qH);
      ctx.fillStyle = "#69db7c";
      ctx.fillRect(x, h - eH - 2, barW, eH);
    });
  }

  // -- Prompt Panel --------------------------------------------------------

  function showPromptPanel(nodeData) {
    const panel = document.getElementById("prompt-panel");
    const title = document.getElementById("prompt-panel-title");
    const body = document.getElementById("prompt-panel-body");
    title.textContent =
      nodeData.id.slice(0, 8) +
      " | N=" + nodeData.N +
      " Q=" + nodeData.Q.toFixed(3) +
      " | " + (nodeData.operator || "root");
    body.textContent = nodeData.prompt_text || "(no prompt text in snapshot)";
    panel.style.display = "flex";
  }

  // -- Data Fetching -------------------------------------------------------

  async function fetchSnapshot() {
    try {
      const res = await fetch(API + "/viz/snapshot");
      currentSnapshot = await res.json();
      updateUI(currentSnapshot);
    } catch (e) {
      console.warn("Snapshot fetch failed:", e);
    }
  }

  async function fetchMetrics() {
    try {
      const res = await fetch(API + "/viz/metrics?window=60");
      const m = await res.json();
      metricsHistory.collisions.push(m.collision_rate || 0);
      metricsHistory.entropy.push(m.spread_entropy || 0);
      if (metricsHistory.collisions.length > 120) {
        metricsHistory.collisions.shift();
        metricsHistory.entropy.shift();
      }
      drawLineChart("chart-collisions", metricsHistory.collisions, "#ff6b6b");
      drawLineChart("chart-entropy", metricsHistory.entropy, "#69db7c");

      if (m.ucb_breakdown) {
        drawStackedBar("chart-ucb-breakdown", m.ucb_breakdown);
      }
    } catch (e) {
      console.warn("Metrics fetch failed:", e);
    }
  }

  async function fetchUCBProbe(nodeId) {
    try {
      const res = await fetch(API + `/viz/node/${nodeId}/ucb_probe`);
      const data = await res.json();
      if (data.children) {
        tooltip.style.display = "block";
        tooltip.innerHTML =
          `<strong>UCB Probe: ${nodeId.slice(0, 8)}</strong><br>` +
          data.children
            .slice(0, 5)
            .map(
              (c) =>
                `${c.node_id.slice(0, 6)}: Q=${c.Q_eff.toFixed(3)} E=${c.exploration_term.toFixed(3)} VLP=${c.vl_penalty.toFixed(3)}`
            )
            .join("<br>");
      }
    } catch (e) {
      console.warn("UCB probe failed:", e);
    }
  }

  function updateUI(snap) {
    renderTree(snap);
    renderWorkers(snap);

    // scatter
    if (snap && snap.nodes) {
      drawScatter(
        "chart-reward-visits",
        snap.nodes.filter((n) => n.N > 0)
      );
    }

    // status bar
    document.getElementById("status-nodes").textContent =
      "Nodes: " + (snap ? snap.node_count : 0);
  }

  // -- WebSocket -----------------------------------------------------------

  function connectWS() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(`${proto}//${location.host}/viz/ws`);
    ws.onopen = () => {
      document.getElementById("status-ws").textContent = "WS: connected";
    };
    ws.onmessage = (evt) => {
      try {
        currentSnapshot = JSON.parse(evt.data);
        updateUI(currentSnapshot);
      } catch (e) {}
    };
    ws.onclose = () => {
      document.getElementById("status-ws").textContent = "WS: disconnected";
      setTimeout(connectWS, 3000);
    };
    ws.onerror = () => ws.close();
  }

  // -- Controls ------------------------------------------------------------

  function setupControls() {
    ["c", "vl_n", "vl_w"].forEach((key) => {
      const slider = document.getElementById("slider-" + key);
      const label = document.getElementById("val-" + key);
      slider.addEventListener("input", () => {
        label.textContent = slider.value;
      });
    });

    document.getElementById("btn-apply").addEventListener("click", async () => {
      const body = {
        c: parseFloat(document.getElementById("slider-c").value),
        vl_n: parseFloat(document.getElementById("slider-vl_n").value),
        vl_w: parseFloat(document.getElementById("slider-vl_w").value),
        source: "human",
      };
      try {
        const res = await fetch(API + "/viz/params", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        const data = await res.json();
        console.log("Params updated:", data);
      } catch (e) {
        console.warn("Param update failed:", e);
      }
    });

    document
      .getElementById("btn-agent")
      .addEventListener("click", async () => {
        const out = document.getElementById("agent-output");
        const btnAccept = document.getElementById("btn-accept");
        const btnOverride = document.getElementById("btn-override");
        out.textContent = "Asking tuning agent...";
        btnAccept.style.display = "none";
        btnOverride.style.display = "none";
        try {
          const res = await fetch(API + "/viz/agent/run", { method: "POST" });
          const data = await res.json();
          if (data.error) {
            out.textContent = "Error: " + data.error;
            return;
          }
          out.textContent =
            (data.diagnosis || "") +
            (data.reasoning ? "\n\n" + data.reasoning : "") +
            (data.recommendation && Object.keys(data.recommendation).length
              ? "\n\nRecommendation: " + JSON.stringify(data.recommendation)
              : "");
          if (data.recommendation && Object.keys(data.recommendation).length) {
            btnAccept.style.display = "inline-block";
            btnOverride.style.display = "inline-block";
          }
        } catch (e) {
          out.textContent = "Error: " + e.message;
        }
      });

    document.getElementById("btn-accept").addEventListener("click", async () => {
      const out = document.getElementById("agent-output");
      try {
        const res = await fetch(API + "/viz/agent/approve", { method: "POST" });
        const data = await res.json();
        out.textContent = data.error || "Applied: " + JSON.stringify(data);
      } catch (e) {
        out.textContent = "Error: " + e.message;
      }
      document.getElementById("btn-accept").style.display = "none";
      document.getElementById("btn-override").style.display = "none";
    });

    document.getElementById("btn-override").addEventListener("click", () => {
      fetch(API + "/viz/agent/reject", { method: "POST" });
      document.getElementById("btn-accept").style.display = "none";
      document.getElementById("btn-override").style.display = "none";
      document.getElementById("agent-output").textContent = "Recommendation rejected.";
    });

    // load current params
    fetch(API + "/viz/params")
      .then((r) => r.json())
      .then((p) => {
        if (p.c !== undefined) {
          document.getElementById("slider-c").value = p.c;
          document.getElementById("val-c").textContent = p.c;
          document.getElementById("slider-vl_n").value = p.vl_n;
          document.getElementById("val-vl_n").textContent = p.vl_n;
          document.getElementById("slider-vl_w").value = p.vl_w;
          document.getElementById("val-vl_w").textContent = p.vl_w;
        }
      })
      .catch(() => {});
  }

  // -- Init ----------------------------------------------------------------

  function init() {
    document.getElementById("prompt-close").addEventListener("click", () => {
      document.getElementById("prompt-panel").style.display = "none";
    });
    setupControls();
    fetchSnapshot();
    connectWS();
    setInterval(fetchMetrics, 3000);
    setInterval(() => {
      if (!ws || ws.readyState !== WebSocket.OPEN) fetchSnapshot();
    }, 5000);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
