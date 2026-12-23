(() => {
  const $ = (id) => document.getElementById(id);
  const chat = $("chat");
  const stateLine = $("state-line");
  const core = $("core");
  const wave = $("wave");
  const waveBars = Array.from(wave.children);
  const citations = $("citations");
  const approvalSlot = $("approval-slot");
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

  let ws;
  let turns = 0;
  let speaking = false;
  let waveTimer = null;

  function now() {
    return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  function addBubble(text, who) {
    const el = document.createElement("div");
    el.className = `bubble ${who}`;
    el.textContent = text;
    const t = document.createElement("span");
    t.className = "time";
    t.textContent = now();
    el.appendChild(t);
    chat.appendChild(el);
    chat.scrollTop = chat.scrollHeight;
  }

  function setState(label, state) {
    stateLine.textContent = label;
    core.dataset.state = state || "idle";
    if (state && state !== "idle") startWave();
    else stopWave();
  }

  function startWave() {
    if (reduceMotion || waveTimer) return;
    const tick = () => {
      for (const bar of waveBars) {
        bar.style.height = (6 + Math.random() * 36).toFixed(0) + "px";
      }
      waveTimer = setTimeout(() => requestAnimationFrame(tick), 110);
    };
    tick();
  }

  function stopWave() {
    if (waveTimer) {
      clearTimeout(waveTimer);
      waveTimer = null;
    }
    for (const bar of waveBars) bar.style.height = "6px";
  }

  function showCitations(text) {
    // Capture "name.ext" file names (comma-separated), keeping the extension and
    // stopping before any trailing outcome text like " Done. The reminder…".
    const match = text.match(
      /Source:\s*([\w \-]+\.\w+(?:\s*,\s*[\w \-]+\.\w+)*)/i,
    );
    citations.innerHTML = "";
    if (!match) {
      citations.innerHTML = '<span class="muted">None yet</span>';
      return;
    }
    match[1].split(",").forEach((name) => {
      const chip = document.createElement("span");
      chip.className = "cite";
      chip.textContent = name.trim();
      citations.appendChild(chip);
    });
  }

  function speak(text) {
    if (!("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text.replace(/_/g, " "));
    speaking = true;
    setState("Speaking", "speaking");
    u.onend = () => { speaking = false; setState("Ready", "idle"); };
    window.speechSynthesis.speak(u);
  }

  function renderApproval(ev) {
    approvalSlot.innerHTML = "";
    const card = document.createElement("div");
    card.className = "approval";
    const rows = Object.entries(ev.details)
      .map(([k, v]) => `<tr><td class="k">${k}</td><td>${escapeHtml(v)}</td></tr>`)
      .join("");
    card.innerHTML = `
      <div class="approval-head">⚠ Approval required — ${escapeHtml(ev.label)}</div>
      <table>${rows}</table>
      <div class="approval-actions">
        <button class="btn-approve" type="button">Approve &amp; save</button>
        <button class="btn-decline" type="button">Decline</button>
      </div>
      <div class="approval-note">Explicit confirmation is required before anything is saved.</div>`;
    card.querySelector(".btn-approve").onclick = () => answer(true, card);
    card.querySelector(".btn-decline").onclick = () => answer(false, card);
    approvalSlot.appendChild(card);
  }

  function answer(approved, card) {
    send({ type: "approval", approved });
    card.remove();
  }

  function escapeHtml(s) {
    const d = document.createElement("div");
    d.textContent = String(s);
    return d.innerHTML;
  }

  function send(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(obj));
  }

  function handle(ev) {
    switch (ev.type) {
      case "ready":
        $("provider-badge").textContent = `Provider: ${ev.provider} / ${ev.model}`;
        $("stat-provider").textContent = ev.provider;
        $("online-badge").classList.add("online");
        $("online-badge").innerHTML = '<span class="dot"></span>online';
        setState("Ready", "idle");
        break;
      case "status":
        setState(ev.message, /thinking/i.test(ev.message) ? "thinking" : "idle");
        break;
      case "approval":
        renderApproval(ev);
        break;
      case "reply":
        addBubble(ev.text, "jarvis");
        showCitations(ev.text);
        turns += 1;
        $("stat-memory").textContent = `${turns} turns`;
        speak(ev.text);
        break;
      case "tool_failed":
        addBubble(`${ev.label} failed: ${ev.message}`, "error");
        break;
      case "ai_failed":
        addBubble(`AI error: ${ev.message}`, "error");
        break;
      case "fatal":
        addBubble(`Jarvis can't start: ${ev.message}`, "error");
        break;
      case "done":
        if (!speaking) setState("Ready", "idle");
        break;
    }
  }

  function connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws`);
    ws.onmessage = (m) => handle(JSON.parse(m.data));
    ws.onclose = () => {
      $("online-badge").classList.remove("online");
      $("online-badge").innerHTML = '<span class="dot"></span>offline';
      setState("Disconnected", "idle");
      setTimeout(connect, 2000);
    };
  }

  function submitText(text) {
    text = text.trim();
    if (!text) return;
    addBubble(text, "user");
    send({ type: "user", text });
  }

  $("composer").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = $("text-input");
    submitText(input.value);
    input.value = "";
  });

  $("interrupt").addEventListener("click", () => {
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    speaking = false;
    setState("Ready", "idle");
  });

  setupMic();
  connect();

  function setupMic() {
    const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const ptt = $("ptt");
    const micBadge = $("mic-badge");
    if (!Rec) {
      ptt.disabled = true;
      ptt.title = "Voice input needs Chrome or Edge";
      return;
    }
    const rec = new Rec();
    rec.lang = "en-US";
    rec.interimResults = false;
    let listening = false;

    rec.onresult = (e) => {
      const text = e.results[0][0].transcript;
      $("text-input").value = text;
      submitText(text);
      $("text-input").value = "";
    };
    rec.onend = () => {
      listening = false;
      ptt.classList.remove("listening");
      micBadge.textContent = "mic idle";
      micBadge.classList.remove("mic-active");
      if (!speaking) setState("Ready", "idle");
    };

    ptt.addEventListener("click", () => {
      if (listening) { rec.stop(); return; }
      try {
        rec.start();
        listening = true;
        ptt.classList.add("listening");
        micBadge.textContent = "mic active";
        micBadge.classList.add("mic-active");
        setState("Listening", "listening");
      } catch (_) { /* already started */ }
    });
  }
})();
