/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "export", // Tauri butuh static files di ./out
  images: { unoptimized: true },
  devIndicators: false, // sembunyikan ikon "N" Next.js di mode dev
};

export default nextConfig;
