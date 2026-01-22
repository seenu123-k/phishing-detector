console.log('✅ AI Phishing Detector: Content script loaded');

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === 'SHOW_PHISHING_BANNER') {
    showBanner(request.data);
  }
});

function showBanner(data) {
  if (document.getElementById('phishing-warning-banner')) return;

  const banner = document.createElement('div');
  banner.id = 'phishing-warning-banner';

  banner.style.cssText = `
    position: fixed;
    top: 0;
    left: 0;
    right: 0;
    background: #cc0000;
    color: white;
    z-index: 999999;
    padding: 14px;
    font-family: Arial;
    display: flex;
    justify-content: space-between;
    align-items: center;
  `;

  banner.innerHTML = `
    <div>
      ⚠️ <b>PHISHING WARNING</b><br>
      Risk: ${data.risk_level}<br>
      Confidence: ${data.confidence.phishing.toFixed(1)}%
    </div>

    <div style="display:flex; gap:10px;">
      <button id="reportPhish"
        style="background:white;color:#cc0000;border:none;
               padding:6px 12px;cursor:pointer;font-weight:bold">
        🚨 Report
      </button>

      <button id="closePhishBanner"
        style="background:white;color:black;border:none;
               padding:6px 12px;cursor:pointer">
        Close
      </button>
    </div>
  `;

  document.body.prepend(banner);

  document.getElementById('closePhishBanner').onclick = () => {
    banner.remove();
  };

  document.getElementById('reportPhish').onclick = () => {
    const reportUrl =
      'https://safebrowsing.google.com/safebrowsing/report_phish/?url=' +
      encodeURIComponent(window.location.href);

    window.open(reportUrl, '_blank');
  };
}