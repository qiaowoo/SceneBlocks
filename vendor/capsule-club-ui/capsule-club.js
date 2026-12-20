/**
 * Capsule Club UI — Zero-Build Web Components (Custom Elements)
 * MIT License · https://github.com/finktheartist/capsule-club-ui
 *
 * Registers 6 drop-in 3D cel-shaded gacha UI Custom Elements:
 *   <capsule-star-pull>  — emits 'pull'     · .pull(stars = 5)
 *   <capsule-toggle>     — emits 'change'   · .toggle()
 *   <capsule-dropzone>   — emits 'drop'     · .reset()
 *   <capsule-claw>       — emits 'select'   · .shuffle()
 *   <capsule-loader>     — emits 'complete' · .reload()
 *   <capsule-plunger>    — emits 'launch'   · .launch(power = 0.95)
 *
 * Every component also bubbles a unified 'capsule-event' CustomEvent
 * with detail: { component, event, ...payload }.
 */

let defaultBaseUrl = new URL('.', import.meta.url).href;

/** Override the base URL used to resolve ./components/<slug>/index.html */
export function setCapsuleBaseUrl(url) {
  defaultBaseUrl = new URL(url, document.baseURI).href;
  if (!defaultBaseUrl.endsWith('/')) defaultBaseUrl += '/';
}

export const CAPSULE_COMPONENTS = Object.freeze({
  'capsule-star-pull': { slug: 'star-pull', title: 'Star Pull · Rating Gacha',     defaultHeight: '540px', event: 'pull' },
  'capsule-toggle':    { slug: 'toggle',    title: 'Capsule Toggle · Switch',      defaultHeight: '500px', event: 'change' },
  'capsule-dropzone':  { slug: 'dropzone',  title: 'Capsule Dropzone · Uploader',  defaultHeight: '540px', event: 'drop' },
  'capsule-claw':      { slug: 'claw',      title: 'Claw Select · Picker',         defaultHeight: '540px', event: 'select' },
  'capsule-loader':    { slug: 'loader',    title: 'Rail Loader · Progress',       defaultHeight: '520px', event: 'complete' },
  'capsule-plunger':   { slug: 'plunger',   title: 'Spring Plunger · Launcher',    defaultHeight: '540px', event: 'launch' },
});

function formatCssSize(val) {
  if (!val) return '';
  const s = String(val).trim();
  return /^\d+(\.\d+)?$/.test(s) ? `${s}px` : s;
}

export class CapsuleElement extends HTMLElement {
  static get observedAttributes() {
    return ['width', 'height', 'grid', 'borderless', 'base', 'lazy'];
  }

  constructor() {
    super();
    this._iframe = null;
    this._lastDetail = null;
    this._onMessage = this._onMessage.bind(this);
    this._onWakeHover = () => this.wake(4500);
    this._onWakeInteract = () => this.wake(6500);

    const shadow = this.attachShadow({ mode: 'open' });
    shadow.innerHTML = `
      <style>
        :host {
          display: block;
          width: 100%;
          height: var(--capsule-default-height, 440px);
          border-radius: var(--capsule-radius, 22px);
          border: var(--capsule-border, 2.8px solid #3d2470);
          box-shadow: var(--capsule-shadow, 0 6px 0 #3d2470);
          background: transparent;
          overflow: hidden;
          box-sizing: border-box;
          contain: layout style;
        }
        :host([borderless]) {
          border: none;
          border-radius: 0;
          box-shadow: none;
        }
        iframe {
          display: block;
          width: 100%;
          height: 100%;
          border: 0;
          background: transparent;
        }
      </style>
      <iframe allow="autoplay"></iframe>
    `;
    this._iframe = shadow.querySelector('iframe');
  }

  get _meta() {
    return CAPSULE_COMPONENTS[this.tagName.toLowerCase()];
  }

  get lastDetail() {
    return this._lastDetail;
  }

  connectedCallback() {
    const meta = this._meta;
    if (meta) {
      this.style.setProperty('--capsule-default-height', meta.defaultHeight);
      this._iframe.title = this.getAttribute('title') || meta.title;
    }
    this._applySize();
    this._syncSrc();
    window.addEventListener('message', this._onMessage);
    this.addEventListener('pointerenter', this._onWakeHover, { passive: true });
    this.addEventListener('pointerdown', this._onWakeInteract, { passive: true });
    this.addEventListener('dragover', this._onWakeInteract, { passive: true });
    this.addEventListener('focusin', this._onWakeInteract, { passive: true });
  }

  disconnectedCallback() {
    window.removeEventListener('message', this._onMessage);
    this.removeEventListener('pointerenter', this._onWakeHover);
    this.removeEventListener('pointerdown', this._onWakeInteract);
    this.removeEventListener('dragover', this._onWakeInteract);
    this.removeEventListener('focusin', this._onWakeInteract);
  }

