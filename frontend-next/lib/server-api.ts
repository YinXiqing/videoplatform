const BACKEND = process.env.BACKEND_URL ?? "http://localhost:5000";

export async function serverFetch(path: string, init?: RequestInit) {
	return fetch(`${BACKEND}${path}`, { cache: "no-store", ...init });
}

/** 可缓存的 SSR 请求（ISR 用）：按 revalidate 秒数缓存后端响应 */
export function serverFetchCached(
	path: string,
	revalidate: number,
	init?: RequestInit,
) {
	return fetch(`${BACKEND}${path}`, { next: { revalidate }, ...init });
}
