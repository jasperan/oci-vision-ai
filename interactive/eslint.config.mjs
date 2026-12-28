import nextVitals from "eslint-config-next/core-web-vitals";
import nextTypescript from "eslint-config-next/typescript";

const config = [{ ignores: ["out/", ".next/", "src/gallery/"] }, ...nextVitals, ...nextTypescript];

export default config;