  attributeChangedCallback(name, oldVal, newVal) {
    if (oldVal === newVal) return;
    if (name === 'width' || name === 'height') {
      this._applySize();
    } else if (this.isConnected && (name === 'grid' || name === 'base' || name === 'lazy')) {
      this._syncSrc();
    }
  }

  _applySize() {
    const w = formatCssSize(this.getAttribute('width'));
    const h = formatCssSize(this.getAttribute('height'));
    if (w) this.style.width = w;
    else this.style.removeProperty('width');
    if (h) this.style.height = h;
    else this.style.removeProperty('height');
  }

  _componentUrl(bust = false) {
    const meta = this._meta;
    if (!meta) return 'about:blank';
    let base = this.getAttribute('base') || defaultBaseUrl;
    if (!base.endsWith('/')) base += '/';
    const url = new URL(`components/${meta.slug}/index.html`, base);
    if (this.hasAttribute('grid')) url.searchParams.set('grid', '1');
    if (meta.slug === 'toggle') url.searchParams.set('v', 'gulubai-3');
    if (['claw','plunger','star-pull'].includes(meta.slug)) url.searchParams.set('v', 'studio-zh-3');
    if (bust) url.searchParams.set('r', String(Date.now()));
    return url.href;
  }

  _syncSrc() {
    if (!this._iframe) return;
    if (this.hasAttribute('lazy')) this._iframe.loading = 'lazy';
    else this._iframe.removeAttribute('loading');
    const next = this._componentUrl(false);
    if (this._iframe.src !== next) this._iframe.src = next;
  }

  _onMessage(e) {
    if (!this._iframe || e.source !== this._iframe.contentWindow) return;
    const data = e.data;
    if (!data || data.type !== 'cc:event') return;

    const detail = data.detail && typeof data.detail === 'object' ? { ...data.detail } : {};
    this._lastDetail = detail;

    if (data.event) {
      this.dispatchEvent(new CustomEvent(data.event, {
        detail,
        bubbles: true,
        composed: true,
      }));
    }
    this.dispatchEvent(new CustomEvent('capsule-event', {
      detail: { component: data.component, event: data.event, ...detail },
      bubbles: true,
      composed: true,
    }));
  }

  /** Send a message directly to the component iframe */
  post(message) {
    try {
      this._iframe?.contentWindow?.postMessage(message, '*');
    } catch {}
  }

  /** Temporarily boost frame pacing to 60fps when running in `grid` mode */
  wake(ms = 5000) {
    this.post({ type: 'cc:hot', ms });
  }

  /** Hard-reload the underlying component scene */
  resetFrame() {
    if (this._iframe) this._iframe.src = this._componentUrl(true);
  }
}

export class CapsuleStarPullElement extends CapsuleElement {
  /** Trigger a 1★–5★ capsule pull programmatically */
  pull(stars = 5) {
    this.wake(8000);
    this.post({ type: 'cc:pull', stars: Math.max(1, Math.min(5, Number(stars) || 5)) });
  }
}

export class CapsuleToggleElement extends CapsuleElement {
  /** Flip the 3D capsule toggle switch programmatically */
  toggle() {
    this.wake(5000);
    this.post({ type: 'cc:toggle' });
  }
}

export class CapsuleDropzoneElement extends CapsuleElement {
  /** Clear the glass dropzone chamber back to idle */
  reset() {
    this.wake(5000);
    this.post({ type: 'cc:reset' });
  }
}

export class CapsuleClawElement extends CapsuleElement {
  /** Shuffle the 5 claw tray capsules with fresh random stickers */
  shuffle() {
    this.wake(5000);
    this.post({ type: 'cc:shuffle' });
  }
}

export class CapsuleLoaderElement extends CapsuleElement {
  /** Replay the 5-capsule rail loading & pop sequence */
  reload() {
    this.wake(8000);
    this.post({ type: 'cc:reload' });
  }
}

export class CapsulePlungerElement extends CapsuleElement {
  /** Launch the loaded breech capsule (power: 0.15..1.0) */
  launch(power = 0.95) {
    this.wake(8000);
    this.post({ type: 'cc:launch', power: Math.max(0.15, Math.min(1, Number(power) || 0.95)) });
  }
}

const ELEMENT_CLASSES = {
  'capsule-star-pull': CapsuleStarPullElement,
  'capsule-toggle':    CapsuleToggleElement,
  'capsule-dropzone':  CapsuleDropzoneElement,
  'capsule-claw':      CapsuleClawElement,
  'capsule-loader':    CapsuleLoaderElement,
  'capsule-plunger':   CapsulePlungerElement,
};

/** Register all 6 Capsule Club Custom Elements (called automatically on import) */
export function registerCapsuleElements() {
  if (typeof customElements === 'undefined') return;
  for (const [tag, Cls] of Object.entries(ELEMENT_CLASSES)) {
    if (!customElements.get(tag)) customElements.define(tag, Cls);
  }
}

registerCapsuleElements();
