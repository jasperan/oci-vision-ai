import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import "./globals.css";

const sans = localFont({
  variable: "--sans",
  src: [
    { path: "../gallery/fonts/plex-sans-400.woff2", weight: "400" },
    { path: "../gallery/fonts/plex-sans-500.woff2", weight: "500" },
    { path: "../gallery/fonts/plex-sans-600.woff2", weight: "600" },
  ],
});
const mono = localFont({ variable: "--mono", src: "../gallery/fonts/plex-mono-400.woff2", weight: "400", preload: false });

const title = "How to read a vision API response";
const description =
  "Confidence, IoU, precision and recall, polygons, landmarks and the sums on a bill, worked through on real photos and recorded OCI responses.";

export const metadata: Metadata = {
  title: `${title} · OCI Vision`,
  description,
  openGraph: { title, description, type: "article", images: ["https://jasperan.github.io/oci-vision-ai/social.jpg"] },
};
export const viewport: Viewport = { colorScheme: "light dark" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`}>
      <body>{children}</body>
    </html>
  );
}
