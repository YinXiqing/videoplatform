declare global {
	interface Window {
		Hls: any;
	}
}

let hlsPromise: Promise<any> | null = null;

/**
 * 惰性加载 hls.js 并缓存到 window.Hls，供 VideoCard hover 预览、
 * VideoPreviewModal 等需要全局 Hls 构造器的地方使用。
 * - 多次调用共享同一个动态 import，不会重复加载
 * - 动态 import 避免把 hls.js 打进首屏 bundle
 * - import 失败时重置缓存，允许下次重试
 */
export function loadHls(): Promise<any> {
	if (typeof window === "undefined") return Promise.resolve(null);
	if (window.Hls) return Promise.resolve(window.Hls);
	if (!hlsPromise) {
		hlsPromise = import("hls.js")
			.then((mod) => {
				window.Hls = mod.default;
				return mod.default;
			})
			.catch((err) => {
				hlsPromise = null;
				throw err;
			});
	}
	return hlsPromise;
}
