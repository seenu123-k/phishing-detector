// ================================
// CACHE
// ================================
const checkedUrls = new Map();
const CACHE_DURATION = 3600000;

// ================================
// TAB LISTENER
// ================================
chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.status === 'complete' && tab.url) {

    const url = tab.url;

    if (
      url.startsWith('chrome://') ||
      url.startsWith('chrome-extension://') ||
      url.startsWith('about:') ||
      url.startsWith('edge://')
    ) return;

    const cached = checkedUrls.get(url);
    if (cached && Date.now() - cached.time < CACHE_DURATION) {
      updateBadge(tabId, cached.is_safe);
      if (!cached.is_safe) {
        showWarning(tabId, cached);
        showNotification(cached);
      }
      return;
    }

    checkUrl(url, tabId);
  }
});

// ================================
// API CALL
// ================================
async function checkUrl(url, tabId) {
  try {
    const res = await fetch('http://localhost:5000/predict', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url })
    });

    const data = await res.json();

    // ---------- SAFE NORMALIZATION ----------
    const prediction = data.prediction || 'Legitimate';
    const is_safe = prediction === 'Legitimate';

    const phishing_conf =
      data.confidence && typeof data.confidence.phishing === 'number'
        ? data.confidence.phishing
        : 0;

    const legit_conf =
      data.confidence && typeof data.confidence.legitimate === 'number'
        ? data.confidence.legitimate
        : 100;

    const normalized = {
      url,
      prediction,
      is_safe,
      confidence: {
        phishing: phishing_conf,
        legitimate: legit_conf
      },
      risk_level: data.risk_level || 'Low',
      time: Date.now()
    };

    checkedUrls.set(url, normalized);

    updateBadge(tabId, normalized.is_safe);

    if (!normalized.is_safe) {
      showWarning(tabId, normalized);
      showNotification(normalized);
    }

  } catch (err) {
    console.error('API Error:', err);
    updateBadge(tabId, null);
  }
}

// ================================
// BADGE
// ================================
function updateBadge(tabId, isSafe) {
  if (isSafe === true) {
    chrome.action.setBadgeText({ tabId, text: '✓' });
    chrome.action.setBadgeBackgroundColor({ tabId, color: '#28a745' });
  } else if (isSafe === false) {
    chrome.action.setBadgeText({ tabId, text: '!' });
    chrome.action.setBadgeBackgroundColor({ tabId, color: '#dc3545' });
  } else {
    chrome.action.setBadgeText({ tabId, text: '' });
  }
}

// ================================
// BANNER INJECTION (SAFE)
// ================================
function showWarning(tabId, data) {
  chrome.tabs.sendMessage(tabId, {
    action: "SHOW_PHISHING_BANNER",
    data: data
  });
}


// ================================
// NOTIFICATION
// ================================
function showNotification(data) {
  chrome.notifications.create({
    type: 'basic',
    iconUrl: 'icon.png',
    title: '⚠️ Phishing Website Detected',
    message:
      `Risk Level: ${data.risk_level}\n` +
      `Confidence: ${data.confidence.phishing.toFixed(1)}%`,
    priority: 2
  });
}

// ================================
// POPUP COMMUNICATION
// ================================
chrome.runtime.onMessage.addListener((req, sender, sendResponse) => {
  if (req.action === 'getResult') {
    sendResponse(checkedUrls.get(req.url) || null);
  }
});