// Shared navigation component
function renderNav(activePage) {
  const pages = [
    { href: 'index.html', label: 'Overview' },
    { href: 'orchestrator-engine.html', label: 'Orchestrator Engine' },
    { href: 'skill-contracts.html', label: 'Skill Contracts' },
    { href: 'evaluator-pipeline.html', label: 'Evaluator Pipeline' },
    { href: 'knowledge-system.html', label: 'Knowledge System' },
  ];
  const nav = document.createElement('nav');
  nav.className = 'topnav';
  nav.innerHTML = '<span class="logo">ClawHarness v2</span>' +
    pages.map(p =>
      `<a href="${p.href}" class="${p.href === activePage ? 'active' : ''}">${p.label}</a>`
    ).join('');
  document.body.insertBefore(nav, document.body.firstChild);
}

// Canvas drawing helpers
const C = {
  colors: {
    bg: '#161b22', text: '#e6edf3', muted: '#8b949e',
    red: '#f85149', orange: '#d29922', green: '#3fb950',
    blue: '#58a6ff', purple: '#bc8cff', cyan: '#39d2c0',
  },
  clear(ctx, w, h) { ctx.fillStyle = this.colors.bg; ctx.fillRect(0, 0, w, h); },
  box(ctx, x, y, w, h, color, label, lines) {
    ctx.fillStyle = color + '18';
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.beginPath(); ctx.roundRect(x - w/2, y - h/2, w, h, 8); ctx.fill(); ctx.stroke();
    ctx.fillStyle = color;
    ctx.font = 'bold 12px -apple-system, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(label, x, y - h/2 + 18);
    if (lines) {
      ctx.font = '10px -apple-system, sans-serif';
      ctx.fillStyle = this.colors.muted;
      lines.forEach((l, i) => ctx.fillText(l, x, y - h/2 + 34 + i * 13));
    }
  },
  arrow(ctx, x1, y1, x2, y2, color, dashed) {
    ctx.strokeStyle = color || this.colors.muted;
    ctx.lineWidth = 1.5;
    ctx.setLineDash(dashed ? [4,4] : []);
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
    ctx.setLineDash([]);
    const angle = Math.atan2(y2 - y1, x2 - x1);
    ctx.fillStyle = color || this.colors.muted;
    ctx.beginPath();
    ctx.moveTo(x2, y2);
    ctx.lineTo(x2 - 8 * Math.cos(angle - 0.35), y2 - 8 * Math.sin(angle - 0.35));
    ctx.lineTo(x2 - 8 * Math.cos(angle + 0.35), y2 - 8 * Math.sin(angle + 0.35));
    ctx.closePath(); ctx.fill();
  },
  label(ctx, x, y, text, color, size) {
    ctx.fillStyle = color || this.colors.muted;
    ctx.font = (size || '11px') + ' -apple-system, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(text, x, y);
  },
  title(ctx, x, y, text) {
    ctx.fillStyle = this.colors.text;
    ctx.font = 'bold 14px -apple-system, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(text, x, y);
  }
};

// Feedback prompt generator (shared across pages with review rows)
function generateFeedback() {
  const rows = document.querySelectorAll('.review-row');
  if (!rows.length) return;
  const approved = [], rejected = [], comments = [];
  rows.forEach(row => {
    const cb = row.querySelector('input[type="checkbox"]');
    const id = cb.dataset.id;
    const title = row.querySelector('.title').textContent;
    const comment = row.querySelector('.review-comment') ? row.querySelector('.review-comment').value.trim() : '';
    if (cb.checked) approved.push('- [x] ' + id + ': ' + title);
    else rejected.push('- [ ] ' + id + ': ' + title);
    if (comment) comments.push('- ' + id + ': ' + comment);
  });
  let prompt = '## ClawHarness v2 Design Review Feedback\n\n';
  prompt += '### Approved\n' + (approved.length ? approved.join('\n') : '(none)') + '\n\n';
  prompt += '### Needs Discussion\n' + (rejected.length ? rejected.join('\n') : '(none)') + '\n\n';
  if (comments.length) prompt += '### Comments\n' + comments.join('\n') + '\n\n';
  prompt += '### Instruction\nImplement approved items. Update docs/known-issues.md after each change.';
  const out = document.getElementById('feedbackOutput');
  document.getElementById('feedbackText').textContent = prompt;
  out.style.display = 'block';
  out.scrollIntoView({ behavior: 'smooth' });
}

function copyFeedback() {
  const text = document.getElementById('feedbackText').textContent;
  navigator.clipboard.writeText(text).then(() => {
    event.target.textContent = 'Copied!';
    setTimeout(() => event.target.textContent = 'Copy to Clipboard', 2000);
  });
}
