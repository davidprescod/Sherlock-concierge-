export const AVATAR_STATES = ["greeting", "idle", "listening", "thinking", "alert"];

const ASSET_CACHE = new Map();

async function resolveAvatarAsset(state, reducedMotion) {
  const safeState = AVATAR_STATES.includes(state) ? state : "idle";
  const cacheKey = `${safeState}:${reducedMotion ? "reduced" : "full"}`;
  if (ASSET_CACHE.has(cacheKey)) {
    return ASSET_CACHE.get(cacheKey);
  }

  if (reducedMotion) {
    const res = { type: "img", src: `/avatar/${safeState}.png` };
    ASSET_CACHE.set(cacheKey, res);
    return res;
  }

  const candidates = [
    { type: "video", src: `/avatar/${safeState}.webm` },
    { type: "video", src: `/avatar/${safeState}.mp4` },
    { type: "img", src: `/avatar/${safeState}.webp` },
    { type: "img", src: `/avatar/${safeState}.png` },
  ];

  for (const candidate of candidates) {
    try {
      const resp = await fetch(candidate.src, { method: "HEAD" });
      if (resp.ok) {
        ASSET_CACHE.set(cacheKey, candidate);
        return candidate;
      }
    } catch {
      // Try next fallback
    }
  }

  const fallback = { type: "img", src: `/avatar/${safeState}.png` };
  ASSET_CACHE.set(cacheKey, fallback);
  return fallback;
}

export class SherlockAvatar extends HTMLElement {
  static get observedAttributes() {
    return ["state", "size", "status-dot"];
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._greetingTimer = null;
    this._motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    this._onMotionChange = () => this.render();
  }

  connectedCallback() {
    this._motionQuery.addEventListener("change", this._onMotionChange);
    this.render();
  }

  disconnectedCallback() {
    this._motionQuery.removeEventListener("change", this._onMotionChange);
    this._clearGreetingTimer();
  }

  attributeChangedCallback(name, oldValue, newValue) {
    if (oldValue !== newValue && this.isConnected) {
      this.render();
    }
  }

  get state() {
    const val = this.getAttribute("state") || "idle";
    return AVATAR_STATES.includes(val) ? val : "idle";
  }

  set state(val) {
    this.setAttribute("state", AVATAR_STATES.includes(val) ? val : "idle");
  }

  get size() {
    return this.getAttribute("size") === "lg" ? "lg" : "sm";
  }

  set size(val) {
    this.setAttribute("size", val === "lg" ? "lg" : "sm");
  }

  _clearGreetingTimer() {
    if (this._greetingTimer) {
      clearTimeout(this._greetingTimer);
      this._greetingTimer = null;
    }
  }

  _scheduleGreetingSettle() {
    this._clearGreetingTimer();
    this._greetingTimer = setTimeout(() => {
      if (this.state === "greeting") {
        this.state = "idle";
        this.dispatchEvent(
          new CustomEvent("sherlock-state-settled", {
            bubbles: true,
            detail: { from: "greeting", to: "idle" },
          })
        );
      }
    }, 2400);
  }

