"use client";
import { useEffect, useState } from "react";

const COOKIE = "age_ok=1";
const COOKIE_DAYS = 180;

/**
 * 年龄确认门：首次访问弹出确认，同意后种 cookie 跳过。
 * 客户端门（页面 HTML 仍对爬虫可见，与主流 tube 站一致）。
 */
export default function AgeGate() {
	const [open, setOpen] = useState(false);

	useEffect(() => {
		const ok = document.cookie.split(";").some((c) => c.trim() === COOKIE);
		if (!ok) setOpen(true);
	}, []);

	const accept = () => {
		// biome-ignore lint/suspicious/noDocumentCookie: 年龄确认门有意写入非敏感标记 cookie
		document.cookie = `${COOKIE}; max-age=${COOKIE_DAYS * 24 * 3600}; path=/; SameSite=Lax`;
		setOpen(false);
	};

	const decline = () => {
		window.location.href = "https://www.google.com";
	};

	if (!open) return null;

	return (
		<div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/95 p-4">
			<div className="bg-white dark:bg-[#1f1f1f] rounded-2xl shadow-2xl max-w-md w-full p-8 text-center">
				<div className="w-14 h-14 mx-auto mb-4 rounded-full bg-primary-100 dark:bg-primary-900/30 flex items-center justify-center">
					<span className="text-2xl font-bold text-primary-700 dark:text-primary-400">
						18+
					</span>
				</div>
				<h2 className="text-xl font-bold text-gray-900 dark:text-gray-100 mb-3">
					年龄确认
				</h2>
				<p className="text-sm text-gray-500 dark:text-gray-400 leading-relaxed">
					本站为成人内容平台，仅限年满 18 周岁的用户访问。
					进入本站即表示您已年满 18 周岁，并同意遵守相关法律法规与平台条款。
				</p>
				<div className="flex gap-3 mt-7">
					<button
						type="button"
						onClick={accept}
						className="flex-1 px-4 py-2.5 bg-primary-600 hover:bg-primary-700 text-white text-sm font-medium rounded-lg transition-colors"
					>
						我已满 18 岁，进入
					</button>
					<button
						type="button"
						onClick={decline}
						className="flex-1 px-4 py-2.5 bg-gray-100 dark:bg-[#2a2a2a] hover:bg-gray-200 dark:hover:bg-[#333] text-gray-700 dark:text-gray-300 text-sm font-medium rounded-lg transition-colors"
					>
						未满 18 岁，离开
					</button>
				</div>
			</div>
		</div>
	);
}
