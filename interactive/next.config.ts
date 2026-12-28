import type { NextConfig } from "next";
import path from "node:path";

const nextConfig: NextConfig = {
  output: "export",
  // GitHub Pages serves the inspector at /oci-vision-ai/ and this page one folder below it.
  basePath: process.env.NODE_ENV === "production" ? "/oci-vision-ai/learn" : "",
  trailingSlash: true,
  images: { unoptimized: true },
  turbopack: { root: path.join(__dirname) },
};

export default nextConfig;