  async render() {
    const state = this.state;
    const size = this.size;
    const showDot = this.hasAttribute("status-dot");
    const reducedMotion = this._motionQuery.matches;
    const px = size === "lg" ? 112 : 40;

    this._clearGreetingTimer();
    if (state === "greeting") {
      this._scheduleGreetingSettle();
    }

    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: inline-block;
          width: ${px}px;
          height: ${px}px;
          flex-shrink: 0;
        }
        .frame {
          position: relative;
          width: ${px}px;
          height: ${px}px;
          aspect-ratio: 1 / 1;
          border-radius: 50%;
          background: #18202c;
          overflow: visible;
          display: grid;
          place-items: center;
          box-sizing: border-box;
        }
        .media-wrap {
          width: 100%;
          height: 100%;
          border-radius: 50%;
          overflow: hidden;
          position: relative;
          background: radial-gradient(circle at 50% 35%, #2a3444 0%, #151c27 72%, #0f141c 100%);
          border: ${size === "lg" ? "2.5px" : "1.5px"} solid var(--ring-color, rgba(205, 162, 78, 0.65));
          transition: border-color 0.25s ease, box-shadow 0.25s ease, transform 0.25s ease;
        }
        img, video {
          width: 100%;
          height: 100%;
          object-fit: cover;
          object-position: center 18%;
          display: block;
          transform-origin: 50% 60%;
        }
        .pulse-ring {
          position: absolute;
          inset: -5px;
          border-radius: 50%;
          pointer-events: none;
          opacity: 0;
        }
        .scan-bar {
          position: absolute;
          left: 34%;
          right: 34%;
          top: 29%;
          height: 2px;
          border-radius: 999px;
          background: linear-gradient(90deg, transparent, #fde047, #f59e0b, transparent);
          box-shadow: 0 0 10px rgba(234, 179, 8, 0.95);
          opacity: 0;
          pointer-events: none;
        }
        .chest-glow {
          position: absolute;
          left: 50%;
          top: 82%;
          width: 34%;
          height: 34%;
          transform: translate(-50%, -50%);
          border-radius: 50%;
          background: radial-gradient(circle, rgba(240, 206, 128, 0.55) 0%, rgba(212, 168, 83, 0.18) 50%, transparent 72%);
          mix-blend-mode: screen;
          opacity: 0;
          pointer-events: none;
        }
        .status-dot {
          position: absolute;
          right: 0;
          bottom: 0;
          width: ${size === "lg" ? "16px" : "11px"};
          height: ${size === "lg" ? "16px" : "11px"};
          border-radius: 50%;
          border: 2px solid #0f141c;
          background: var(--dot-color, #22c55e);
          z-index: 3;
        }

        /* State themes */
        .frame[data-state="greeting"] {
          --ring-color: #d4a853;
          --dot-color: #d4a853;
        }
        .frame[data-state="idle"] {
          --ring-color: rgba(205, 162, 78, 0.65);
          --dot-color: #22c55e;
        }
        .frame[data-state="listening"] {
          --ring-color: #38bdf8;
          --dot-color: #38bdf8;
        }
        .frame[data-state="thinking"] {
          --ring-color: #eab308;
          --dot-color: #eab308;
        }
        .frame[data-state="alert"] {
          --ring-color: #f59e0b;
          --dot-color: #f59e0b;
        }
        .frame[data-state="alert"] .media-wrap {
          box-shadow: 0 0 0 3px rgba(245, 158, 11, 0.35), 0 0 18px rgba(245, 158, 11, 0.5);
        }

        /* Animations (disabled under prefers-reduced-motion) */
        @media (prefers-reduced-motion: no-preference) {
          .frame[data-state="greeting"] img,
          .frame[data-state="greeting"] video {
            animation: sherlock-cap-tip 1.15s ease-in-out 2;
          }
          .frame[data-state="greeting"] .chest-glow {
            animation: sherlock-chest-shimmer 1.15s ease-in-out 2;
          }
          .frame[data-state="idle"] img,
          .frame[data-state="idle"] video {
            animation: sherlock-breathe 3.6s ease-in-out infinite;
          }
          .frame[data-state="idle"] .chest-glow {
            opacity: 0.45;
            animation: sherlock-chest-shimmer 3.6s ease-in-out infinite;
          }
          .frame[data-state="listening"] .media-wrap {
            transform: scale(1.04) translateY(-1px);
            box-shadow: 0 0 16px rgba(56, 189, 248, 0.32);
          }
          .frame[data-state="listening"] .pulse-ring {
            opacity: 1;
            border: 2px solid rgba(56, 189, 248, 0.78);
            animation: sherlock-pulse 1.3s ease-out infinite;
          }
          .frame[data-state="thinking"] .scan-bar {
            opacity: 1;
            animation: sherlock-scan 1.05s ease-in-out infinite;
          }
          .frame[data-state="thinking"] .chest-glow {
            opacity: 0.9;
            animation: sherlock-chest-pulse 1s ease-in-out infinite;
          }
          .frame[data-state="thinking"] .pulse-ring {
            opacity: 1;
            border: 2px dashed rgba(234, 179, 8, 0.75);
            animation: sherlock-spin 3.2s linear infinite;
          }
          .frame[data-state="alert"] .pulse-ring {
            opacity: 1;
            border: 2px solid rgba(245, 158, 11, 0.9);
            animation: sherlock-pulse 1s ease-out infinite;
          }
          .frame[data-state="alert"] .chest-glow {
            background: radial-gradient(circle, rgba(245, 158, 11, 0.65) 0%, transparent 72%);
            animation: sherlock-chest-pulse 0.85s ease-in-out infinite;
          }
        }

        @keyframes sherlock-cap-tip {
          0%, 100% { transform: rotate(0deg) translateY(0) scale(1); }
          32% { transform: rotate(-6deg) translateY(-3px) scale(1.03); }
          68% { transform: rotate(4deg) translateY(-1px) scale(1.02); }
        }
        @keyframes sherlock-breathe {
          0%, 100% { transform: scale(1) translateY(0); }
          50% { transform: scale(1.025) translateY(-1px); }
        }
        @keyframes sherlock-chest-shimmer {
          0%, 100% { opacity: 0.18; transform: translate(-50%, -50%) scale(0.92); }
          50% { opacity: 0.6; transform: translate(-50%, -50%) scale(1.1); }
        }
        @keyframes sherlock-chest-pulse {
          0%, 100% { opacity: 0.35; transform: translate(-50%, -50%) scale(0.9); }
          50% { opacity: 0.95; transform: translate(-50%, -50%) scale(1.22); }
        }
        @keyframes sherlock-pulse {
          0% { transform: scale(0.96); opacity: 0.88; }
          100% { transform: scale(1.22); opacity: 0; }
        }
        @keyframes sherlock-scan {
          0%, 100% { transform: translateY(-3px) scaleX(0.85); opacity: 0.55; }
          50% { transform: translateY(4px) scaleX(1.12); opacity: 1; }
        }
        @keyframes sherlock-spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
      </style>
      <div class="frame" data-state="${state}" role="img" aria-label="Sherlock avatar (${state})">
        <div class="pulse-ring"></div>
        <div class="media-wrap">
          <img src="/avatar/${state}.png" alt="Sherlock (${state})" width="${px}" height="${px}" />
          <div class="chest-glow"></div>
          <div class="scan-bar"></div>
        </div>
        ${showDot ? '<span class="status-dot" aria-hidden="true"></span>' : ""}
      </div>
    `;

    const asset = await resolveAvatarAsset(state, reducedMotion);
    // Guard against stale async resolution if state changed mid-fetch
    if (this.state !== state || !this.isConnected) return;

    const mediaWrap = this.shadowRoot.querySelector(".media-wrap");
    if (!mediaWrap) return;

    if (asset.type === "video" && !reducedMotion) {
      const video = document.createElement("video");
      video.src = asset.src;
      video.muted = true;
      video.playsInline = true;
      video.autoplay = true;
      video.loop = state !== "greeting";
      video.setAttribute("aria-label", `Sherlock (${state})`);
      if (state === "greeting") {
        video.addEventListener("ended", () => {
          this._clearGreetingTimer();
          if (this.state === "greeting") {
            this.state = "idle";
          }
        });
      }
      const existingImg = mediaWrap.querySelector("img");
      if (existingImg) existingImg.replaceWith(video);
    } else {
      const existingImg = mediaWrap.querySelector("img");
      if (existingImg && existingImg.getAttribute("src") !== asset.src) {
        existingImg.setAttribute("src", asset.src);
      }
    }
  }
}

if (!customElements.get("sherlock-avatar")) {
  customElements.define("sherlock-avatar", SherlockAvatar);
}
