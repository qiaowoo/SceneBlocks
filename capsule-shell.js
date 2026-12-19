(() => {
  'use strict';

  const bump = element => {
    if (!element) return;
    element.classList.remove('capsule-bump');
    void element.offsetWidth;
    element.classList.add('capsule-bump');
  };

  document.addEventListener('click', event => {
    const target = event.target.closest('button, .asset-card, #stage [data-object], #stage [data-camera]');
    if (!target) return;
    bump(target);
  });

  window.addEventListener('capsule-event', event => {
    document.body.classList.remove('capsule-event-flash');
    void document.body.offsetWidth;
    document.body.classList.add('capsule-event-flash');
    const source = event.target?.closest?.('.capsule-dialog, #assetDrawer');
    bump(source || document.querySelector('#stage'));
  });

  document.addEventListener('click', event => {
    if (event.target.closest('#snap, #play, #openCapturePod, #openViewPod')) {
      bump(document.querySelector('footer'));
    }
    if (event.target.closest('nav button')) {
      bump(document.querySelector('#stage'));
    }
  });
})();
