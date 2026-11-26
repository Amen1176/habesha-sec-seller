document.addEventListener('submit',function(e){var m=(e.submitter&&e.submitter.getAttribute('data-confirm'))||e.target.getAttribute('data-confirm');if(m&&!window.confirm(m))e.preventDefault();});
document.addEventListener('error',function(e){var t=e.target;if(t&&t.tagName==='IMG'&&t.hasAttribute('data-fb'))t.remove();},true);
document.addEventListener('DOMContentLoaded',function(){document.querySelectorAll('img[data-fb]').forEach(function(i){if(i.complete&&i.naturalWidth===0)i.remove();});});
