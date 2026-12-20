(() => {
  'use strict';

  const API = 'http://127.0.0.1:8800/api/scenes/active';

  async function switchEnvironment(scene) {
    try {
      await fetch(API, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ scene_id: scene }),
      });
    } catch (err) {
      /* 后端未就绪时静默忽略 */
    }
  }

  // 点击 dock 里的场景切换按钮 -> 后端 -> Blender 切背景世界
  document.addEventListener('click', event => {
    const btn = event.target.closest('#sceneLibrary nav button[data-k]');
    if (btn) switchEnvironment(btn.dataset.k);
  });

  const current = document.querySelector('#sceneLibrary nav button[aria-pressed="true"]')?.dataset.k
    || document.querySelector('nav button.on')?.dataset.k
    || 'moon';
  switchEnvironment(current);
})();
