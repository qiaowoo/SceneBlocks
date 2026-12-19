(() => {
  'use strict';
  const q = id => document.getElementById(id);
  const timers = new WeakMap();
  const interactive = 'button, summary, a[href], [role="button"]';

  // One short mechanical response per action. Never animate layout coordinates.
  function pulse(element, kind = 'click') {
    if (!element?.isConnected || element.hidden) return;
    const last = timers.get(element);
    if (last) clearTimeout(last);
    element.removeAttribute('data-studio-feedback');
    // Restart even on rapid repeated operations without stacking animations.
    void element.offsetWidth;
    element.dataset.studioFeedback = kind;
    timers.set(element, setTimeout(() => {
      element.removeAttribute('data-studio-feedback');
      timers.delete(element);
    }, 460));
  }

  // Application callbacks report actual outcomes; a capsule animation is not a success signal.
  window.StudioFeedback = Object.freeze({
    success: element => pulse(element, 'success'),
    error: element => pulse(element, 'error'),
    pending: element => pulse(element, 'pending'),
    capture() {
      pulse(q('stage'), 'success');
      pulse(q('strip')?.lastElementChild, 'success');
      if (q('capturePod')?.open) pulse(q('captureStatus'), 'success');
    }
  });

  document.addEventListener('click', event => {
    const target = event.target.closest?.(interactive);
    if (!target || target.matches(':disabled,[aria-disabled="true"]')) return;
    const tab = target.closest('#assetTabs');
    const tabIndex = tab ? Array.from(tab.children).indexOf(target) : -1;
    // Tab rendering replaces the clicked button. Resolve it after the handler.
    queueMicrotask(() => {
      const current = tabIndex >= 0 ? tab.children[tabIndex] : target;
      if (!current?.isConnected || current.matches(':disabled')) return;
      pulse(current, current.matches('.on,[aria-pressed="true"],[aria-selected="true"]') ? 'lock' : 'click');
    });
  }, true);

  // A drawer or modal should feel like a stationary compartment opening, not a moving viewport.
  const panels = [q('assetDrawer'), ...document.querySelectorAll('dialog')].filter(Boolean);
  const observer = new MutationObserver(records => {
    for (const {target} of records) {
      const visible = target.tagName === 'DIALOG' ? target.open : !target.hidden;
      if (visible) pulse(target, 'open');
      else if (target.id === 'assetDrawer') pulse(q('openAssets'), 'lock');
    }
  });
  panels.forEach(panel => observer.observe(panel, {attributes: true, attributeFilter: ['open','hidden']}));

  // Click/drag selection is redrawn by the SVG editor; highlight the fresh anchor only.
  const stage = q('stage');
  let drag = null;
  stage?.addEventListener('pointerdown', event => {
    const hit = event.target.closest?.('[data-object], [data-camera]');
    if (!hit) { drag = null; return; }
    drag = {x:event.clientX, y:event.clientY, id:hit.dataset.object, camera:hit.hasAttribute('data-camera')};
  }, true);
  stage?.addEventListener('lostpointercapture', () => {
    if (!drag) return;
    const {id, camera} = drag;
    drag = null;
    const hit = camera ? stage.querySelector('[data-camera]') : [...stage.querySelectorAll('[data-object]')].find(el => el.dataset.object === id);
    pulse(hit, 'lock');
  });
  stage?.addEventListener('pointercancel', () => { drag = null; });

  // The toy widgets already have their own movement and sound. Don't replay their loader or launch as success.
  window.addEventListener('capsule-event', event => {
    if (event.detail?.event === 'complete') return;
    const component = event.target;
    if (component instanceof Element) pulse(component, 'lock');
  });
})();
