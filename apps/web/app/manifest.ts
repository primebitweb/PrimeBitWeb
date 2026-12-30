import type { MetadataRoute } from "next";

/** Lets the system be added to the phone's Home Screen as an app: needed for push notifications on the iPhone. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "PrimeBitWeb",
    short_name: "PrimeBitWeb",
    description: "PrimeBitWeb AI Company OS",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: "#ffffff",
    theme_color: "#010F2A",
    lang: "ar",
    dir: "rtl",
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
  };
}
