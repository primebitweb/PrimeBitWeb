/** Push notifications with sound on this device (Phase 11b): browser side. */
import { apiFetch, apiGet, apiPost } from "./api";

export type PushDevice = { id: string; device: string | null; created_at: string; last_success_at: string | null; failures: number; service: string; tail: string };
export type PushConfig = { configured: boolean; public_key: string | null; categories: string[]; devices: PushDevice[] };
export type PushTestResult = { sent: number; gone: number; failed: number; devices: number };

export const getPushConfig = () => apiGet<PushConfig>("/push/config");
export const sendPushTest = () => apiPost<PushTestResult>("/push/test");
export const removePushDevice = (id: string) => apiFetch<void>(`/push/subscriptions/${id}`, { method: "DELETE" });

const ON_KEY = "pbw_push_on";

export type PushSupport = "ok" | "ios-home-screen" | "insecure" | "unsupported";

function isIos(): boolean {
  return /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

function standalone(): boolean {
  return window.matchMedia("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;
}

/** Can this browser get push notifications right now, and if not, why. */
export function pushSupport(): PushSupport {
  if (typeof window === "undefined") return "unsupported";
  if (!window.isSecureContext) return "insecure";
  const has = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  if (isIos() && !standalone()) return "ios-home-screen";
  return has ? "ok" : "unsupported";
}

/** A short name for this device, shown in the list of devices. */
export function deviceName(): string {
  const ua = navigator.userAgent;
  const os = /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) || isIos() ? "iPad" : /Android/.test(ua) ? "Android" : /Windows/.test(ua) ? "Windows" : /Mac/.test(ua) ? "Mac" : /Linux/.test(ua) ? "Linux" : "Device";
  const browser = /Edg\//.test(ua) ? "Edge" : /OPR\//.test(ua) ? "Opera" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "";
  return standalone() ? `${os} · App` : browser ? `${os} · ${browser}` : os;
}

/** Register the service worker (does nothing where push is not available). */
export function registerServiceWorker(): void {
  if (typeof window === "undefined" || !("serviceWorker" in navigator) || !window.isSecureContext) return;
  navigator.serviceWorker.register("/sw.js").catch(() => undefined);
}

function keyBytes(b64url: string): Uint8Array<ArrayBuffer> {
  const pad = "=".repeat((4 - (b64url.length % 4)) % 4);
  const raw = atob((b64url + pad).replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

function sameKey(a: ArrayBuffer | null | undefined, b: Uint8Array): boolean {
  if (!a) return false;
  const x = new Uint8Array(a);
  return x.length === b.length && x.every((v, i) => v === b[i]);
}

/** Ask for permission (must run from a tap), subscribe this browser and tell the server. */
export async function enablePush(publicKey: string): Promise<void> {
  const permission = await Notification.requestPermission();
  if (permission !== "granted") throw new Error(permission === "denied" ? "denied" : "dismissed");
  const reg = await navigator.serviceWorker.register("/sw.js");
  await navigator.serviceWorker.ready;
  const key = keyBytes(publicKey);
  let sub = await reg.pushManager.getSubscription();
  if (sub && !sameKey(sub.options.applicationServerKey, key)) {
    await sub.unsubscribe(); // the server's keys changed
    sub = null;
  }
  if (!sub) {
    try {
      sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    } catch {
      throw new Error("push_service"); // the browser could not reach its push service (Apple / Google)
    }
  }
  const json = sub.toJSON();
  await apiPost("/push/subscriptions", { endpoint: json.endpoint, keys: json.keys, device: deviceName() });
  try {
    localStorage.setItem(ON_KEY, "1");
  } catch {}
}

/** Stop push on this device only. */
export async function disablePush(): Promise<void> {
  const reg = await navigator.serviceWorker.getRegistration();
  const sub = await reg?.pushManager.getSubscription();
  if (sub) {
    await apiPost("/push/unsubscribe", { endpoint: sub.endpoint }).catch(() => undefined);
    await sub.unsubscribe().catch(() => false);
  }
  try {
    localStorage.removeItem(ON_KEY);
  } catch {}
}

/** The push address of this browser, if it is subscribed. */
export async function currentEndpoint(): Promise<string | null> {
  if (pushSupport() !== "ok") return null;
  const reg = await navigator.serviceWorker.getRegistration();
  const sub = await reg?.pushManager.getSubscription();
  return sub?.endpoint ?? null;
}

/** True when this device gets push notifications (then the in-app sound stays quiet to avoid ringing twice). */
export function pushOnHere(): boolean {
  try {
    return localStorage.getItem(ON_KEY) === "1";
  } catch {
    return false;
  }
}
