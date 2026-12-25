import type { NextConfig } from "next";

const API_URL = process.env.BACKEND_URL || "http://localhost:5000";

const nextConfig: NextConfig = {
	reactStrictMode: false,
	devIndicators: false,
	allowedDevOrigins: ["192.168.1.16"],
	experimental: {
		proxyClientMaxBodySize: 500 * 1024 * 1024, // 与后端 MAX_UPLOAD_SIZE 对齐
	},
	async rewrites() {
		return [
			{
				source: "/api/:path*",
				destination: `${API_URL}/api/:path*`,
			},
			{
				source: "/uploads/:path*",
				destination: `${API_URL}/uploads/:path*`,
			},
		];
	},
	images: {
		remotePatterns: [
			{ protocol: "https", hostname: "**" },
			{ protocol: "http", hostname: "**" },
		],
	},
};

export default nextConfig;
