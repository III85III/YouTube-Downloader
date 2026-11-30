(() => {
  const $ = (id) => document.getElementById(id);
  const app = $('app');
  const urlInput = $('url-input');
  const folderInput = $('folder-input');
  const fastToggle = $('fast-toggle');
  const downloadButton = $('download-button');
  const stopButton = $('stop-button');
  const formMessage = $('form-message');
  const previewCard = $('preview');
  const drawer = $('activity-drawer');
  const profileDialog = $('profile-dialog');
  const speedCanvas = $('speed-canvas');
  const illusionCanvas = $('illusion-canvas');
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

  let api = null;
  let previewTimer = null;
  let previewRevision = -1;
  let currentPhase = 'idle';
  let targetPercent = 0;
  let shownPercent = 0;
  let percentAnimating = false;
  let speedSamples = Array(42).fill(0);
  let lastSpeed = '';
  let pointer = { x: 0, y: 0 };
  let activityOpen = false;

  function selectedQuality() {
    return document.querySelector('input[name="quality"]:checked')?.value || '720p';
  }

  function splitUrls(value) {
    return value.trim().split(/[\s,]+/).map(item => item.trim()).filter(Boolean);
  }

  function youtubeUrl(value) {
    try {
      const url = new URL(value.trim());
      const host = url.hostname.toLowerCase();
      if (!['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be'].includes(host)) return false;
      if (!['http:', 'https:'].includes(url.protocol)) return false;
      if (host === 'youtu.be') return url.pathname.length > 1;
      if (url.pathname === '/watch') return Boolean(url.searchParams.get('v'));
      return url.pathname.startsWith('/live/') || url.pathname.startsWith('/shorts/') || url.pathname.startsWith('/embed/');
    } catch { return false; }
  }

  function showFormError(message) {
    formMessage.textContent = message || '';
    urlInput.setAttribute('aria-invalid', message ? 'true' : 'false');
  }

  function schedulePreview() {
    clearTimeout(previewTimer);
    showFormError('');
    if (!api) return;
    const urls = splitUrls(urlInput.value);
    if (!urls.length || !youtubeUrl(urls[0])) {
      api.clear_preview();
      return;
    }
    previewTimer = setTimeout(() => api.request_preview(urls[0], selectedQuality()), 550);
  }

  function renderPreview(preview) {
    if (!preview || preview.phase === 'hidden') {
      previewCard.hidden = true;
      app.classList.remove('has-preview');
      return;
    }
    previewCard.hidden = false;
    app.classList.add('has-preview');
    previewCard.classList.toggle('is-loading', preview.phase === 'loading');
    const image = $('preview-image');
    image.style.display = preview.thumbnail ? 'block' : 'none';
    $('thumb-fallback').style.display = preview.thumbnail ? 'none' : 'block';
    if (preview.thumbnail) image.src = preview.thumbnail;
    if (preview.phase === 'loading') {
      $('preview-title').textContent = 'Fetching video information…';
      $('preview-meta').textContent = 'This can take a few seconds for archived streams.';
      $('preview-kind').textContent = 'LINK';
      $('preview-state').textContent = 'FETCHING';
    } else if (preview.phase === 'ready') {
      $('preview-title').textContent = preview.title || 'Untitled video';
      $('preview-meta').textContent = [preview.channel, preview.duration, `${preview.size} at ${preview.quality}`].filter(Boolean).join('  ·  ');
      $('preview-kind').textContent = preview.kind || 'VIDEO';
      $('preview-state').textContent = 'READY';
    } else {
      $('preview-title').textContent = 'Preview unavailable';
      $('preview-meta').textContent = preview.message || 'You can still try to download this link.';
      $('preview-kind').textContent = 'LINK';
      $('preview-state').textContent = 'CHECK LINK';
    }
  }

  function speedMbps(text) {
    const match = text.match(/([\d.]+)\s*Mb\/s/);
    return match ? Number(match[1]) : 0;
  }

  function fitCanvas(canvas) {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.max(1, Math.round(rect.width * dpr));
    const height = Math.max(1, Math.round(rect.height * dpr));
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, w: rect.width, h: rect.height };
  }

  function drawSparkline() {
    const { ctx, w, h } = fitCanvas(speedCanvas);
    ctx.clearRect(0, 0, w, h);
    ctx.strokeStyle = '#33333d';
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(0, h - 5); ctx.lineTo(w, h - 5); ctx.stroke();
    const max = Math.max(2, ...speedSamples) * 1.18;
    const points = speedSamples.map((value, index) => [index * w / (speedSamples.length - 1), h - 5 - value / max * (h - 9)]);
    ctx.beginPath();
    points.forEach(([x, y], index) => index ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
    ctx.lineTo(w, h - 5); ctx.lineTo(0, h - 5); ctx.closePath();
    const fill = ctx.createLinearGradient(0, 0, 0, h);
    fill.addColorStop(0, '#e11d4855'); fill.addColorStop(1, '#e11d4800');
    ctx.fillStyle = fill; ctx.fill();
    ctx.beginPath();
    points.forEach(([x, y], index) => index ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
    ctx.strokeStyle = '#ef5576'; ctx.lineWidth = 1.8; ctx.lineJoin = 'round'; ctx.stroke();
  }

  function drawIllusion(time) {
    const { ctx, w, h } = fitCanvas(illusionCanvas);
    ctx.clearRect(0, 0, w, h);
    const active = ['connecting', 'info', 'downloading', 'merging'].includes(currentPhase);
    const t = reduceMotion.matches ? 0 : time * (active ? .00115 : .00046);
    const cx = w * .52 + pointer.x * 7;
    const cy = h * .48 + pointer.y * 4;
    const glow = ctx.createRadialGradient(cx, cy, 8, cx, cy, 85);
    glow.addColorStop(0, active ? '#e11d4830' : '#e11d481a');
    glow.addColorStop(1, '#e11d4800');
    ctx.fillStyle = glow; ctx.fillRect(0, 0, w, h);
    for (let ring = 0; ring < 6; ring++) {
      const radius = 13 + ring * 9.4;
      ctx.beginPath();
      for (let step = 0; step <= 140; step++) {
        const a = step / 140 * Math.PI * 2;
        const wave = Math.sin(a * 4 + t * (ring % 2 ? -1 : 1) + ring * .75) * (3.2 + ring * .24);
        const x = cx + Math.cos(a + t * .08) * (radius + wave) * 1.48;
        const y = cy + Math.sin(a) * (radius + wave) * .73;
        step ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
      }
      ctx.closePath();
      const alpha = .12 + ring * .075;
      ctx.strokeStyle = ring % 2 ? `rgba(242, 98, 132, ${alpha})` : `rgba(185, 95, 121, ${alpha})`;
      ctx.lineWidth = ring === 5 ? 1.4 : 1;
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.arc(cx, cy, 5.5, 0, Math.PI * 2);
    ctx.fillStyle = active ? '#f43f5e' : '#b75973';
    ctx.shadowBlur = active ? 16 : 7; ctx.shadowColor = '#f43f5e'; ctx.fill(); ctx.shadowBlur = 0;
    if (!reduceMotion.matches) requestAnimationFrame(drawIllusion);
  }

  function animatePercent() {
    if (Math.abs(targetPercent - shownPercent) > .03) {
      shownPercent += (targetPercent - shownPercent) * .16;
      requestAnimationFrame(animatePercent);
    } else { shownPercent = targetPercent; percentAnimating = false; }
    $('percentage').innerHTML = `${shownPercent.toFixed(shownPercent < 1 && shownPercent > 0 ? 1 : 0)}<span>%</span>`;
  }

  function applyState(state) {
    currentPhase = state.phase || 'idle';
    $('signal-value').textContent = currentPhase.toUpperCase();
    $('transfer-status').textContent = state.status || 'Ready for a link';
    $('transfer-error').textContent = state.error || '';
    $('received-value').textContent = state.received || '—';
    $('speed-value').textContent = state.speed || '—';
    $('eta-value').textContent = state.eta || '—';
    $('activity-line').textContent = state.activity || 'Activity log ready.';
    downloadButton.disabled = false;
    downloadButton.querySelector('span').textContent = state.running ? 'Add download' : 'Download';
    stopButton.disabled = !state.running;
    app.classList.toggle('is-running', Boolean(state.running));
    const telemetry = $('telemetry');
    telemetry.classList.toggle('is-active', Boolean(state.running));
    telemetry.classList.toggle('is-downloading', currentPhase === 'downloading');
    telemetry.classList.toggle('is-complete', currentPhase === 'complete');
    const percent = Math.max(0, Math.min(100, Number(state.percent) || 0));
    $('progress-fill').style.width = `${percent}%`;
    if (Math.abs(targetPercent - percent) > .01) {
      targetPercent = percent;
      if (reduceMotion.matches) { shownPercent = percent; $('percentage').innerHTML = `${percent.toFixed(0)}<span>%</span>`; }
      else if (!percentAnimating) { percentAnimating = true; requestAnimationFrame(animatePercent); }
    }
    if (state.speed !== lastSpeed) {
      lastSpeed = state.speed;
      speedSamples.push(speedMbps(state.speed || ''));
      speedSamples.shift();
      drawSparkline();
    }
  }

  async function refreshActivity() {
    if (!api || !activityOpen) return;
    const lines = await api.get_activity();
    $('activity-log').textContent = lines.length ? lines.join('\n') : 'No activity yet.';
    $('activity-log').scrollTop = $('activity-log').scrollHeight;
  }

  async function poll() {
    if (!api) return;
    try {
      const state = await api.get_state();
      applyState(state);
      if (state.preview_revision !== previewRevision) {
        previewRevision = state.preview_revision;
        renderPreview(await api.get_preview());
      }
      if (activityOpen) await refreshActivity();
    } catch (error) {
      $('activity-line').textContent = `Interface connection: ${error.message || error}`;
    }
    setTimeout(poll, 350);
  }

  async function init() {
    api = window.pywebview?.api;
    if (!api) return;
    const initial = await api.get_initial();
    $('profile-name').textContent = initial.profile;
    $('profile-name-input').value = initial.profile;
    if (initial.avatar) { $('profile-avatar').src = initial.avatar; $('profile-preview-avatar').src = initial.avatar; }
    folderInput.value = initial.folder;
    const choice = document.querySelector(`input[name="quality"][value="${initial.quality}"]`);
    if (choice) choice.checked = true;
    fastToggle.checked = initial.fast;
    $('engine-text').textContent = initial.engine_ready ? 'Engine Ready' : 'Engine unavailable';
    $('engine-pill').classList.toggle('is-error', !initial.engine_ready);
    applyState(initial.state);
    poll();
  }

  urlInput.addEventListener('input', schedulePreview);
  urlInput.addEventListener('paste', () => setTimeout(schedulePreview, 10));
  document.querySelectorAll('input[name="quality"]').forEach(input => input.addEventListener('change', () => {
    if (api) api.save_preferences(folderInput.value, selectedQuality(), fastToggle.checked);
    schedulePreview();
  }));
  folderInput.addEventListener('change', () => api?.save_preferences(folderInput.value, selectedQuality(), fastToggle.checked));
  fastToggle.addEventListener('change', () => api?.save_preferences(folderInput.value, selectedQuality(), fastToggle.checked));
  $('paste-button').addEventListener('click', async () => {
    if (!api) return;
    const text = await api.paste_clipboard();
    if (text) { urlInput.value = text; schedulePreview(); urlInput.focus(); }
    else showFormError('The clipboard does not contain a link.');
  });
  $('browse-button').addEventListener('click', async () => {
    if (!api) return;
    const chosen = await api.choose_folder(folderInput.value);
    if (chosen) { folderInput.value = chosen; api.save_preferences(chosen, selectedQuality(), fastToggle.checked); }
  });
  $('download-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (!api) return;
    const urls = splitUrls(urlInput.value);
    if (!urls.length || !urls.every(youtubeUrl)) { showFormError('Enter valid YouTube video or saved live URLs (one per line or space-separated).'); urlInput.focus(); return; }
    showFormError('');
    downloadButton.disabled = true;
    const result = await api.start_download(urls.join('\n'), folderInput.value, selectedQuality(), fastToggle.checked);
    if (!result.ok) { showFormError(result.error || 'Could not start download.'); downloadButton.disabled = false; }
    else { urlInput.value = ''; await api.clear_preview(); applyState(await api.get_state()); }
  });
  stopButton.addEventListener('click', async () => { if (api) { await api.cancel_download(); applyState(await api.get_state()); } });
  $('open-folder-button').addEventListener('click', async () => {
    if (!api) return;
    const result = await api.open_folder(folderInput.value);
    if (!result.ok) showFormError(result.error);
  });

  function setDrawer(open) {
    activityOpen = open;
    app.classList.toggle('drawer-open', open);
    drawer.setAttribute('aria-hidden', String(!open));
    $('activity-button').setAttribute('aria-expanded', String(open));
    if (open) refreshActivity();
  }
  $('activity-button').addEventListener('click', () => setDrawer(!activityOpen));
  $('close-activity').addEventListener('click', () => setDrawer(false));
  $('drawer-scrim').addEventListener('click', () => setDrawer(false));
  $('copy-activity').addEventListener('click', async () => {
    if (!api) return;
    const copied = await api.copy_activity();
    $('copy-activity').textContent = copied ? 'Copied' : 'Select and copy the text above';
    setTimeout(() => { $('copy-activity').textContent = 'Copy details'; }, 1700);
  });

  $('profile-button').addEventListener('click', () => profileDialog.showModal());
  $('close-profile').addEventListener('click', () => profileDialog.close());
  $('change-avatar').addEventListener('click', async () => {
    if (!api) return;
    const image = await api.choose_avatar();
    if (image) { $('profile-avatar').src = image; $('profile-preview-avatar').src = image; }
  });
  $('reset-avatar').addEventListener('click', async () => {
    if (!api) return;
    const image = await api.reset_avatar();
    if (image) { $('profile-avatar').src = image; $('profile-preview-avatar').src = image; }
  });
  $('profile-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (!api) return;
    const name = await api.save_profile($('profile-name-input').value);
    $('profile-name').textContent = name;
    profileDialog.close();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && activityOpen) setDrawer(false);
  });

  $('minimize-button').addEventListener('click', () => api?.minimize_window());
  $('maximize-button').addEventListener('click', () => api?.toggle_maximize());
  $('close-button').addEventListener('click', () => api?.close_window());

  document.querySelector('.hero').addEventListener('pointermove', event => {
    const rect = event.currentTarget.getBoundingClientRect();
    pointer = { x: (event.clientX - rect.left) / rect.width * 2 - 1, y: (event.clientY - rect.top) / rect.height * 2 - 1 };
  });
  document.querySelector('.hero').addEventListener('pointerleave', () => { pointer = { x: 0, y: 0 }; });
  window.addEventListener('resize', () => { drawSparkline(); if (reduceMotion.matches) drawIllusion(0); });
  drawSparkline();
  requestAnimationFrame(drawIllusion);
  window.addEventListener('pywebviewready', init);
  if (window.pywebview?.api) init();
})();
