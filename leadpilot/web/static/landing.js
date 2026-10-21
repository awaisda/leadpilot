(function() {
  'use strict';

  // Prevent double submissions on the lead enquiry form
  var form = document.getElementById('apply-form') || document.querySelector('#apply form');
  if (form) {
    form.addEventListener('submit', function() {
      if (form.checkValidity && !form.checkValidity()) {
        return;
      }
      var submitBtn = form.querySelector('button[type="submit"]');
      if (submitBtn && !submitBtn.disabled) {
        setTimeout(function() {
          submitBtn.disabled = true;
          submitBtn.textContent = 'Sending enquiry…';
        }, 10);
      }
    });
  }

  // Close mobile menu details dropdown when an anchor link is clicked
  var mobileMenu = document.querySelector('.mobile-nav');
  if (mobileMenu) {
    var links = mobileMenu.querySelectorAll('a');
    for (var i = 0; i < links.length; i++) {
      links[i].addEventListener('click', function() {
        mobileMenu.removeAttribute('open');
      });
    }
  }
})();
